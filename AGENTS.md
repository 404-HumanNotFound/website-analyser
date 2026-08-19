# AGENTS.md

## Project
`404scanner.py` — a single-file, stdlib-only Python 3 CLI tool that recursively
crawls a website and reports broken links/resources (4xx/5xx, timeouts, and
connection errors).

The build spec lives in `PROMPT.404analyser.md` — treat it as the source of
truth for behaviour. This file tracks facts about the current implementation:
decisions made, how to run/test it, and known limitations. Expand it as the
project grows.

## Current state
- [x] Implemented — v1. Tested against a local fixture server covering: good
  links, 404s, a redirect loop, an off-site link (DNS failure), a link
  outside the target sub-path, robots.txt disallow rules, resource-type
  filtering, `--exclude`, `--error-codes`, `--depth`, all four report
  formats, and Ctrl-C mid-run. All three verbosity levels (`-v`/`-vv`/`-vvv`)
  were individually verified against the fixture server, including catching
  and fixing a stacking bug (see "Verbosity stacking" below).
- Thread-safety and scale: a second fixture (306 in-scope URLs, 300 pages all
  cross-linking to the same 5 "hot" URLs to maximise lock contention on
  `Crawler.discover()`) was crawled at `--threads 30` and `--threads 60`. A
  request-logging server confirmed every one of the 306 URLs was fetched
  exactly once (verified across 4 repeated runs, 0 duplicate fetches each
  time), and the referrer set on the hot URLs correctly accumulated all 300
  referring pages with none lost — i.e. the lock around the
  check-then-set-queued flag in `discover()` isn't racy under real
  concurrency, not just by code inspection.
- Second full Acceptance-checklist pass (triggered by a real failure against
  www.substance.net — see "Networking behaviour" below): every line in the
  checklist re-verified against fresh fixtures, one item per line, with
  server-log or synthetic-fixture evidence rather than inference. Found and
  fixed four real bugs in the process (three from the triggering
  investigation, one new): see the `error_detail` / `detect_scheme` /
  redirect-chain / base-URL entries under "Key design decisions" below. Every
  fix was re-verified against the full existing test suite afterward
  (small fixture, 300-page dedup fixture at `--threads 30/60`, Ctrl-C) to
  confirm no regressions.
- `data:` URI handling and lazy-load image attributes: two small fixes, see
  the corresponding entries under "Key design decisions" below. Verified
  against a dedicated fixture server serving a page with four `<img>` tags,
  each carrying the same `data:image/svg+xml,...` placeholder in `src` plus
  a real URL in one of `data-src`/`data-original`/`data-orig-src`/
  `data-lazy-src` (one of the four pointed at a deliberately-404ing path as
  a negative control). Request log confirmed the placeholder was never
  fetched and all four real URLs were, including the 404 being correctly
  surfaced as an issue rather than silently skipped.
