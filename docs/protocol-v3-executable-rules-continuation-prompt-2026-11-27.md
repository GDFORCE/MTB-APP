# Continuation prompt — executable rules from the Condition Inventory (Issues 5–10)

27 November 2026. **Current.** Paste the block below into a new session to restore the context. Saving this
prompt authorizes nothing: no paid AI call, deployment, engine, app or database change, or data migration.

```text
Read AGENTS.md, then:
- docs/protocol-v3-executable-rules-requirement-2026-11-27.md (the requirement, saved unchanged);
- docs/protocol-v3-executable-rules-approval-2026-11-27.md (my approval and decisions);
- docs/protocol-v3-executable-rules-design-2026-11-27.md (the design, section 0 = the decisions);
- docs/protocol-v3-executable-rules-build-record-2026-11-27.md (what is built, tests, limitations).

Where we are: the pipeline reads the whole protocol (Issue 1, done), and the Protocol Condition Inventory finds
the "if X happens, the schedule changes" requirements (Issues 2-3, built; one NCT01852942 run, stopped at 32 of
35 calls when the OpenAI credit ran out). Issues 1-3 are committed as 3252e86. Issues 5-10 phases 1-2 are built
without paid calls in backend/app/protocol_v3/rulegen/:
- stable ids for every action, branch and exception;
- groups run in order;
- one combined input + rule request per group;
- deterministic checks;
- at most 2 targeted correction rounds;
- traceability and reports;
- --plan, --no-calls, --check.
30 new tests; the 75 earlier v3 tests and the S-103 probes (96/105) are unchanged. --check finds the 8 stuck
rules and 3 never-started activities in the 25 November NCT01852942 rules. --plan estimates $2.69 for the live run.

Check git status yourself; the rulegen work may not be committed yet.

Next actions, each needing my explicit authorization and OpenAI credit:
1. finish the NCT01852942 inventory (--instructions ci-1, about $0.25);
2. the phase 3 live rulegen run on it (about $2.7, run --plan first);
3. review that run.
A live rulegen run refuses an unfinished inventory by design.

Open decisions for me (from the build record, section 5):
- connecting v3 to the app;
- whether the engine should wait for a confirmation before treating "no record" as "did not happen"
  (confirmedCompleteBy is not read today).
Do not make paid AI calls, change the engine, app or database, or deploy without my approval.
Artifacts: .tmp/condition-inventory/nct01852942/ (inventory) and
D:/mtb_tmp/protocol-v3-runs/NCT01852942-2026-11-25/live-run/protocol.v3.json (base definition).
```
