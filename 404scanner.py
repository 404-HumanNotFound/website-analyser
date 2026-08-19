#!/usr/bin/env python3
"""404scanner.py -- recursively crawl a website and report broken links/resources.

Single-file, stdlib-only. See PROMPT.404analyser.md for the full spec.
"""

import argparse
import csv
import io
import json
import queue
import socket
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from dataclasses import dataclass, field
from html import escape as html_escape
from html.parser import HTMLParser

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36 404scanner/1.0"
)

REDIRECT_CODES = (301, 302, 303, 307, 308)

RESOURCE_PRESETS = {
    "links": {"links"},
    "links+images": {"links", "images"},
    "standard": {"links", "images", "css", "js"},
    "all": {"links", "images", "css", "js", "iframes"},
}
VALID_RESOURCE_TYPES = {"links", "images", "css", "js", "iframes"}

SKIP_HREF_PREFIXES = ("mailto:", "tel:", "javascript:", "data:")

# Not exhaustive -- see "Known limitations" in AGENTS.md.
LAZY_IMAGE_ATTRS = ("data-src", "data-original", "data-orig-src", "data-lazy-src")

MAX_BODY_BYTES = 2_000_000


# --------------------------------------------------------------------------
# Option parsing helpers
# --------------------------------------------------------------------------

def parse_error_codes(spec):
    codes = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            lo, hi = part.split("-", 1)
            lo, hi = int(lo), int(hi)
            if lo > hi:
                raise ValueError(f"invalid range: {part}")
            codes.update(range(lo, hi + 1))
        else:
            codes.add(int(part))
    if not codes:
        raise ValueError("no error codes specified")
    return codes


def parse_resource_types(spec):
    spec = spec.strip()
    if spec in RESOURCE_PRESETS:
        return set(RESOURCE_PRESETS[spec])
    types = set()
    for part in spec.split(","):
        part = part.strip().lower()
        if not part:
            continue
        if part not in VALID_RESOURCE_TYPES:
            raise ValueError(f"unknown resource type: {part}")
        types.add(part)
    if not types:
        raise ValueError("no resource types specified")
    return types


def error_codes_type(spec):
    try:
        return parse_error_codes(spec)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc))


def resource_types_type(spec):
    try:
        return parse_resource_types(spec)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc))


def parse_target(target):
    """Split TARGET into (scheme_or_None, netloc, base_path)."""
    if "://" in target:
        parts = urllib.parse.urlsplit(target)
        return parts.scheme, parts.netloc, parts.path
    if "/" in target:
        netloc, _, rest = target.partition("/")
        return None, netloc, "/" + rest
    return None, target, ""


def normalize_base_path(path):
    if not path or path == "/":
        return ""
    return path.rstrip("/")


class Scope:
    def __init__(self, base_netloc, base_path):
        self.base_netloc = base_netloc.lower()
        self.base_path = normalize_base_path(base_path)

    def in_scope(self, url):
        parts = urllib.parse.urlsplit(url)
        if parts.netloc.lower() != self.base_netloc:
            return False
        if not self.base_path:
            return True
        path = parts.path or "/"
        return path == self.base_path or path.startswith(self.base_path + "/")


def strip_fragment(url):
    parts = urllib.parse.urlsplit(url)
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, parts.query, ""))


def should_skip_href(href):
    if not href:
        return True
    h = href.strip()
    if not h or h.startswith("#"):
        return True
    low = h.lower()
    return any(low.startswith(p) for p in SKIP_HREF_PREFIXES)


