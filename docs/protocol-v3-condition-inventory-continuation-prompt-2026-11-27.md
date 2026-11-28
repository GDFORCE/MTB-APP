# Continuation prompt — protocol v3, condition inventory (27 November 2026)

**Current.** Paste the block below into a new Claude Code session opened in the repo to get the context back.
It replaces the earlier launchers for this work (listed in [claude-code-prompts-index.md](claude-code-prompts-index.md)).
Saving it does not authorize paid AI calls, deployment, clinical policy changes or data migration.

```text
You are continuing my work on MTB-APP (D:\MTB_Intern_work_folder\APP-New-approch\MTB-APP, branch
kit/protocol-rules). Read these first, in this order, and check git status yourself (nothing from this
work is committed):
  1. AGENTS.md
  2. docs/protocol-v3-condition-inventory-continuation-prompt-2026-11-27.md (this prompt and the status in it)
  3. docs/audits/nct01852942-condition-inventory-evaluation-2026-11-27.md (results, costs, changes applied)
  4. docs/protocol-v3-condition-inventory-design-2026-11-27.md (design revision 3.1; requirement and
     amendment files it links)
  5. docs/protocol-v3-pdf-preservation-handover-2026-11-27.md (issue 1, step 1)

What we are doing: we are fixing, one issue at a time, why the protocol-to-schedule pipeline misses
"what happens if something happens" rules.
  Issue 1 - the AI must get the complete protocol: DONE.
  Issue 2 - identify every "if/when X happens, Y changes" condition: BUILT and evaluated once.
  Next - make the schedule act on the conditions: NOT STARTED.

Where things are:
- Step 1, backend/app/protocol_v3/parse.py: one record per PDF page, with the PDF's own text exact and
  LlamaParse tables, diagrams, picture text and scanned text each labelled. The markdown is built from
  those records and checked word by word. CLI: python -m app.protocol_v3 <pdf> --out <dir> --pages-only
  [--llamaparse-json <saved reply>].
- Condition inventory, backend/app/protocol_v3/conditions/: sections from the protocol's own headings,
  one model call per section with the complete protocol as a cached shared prefix and the task last,
  program quotation checks with one repair round, a per-section completeness review, then consolidation.
  CLI: python -m app.protocol_v3.conditions <step-1 dir> [--plan] [--no-calls] [--instructions ci-1|ci-2]
  [--option pathway|summary] [--cache-mode explicit|implicit].
  - Instructions ci-2 are the default (will/shall = must, per-action timing, different triggers stay
    separate, compact one-line JSON). ci-1 is kept word for word, its hash pinned in a test, so the
    first run can be finished.
  - Explicit cache breakpoints are the default.
  - The pathway and summary switches are OFF until tested.
- Scoring: backend/scripts/condition_inventory_score.py against
  docs/audits/nct01852942-condition-reference-2026-11-27.json (94 requirements, 18 relationships,
  quotations verified; not yet reviewed by me).
- Local, git-ignored artifacts in .tmp/condition-inventory/:
  - nct01852942/step1, with conditions/ holding the first run's calls, inventory and reports;
  - s103/step1 (Syneos, 100 pages) and s100/step1 (ARENA, 191 pages), step 1 only.
  - Saved LlamaParse replies: .tmp/s103-llamaparse/provider-result.json and
    .tmp/protocol-preservation-test/s100-provider.json. The earlier v3 run (baseline):
    D:/mtb_tmp/protocol-v3-runs/NCT01852942-2026-11-25/.

Results so far (NCT01852942, one live run, instructions ci-1):
- 94/94 reference requirements present, 126/127 actions, 14/18 cross-section links, 623/623 quotations
  verified. The old v3 rules found 14/94.
- Cost $3.04 actual vs $2.24 estimated.
- The run stopped at 32 of 35 calls when the OpenAI credit ran out: the reviews of S15 and S16 and the
  consolidation are missing.
- Known gaps: R23 (resume or increase dose after a reduction) missing; about 17% noise (objectives,
  logistics); duplicates not merged yet.
- With the later changes, a ci-2 run on NCT01852942 is estimated at $2.38 (--plan, reasoning not
  included).

Rules for working with me:
- No paid calls (OpenAI or LlamaParse) without my explicit approval for that specific run. The OpenAI
  account currently has no credit. Use --plan for estimates, saved replies and --no-calls for checks.
- Accuracy comes first. Do not lower reasoning effort or remove safeguards to save cost. Keep costs
  measurable, and report estimated and actual usage separately.
- No protocol-specific hardcoding. Do not guess unstated values.
- For a new issue, I usually send a written requirement. Save it unchanged under docs/, propose the
  design for my approval, then build. Save prompts and designs under docs/ and keep
  docs/claude-code-prompts-index.md and docs/claude-code-next-prompt.md current.
- Explain in plain language. Verify claims with commands or files before stating them.
- Tests: from backend/, run
  python -X utf8 -m pytest tests/test_protocol_v3_conditions.py tests/test_protocol_v3_parse.py tests/test_protocol_v3_pipeline.py tests/test_protocol_v3_engine.py -q -p no:cacheprovider
  (75 should pass). Do not run the whole backend suite at once (see AGENTS.md).

Waiting on me:
(a) Credit, then approval to finish the first run
    (python -m app.protocol_v3.conditions ../.tmp/condition-inventory/nct01852942/step1 --instructions ci-1,
    about $0.25) and/or one ci-2 test run (about $2.38).
(b) My review of the reference set.
(c) The next stage (Issues 5-10): turn the inventory into inputs and executable rules. My requirement is
    docs/protocol-v3-executable-rules-requirement-2026-11-27.md and its design is
    docs/protocol-v3-executable-rules-design-2026-11-27.md; the design awaits my approval and its section 8
    decisions. The Issues 1-3 work is committed as 3252e86.
    Later stages, not yet started: patient-scenario testing of the rules, and engine fixes (a visit waiting
    on an unknown prerequisite shows "overdue"; the order of steps within a visit is not checked).

Start by confirming what you read, run the tests, and give me a short status (about 10 lines). Then ask me
what to do next. Do not start building or calling the model before I answer.
```
