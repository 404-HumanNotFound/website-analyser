
/
Claude finished the response

Searched the web
Searched the web
Good find — and I could actually verify part of this myself. https://www.substance.net is live and serving full content when I fetch it directly. http://www.substance.net redirects to the https version, which is completely standard. So the site itself isn't down — this is a real bug in the scanner, and I think I can trace exactly what's happening.

What's actually going on (two compounding issues):

detect_scheme()'s HTTPS probe is failing for this site specifically, almost certainly a TLS-layer issue — either a certificate/handshake mismatch or bot-protection that fingerprints Python's urllib/ssl client differently from a normal browser (a very common real-world gotcha; plenty of sites behind Cloudflare or similar treat non-browser TLS handshakes with suspicion even while serving normal HTTP fine). I can reach the site over HTTPS from here, so it isn't a real outage.
detect_scheme() then falls back to HTTP — and wrongly accepts it as "working." Here's the actual bug: HTTP on this site just 301-redirects to HTTPS (again, completely standard). Look at this branch:
python
   except urllib.error.HTTPError:
       return scheme  # we connected and got a real HTTP response
A 3xx redirect is an HTTPError here (because ManualRedirectHandler.redirect_request returns None, so the opener raises instead of following it). The code treats "got any HTTP response at all" as proof the scheme works — but it never checks where that redirect points. In this case it points straight back to the HTTPS that already failed. So http gets picked as the "working" scheme when it was never actually usable on its own.

Then the real crawl makes it worse, silently. When the crawler actually fetches http://www.substance.net, it follows that same redirect to HTTPS inside perform_fetch's loop — and hits the identical TLS failure. But that failure isn't caught inside the redirect loop, so it propagates out to fetch_with_retries, which retries the whole thing from scratch (matching the retries=1 you saw) and, on final failure, returns "chain": [] — discarding the fact that a redirect was ever involved. That's why -vvv shows redirects=0 despite a redirect almost certainly having happened.
On top of that, the real exception is never surfaced. Every connection-level failure gets bucketed into just "timeout" or "connection-error" — the actual str(e) (which would likely say something like SSLError or certificate verify failed) is discarded entirely. That's the main reason this looked like a mysterious bug rather than an explainable TLS problem — the tool had the real answer and threw it away.
What I'd ask CC to fix, in order of importance:

Stop discarding the underlying exception reason — surface it (e.g. in the JSON report and at -vvv) instead of only the bucketed label. This alone would probably have told you exactly what's wrong on first run.
Don't reset chain to [] in the retry-exhausted fallback — keep whatever redirect progress was made before the failure.
Reconsider detect_scheme()'s definition of "works": a scheme that only produces a redirect back to the other, already-failed scheme shouldn't count as reachable. At minimum, a redirect response during detection should be a weaker signal than a direct 2xx/4xx.
Worth confirming the TLS root cause directly before Code touches anything — ask CC to run python3 -c "import urllib.request; urllib.request.urlopen('https://www.substance.net', timeout=10)" and show you the exact exception. That'll tell you definitively whether it's a cert issue, a TLS version/cipher mismatch, or bot-protection — and which of the fixes above actually matters most.

Once you know the real cause, I can help write this up properly for PROMPT.404analyser.md (this is a genuine spec gap, not just an implementation bug — "try https, fall back to http" was never designed to handle "http exists but only to bounce you back to the https that doesn't work") and log it in PROMPT_REFINEMENT_LOG.md.



Message collapsed

Edited 5 files, viewed a file, read a file · 3 notes
Edited 5 files, viewed a file, read a file · 3 notes
Here's the prompt to paste into CC:

Read PROMPT.404analyser.md end to end — it's changed since you last saw it,
especially "Protocol detection," "Networking behaviour," "Report contents,"
and the Acceptance checklist.

1. Run the full Acceptance checklist against the existing 404scanner.py.
   Do not rebuild. Report pass/fail/not-tested per line, same format as
   before.

2. Separately, fix these three issues, found while investigating a real
   failure against www.substance.net (a live site whose http:// redirects
   straight back to https://, and whose https:// this client can't complete
   a TLS handshake with):

   - Connection-level failures (timeout/connection-error) currently discard
     the underlying exception's message — capture and surface it, in the
     JSON report and at -vvv, alongside the existing bucketed category.
   - fetch_with_retries's retry-exhausted fallback resets the redirect chain
     to [] — preserve whatever hops were actually followed before the final
     failure instead of discarding them.
   - detect_scheme() accepts a scheme purely because it got some HTTP
     response back, even when that response is a redirect pointing straight
     back to the OTHER candidate scheme, which already failed to connect.
     That shouldn't count as "this scheme works" — see the updated Protocol
     detection section for the exact requirement. Design is your call.

