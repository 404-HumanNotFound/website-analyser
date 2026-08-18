# Website Analyser Tools

## 404scanner.py

A single-file, dependency-free Python 3 CLI tool that recursively crawls a
website and reports broken links and resources — 404s, other 4xx/5xx status
codes, timeouts, connection errors, and redirect loops.

### Requirements

- Python 3.9 or later.
- No third-party packages. Nothing to `pip install`. Just download
  `404scanner.py` and run it.

### Install

There's no install step — it's a single script:

```
curl -O https://raw.githubusercontent.com/404-HumanNotFound/website-analyser-tools/main/404scanner.py
python3 404scanner.py --help
```

(Or just copy `404scanner.py` into your project / `PATH` and run it with
`python3`.)

### Usage

```
404scanner.py [options] TARGET
```

`TARGET` is a hostname or URL, optionally with a sub-path:

- `example.com`
- `https://example.com`
- `example.com/blog`

If no scheme is given, `https://` is tried first, falling back to `http://`
only if the connection itself fails (not just a 4xx/5xx response).

#### Scope

A discovered URL is only crawled if it shares the target's host **and** its
path starts with the target's sub-path. Anything else — a different host, or
the same host but a path outside the given sub-path (including paths "above"
it) — is treated as off-site: checked for a valid status (if
`--check-offsite` is given) but never crawled further.

### Options

| Flag | Default | Description |
|---|---|---|
| `--check-offsite` | off | Also request off-site URLs to check their status code. Never crawled regardless. |
| `--depth N` | unlimited | Max recursion depth from the target. `0` = only scan the target page itself. |
| `--threads N` | 5 | Number of worker threads fetching pages concurrently. |
| `-v`, `-vv`, `-vvv` | none | Verbosity, stackable. `-v`: an in-place running total (`Scanned: N  Issues: M`). `-vv`: one line per URL as it's checked, with the running total folded into each line. `-vvv`: adds method, redirect-hop count, response time, and retry count to each line. |
| `--output-mode {summary,full}` | `full` | `summary` = final counts + issues only. `full` = every checked URL plus the summary. |
| `--report PATH` | none | Also write the report to this file. |
| `--report-format {text,json,csv,html}` | `text` | Format for `--report`. Independent of `--output-mode`. Stdout is always plain text. |
| `--error-codes SPEC` | `400-599` | Which HTTP status codes count as issues. Comma-separated codes/ranges, e.g. `404,410,500-599`. Timeouts, connection errors, and redirect loops are always reported regardless of this setting. |
| `--resource-types SPEC` | `all` | What to check beyond `<a href>` links. Named preset or custom comma list — see below. |
| `--exclude PATTERN` | none | Regex on the full URL; matches are skipped entirely. Repeatable. |
| `--timeout SECONDS` | 10 | Per-request timeout. |
| `--retries N` | 1 | Retries on connection failure/timeout before marking as an error. Not applied to a definitive 4xx/5xx. |
| `--max-redirects N` | 5 | Redirect chains longer than this are reported as `too-many-redirects`. |
| `--user-agent STRING` | browser-style UA | Sent with every request. |
| `--respect-robots` / `--ignore-robots` | respect | Whether to honor `robots.txt` on the target host. Off-site status checks are never gated by it. |
| `--delay SECONDS` | 0 | Fixed delay each thread waits between its own requests (politeness / rate limiting). |

#### Resource types

`--resource-types` controls what gets checked beyond `<a href>` links.
Presets (each includes everything in the one above it):

| Preset | Includes |
|---|---|
| `links` | `<a href>` only |
| `links+images` | + `<img src>`, `<img srcset>` |
| `standard` | + `<link href>` (stylesheets), `<script src>` |
| `all` (default) | + `<iframe src>`, `<embed src>`, `<object data>` |

Or supply a custom comma-separated list of individual types: `links`,
`images`, `css`, `js`, `iframes`. Example: `--resource-types links,css,iframes`
checks links, stylesheets, and iframes only.

### Examples

```
404scanner.py example.com
404scanner.py https://example.com/blog --depth 3 --threads 10 -vv --check-offsite
404scanner.py example.com/docs --report report.json --report-format json --output-mode summary
404scanner.py example.com --error-codes 404,410,500-599 --exclude '.*\/logout.*'
```

### Exit codes

| Code | Meaning |
|---|---|
| `0` | Completed, no issues found. |
| `1` | Completed, issues found. |
| `2` | Could not reach the target at all (both protocols failed, DNS failure, etc.). |
| `130` | Interrupted by Ctrl-C. Partial results are still printed/written. |

### Ctrl-C

Pressing Ctrl-C stops the crawler from dispatching new work, lets in-flight
requests finish (or time out), then prints/writes whatever report it's
gathered so far and exits with code 130.

### License

No license file has been added yet — add one appropriate to how this project
will be distributed.
