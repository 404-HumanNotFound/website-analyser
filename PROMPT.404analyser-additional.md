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