def parse_srcset(srcset):
    """Split a srcset attribute into candidate URLs.

    Per the HTML spec's "parse a srcset attribute" algorithm, candidates are
    comma-separated but the URL token itself is delimited by *whitespace*,
    not by comma -- a URL may legitimately contain commas (most commonly a
    `data:` URI holding raw, unencoded SVG path/style markup, e.g.
    `M0,0,L1,1`). Naively splitting the whole attribute on "," breaks such a
    URI into garbage fragments that don't start with "data:" and so slip
    past should_skip_href(), each getting urljoin()'d into a phantom path.
    Stopping URL collection only at whitespace (falling back to comma only
    when the collected token ends in one, meaning no descriptor followed)
    avoids that regardless of scheme.
    """
    urls = []
    i, n = 0, len(srcset)
    while i < n:
        while i < n and (srcset[i].isspace() or srcset[i] == ","):
            i += 1
        if i >= n:
            break
        start = i
        while i < n and not srcset[i].isspace():
            i += 1
        url = srcset[start:i]
        if url.endswith(","):
            # No descriptor for this candidate -- the trailing comma(s) are
            # the separator, not part of the URL.
            url = url.rstrip(",")
            if url:
                urls.append(url)
            continue
        if url:
            urls.append(url)
        # Skip the trailing descriptor (e.g. "2x", "480w") up to the next comma.
        while i < n and srcset[i] != ",":
            i += 1
    return urls


# --------------------------------------------------------------------------
# HTML link extraction
# --------------------------------------------------------------------------

class LinkExtractor(HTMLParser):
    """Extracts (url, resource_type) pairs from an HTML document."""

    def __init__(self, resource_types):
        super().__init__(convert_charrefs=True)
        self.resource_types = resource_types
        self.found = []

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        attrs_dict = {k.lower(): v for k, v in attrs if k}

        if tag == "a" and "links" in self.resource_types:
            href = attrs_dict.get("href")
            if href:
                self.found.append((href.strip(), "link"))

        elif tag == "img" and "images" in self.resource_types:
            src = attrs_dict.get("src")
            if src:
                self.found.append((src.strip(), "image"))
            srcset = attrs_dict.get("srcset")
            if srcset:
                for url in parse_srcset(srcset):
                    self.found.append((url, "image"))
            for attr in LAZY_IMAGE_ATTRS:
                lazy_src = attrs_dict.get(attr)
                if lazy_src:
                    self.found.append((lazy_src.strip(), "image"))

        elif tag == "link" and "css" in self.resource_types:
            rel = (attrs_dict.get("rel") or "").lower()
            href = attrs_dict.get("href")
            if href and "stylesheet" in rel:
                self.found.append((href.strip(), "css"))

        elif tag == "script" and "js" in self.resource_types:
            src = attrs_dict.get("src")
            if src:
                self.found.append((src.strip(), "js"))

        elif tag in ("iframe", "embed") and "iframes" in self.resource_types:
            src = attrs_dict.get("src")
            if src:
                self.found.append((src.strip(), "iframe"))

        elif tag == "object" and "iframes" in self.resource_types:
            data = attrs_dict.get("data")
            if data:
                self.found.append((data.strip(), "iframe"))


# --------------------------------------------------------------------------
# Networking
# --------------------------------------------------------------------------

class ManualRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Disables automatic redirect-following so we can count/inspect hops."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def build_opener():
    return urllib.request.build_opener(ManualRedirectHandler)


class FetchConnectionError(Exception):
    """A connection-level failure inside perform_fetch's redirect loop.

    Carries whatever redirect progress had already been made (chain,
    in-flight URL/method) so a caller can report it instead of losing it.
    """

    def __init__(self, original, chain, current_url, current_method):
        self.original = original
        self.chain = chain
        self.current_url = current_url
        self.current_method = current_method
        super().__init__(str(original))


def classify_connection_error(exc):
    """Bucket a connection-level exception into ('timeout'|'connection-error', detail)."""
    reason = exc.reason if isinstance(exc, urllib.error.URLError) else exc
    error_type = "timeout" if isinstance(reason, (TimeoutError, socket.timeout)) else "connection-error"
    return error_type, str(exc)