3. Build a fixture that reproduces the redirect-back-to-failed-scheme
   scenario deterministically — e.g. a local server where plain HTTP returns
   a 301 to a local HTTPS listener that's deliberately unreachable (closed
   port, connection refused, or similar) — so this is verifiable without
   depending on a real external site. Use it to verify all three fixes, and
   to satisfy the new checklist items covering this.

4. Fix only what's actually found to fail, whether from the checklist run or
   the three items above. Commit each fix separately, with a message naming
   what it closes (e.g. "fix: connection-error now includes underlying
   exception message (checklist item)").

5. Update AGENTS.md with whatever you find or decide, as usual. If you need
   to touch PROMPT.404analyser.md itself for anything beyond what's already
   there, flag it back rather than editing it directly.
What changed in the spec, and why each piece matters going forward:

Protocol detection now explicitly rules out the exact failure mode you hit: a redirect back to an already-failed scheme doesn't count as "reachable." This was a genuine gap — the original spec only ever said "try https, fall back on connection failure," and never considered a scheme that technically responds but only to bounce you somewhere already known to be broken.
Networking behaviour now requires the underlying exception detail to be captured, and requires redirect-chain progress to survive a failure instead of being reset. This is the part that actually would have solved your immediate confusion first-try — with the real exception message in front of you, "why is this connection-error happening on a site that's clearly up" stops being a mystery.
The Acceptance checklist got the durable part of the fix: three new lines, including a fixture-based test for the redirect-back-to-failed-scheme scenario specifically. That's what turns this from "a bug we happened to notice because you tried a flaky real site" into something the checklist would catch on any future run, against a fixture, without needing another live site to get unlucky against.

Prompt.404analyser
Document · MD 

Prompt refinement log
Document · MD 





Claude is AI and can make mistakes. Please double-check responses.


Prompt.404analyser · MD
404scanner.py — Build Prompt for Claude Code
Spec history: see PROMPT_REFINEMENT_LOG.md for why this file looks the way it does. Append an entry there any time this file changes — including changes Claude Code makes on its own after hitting a real limitation during implementation.

How to start
With CLAUDE.md, AGENTS.md, this file, and PROMPT_REFINEMENT_LOG.md in the project directory, the first message to Claude Code only needs to be:

Implement 404scanner.py per PROMPT.404analyser.md, following the testing and refinement loop at the end of this file.

Nothing else needs handing over verbally — test methodology, documentation upkeep, and the stdlib-only constraint are already part of the spec below, not a separate instruction set kept elsewhere.

Goal
Build a single self-contained Python 3 script named 404scanner.py that recursively crawls a website starting from a given URL, checks every link and embedded resource it finds, and reports anything that returns an error status (404, other 4xx, 5xx, timeouts, connection errors). Use this file as the standing spec while iterating in Claude Code — refine the implementation, not the scope, unless a real limitation surfaces during testing. If scope has to change, update this file and AGENTS.md to match before continuing.

Hard constraints
Single file. Everything lives in 404scanner.py. No package, no companion modules, no config file.
Zero third-party dependencies. Standard library only — urllib.request, urllib.parse, urllib.robotparser, urllib.error, html.parser.HTMLParser, concurrent.futures, threading, queue, argparse, json, csv, re, dataclasses, time, sys. Anything requiring pip install is out of scope — if stdlib genuinely can't do something, flag it back instead of reaching for a dependency.
Target Python 3.9+. Avoid syntax that needs newer versions without good reason.
Must run to completion without unhandled exceptions against a real, messy website: redirects, timeouts, malformed HTML, mixed relative/absolute URLs, non-HTTP schemes, missing href/src attributes, etc.
Must handle Ctrl-C gracefully: stop dispatching new work, let in-flight requests finish or time out, print whatever summary/report has been gathered so far, and exit non-zero.
CLI
404scanner.py [options] TARGET
TARGET is a hostname or URL, optionally with a sub-path, e.g.:

example.com
https://example.com
example.com/blog
Protocol detection
If TARGET has no scheme, try https:// first. If that fails to connect (not just returns a 4xx/5xx — an actual connection failure), fall back to http://. Once a scheme is picked, use it for the whole run.

A redirect response during detection is not by itself proof that scheme works. Specifically: if a candidate scheme's only response is a redirect back to the other candidate scheme, and that other scheme has already failed to connect, this does not count as "reachable" — treat it the same as a connection failure for detection purposes. (Found via a real site where http:// 301s straight back to https://, and https:// was the one actually failing — the naive "we got an HTTP response" check picked http as "working" when neither scheme was genuinely usable.)

Scope rules
base_netloc = the host from TARGET.
base_path = the path prefix from TARGET (empty string if none given).
A discovered URL is in-scope (crawlable) only if it shares base_netloc and its path starts with base_path.
Anything else — a different host, or the same host but a path outside base_path (including paths "above" it) — is off-site.
In-scope URLs are fetched and, if HTML, parsed for more links, recursively, up to --depth.
Off-site URLs are never parsed for further links, ever. They are only fetched to check their status code, and only if --check-offsite is set. Each off-site URL is checked once per run regardless of how many in-scope pages link to it.
Example: target = example.com/blog. A link to example.com/blog/2024/post is in-scope. A link to example.com/about is off-site (same host, path outside the prefix). A link to other-site.com is off-site.
Options
Flag	Default	Description
--check-offsite	off	Also request off-site URLs to check their status code. Never crawled regardless.
--depth N	unlimited	Max recursion depth from the target. 0 = only scan the target page itself.
--threads N	5	Number of worker threads fetching pages concurrently.
-v, -vv, -vvv	none	Verbosity, see below. Stackable (-vv implies -v).
--output-mode {summary,full}	full	summary = only final counts + list of broken items. full = every issue as found, plus the summary.
--report PATH	none	Write the report to this file. If omitted, only stdout output is produced.
--report-format {text,json,csv,html}	text	Format for --report. Independent of --output-mode.
--error-codes SPEC	400-599	Which HTTP status codes count as issues. Comma-separated codes and ranges, e.g. 404,410,500-599.
--resource-types SPEC	all	What to check beyond <a href> links. Named preset or custom comma list — see "Resource types" below.
--exclude PATTERN	none	Regex on the full URL; matches are skipped entirely. Repeatable.
--timeout SECONDS	10	Per-request timeout.
--retries N	1	Retries on connection failure/timeout before marking as an error (not applied to a clean 4xx/5xx — that's already definitive).
--max-redirects N	5	Redirect chains longer than this count as an error.
--user-agent STRING	normal browser-style UA	Sent with every request.
--respect-robots / --ignore-robots	respect	Whether to honour robots.txt on the target host when deciding what to crawl.
--delay SECONDS	0	Fixed delay each thread waits between its own requests (politeness / rate limit).
Verbosity
(none): nothing until the run finishes, then the summary.
-v: running total of pages scanned / issues found as the run progresses.
-vv: adds one line per URL as each thread finishes checking it (thread id, URL, status).
-vvv: adds full detail per request — method used (HEAD/GET), redirect chain if any, response time, retry attempts.
Exit codes
0: completed, no issues found.
1: completed, issues found.
2: could not reach the target at all (both protocols failed, DNS failure, etc.).
Networking behaviour
Try HEAD first; if the server returns 405/501 or otherwise misbehaves on HEAD, fall back to GET for that URL.
Follow redirects up to --max-redirects; evaluate the final status code against --error-codes.
Thread-safe: a shared visited-set (with lock) ensures no URL is fetched twice in the same run, even under concurrency.
Skip mailto:, tel:, javascript:, and pure #fragment links without making a request.
Never discard the underlying failure reason. When a fetch ends in timeout, connection-error, or too-many-redirects, capture the original exception's message alongside the categorical type — the category alone isn't enough to debug a real failure. A generic "connection-error" with no detail behind it is a diagnosis dead-end for whoever reads the report.
Any redirect hops already followed before a fetch ultimately fails (via timeout or connection-error, not just a clean status) must still appear in that entry's redirect chain — retrying or giving up must not silently reset progress that was actually made.
Resource types
--resource-types controls what gets checked beyond <a href> links. It's a runtime parameter, not a fixed behaviour — accepts either a named preset or a custom comma-separated list of individual types.

Presets (each includes everything in the one above it):

links — <a href> only.
links+images — adds <img src>, <img srcset>.
standard — adds <link href> (stylesheets) and <script src>.
all (default) — adds <iframe src>, <embed src>, <object data>.
Individual type keywords, for a custom list: links, images, css, js, iframes. Example: --resource-types links,css,iframes checks links, stylesheets, and iframes only — skipping images and scripts.

Parsing is done with html.parser.HTMLParser — no third-party HTML parser.

Report contents
Regardless of format, each issue in the report includes: the broken URL, its status code (or error type — timeout, connection-error, too-many-redirects — plus the underlying exception detail behind that type, per "Networking behaviour" above), the page(s) that linked to it, and whether it was in-scope or off-site. In full output-mode, also include every URL successfully checked with its status. In summary mode, include only the issues plus final counts (pages scanned, resources checked, issues found, run time).

Acceptance checklist
This replaces "confirm behaviour matches the spec" with something that can't be partially done without it being visible. Every line is an individually testable claim — work through all of them with a real test run, not by reasoning about the code. Where a behaviour has multiple levels or modes (verbosity, resource-type presets, report formats), test each one individually — one passing example does not stand in for the others.

When reporting status, go line by line: pass, fail, or not tested. A prose summary that doesn't map onto every line here is not sufficient, and folding an untested item silently into "everything works" is worse than reporting it as untested. Prefer an inspectable artefact (a saved test script, fixture, or server log, per the threading test precedent) over a narrated claim — note where each artefact lives.

CLI flags

 --check-offsite off (default): off-site links are never fetched — no request is made (verify via server log, same as --exclude).
 --check-offsite on: off-site links are fetched once for status, never crawled further.
 --depth 0: only the target page itself is scanned.
 --depth N (N>0): recursion stops at exactly N levels.
 --depth unset: recursion is unbounded (limited only by scope + visited-set).
 --threads: zero duplicate fetches across a run, verified against a request-logging server (not "it didn't crash"), at two different thread counts, repeated more than once to rule out a lucky run.
 -v alone: running total of pages/issues as the run progresses; no per-URL lines.
 -vv alone: adds a per-URL line as each thread finishes (thread id, URL, status), and -v's running total is still present.
 -vvv alone: adds full per-request detail (method, redirect chain, response time, retries), and -v/-vv output is still present.
 No verbosity flag: only the final summary prints — nothing during the run.
 --output-mode summary: only final counts + issues, no per-URL success log.
 --output-mode full: every issue shown as found, plus the summary.
 --report + each of --report-format text/json/csv/html individually: file written, contents match the format and the active --output-mode.
 --error-codes with a custom spec: a code outside the spec is confirmed NOT flagged, not just that in-spec codes are.
 --resource-types: each preset (links, links+images, standard, all) and one custom list produce different, correct check counts on the same fixture page.
 --exclude: a matching URL is skipped entirely (never fetched — check the server log); two patterns at once both apply.
 --timeout: a deliberately slow/unresponsive endpoint is marked as a timeout at roughly the configured value.
 --retries: a flaky endpoint is retried the configured number of times before being marked an error.
 --max-redirects: a chain longer than the limit is an error; one within the limit is followed and evaluated on final status.
 --user-agent: the configured string is actually sent — confirmed via server log, not assumed from the code.
 --respect-robots (default): a robots.txt-disallowed path is not crawled.
 --ignore-robots: the same disallowed path IS crawled.
 --delay: a measurable pause exists between one thread's own consecutive requests.
Core behaviours

 Protocol detection: bare hostname tries https:// first, falls back to http:// only on a genuine connection failure, not a 4xx/5xx.
 Protocol detection: a candidate scheme whose only response is a redirect back to the other, already-failed candidate scheme is not accepted as reachable — test against a fixture where http:// 301s to a deliberately-unreachable https://.
 Connection-level failures (timeout, connection-error) include the underlying exception's message in the report, not just the bucketed category.
 A fetch that fails after following one or more redirects still reports the hops it completed before failing — the chain is not reset to empty just because the overall attempt failed.
 Scope: a link to a path outside the given sub-path is off-site and not crawled, even on the same host.
 Scope: a link to a different host is off-site.
 HEAD-then-GET fallback: a URL rejecting HEAD (405/501) is retried with GET and checked correctly.
 mailto:, tel:, javascript:, and #fragment-only links are skipped without making a request.
 Exit code 0 on a run with zero issues.
 Exit code 1 on a run with at least one issue.
 Exit code 2 when the target is unreachable on both protocols.
 Ctrl-C: partial results print, process exits non-zero, nothing hangs.
Testing / refinement loop for Claude Code
Implement against this spec.
Work through the Acceptance checklist above with real test runs — see that section for how to report results. Use a fixture large enough for the claim being tested (the "few hundred pages" bar exists specifically because concurrency bugs don't show up on a dozen-URL fixture).
Fix, re-run, repeat until every checklist line passes with no stack traces, at a reasonable speed with --threads 10 on a few hundred pages.
Update AGENTS.md with any decisions made or limitations discovered during implementation.
If this spec needed changing to get there, append an entry to PROMPT_REFINEMENT_LOG.md describing the trigger and the change before moving on.
Create and maintain README.md — the user-facing doc (installation/requirements, usage synopsis, full options reference, examples, exit codes, licence). Keep it separate from AGENTS.md: README is for someone using the tool, AGENTS.md is for the agent working on the code. Update README whenever a flag is added, renamed, or its default changes.
Do not add third-party dependencies to solve a problem — solve it with stdlib, or flag the limitation back instead of silently reaching for pip install.
Example usage
404scanner.py example.com
404scanner.py https://example.com/blog --depth 3 --threads 10 -vv --check-offsite
404scanner.py example.com/docs --report report.json --report-format json --output-mode summary
404scanner.py example.com --error-codes 404,410,500-599 --exclude '.*\/logout.*'














