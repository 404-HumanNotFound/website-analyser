# 404scanner.py — Build Prompt for Claude Code

> Spec history: see `PROMPT_REFINEMENT_LOG.md` for why this file looks the way
> it does. Append an entry there any time this file changes — including
> changes Claude Code makes on its own after hitting a real limitation during
> implementation.

## How to start
With `CLAUDE.md`, `AGENTS.md`, this file, and `PROMPT_REFINEMENT_LOG.md` in
the project directory, the first message to Claude Code only needs to be:

> Implement 404scanner.py per PROMPT.404analyser.md, following the testing
> and refinement loop at the end of this file.

Nothing else needs handing over verbally — test methodology, documentation
upkeep, and the stdlib-only constraint are already part of the spec below,
not a separate instruction set kept elsewhere.

## Goal
Build a single self-contained Python 3 script named `404scanner.py` that recursively
crawls a website starting from a given URL, checks every link and embedded resource
it finds, and reports anything that returns an error status (404, other 4xx, 5xx,
timeouts, connection errors). Use this file as the standing spec while iterating in
Claude Code — refine the *implementation*, not the *scope*, unless a real limitation
surfaces during testing. If scope has to change, update this file and `AGENTS.md` to
match before continuing.

## Hard constraints
- **Single file.** Everything lives in `404scanner.py`. No package, no companion
  modules, no config file.
- **Zero third-party dependencies.** Standard library only —
  `urllib.request`, `urllib.parse`, `urllib.robotparser`, `urllib.error`,
  `html.parser.HTMLParser`, `concurrent.futures`, `threading`, `queue`, `argparse`,
  `json`, `csv`, `re`, `dataclasses`, `time`, `sys`. Anything requiring `pip install`
  is out of scope — if stdlib genuinely can't do something, flag it back instead of
  reaching for a dependency.
- **Target Python 3.9+.** Avoid syntax that needs newer versions without good reason.
- Must run to completion without unhandled exceptions against a real, messy website:
  redirects, timeouts, malformed HTML, mixed relative/absolute URLs, non-HTTP
  schemes, missing `href`/`src` attributes, etc.
- Must handle Ctrl-C gracefully: stop dispatching new work, let in-flight requests
  finish or time out, print whatever summary/report has been gathered so far, and
  exit non-zero.

## CLI

```
404scanner.py [options] TARGET
```

`TARGET` is a hostname or URL, optionally with a sub-path, e.g.:
- `example.com`
- `https://example.com`
- `example.com/blog`

### Protocol detection
If `TARGET` has no scheme, try `https://` first. If that fails to *connect*
(not just returns a 4xx/5xx — an actual connection failure), fall back to
`http://`. Once a scheme is picked, use it for the whole run.

### Scope rules
- `base_netloc` = the host from `TARGET`.
- `base_path` = the path prefix from `TARGET` (empty string if none given).
- A discovered URL is **in-scope** (crawlable) only if it shares `base_netloc`
  **and** its path starts with `base_path`.
- Anything else — a different host, *or* the same host but a path outside
  `base_path` (including paths "above" it) — is **off-site**.
- In-scope URLs are fetched and, if HTML, parsed for more links, recursively, up
  to `--depth`.
- Off-site URLs are **never** parsed for further links, ever. They are only
  fetched to check their status code, and only if `--check-offsite` is set. Each
  off-site URL is checked once per run regardless of how many in-scope pages
  link to it.
- Example: target = `example.com/blog`. A link to `example.com/blog/2024/post`
  is in-scope. A link to `example.com/about` is off-site (same host, path
  outside the prefix). A link to `other-site.com` is off-site.

### Options