def perform_fetch(url, method, opener, timeout, max_redirects, user_agent, read_body=False):
    """Single attempt (no retry). Returns a result dict, or raises
    FetchConnectionError (carrying any redirect progress made so far) on a
    connection-level failure (timeout / connection error)."""
    chain = []
    current_url = url
    current_method = method

    while True:
        req = urllib.request.Request(current_url, method=current_method,
                                      headers={"User-Agent": user_agent})
        body = b""
        content_type = ""
        try:
            resp = opener.open(req, timeout=timeout)
            status = resp.getcode()
            headers = resp.headers
            content_type = headers.get("Content-Type", "") or ""
            if read_body and "html" in content_type.lower():
                body = resp.read(MAX_BODY_BYTES)
            resp.close()
        except urllib.error.HTTPError as e:
            status = e.code
            headers = e.headers
            content_type = (headers.get("Content-Type", "") or "") if headers else ""
            e.close()
        except (urllib.error.URLError, OSError, TimeoutError, socket.timeout) as e:
            raise FetchConnectionError(e, chain, current_url, current_method) from e

        if current_method == "HEAD" and status in (405, 501):
            current_method = "GET"
            continue

        if status in REDIRECT_CODES:
            loc = headers.get("Location") if headers else None
            if not loc:
                return {"status": status, "chain": chain, "final_url": current_url,
                        "method": current_method, "content_type": content_type, "body": body,
                        "error_detail": ""}
            chain.append(current_url)
            if len(chain) > max_redirects:
                detail = f"exceeded --max-redirects={max_redirects} (stopped at {current_url})"
                return {"status": "too-many-redirects", "chain": chain, "final_url": current_url,
                        "method": current_method, "content_type": content_type, "body": body,
                        "error_detail": detail}
            current_url = urllib.parse.urljoin(current_url, loc)
            continue

        return {"status": status, "chain": chain, "final_url": current_url,
                "method": current_method, "content_type": content_type, "body": body,
                "error_detail": ""}


def fetch_with_retries(url, method, opener, timeout, max_redirects, user_agent, retries,
                        read_body=False):
    attempts = 0
    error_type = "connection-error"
    error_detail = ""
    chain = []
    last_url = url
    last_method = method
    while True:
        try:
            result = perform_fetch(url, method, opener, timeout, max_redirects, user_agent,
                                    read_body=read_body)
            result["retries_used"] = attempts
            return result
        except FetchConnectionError as fce:
            chain = fce.chain
            last_url = fce.current_url
            last_method = fce.current_method
            error_type, error_detail = classify_connection_error(fce.original)

        if attempts >= retries:
            return {"status": error_type, "chain": chain, "final_url": last_url,
                    "method": last_method, "content_type": "", "body": b"",
                    "retries_used": attempts, "error_detail": error_detail}
        attempts += 1


def load_robots(scheme, netloc, user_agent, timeout):
    rp = urllib.robotparser.RobotFileParser()
    robots_url = f"{scheme}://{netloc}/robots.txt"
    rp.set_url(robots_url)
    try:
        req = urllib.request.Request(robots_url, headers={"User-Agent": user_agent})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
        rp.parse(raw.splitlines())
    except Exception:
        rp.parse([])  # unreachable robots.txt -> treat as allow-all
    return rp


def detect_scheme(netloc, opener, timeout, user_agent):
    """Try https:// then http://, picking the first one that's genuinely usable.

    A redirect response alone isn't proof a scheme works: if a candidate's
    only response is a redirect back to the *other* candidate scheme (same
    netloc), that doesn't count as reachable -- it's just bouncing you to
    the scheme we're either about to try, or already found unusable.
    """
    for scheme in ("https", "http"):
        other_scheme = "http" if scheme == "https" else "https"
        test_url = f"{scheme}://{netloc}/"
        req = urllib.request.Request(test_url, method="HEAD", headers={"User-Agent": user_agent})
        try:
            opener.open(req, timeout=timeout).close()
            return scheme  # definitive 2xx
        except urllib.error.HTTPError as e:
            status = e.code
            location = e.headers.get("Location") if e.headers else None
            e.close()
            if status in REDIRECT_CODES and location:
                resolved = urllib.parse.urlsplit(urllib.parse.urljoin(test_url, location))
                if resolved.scheme == other_scheme and resolved.netloc == netloc:
                    continue  # bounces straight to the other candidate -- not proof this works
            return scheme  # a definitive status (4xx/5xx, or a redirect elsewhere)
        except (urllib.error.URLError, OSError, TimeoutError):
            continue
    return None


# --------------------------------------------------------------------------
# Crawler
# --------------------------------------------------------------------------

