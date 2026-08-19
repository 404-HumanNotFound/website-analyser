# Prompt Refinement Log

Tracks how `PROMPT.404analyser.md` has changed over time and why. This is
different from `AGENTS.md`'s change log: AGENTS.md records facts/decisions
about the *tool* as it's built; this file records the history of edits to the
*spec itself* — useful for understanding why a requirement is worded the way
it is, whether that came from human feedback or from Claude Code hitting a
real limitation during implementation.

Whenever `PROMPT.404analyser.md` changes, add an entry here: what triggered
it, what changed, and why. Newest entry at the bottom.

---

## 2026-08-18 — v1: Initial spec
**Trigger:** Initial request to build 404scanner.py. Clarifying questions
asked and answered before drafting:
- Dependencies: stdlib-only (no pip installs).
- Resource types: everything, including iframes/embeds.
- Report format: should be a runtime parameter, not a fixed choice.
- Two secondary items (robots.txt handling, rate-limiting) resolved with
  proposed safe defaults: respect robots.txt by default, `--delay` optional
  and off by default.

**Change:** First draft of `PROMPT.404analyser.md` and `AGENTS.md` — full CLI,
scope/off-site rules (including the sub-path "anything above is off-site"
behaviour), networking behaviour, verbosity levels, report contents, and the
testing/refinement loop.

## 2026-08-18 — v2: Parameterize `--resource-types`
**Trigger:** Human reflection — the "everything incl. iframes/embeds" answer
had been baked in as a fixed default rather than treated as a flag, unlike
report format which was already parameterized.

**Change:** `--resource-types` reworked into named presets (`links`,
`links+images`, `standard`, `all`) plus a custom comma list, so any subset is
selectable at runtime. `all` remains only the *default* value, not a settled
design decision.

## 2026-08-18 — v3: Separate `README.md` from `AGENTS.md`
**Trigger:** Human question — pointed out `AGENTS.md` was drifting into
end-user documentation territory (a "How to run" section) that belonged in a
`README.md` instead, which didn't exist yet.

**Change:** Added `README.md` (install/requirements, usage, full options
table, examples, exit codes, licence placeholder) as the user-facing doc.
Trimmed `AGENTS.md`'s "How to run" section to defer to README instead of
duplicating it. Added a step to the refinement loop instructing Claude Code to
create and keep `README.md` current as the CLI evolves.

## 2026-08-18 — v4: Add this log
**Trigger:** Human request for a record of how the prompt itself has been
refined, this conversation being the initial log.

**Change:** Added `PROMPT_REFINEMENT_LOG.md` (this file), reconstructing the
three prior refinements. Added a step to the refinement loop instructing
Claude Code to append an entry here whenever it edits `PROMPT.404analyser.md`
— including spec changes it makes on its own after hitting a real limitation
during implementation, not just human-directed ones.

## 2026-08-18 — v5: Fold the kickoff message into the spec
**Trigger:** Human question — the kickoff message given for pasting into
Claude Code was only living in chat, separate from the spec file, which meant
it would silently go stale the next time the spec changed.

**Change:** Added a "How to start" section at the top of
`PROMPT.404analyser.md` with the minimal trigger message to give Claude Code.
It deliberately stays minimal — test methodology, doc upkeep, and the
stdlib-only constraint are already covered by the refinement loop later in
the file, so the kickoff message doesn't restate them.

## 2026-08-18 — v6: Testing gap — thread-safety of the visited-set unverified
**Trigger:** Human question, after v1 was reported implemented and tested,
asking whether the visited-set's thread-safety under `--threads` had actually
been verified, and whether testing had gone beyond a handful of pages. It
hadn't: the initial testing pass used a dozen-URL fixture at default thread
count and never exercised concurrent contention on the dedup lock, despite
the refinement loop's step 3 explicitly calling for "a reasonable speed with
`--threads 10` on a few hundred pages" before considering the loop done.

**Change:** No change to `PROMPT.404analyser.md` — this was a gap in
following the existing testing loop, not a scope or requirement gap. Closed
by building a second fixture (300 pages, all cross-linking to the same 5
"hot" URLs specifically to maximise lock contention on the crawler's
discover-and-dedup step) plus a request-logging test server, then running at
`--threads 30` and `--threads 60` across 4 repeated runs. Confirmed zero
duplicate fetches and no lost referrers each time. Recorded in `AGENTS.md`.

## 2026-08-18 — v7: Testing gap — verbosity levels untested, stacking bug found
**Trigger:** Human question pointing out that `-v`/`-vv`/`-vvv` verbosity
output was never actually exercised or shown in the testing report, despite
being part of the spec's CLI surface.

