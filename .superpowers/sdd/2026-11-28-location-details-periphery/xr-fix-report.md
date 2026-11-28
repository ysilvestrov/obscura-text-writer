# Cross-review fixes (location details)

- F2 fixed: `memoryRows` restore gets `then` (PUT /location-details/{cid} {mode:'shown'}) when hidden_here && !rule && mark.mode not hidden/shown; `markDetail` sends it after the first PUT with the revision from the first response. Node test of the rows in locations.mjs; the request order in locations-panel.js has no node harness (not unit-tested).
- F3 fixed: detail button, kind menu, both handlers and storyMoved respect detailBusy||kindBusy; tests in memory-kind.mjs (both directions, revisions).
- F4 fixed: exact (place_detail, markable) per scene asserted before the marking loop.
- F5 fixed: explicit expected-boolean table for record_rule and is_candidate (test renamed, traceability updated).
- F6 fixed: all twelve ids asserted.
- SPEC UI bullets updated; site memory.md uk/en updated and rehashed.