@dataclass
class ResultEntry:
    url: str
    in_scope: bool
    rtype: str
    referrers: set = field(default_factory=set)
    queued: bool = False
    checked: bool = False
    was_crawled: bool = False
    status: object = None
    method: str = ""
    redirect_chain: list = field(default_factory=list)
    elapsed: float = 0.0
    retries: int = 0
    error_detail: str = ""


class Crawler:
    def __init__(self, args, scope, opener, robots, target_url, error_codes, resource_types,
                 exclude_patterns):
        self.args = args
        self.scope = scope
        self.opener = opener
        self.robots = robots
        self.target_url = target_url
        self.error_codes = error_codes
        self.resource_types = resource_types
        self.exclude_patterns = exclude_patterns

        self.max_depth = args.depth
        self.num_threads = args.threads
        self.timeout = args.timeout
        self.max_redirects = args.max_redirects
        self.retries = args.retries
        self.user_agent = args.user_agent
        self.delay = args.delay
        self.check_offsite = args.check_offsite
        self.respect_robots = args.respect_robots
        self.verbosity = args.verbosity

        self.results = {}
        self.lock = threading.Lock()
        self.q = queue.Queue()
        self.stop_event = threading.Event()

        self.checked_count = 0
        self.issue_count = 0
        self.target_unreachable = False
        self.elapsed = 0.0

    def is_excluded(self, url):
        return any(p.search(url) for p in self.exclude_patterns)

    def classify_error(self, status):
        if isinstance(status, str):
            return True
        return status in self.error_codes

    def discover(self, url, referrer, depth, rtype, is_offsite):
        if self.is_excluded(url):
            return
        if is_offsite and not self.check_offsite:
            return
        with self.lock:
            entry = self.results.get(url)
            if entry is None:
                entry = ResultEntry(url=url, in_scope=not is_offsite, rtype=rtype)
                self.results[url] = entry
            if referrer:
                entry.referrers.add(referrer)
            if entry.queued:
                return
            entry.queued = True
        self.q.put((url, depth, rtype, is_offsite))

    def worker_loop(self, idx):
        while True:
            if self.stop_event.is_set():
                return
            try:
                item = self.q.get(timeout=0.5)
            except queue.Empty:
                continue
            try:
                self.process_item(idx, *item)
            except Exception as exc:  # never let one bad URL kill the run
                if self.verbosity:
                    print(f"[thread-{idx}] error processing {item[0]}: {exc}", file=sys.stderr)
            finally:
                self.q.task_done()

    def process_item(self, idx, url, depth, rtype, is_offsite):
        if self.stop_event.is_set():
            return

        if not is_offsite and self.respect_robots and self.robots is not None:
            if not self.robots.can_fetch(self.user_agent, url):
                if self.verbosity >= 3:
                    print(f"[thread-{idx}] skipped (robots.txt): {url}")
                return

        if self.delay:
            time.sleep(self.delay)

        is_crawl_candidate = (
            rtype == "link" and not is_offsite
            and (self.max_depth is None or depth <= self.max_depth)
        )
        method = "GET" if is_crawl_candidate else "HEAD"

        start = time.time()
        result = fetch_with_retries(url, method, self.opener, self.timeout, self.max_redirects,
                                     self.user_agent, self.retries, read_body=is_crawl_candidate)
        elapsed = time.time() - start

        with self.lock:
            entry = self.results[url]
            entry.checked = True
            entry.was_crawled = is_crawl_candidate
            entry.status = result["status"]
            entry.method = result.get("method", method)
            entry.redirect_chain = result.get("chain", [])
            entry.elapsed = elapsed
            entry.retries = result.get("retries_used", 0)
            entry.error_detail = result.get("error_detail", "")
            self.checked_count += 1
            is_issue = self.classify_error(entry.status)
            if is_issue:
                self.issue_count += 1
            if url == self.target_url and result["status"] in ("timeout", "connection-error"):
                self.target_unreachable = True
            checked_snapshot = self.checked_count
            issue_snapshot = self.issue_count

        self.log_progress(idx, url, result, elapsed, checked_snapshot, issue_snapshot)

        if is_crawl_candidate and isinstance(result["status"], int) \
                and 200 <= result["status"] < 300 and "html" in result.get("content_type", "").lower():
            # Relative links must resolve against the URL the body actually came
            # from, not the pre-redirect URL we originally requested.
            base_url = result.get("final_url") or url
            self.parse_and_enqueue(base_url, result.get("body", b""), depth)

    def parse_and_enqueue(self, page_url, body, depth):
        try:
            text = body.decode("utf-8", errors="replace")
        except Exception:
            return
        extractor = LinkExtractor(self.resource_types)
        try:
            extractor.feed(text)
            extractor.close()
        except Exception:
            pass

        for href, ftype in extractor.found:
            if should_skip_href(href):
                continue
            new_url = urllib.parse.urljoin(page_url, href)
            new_url = strip_fragment(new_url)
            scheme = urllib.parse.urlsplit(new_url).scheme
            if scheme not in ("http", "https"):
                continue
            child_in_scope = self.scope.in_scope(new_url)
            self.discover(new_url, page_url, depth + 1, ftype, is_offsite=not child_in_scope)

    def log_progress(self, idx, url, result, elapsed, checked_count, issue_count):
        if self.verbosity <= 0:
            return
        if self.verbosity == 1:
            print(f"\rScanned: {checked_count}  Issues: {issue_count}", end="", flush=True)
            return
        status = result["status"]
        line = f"[thread-{idx}] {status} {url} (scanned={checked_count}, issues={issue_count})"
        if self.verbosity >= 3:
            chain = result.get("chain") or []
            extra = f" method={result.get('method')} redirects={len(chain)} time={elapsed:.3f}s retries={result.get('retries_used', 0)}"
            line += extra
            detail = result.get("error_detail")
            if detail:
                line += f" detail={detail!r}"
        print(line)

    def run(self):
        self.discover(self.target_url, None, 0, "link", is_offsite=False)
        start_time = time.time()
        threads = []
        for i in range(self.num_threads):
            t = threading.Thread(target=self.worker_loop, args=(i,), daemon=True)
            t.start()
            threads.append(t)
        try:
            self.q.join()
        finally:
            self.stop_event.set()
            for t in threads:
                t.join(timeout=self.timeout + 2)
            if self.verbosity == 1:
                print()
            self.elapsed = time.time() - start_time

    def build_report(self):
        all_entries = [e for e in self.results.values() if e.checked]
        issues = [e for e in all_entries if self.classify_error(e.status)]
        pages_scanned = sum(1 for e in all_entries if e.was_crawled)
        resources_checked = sum(1 for e in all_entries if not e.was_crawled)
        return {
            "target": self.target_url,
            "elapsed": self.elapsed,
            "pages_scanned": pages_scanned,
            "resources_checked": resources_checked,
            "issues": sorted(issues, key=lambda e: e.url),
            "all": sorted(all_entries, key=lambda e: e.url),
            "target_unreachable": self.target_unreachable,
        }