| Flag | Default | Description |
|---|---|---|
| `--check-offsite` | off | Also request off-site URLs to check their status code. Never crawled regardless. |
| `--depth N` | unlimited | Max recursion depth from the target. `0` = only scan the target page itself. |
| `--threads N` | 5 | Number of worker threads fetching pages concurrently. |
| `-v`, `-vv`, `-vvv` | none | Verbosity, see below. Stackable (`-vv` implies `-v`). |
| `--output-mode {summary,full}` | `full` | `summary` = only final counts + list of broken items. `full` = every issue as found, plus the summary. |
| `--report PATH` | none | Write the report to this file. If omitted, only stdout output is produced. |
| `--report-format {text,json,csv,html}` | `text` | Format for `--report`. Independent of `--output-mode`. |
| `--error-codes SPEC` | `400-599` | Which HTTP status codes count as issues. Comma-separated codes and ranges, e.g. `404,410,500-599`. |
| `--resource-types SPEC` | `all` | What to check beyond `<a href>` links. Named preset or custom comma list — see "Resource types" below. |
| `--exclude PATTERN` | none | Regex on the full URL; matches are skipped entirely. Repeatable. |
| `--timeout SECONDS` | 10 | Per-request timeout. |
| `--retries N` | 1 | Retries on connection failure/timeout before marking as an error (not applied to a clean 4xx/5xx — that's already definitive). |
| `--max-redirects N` | 5 | Redirect chains longer than this count as an error. |
| `--user-agent STRING` | normal browser-style UA | Sent with every request. |
| `--respect-robots` / `--ignore-robots` | respect | Whether to honor `robots.txt` on the target host when deciding what to crawl. |
| `--delay SECONDS` | 0 | Fixed delay each thread waits between its own requests (politeness / rate limit). |

### Verbosity
- (none): nothing until the run finishes, then the summary.
- `-v`: running total of pages scanned / issues found as the run progresses.
- `-vv`: adds one line per URL as each thread finishes checking it (thread id, URL, status).
- `-vvv`: adds full detail per request — method used (HEAD/GET), redirect chain if any, response time, retry attempts.

### Exit codes
- `0`: completed, no issues found.
- `1`: completed, issues found.
- `2`: could not reach the target at all (both protocols failed, DNS failure, etc.).

## Networking behavior
- Try `HEAD` first; if the server returns 405/501 or otherwise misbehaves on
  HEAD, fall back to `GET` for that URL.
- Follow redirects up to `--max-redirects`; evaluate the *final* status code
  against `--error-codes`.
- Thread-safe: a shared visited-set (with lock) ensures no URL is fetched twice
  in the same run, even under concurrency.
- Skip `mailto:`, `tel:`, `javascript:`, and pure `#fragment` links without
  making a request.

## Resource types
`--resource-types` controls what gets checked beyond `<a href>` links. It's a
runtime parameter, not a fixed behavior — accepts either a named preset or a
custom comma-separated list of individual types.

Presets (each includes everything in the one above it):
- `links` — `<a href>` only.
- `links+images` — adds `<img src>`, `<img srcset>`.
- `standard` — adds `<link href>` (stylesheets) and `<script src>`.
- `all` (default) — adds `<iframe src>`, `<embed src>`, `<object data>`.

Individual type keywords, for a custom list: `links`, `images`, `css`, `js`,
`iframes`. Example: `--resource-types links,css,iframes` checks links,
stylesheets, and iframes only — skipping images and scripts.

Parsing is done with `html.parser.HTMLParser` — no third-party HTML parser.

## Report contents
Regardless of format, each issue in the report includes: the broken URL, its
status code (or error type — `timeout`, `connection-error`, `too-many-redirects`),
the page(s) that linked to it, and whether it was in-scope or off-site. In `full`
output-mode, also include every URL successfully checked with its status. In
`summary` mode, include only the issues plus final counts (pages scanned,
resources checked, issues found, run time).

## Testing / refinement loop for Claude Code
1. Implement against this spec.
2. Run it against a real site you have permission to scan, or a small local
   HTTP server (`python3 -m http.server`) serving a fixture page with: a few
   good links, a few 404s, a redirect loop, one off-site link, and one link
   outside the target sub-path. Confirm behavior matches every section above.
3. Fix, re-run, repeat until it completes cleanly with correct results and no
   stack traces, at a reasonable speed with `--threads 10` on a few hundred
   pages.
4. Update `AGENTS.md` with any decisions made or limitations discovered during
   implementation.
5. If this spec needed changing to get there, append an entry to
   `PROMPT_REFINEMENT_LOG.md` describing the trigger and the change before
   moving on.
6. Create and maintain `README.md` — the user-facing doc (installation/requirements,
   usage synopsis, full options reference, examples, exit codes, license). Keep
   it separate from `AGENTS.md`: README is for someone using the tool, AGENTS.md
   is for the agent working on the code. Update README whenever a flag is added,
   renamed, or its default changes.
7. Do not add third-party dependencies to solve a problem — solve it with
   stdlib, or flag the limitation back instead of silently reaching for
   `pip install`.

## Example usage
```
404scanner.py example.com
404scanner.py https://example.com/blog --depth 3 --threads 10 -vv --check-offsite
404scanner.py example.com/docs --report report.json --report-format json --output-mode summary
404scanner.py example.com --error-codes 404,410,500-599 --exclude '.*\/logout.*'
```
