# AGENTS.md

## Project
`404scanner.py` — a single-file, stdlib-only Python 3 CLI tool that recursively
crawls a website and reports broken links/resources (4xx/5xx, timeouts, and
connection errors).

The build spec lives in `PROMPT.404analyser.md` — treat it as the source of
truth for behavior. This file tracks facts about the current implementation:
decisions made, how to run/test it, and known limitations. Expand it as the
project grows.

## Current state
- [ ] Not yet implemented

(Update this line as work proceeds: `In progress`, `Implemented — v1`, etc.)

## File structure
- `404scanner.py` — the entire tool.
- `PROMPT.404analyser.md` — build/refinement spec, source of truth for behavior.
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
- **Resource types:** fully parameterized via `--resource-types` — named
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

## How to run
See `README.md` for full installation-free usage instructions and examples —
that's the user-facing doc and should be kept in sync with the CLI. This file
only needs the quick agent-facing sanity check:
```
python3 404scanner.py example.com -vv --threads 10
```

## How to test
Point it at a small local HTTP server (`python3 -m http.server`) serving a
fixture page with: a few good links, a few 404s, a redirect loop, one off-site
link, and one link outside the target sub-path. Confirm the report matches
expectations before testing against a real remote site.

## Known limitations / TODO
- (update as discovered during implementation)

## Change log
- 2026-08-18 — Initial spec drafted: stdlib-only, all-resource-types by
  default, configurable report format, off-site checking off by default,
  robots.txt respected by default.
- 2026-08-18 — `--resource-types` reworked from a fixed "all by default"
  decision into a fully parameterized option: named presets (`links`,
  `links+images`, `standard`, `all`) plus a custom comma list.
- 2026-08-18 — Added `README.md` as the user-facing doc; AGENTS.md now
  defers to it for usage instructions instead of duplicating them.

