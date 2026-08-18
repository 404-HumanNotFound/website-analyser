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
behavior), networking behavior, verbosity levels, report contents, and the
testing/refinement loop.

## 2026-08-18 — v2: Parameterise `--resource-types`
**Trigger:** Human reflection — the "everything incl. iframes/embeds" answer
had been baked in as a fixed default rather than treated as a flag, unlike
report format which was already parameterised.

**Change:** `--resource-types` reworked into named presets (`links`,
`links+images`, `standard`, `all`) plus a custom comma list, so any subset is
selectable at runtime. `all` remains only the *default* value, not a settled
design decision.

## 2026-08-18 — v3: Separate `README.md` from `AGENTS.md`
**Trigger:** Human question — pointed out `AGENTS.md` was drifting into
end-user documentation territory (a "How to run" section) that belonged in a
`README.md` instead, which didn't exist yet.

**Change:** Added `README.md` (install/requirements, usage, full options
table, examples, exit codes, license placeholder) as the user-facing doc.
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