- `data:` URI leak in `srcset` (real-world regression, not covered by the
  previous round's fixture): the previous round's fixture only put the
  `data:` placeholder in `<img src>`, never in `<img srcset>`, so it never
  exercised `srcset`'s separate comma-list parsing. See the `parse_srcset()`
  entry under "Key design decisions" below for the bug and fix. Re-verified
  the src-only case, the srcset-only case, both together, and all three
  `data-src`/`data-original`/`data-orig-src` lazy attrs against a fresh
  fixture — no regression from the refactor.

## File structure
- `404scanner.py` — the entire tool.
- `PROMPT.404analyser.md` — build/refinement spec, source of truth for behaviour.
- `PROMPT_REFINEMENT_LOG.md` — history of edits to the spec itself, and why.
- `AGENTS.md` — this file (agent-facing facts/decisions/testing process).
- `README.md` — user-facing docs (install, usage, examples). Keep in sync with the CLI as it evolves.

## Language & runtime
- Python 3.9+, standard library only. No `requirements.txt`, no virtualenv
  needed to run it.
- Uses `urllib.request` / `urllib.parse` / `urllib.robotparser` for networking,
  `html.parser.HTMLParser` for HTML parsing, `concurrent.futures.ThreadPoolExecutor`
  for threading, `argparse` for the CLI.

## Key design decisions
- **Dependencies:** stdlib-only, chosen deliberately for portability — runs
  anywhere with a base Python install, no pip access needed.
- **Resource types:** fully parameterised via `--resource-types` — named
  presets (`links`, `links+images`, `standard`, `all`) or a custom comma list
  of individual types (`links,images,css,js,iframes`). Defaults to `all`, but
  nothing about resource scope is hardcoded.
- **Report format:** a runtime parameter (`--report-format {text,json,csv,html}`),
  not a fixed choice, so different formats can be compared.
- **Off-site checking:** defaults to off (`--check-offsite` to enable). When
  enabled, off-site URLs are only ever status-checked once, never crawled.
- **Sub-path scoping:** a URL is in-scope only if it shares the target host
  *and* its path starts with the given sub-path prefix. Anything else —
  including paths "above" the given sub-path — is off-site.
- **robots.txt:** respected by default when crawling the target host;
  `--ignore-robots` overrides. A single off-site status check isn't treated as
  a crawl and isn't gated by the target's robots.txt.
- **Rate limiting:** off by default (`--delay 0`); `--delay N` adds a per-thread
  pause between that thread's own requests.
- **`--depth` semantics:** depth limits *link-following*, not *status-checking*.
  The target page is depth 0 and is always fetched (GET) and parsed for
  resources per `--resource-types`. Every resource referenced from an
  in-depth page gets its status checked regardless of depth — `--depth 0`
  still checks everything linked from the target page, it just never follows
  those links to parse *their* pages for further links. Only `<a href>`
  targets that are in-scope, HTML, and within `--depth` get recursively
  parsed. Images/CSS/JS/iframes are never parsed for further links regardless
  of depth, since they aren't navigable pages.
- **HEAD vs GET:** pages that are candidates for recursive crawling (in-scope
  `<a href>` targets within depth) are fetched with GET directly, since the
  body is needed anyway. Everything else (images/css/js/iframes, off-site
  URLs, and in-scope links beyond `--depth`) is checked with the spec's
  HEAD-first-then-GET-on-405/501 flow, since only the status code is needed.
- **Redirect handling:** implemented manually via a `urllib.request.HTTPRedirectHandler`
  subclass whose `redirect_request` returns `None`, which makes the opener
  hand back the raw 3xx response instead of auto-following it. This lets the
  crawler walk the chain itself, count hops against `--max-redirects`, and
  report `too-many-redirects` on loops (verified against a real redirect loop
  in testing).
- **robots.txt scope:** fetched once at the start of the run from the target
  host and consulted only for in-scope fetches; off-site status checks are
  exempt, matching the spec's exemption for off-site checks. If robots.txt
  itself is unreachable, the run proceeds as if everything is allowed.
- **Report structure:** `--output-mode` controls what's included (summary =
  issues + counts only; full = all checked URLs + issues + counts) for both
  the stdout printout and the `--report` file. `--report-format` only affects
  the `--report` file's format — stdout is always the human-readable text
  rendering.
- **Non-HTTP status values:** `timeout`, `connection-error`, and
  `too-many-redirects` are always treated as issues regardless of
  `--error-codes`, since that flag is documented as filtering *HTTP status
  codes* specifically — the goal statement separately calls out timeouts and
  connection errors as always-reportable.
- **URL dedup:** exact string match after stripping the fragment (no further
  normalization, e.g. `/page` and `/page/` are treated as distinct URLs).
- **Verbosity stacking:** `-v` prints an in-place (`\r`-overwritten) running
  total. `-vv` prints one line per completed URL (`[thread-N] status url`);
  to genuinely satisfy "stackable, `-vv` implies `-v`" the running total is
  folded into each of those lines (`(scanned=N, issues=M)`) rather than kept
  as a separate overwriting line, since mixing a `\r`-updating line with
  regular newline-terminated lines doesn't render sensibly. `-vvv` appends
  `method=`, `redirects=`, `time=`, `retries=` to each line. This was a real
  bug caught in review: the first implementation had `-vv`/`-vvv` silently
  drop the running-total info `-v` provides instead of including it —
  verified fixed by rerunning all three levels against the fixture server.
- **Ctrl-C:** relies on Python's default `SIGINT` → `KeyboardInterrupt`
  behaviour (no custom signal handler installed) so blocking calls
  (`queue.Queue.join()`, `time.sleep()`) get interrupted promptly. Verified
  with a subprocess-driven test: `SIGINT` sent ~2s into a slow (`--delay 1`)
  run produced partial results and exit code 130 in well under a second.
  Note for future testing: sending `kill -INT` to a process backgrounded with
  shell `&` inside a non-interactive script does *not* reliably reproduce
  Ctrl-C, because POSIX shells set `SIGINT` to ignored for such background
  jobs — that's a shell-scripting artefact, not scanner behaviour. Test via a
  real terminal Ctrl-C, or a `subprocess.Popen` + `send_signal` harness.
