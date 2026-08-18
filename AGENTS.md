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
  the fetching page's own URL.
- HTML bodies are capped at 2MB (`MAX_BODY_BYTES`) when read for parsing;
  content beyond that is silently truncated before feeding to the parser.
- `srcset` parsing takes the URL from each comma-separated candidate and
  ignores width/density descriptors — fine for status-checking purposes.
- robots.txt is fetched once at run start; a site that changes it mid-crawl
  won't be picked up.
- No persistent state across runs — every run starts fresh (no resume/cache).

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