# --------------------------------------------------------------------------
# Report rendering
# --------------------------------------------------------------------------

def fmt_status(status):
    return str(status)


def entry_to_dict(e):
    return {
        "url": e.url,
        "status": e.status,
        "in_scope": e.in_scope,
        "type": e.rtype,
        "method": e.method,
        "redirect_chain": e.redirect_chain,
        "referrers": sorted(e.referrers),
        "response_time": round(e.elapsed, 4),
        "retries": e.retries,
        "error_detail": e.error_detail or None,
    }


def render_text(report, output_mode):
    lines = []
    lines.append(f"404scanner report for {report['target']}")
    lines.append(f"Run time: {report['elapsed']:.2f}s")
    lines.append(f"Pages scanned: {report['pages_scanned']}")
    lines.append(f"Resources checked: {report['resources_checked']}")
    lines.append(f"Issues found: {len(report['issues'])}")
    if report["target_unreachable"]:
        lines.append("WARNING: target could not be reached at all")
    lines.append("")

    if output_mode == "full":
        lines.append("--- All checked URLs ---")
        if not report["all"]:
            lines.append("(none)")
        for e in report["all"]:
            scope = "in-scope" if e.in_scope else "off-site"
            lines.append(f"[{fmt_status(e.status)}] {e.url} ({e.rtype}, {scope})")
        lines.append("")

    lines.append("--- Issues ---")
    if not report["issues"]:
        lines.append("None")
    for e in report["issues"]:
        scope = "in-scope" if e.in_scope else "off-site"
        refs = ", ".join(sorted(e.referrers)) or "(start URL)"
        lines.append(f"[{fmt_status(e.status)}] {e.url} ({e.rtype}, {scope})")
        lines.append(f"    linked from: {refs}")
        if e.error_detail:
            lines.append(f"    detail: {e.error_detail}")
    return "\n".join(lines)