- **Underlying exception detail:** connection-level failures (`timeout`,
  `connection-error`) used to bucket away the actual exception, leaving no
  way to distinguish e.g. a DNS failure from a TLS handshake failure from a
  plain connection refusal. `perform_fetch` now raises a `FetchConnectionError`
  carrying the original exception (plus whatever redirect chain/URL/method it
  had reached), and `fetch_with_retries` classifies it into
  `(timeout|connection-error, detail)`. `error_detail` is synthesized (not
  exception-derived) for `too-many-redirects`, since that's a policy stop,
  not a raised exception. Per the spec's "regardless of format" wording under
  "Report contents", `error_detail` is surfaced in **all four** report
  formats (not just JSON) and appended to `-vvv` lines — narrower than the
  literal trigger prompt ("in the JSON report and at -vvv") but matching the
  actual spec section it points at.
- **Redirect chain on connection failure:** `fetch_with_retries`'s
  retry-exhausted fallback used to unconditionally reset the reported
  redirect chain to `[]`, discarding any hops genuinely followed before the
  final failure. Fixed via the same `FetchConnectionError` carrying partial
  `chain`/`current_url`/`current_method` state out of `perform_fetch`'s
  redirect loop. Verified against a real repro: an HTTP endpoint that 301s to
  an HTTPS listener whose TLS handshake fails — the report now shows
  `redirects=1` and the real SSL error message instead of `redirects=0` and a
  bare `connection-error`.
