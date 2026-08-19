Read PROMPT.404analyser.md again — "Networking behaviour" and "Resource
types" both changed, plus two new Acceptance checklist items.

1. Fix: data: URIs (e.g. an inline SVG lazyload placeholder in <img src>)
   are being resolved as if they were a relative path and joined onto the
   target's origin, producing a phantom 404. data: needs to be recognised
   by scheme and skipped before any URL-joining happens — same treatment
   as mailto:/tel:/javascript:/#fragment, which are already handled
   correctly.

2. Add: when the images resource-type is active, also check these
   lazy-load attributes if present on an <img> tag, alongside src/srcset —
   data-src, data-original, data-orig-src, data-lazy-src. Treat each as an
   independent candidate URL; don't worry about de-duplication, the
   existing visited-set handles that. This list is deliberately not
   exhaustive — if you hit a site using some other convention, note it in
   AGENTS.md's Known limitations rather than trying to special-case it.

3. Verify both against a fixture page containing a real lazyload-style tag
   (data: placeholder in src, real URL in data-orig-src or similar) —
   confirm the placeholder never gets fetched or turned into a garbage URL,
   and the real URL does get checked.

4. Commit the two fixes separately, each with a message naming what it
   closes.

5. Update AGENTS.md as usual.