def render_json(report, output_mode):
    data = {
        "target": report["target"],
        "elapsed": report["elapsed"],
        "pages_scanned": report["pages_scanned"],
        "resources_checked": report["resources_checked"],
        "issue_count": len(report["issues"]),
        "target_unreachable": report["target_unreachable"],
        "issues": [entry_to_dict(e) for e in report["issues"]],
    }
    if output_mode == "full":
        data["all_checked"] = [entry_to_dict(e) for e in report["all"]]
    return json.dumps(data, indent=2)


def render_csv(report, output_mode):
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["is_issue", "url", "status", "type", "scope", "method", "referrers",
                      "error_detail"])
    rows = report["all"] if output_mode == "full" else report["issues"]
    issue_urls = {e.url for e in report["issues"]}
    for e in rows:
        writer.writerow([
            "yes" if e.url in issue_urls else "no",
            e.url,
            e.status,
            e.rtype,
            "in-scope" if e.in_scope else "off-site",
            e.method,
            "; ".join(sorted(e.referrers)),
            e.error_detail,
        ])
    return buf.getvalue()


def render_html(report, output_mode):
    def row(e, is_issue):
        scope = "in-scope" if e.in_scope else "off-site"
        refs = html_escape(", ".join(sorted(e.referrers)))
        detail = html_escape(e.error_detail) if e.error_detail else ""
        cls = "issue" if is_issue else "ok"
        return (f"<tr class='{cls}'><td>{html_escape(fmt_status(e.status))}</td>"
                f"<td>{html_escape(e.url)}</td><td>{html_escape(e.rtype)}</td>"
                f"<td>{scope}</td><td>{refs}</td><td>{detail}</td></tr>")

    issue_urls = {e.url for e in report["issues"]}
    issue_rows = "\n".join(row(e, True) for e in report["issues"]) or "<tr><td colspan='6'>None</td></tr>"

    all_section = ""
    if output_mode == "full":
        all_rows = "\n".join(row(e, e.url in issue_urls) for e in report["all"])
        all_section = f"""
        <h2>All checked URLs</h2>
        <table>
          <tr><th>Status</th><th>URL</th><th>Type</th><th>Scope</th><th>Referrers</th><th>Detail</th></tr>
          {all_rows}
        </table>
        """

    return f"""<!doctype html>
<html><head><meta charset="utf-8"><title>404scanner report</title>
<style>
body {{ font-family: sans-serif; margin: 2em; }}
table {{ border-collapse: collapse; width: 100%; margin-bottom: 2em; }}
th, td {{ border: 1px solid #ccc; padding: 4px 8px; text-align: left; font-size: 0.9em; }}
tr.issue {{ background: #fdd; }}
</style></head>
<body>
<h1>404scanner report for {html_escape(report['target'])}</h1>
<p>Run time: {report['elapsed']:.2f}s | Pages scanned: {report['pages_scanned']} |
Resources checked: {report['resources_checked']} | Issues found: {len(report['issues'])}</p>
<h2>Issues</h2>
<table>
  <tr><th>Status</th><th>URL</th><th>Type</th><th>Scope</th><th>Referrers</th><th>Detail</th></tr>
  {issue_rows}
</table>
{all_section}
</body></html>
"""