**Change:** No change to `PROMPT.404analyser.md` — again a testing-process
gap, not a scope change. Testing each level individually against the fixture
server surfaced a real implementation bug: `-vv` and `-vvv` silently dropped
the running-total info that `-v` alone provides, instead of including it —
violating the spec's "Stackable (`-vv` implies `-v`)" requirement. Fixed by
folding the running total into each per-URL line at `-vv` and above (rather
than trying to interleave a `\r`-overwriting line with newline-terminated
per-URL lines, which wouldn't render sensibly). Re-verified all three levels
plus the no-flag case against the fixture server. Recorded in `AGENTS.md`.

## 2026-08-18 — v8: Explicit, enumerated acceptance checklist
**Trigger:** During implementation, Claude Code's own completion report
covered most of the spec convincingly but silently omitted two required test
items (thread-safety under concurrency, and the individual verbosity levels)
without flagging the gap. On threading, once asked directly, CC built a
proper adversarial fixture (306 pages, high lock contention, a
request-logging server, repeated runs) and confirmed it was solid. On
verbosity, once asked, it turned out only `-vv` had actually been exercised —
`-v` and `-vvv` had not. Caught by the human re-checking the report against
the spec line by line, not by CC self-auditing. The old instruction —
"confirm behaviour matches every section above" — was too open-ended to make
a partial pass visible.

**Change:** Added an explicit **Acceptance checklist** section: one checkbox
per CLI flag and core behaviour, phrased as a specific testable claim (e.g.
each verbosity level individually, each report format individually, each
resource-type preset individually), with an instruction to report pass/fail/
not-tested per line rather than in prose, and to prefer inspectable test
artefacts over narrated claims. The testing/refinement loop now points at
this checklist instead of a general "confirm the spec" instruction.

## 2026-08-18 — v9: Checklist wording fix — `--check-offsite` off item was unverifiable
**Trigger:** First read of the actual `404scanner.py` source against the
checklist. The `--check-offsite` off item claimed off-site links are
"recorded as skipped" — but `discover()` returns before ever adding an entry
for them, so nothing exists to point to as evidence, at any verbosity level.
The checklist line as written couldn't actually be satisfied by any output
the tool produces, which defeats the point of the checklist. Not a code bug —
a wording mismatch between the checklist and the (reasonable) implementation.

**Change:** Reworded the item to match how `--exclude` is already phrased:
verified externally via server log (no request made) rather than via an
internal record the tool doesn't keep. No implementation change requested.

## 2026-08-18 — v10: Protocol-detection false positive, and silently discarded diagnostics
**Trigger:** Human ran the implemented tool against a real site
(`www.substance.net`) and got a confusing result: reported as
`http://www.substance.net`, `connection-error`, target unreachable — despite
the site being fully live and reachable over HTTPS from other clients.
Investigation (verified by fetching the site directly) found two compounding
implementation gaps, both real bugs rather than spec ambiguity:
1. The site's `http://` 301-redirects straight back to `https://`, and this
   client's `https://` specifically fails to complete a TLS handshake (most
   likely bot-protection or a TLS fingerprint mismatch — a well-known
   category of gotcha for Python's stdlib `ssl`/`urllib`). `detect_scheme()`
   treated "got an HTTP response" as proof `http` was reachable without
   checking that the response was a redirect back to the scheme that had
   already failed — so it committed to a scheme that was never actually
   usable.
2. When the real crawl then followed that redirect and hit the same TLS
   failure, the error was bucketed into a generic `connection-error` with no
   underlying detail, and the redirect chain that had actually been followed
   was reset to empty on the final retry-exhausted failure — destroying the
   two pieces of information that would have made the failure
   self-explanatory instead of looking like a mystery bug.

**Change:** Tightened "Protocol detection" to require that a redirect back to
an already-failed candidate scheme doesn't count as that scheme being
reachable. Added two new requirements to "Networking behaviour": the
underlying exception detail must be captured and surfaced (not just the
categorical type), and partial redirect-chain progress must survive an
eventual failure rather than being discarded. Extended "Report contents" to
require the failure detail actually appears in the report. Added matching
Acceptance checklist items, including a fixture-based test for the exact
redirect-back-to-failed-scheme scenario, so this class of bug is caught by
the checklist next time rather than requiring a human to hit a real flaky
site again.

## 2026-08-18 — v11: `data:` URI mishandling, and lazy-loaded image support
**Trigger:** Human testing against a real site found an `<img>` using a
common lazyload pattern — a `data:image/svg+xml,...` placeholder in `src`,
with the real image URL in a `data-orig-src` attribute. The tool was
resolving the placeholder's own content as if it were a relative path and
joining it onto the site's origin, producing a garbage URL that then got
reported as a phantom 404. Root cause: `data:` was simply missing from the
existing "skip without fetching" scheme list (`mailto:`, `tel:`,
`javascript:`, `#fragment`) — an oversight, not a deliberate exclusion.

Fixing that in isolation would leave a second, related gap: once the
placeholder is correctly skipped, the *real* image URL for any lazy-loaded
`<img>` on any site using this pattern would go unchecked entirely, since it
was never in `src` to begin with. This second part is scope, not a bug — the
original spec never mentioned lazy-load attributes at all.

**Change:** Added `data:` to the Networking behaviour skip list, with an
explicit note that scheme must be checked before any URL-joining occurs (that
ordering was the actual mechanism of the bug). Added a new "Lazy-loaded
images" subsection under Resource types: when the `images` type is active,
also check a documented, deliberately non-exhaustive list of common lazy-load
attributes (`data-src`, `data-original`, `data-orig-src`, `data-lazy-src`)
alongside `src`/`srcset`. Added two matching Acceptance checklist items. The
lazy-load list is intentionally bounded — sites using an unlisted convention
are a documented known limitation, not something to chase indefinitely.

## 2026-08-18 — v12: `data:` leak persisted via a sibling code path (`srcset`)
**Trigger:** Human re-tested against the same real site after (reportedly)
applying the v11 fix, and the identical symptom recurred — data-URI SVG
markup turned into a garbage 404 path — on a different page. Hypothesis:
lazy-load implementations commonly place the placeholder in *both* `src` and
`srcset`; if the v11 fix was applied at the `src` extraction site only,
`srcset`'s separate comma-list-candidate parsing would carry the exact same
bug untouched. Not yet confirmed against the actual code — this entry
documents the spec tightening either way, since it's the correct requirement
regardless of which specific site was missed.

**Change:** Added a requirement to Networking behaviour that fetchability
filtering (`data:` and the rest) must live in exactly one function every
extraction path calls, rather than being patched into individual attribute
sites — naming the src-vs-srcset split as the concrete failure mode found in
practice. Added a checklist item specifically requiring the `data:` skip be
verified against a `srcset` placeholder, not just `src`.
