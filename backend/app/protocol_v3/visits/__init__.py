"""Visit and path map (step 2, after the condition list): every visit, event, branch and link of a protocol with
quotations, and every complete path through them, computed by the program.

- ``tables``: the program's own reading of ruled schedule tables (a second reader, never the main source);
- ``requests``: the AI instructions (vi-1) and tasks: FRAME, DETAIL per section, REPAIR, REVIEW per section;
- ``model``: the store, and how replies are cleaned and merged (nothing the AI writes is dropped or renamed);
- ``paths``: the checks and the path builder;
- ``run``: the run (reuses the condition list's client, cache keys, quotation checks and replay);
- ``report``: visits.md with the paths as one flowchart.

Design: docs/protocol-v3-visit-path-inventory-design-2026-12-01.md.
"""