RENDERERS = {
    "text": render_text,
    "json": render_json,
    "csv": render_csv,
    "html": render_html,
}


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def build_arg_parser():
    parser = argparse.ArgumentParser(
        prog="404scanner.py",
        description="Recursively crawl a website and report broken links/resources.",
    )
    parser.add_argument("target", help="Hostname or URL, optionally with a sub-path.")
    parser.add_argument("--check-offsite", action="store_true", default=False,
                         help="Also request off-site URLs to check their status code.")
    parser.add_argument("--depth", type=int, default=None,
                         help="Max recursion depth from the target. 0 = only the target page.")
    parser.add_argument("--threads", type=int, default=5, help="Number of worker threads.")
    parser.add_argument("-v", dest="verbosity", action="count", default=0,
                         help="Increase verbosity (stackable: -v, -vv, -vvv).")
    parser.add_argument("--output-mode", choices=["summary", "full"], default="full")
    parser.add_argument("--report", default=None, help="Write the report to this file.")
    parser.add_argument("--report-format", choices=["text", "json", "csv", "html"], default="text")
    parser.add_argument("--error-codes", type=error_codes_type, default="400-599",
                         help="Comma-separated codes/ranges that count as issues.")
    parser.add_argument("--resource-types", type=resource_types_type, default="all",
                         help="Named preset (links, links+images, standard, all) or custom list.")
    parser.add_argument("--exclude", action="append", default=[],
                         help="Regex on the full URL; matches are skipped. Repeatable.")
    parser.add_argument("--timeout", type=float, default=10, help="Per-request timeout (s).")
    parser.add_argument("--retries", type=int, default=1,
                         help="Retries on connection failure/timeout before marking as an error.")
    parser.add_argument("--max-redirects", type=int, default=5,
                         help="Redirect chains longer than this count as an error.")
    parser.add_argument("--user-agent", default=DEFAULT_USER_AGENT)
    robots_group = parser.add_mutually_exclusive_group()
    robots_group.add_argument("--respect-robots", dest="respect_robots", action="store_true",
                               default=True, help="Honor robots.txt on the target host (default).")
    robots_group.add_argument("--ignore-robots", dest="respect_robots", action="store_false",
                               help="Ignore robots.txt on the target host.")
    parser.add_argument("--delay", type=float, default=0,
                         help="Fixed delay each thread waits between its own requests.")
    return parser


def compile_excludes(patterns, parser):
    import re
    compiled = []
    for p in patterns:
        try:
            compiled.append(re.compile(p))
        except re.error as exc:
            parser.error(f"invalid --exclude regex {p!r}: {exc}")
    return compiled


def main():
    parser = build_arg_parser()
    args = parser.parse_args()

    exclude_patterns = compile_excludes(args.exclude, parser)

    scheme, netloc, raw_path = parse_target(args.target)
    if not netloc:
        parser.error(f"could not parse target: {args.target!r}")

    opener = build_opener()

    if scheme is None:
        scheme = detect_scheme(netloc, opener, args.timeout, args.user_agent)
        if scheme is None:
            print(f"error: could not reach {netloc} over https or http", file=sys.stderr)
            sys.exit(2)

    target_url = f"{scheme}://{netloc}{raw_path}"
    scope = Scope(netloc, raw_path)

    robots = None
    if args.respect_robots:
        robots = load_robots(scheme, netloc, args.user_agent, args.timeout)

    crawler = Crawler(args, scope, opener, robots, target_url, args.error_codes,
                       args.resource_types, exclude_patterns)

    interrupted = False
    try:
        crawler.run()
    except KeyboardInterrupt:
        interrupted = True
        print("\nInterrupted by user -- showing partial results.", file=sys.stderr)

    report = crawler.build_report()

    text_output = render_text(report, args.output_mode)
    print(text_output)

    if args.report:
        content = RENDERERS[args.report_format](report, args.output_mode)
        try:
            with open(args.report, "w", encoding="utf-8", newline="" if args.report_format == "csv" else None) as f:
                f.write(content)
        except OSError as exc:
            print(f"error: could not write report to {args.report}: {exc}", file=sys.stderr)

    if interrupted:
        sys.exit(130)
    if report["target_unreachable"]:
        sys.exit(2)
    if report["issues"]:
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()
