# Website Analyser Tools

This project has been specified by a human through the use of PROMPT.*.md files

## 404scanner.py

A single-file, dependency-free Python 3 tool that recursively crawls a website
and reports broken links and resources — 404s, other 4xx/5xx responses,
timeouts, and connection errors.

### Requirements
- Python 3.9 or later.
- No installation and no third-party dependencies — standard library only.

### Usage
```
python3 404scanner.py [options] TARGET
```

`TARGET` is a hostname or URL, optionally with a sub-path:
```
example.com
https://example.com
example.com/blog
```
If no protocol is given, `https://` is tried first, falling back to `http://`.

### Scope
Only pages under `TARGET`'s host *and* path prefix are crawled. Anything else
(a different host, or the same host but outside that path prefix) is treated
as off-site: checked for a status code only if `--check-offsite` is set, and
never crawled further.

### Options

| Flag | Default | Description |
|---|---|---|
| `--check-offsite` | off | Also request off-site URLs to check their status code. |
| `--depth N` | unlimited | Max recursion depth. `0` = only the target page. |
| `--threads N` | 5 | Number of concurrent worker threads. |
| `-v` / `-vv` / `-vvv` | none | Verbosity — running totals, per-URL lines, full per-request detail. |
| `--output-mode {summary,full}` | `full` | `summary` = final counts + issues only. `full` = every issue as found, plus the summary. |
| `--report PATH` | none | Write the report to a file. |
| `--report-format {text,json,csv,html}` | `text` | Format for `--report`. |
| `--error-codes SPEC` | `400-599` | Which status codes count as issues, e.g. `404,410,500-599`. |
| `--resource-types SPEC` | `all` | What to check besides links: a preset (`links`, `links+images`, `standard`, `all`) or a custom comma list (`links,images,css,js,iframes`). |
| `--exclude PATTERN` | none | Regex on the full URL to skip. Repeatable. |
| `--timeout SECONDS` | 10 | Per-request timeout. |
| `--retries N` | 1 | Retries on connection failure/timeout. |
| `--max-redirects N` | 5 | Redirect chains longer than this are an error. |
| `--user-agent STRING` | browser-style UA | Sent with every request. |
| `--respect-robots` / `--ignore-robots` | respect | Honour the target host's `robots.txt` when crawling. |
| `--delay SECONDS` | 0 | Per-thread pause between its own requests. |

### Examples
```
404scanner.py example.com
404scanner.py https://example.com/blog --depth 3 --threads 10 -vv --check-offsite
404scanner.py example.com/docs --report report.json --report-format json --output-mode summary
404scanner.py example.com --error-codes 404,410,500-599 --exclude '.*\/logout.*'
```

### Exit codes
- `0` — completed, no issues found.
- `1` — completed, issues found.
- `2` — could not reach the target at all.