- **`detect_scheme()` redirect-back-to-failed-scheme:** previously accepted
  a scheme as "working" purely because *some* HTTP response came back,
  without checking where a redirect pointed — so a site where `http://`
  301s straight to `https://`, and `https://` fails to connect, had `http`
  picked as "working" even though neither scheme was actually usable. Fixed:
  a redirect is only accepted as proof of reachability if it doesn't resolve
  to the *other* candidate scheme on the same netloc; if it does, that
  candidate is treated the same as a connection failure. Applied
  unconditionally regardless of try order (not just "when the other scheme
  already failed") since https is always tried first — this also handles the
  rarer symmetric case (https redirecting to http on the very first attempt)
  for free, and is simpler than tracking per-scheme failure state. Verified
  against `/tmp/redirect_scheme_fixture` (a single plain-HTTP port whose only
  response is a 301 to `https://<same netloc>/`, which fails TLS
  immediately since it's not actually a TLS listener): before the fix,
  `detect_scheme()` picked `http` anyway; after, the target is correctly
  reported unreachable (exit 2).
- **Relative-link base URL bug (found during this round, not one of the
  three trigger items):** `process_item()` was passing the *pre-redirect*
  queued URL into `parse_and_enqueue()` as the base for resolving relative
  `href`/`src` values, instead of `result["final_url"]` — the URL the HTML
  body was actually served from after `perform_fetch` followed any
  redirects. Any crawled page reached via a redirect (e.g. a directory
  request like `/pages` getting a standard 301 to `/pages/`) had its
  relative links resolved against the wrong base, silently corrupting both
  the resolved URL and its scope classification (children of `/pages/` were
  computed as siblings of `/pages` and misclassified as off-site). Found
  while re-verifying the `--check-offsite` checklist item against a sub-path
  target on the 300-page fixture — nearly the whole site came back
  misclassified. Fixed by using `result["final_url"]` (falling back to the
  original URL when absent, e.g. on a non-redirected fetch) as the base.
  Re-verified against the dedup/thread-safety stress test too (zero
  duplicate fetches, unaffected).
- **`data:` URIs skipped by scheme, before URL-joining:** `SKIP_HREF_PREFIXES`
  now includes `data:` alongside `mailto:`/`tel:`/`javascript:`, so it's
  caught in `should_skip_href()` before `urljoin()` ever runs — the same
  place and same treatment as the other non-fetchable schemes, rather than
  relying on the later `scheme not in ("http", "https")` filter in
  `parse_and_enqueue()` to catch it after the fact. Matters specifically for
  inline SVG/base64 lazyload placeholders in `<img src>`, which is what
  triggered this: report a `data:` URI's own content getting treated as a
  path fragment and joined onto the target's origin, producing a phantom
  404 keyed on garbage. Verified with a fixture placeholder containing an
  unescaped `#` inside the SVG markup (a realistic case, since raw inline
  SVG often uses `#`-prefixed hex colors) — confirmed it's never requested.
- **Lazy-loaded image attributes:** when the `images` resource type is
  active, `LinkExtractor` now also reads `data-src`, `data-original`,
  `data-orig-src`, and `data-lazy-src` off `<img>` tags, alongside
  `src`/`srcset`, treating each as an independent candidate URL (see
  `LAZY_IMAGE_ATTRS`). Exists because `src` on a lazy-loaded image is
  typically just the `data:` placeholder — skipping it per the fix above,
  with nothing else, would make the `images` type blind to the real image
  rather than just no-longer-broken on the placeholder. No de-duplication
  needed beyond the existing visited-set. This list is deliberately not
  exhaustive — see "Known limitations" below.
- **`parse_srcset()` — `srcset` comma-splitting was breaking `data:` URIs
  into garbage fragments:** a real-world report (a page not covered by the
  previous round's fixture) showed the `data:` leak still happening after
  the fixes above. Root cause was *not* a missing wire-up — `should_skip_href()`
  was already the single check called uniformly for every extracted
  `(href, type)` pair in `parse_and_enqueue()`, `srcset` candidates included.
  The actual bug was upstream: `LinkExtractor` tokenized `srcset` with a
  naive `srcset.split(",")`, and a `data:` URI legitimately containing
  commas (e.g. raw, unescaped SVG path/style data like `M0,0,L1,1`) got
  chopped into multiple fragments at those internal commas. Only the first
  fragment still starts with `data:` and gets caught by
  `should_skip_href()`; the rest are schemeless garbage strings that sail
  through the check, get `urljoin()`'d onto the page's origin, and surface
  as phantom 404s. Fixed by replacing the naive split with `parse_srcset()`,
  which follows the HTML spec's actual "parse a srcset attribute" algorithm:
  the URL token is delimited by *whitespace*, not by comma — a comma is
  only a candidate separator when it immediately follows the URL with no
  intervening whitespace (i.e., no descriptor). This means a `data:` URI's
  internal commas are preserved as part of the URL and the whole thing
  reaches `should_skip_href()` intact. Note: raw *spaces* inside an
  unencoded `data:` URI still break `srcset` tokenizing, per spec — that
  matches real browser behaviour and is not a bug; only commas needed
  fixing. Verified against a fixture with the placeholder (spaces encoded,
  commas raw — the realistic authoring mistake) as the sole `srcset`
  candidate, as one of two candidates alongside a real URL, and combined
  with `src` and a lazy-load attr on the same `<img>` — all real URLs were
  fetched, the `data:` URI and its would-be fragments never were, and the
  `src`-only case was re-verified for regression.

## How to run
See `README.md` for full installation-free usage instructions and examples —
that's the user-facing doc and should be kept in sync with the CLI. This file
only needs the quick agent-facing sanity check:
```
python3 404scanner.py example.com -vv --threads 10
```

## How to test
See the **Acceptance checklist** in `PROMPT.404analyser.md` — one line per
flag and behaviour, meant to be worked through and reported on individually
rather than confirmed in prose. Use a fixture sized to the claim being tested;
concurrency bugs specifically need a few hundred pages, not a dozen, to have
a chance of surfacing.

## Working conventions
- **Patch, don't rebuild, once there's a working baseline.** If an acceptance-
  checklist pass turns up a gap, fix the specific gap and re-verify it — don't
  discard an implementation that's already passed hard-won tests (e.g.
  concurrency under contention) just because a *different*, unrelated item
  wasn't yet confirmed. "Not tested" isn't the same claim as "broken."
- **Commit incrementally.** Once a checklist item passes, commit that fix on
  its own with a message naming the checklist line it closes. This keeps an
  inspectable trail of what each round of testing actually caught, rather than
  one large diff that hides it.
- **Full rebuilds are a deliberate, separate experiment**, not a default
  response to a testing gap — e.g. "does the current spec produce a clean
  pass from a blank slate." Run that in a throwaway branch/directory and
  compare against the working baseline; don't let it replace the baseline.

## Known limitations / TODO
- No `<base href>` tag support — relative URLs are always resolved against
  the fetching page's own final URL (post-redirect, if any — see the
  relative-link base URL fix above), never a page-declared `<base>`.
- HTML bodies are capped at 2MB (`MAX_BODY_BYTES`) when read for parsing;
  content beyond that is silently truncated before feeding to the parser.
- `srcset` parsing takes the URL from each comma-separated candidate and
  ignores width/density descriptors — fine for status-checking purposes.
- robots.txt is fetched once at run start; a site that changes it mid-crawl
  won't be picked up.
- No persistent state across runs — every run starts fresh (no resume/cache).
- Lazy-load image attributes are checked via a fixed, non-exhaustive list
  (`data-src`, `data-original`, `data-orig-src`, `data-lazy-src` —
  `LAZY_IMAGE_ATTRS`). A site using some other convention (e.g.
  `data-lazy`, `data-echo`, a `<noscript>` fallback image, or a JS
  framework's own attribute) won't have that image checked. Not special-
  cased deliberately — see the "Lazy-loaded images" section of
  `PROMPT.404analyser.md`.

## Change log
- 2026-08-18 — Initial spec drafted: stdlib-only, all-resource-types by
  default, configurable report format, off-site checking off by default,
  robots.txt respected by default.
- 2026-08-18 — `--resource-types` reworked from a fixed "all by default"
  decision into a fully parameterised option: named presets (`links`,
  `links+images`, `standard`, `all`) plus a custom comma list.
- 2026-08-18 — Added `README.md` as the user-facing doc; AGENTS.md now
  defers to it for usage instructions instead of duplicating them.
- 2026-08-18 — Implemented v1 (`404scanner.py`). No spec changes needed —
  all interpretive calls (depth semantics, HEAD/GET selection, report
  structure, non-HTTP-status error handling) are documented above as
  implementation decisions, not scope changes.
- 2026-08-18 — `How to test` now points at the Acceptance checklist in
  `PROMPT.404analyser.md` instead of the old dozen-URL fixture description.
  Added `Working conventions`: patch a working implementation instead of
  rebuilding it when a testing gap turns up, commit incrementally per
  checklist item, and treat a full rebuild as a deliberate separate
  experiment rather than a default response.
- 2026-08-18 — Second Acceptance-checklist pass, triggered by a real failure
  against www.substance.net (http:// redirecting straight back to an
  unreachable https://). Every checklist line re-verified fresh; found and
  fixed four bugs: connection-level failures discarding the underlying
  exception message, the redirect chain being reset to `[]` on
  retry-exhausted failure, `detect_scheme()` accepting a scheme whose only
  response redirected back to the other already-failed scheme, and (found
  independently during this pass) relative links being resolved against the
  pre-redirect URL instead of the final one. Each fix committed separately
  and re-verified against the full existing suite (small fixture, 300-page
  dedup fixture at `--threads 30/60`, Ctrl-C). No `PROMPT.404analyser.md`
  changes needed on my part — the spec was already updated with the new
  Protocol detection rule, Networking behaviour requirements, and checklist
  items before this session started.
- 2026-08-19 — Two fixes per the updated "Networking behaviour" and
  "Resource types" spec sections: `data:` URIs are now skipped by scheme in
  `should_skip_href()` before any `urljoin()` call, instead of relying on
  the post-join scheme filter to catch them; and, when the `images`
  resource type is active, `LinkExtractor` now also reads
  `data-src`/`data-original`/`data-orig-src`/`data-lazy-src` off `<img>`
  tags as independent candidate URLs, so a lazy-loaded image whose `src` is
  just a `data:` placeholder still gets its real URL checked. Both verified
  against a dedicated fixture server (see "Current state" above). Each fix
  committed separately. No `PROMPT.404analyser.md` changes needed — the
  spec already covered both before this session started.
- 2026-08-19 — Follow-up: the `data:` leak recurred on a real page not
  covered by the previous fixture. The previous round's `should_skip_href()`
  fix was already present and already correctly wired as a single check
  called uniformly for every extracted URL — no refactor was needed there.
  The actual gap was `srcset`'s own tokenizing: a naive `.split(",")` broke
  `data:` URIs containing raw commas (e.g. unescaped SVG path data) into
  garbage fragments before `should_skip_href()` ever saw them whole. Fixed
  with `parse_srcset()`, a spec-correct (whitespace-delimited, not
  comma-delimited) tokenizer — see the `parse_srcset()` entry under "Key
  design decisions" above. Verified against a fresh fixture covering the
  `srcset`-only case (the one that had leaked through), the `src`-only case
  (regression check), and both combined with a lazy-load attr on the same
  `<img>`. Single commit — no separate refactor commit was needed since the
  single-function shape already existed.