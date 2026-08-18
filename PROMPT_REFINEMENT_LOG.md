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
