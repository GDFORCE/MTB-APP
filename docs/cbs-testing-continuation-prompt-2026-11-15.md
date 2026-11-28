# Current continuation: test the independent CBS approach

Saved 15 November 2026. This replaces the 14 November app-integration launcher as the current next
action. The owner's latest instruction is to keep CBS separate from kit and build/test the approach
with clarification handling and guardrails. Earlier protocol-as-code prompts remain preserved.

```text
Read AGENTS.md, prototypes/cbs/README.md and docs/cbs-implementation-status-2026-11-15.md.
Check git status and the actual code. Preserve unrelated work.

CURRENT SCOPE
CBS is a separate local experiment under prototypes/cbs. Do not integrate it into kit, change the
application databases, migrate patients or change schedule authority. It has its own local SQLite
store and API, input declarations, clarification/version workflow and isolated generated-code runtime.
The owner wants to test whether an AI can write the scheduling program and helper functions a
protocol needs, instead of forcing it into kit's fixed vocabulary.

WHAT EXISTS
- Four-call source-only generation pipeline, declared site/enrollment/runtime inputs, typed history
  fields and reviewer questions. No participant data goes to the generation client.
- QuickJS WebAssembly sandbox inside disposable workers. No host capabilities. Time/memory/output
  budgets, deterministic inputs and strict output validation.
- Three explicitly hand-authored constructed reference programs: calendar/missed visits, crossover,
  and cycles/lab gates/dose levels. Together: 21 scenarios and 71 independent expected checks.
- Mechanical source, coverage, timing-basis and output checks; independent expected cases; immutable
  versions and experimental releases; pinned synthetic records; local authenticated test screen.
- This demonstrates execution and guards. It is not proof of live LLM extraction accuracy.

NEXT WORK
1. Run the CBS tests from prototypes/cbs: python -m pytest tests/test_cbs.py -q.
   Inspect any failures; do not loosen the guards to pass them.
2. Test a permitted real protocol with independent expected cases. CRD/09 is available locally at:
   D:/Patient Visit Schedules-20260429T140317Z-3-001/Patient Visit Schedules/full_protocol/Protocols/
   1  CRD-09_Protocol_Version 01_12Aug16_Final.pdf
   Its pregnancy follow-up and vital-window wording contain source questions; do not silently pick
   a reading or copy the illustrative crossover fixture as if it were that protocol.
3. Specify expected scenarios from the document independently of generated code. Include the normal
   path, every supported stop/withdrawal branch, unknown actual dose dates, timing anchors, windows,
   source conflicts and continuing safety follow-up. Use actual output counts for stated totals.
   Expected values must not be obtained by running the generated implementation.
4. Check CBS provider configuration without printing secrets. CBS does not load backend/.env.
   Use an explicitly configured OPENAI_API_KEY and CBS_MODEL. Keep the default four-request budget,
   no automatic retries or fallback, and do not run a paid corpus batch. If configuration is absent,
   report what is missing and continue independent offline work.
5. Run live generation when configured and within that budget. Record source reading, schema,
   representation, required-data, execution, display and verifier failures separately. Do not turn
   a rejection into a successful analysis, truncate a source, guess a calendar or bypass a question.
6. Show the actual clarification questions with quotes/pages to the owner. Record answers with who,
   when and rationale. Rebuild a new version and reverify; do not edit generated programs by hand.
7. Extend CBS from reproduced general failures, rather than adding a CRD-only conditional to the
   trusted core. Add regression scenarios and guardrail tests. Keep kit code and saved schedules
   untouched. Shared helper promotion remains a reviewed code change.
8. Record measured results and remaining limitations in a dated CBS status document. Maintain the
   prompt index and next launcher. Do not claim that a finite test set covers all protocols.

BOUNDARIES
- Synthetic participants only. No real-patient enrollment, migration, deployment or policy changes.
- No protocol PDFs, provider keys, access tokens, stores or test records in Git.
- Evidence presence, reader agreement and passing generated self-tests are not independent proof.
- Source questions and missing inputs must stay visible; dependent outputs remain pending.
- Existing historical prompts about integrating protocol-as-code into kit are not current CBS scope.

FINISH WITH
What ran, which independent cases passed/failed, source questions still open, changes made, guardrails
verified, whether any live calls were made, and the next concrete test. Use plain language.
```
