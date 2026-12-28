# Current continuation prompt

**Current next action (28 December 2026):** [screens-71-to-100-prompt-2026-12-28.md](screens-71-to-100-prompt-2026-12-28.md): numbers 71 to 100 of the screens PDF in one job. It replaces the three prompts of the same day. **Built on 28 December 2026, not committed**; two yes/no answers about older data are open.

**Now next:** read [handover-another-account-2026-12-28.md](handover-another-account-2026-12-28.md), then the prompt below.

**After it:** [screens-101-to-319-prompt-2026-12-28.md](screens-101-to-319-prompt-2026-12-28.md), ready to use: numbers 101 to 319 (the end of the PDF) in one prompt. It replaces the three prompts for 101 to 131, 132 to 200 and 201 to 319.

**Current next action (26 December 2026):** The screen-by-screen audit of every profile except the patient is finished ([its prompt](profile-audit-continuation-prompt-2026-12-26.md) is no longer needed). The owner picks what to fix from the report, which is kept outside the repository. The actions below are still open too.

**Current next action (21 December 2026):** Ayutra sets up Firebase for push notifications by following [firebase-push-setup-ayutra-2026-12-21.md](firebase-push-setup-ayutra-2026-12-21.md) (Parts 1–4). The Android app ID is now `com.ayutra.mytrialboard`. Then Claude builds the new APK and tests every notification on a phone (Part 5). The notifications themselves are built ([plan and status](notifications-plan-2026-12-21.md)).

**Current next action (19 December 2026):** Finish the [standalone Android APK release](android-render-apk-continuation-prompt-2026-12-19.md). Render and Atlas were reachable on the verified deploy. The Android preview profile is configured locally. Verify the current hosted authentication settings, Expo project access and signing, then build and test the APK.

**Current next action (9 December 2026, later):** [brief-full-detail-coder-prompt-2026-12-09.md](brief-full-detail-coder-prompt-2026-12-09.md) is built (record: last section of [brief-engine-2026-12-07.md](brief-engine-2026-12-07.md)). Every saved template now fails the check until regenerated: none defines `BRIEF_DISAGREEMENTS`. The owner decides whether to regenerate templates (paid writer calls, or hand runs) and re-save the trials. No paid AI runs without asking; nothing was re-saved.

**Earlier (8 December 2026):** add OpenAI credits, then upload the Picankibart PDF again in Add Trial to finish the brief run (stopped at the narrative step on no credits; 21 answers saved). Handover: [handover-picankibart-brief-run-2026-12-08.md](handover-picankibart-brief-run-2026-12-08.md).

**Earlier (1 December 2026, evening):** the owner reads the new pipeline's code line by line ([schedule-pipeline-code-2026-12-01.md](schedule-pipeline-code-2026-12-01.md)); step 3 is rebuilt as one schedule program per protocol written from the visit map and accepted when every case passes ([record](protocol-v3-schedule-program-design-2026-12-01.md)). Then the paid test run on NCT01852942 (conditions, visits, schedule), still needing the owner's approval.

**Earlier (1 December 2026, later):** the owner reviews the NCT01852942 answer key
([readable](audits/nct01852942-visit-path-reference-2026-12-01.md)), then approves the paid test run (about $0.25 to
finish the condition list + about $1 for visits and paths, Flex estimates). The three commands and the scorer are in
the [design record, section 7b](protocol-v3-visit-path-inventory-design-2026-12-01.md). The theory test already passes:
the key's own structure forms exactly its 9 paths after the path-builder fixes.

**Earlier the same day:** the owner decides on the first live run of the new visits-and-paths stage
(step 2b, [design and build record](protocol-v3-visit-path-inventory-design-2026-12-01.md)). It is built and tested
with a scripted model; no paid call has been made. Choose the protocol first: NCT02365467's PDF is only printed pages
51–100 of 200 (its map can never be complete); NCT01852942 is whole but its condition list needs its 4 missing calls
(about $0.25) before the visits stage (about $1 on Flex, estimate) can run. Then build a reference list of visits,
links and paths for that protocol, checked by the owner, to measure what was missed. Step 3 (the flow map reading the
visit map) comes after.

To resume, paste:

```text
Read AGENTS.md and docs/protocol-v3-visit-path-inventory-design-2026-12-01.md. Step 2b (visits and paths) is built
(backend/app/protocol_v3/visits). My decisions: <protocol for the live run>, <live run approved yes/no>. No closed
lists: what the AI writes is kept, never renamed or dropped. No paid AI calls beyond what I approve here.
```

**Superseded next action (29 November 2026):** run the first live Add Trial walkthrough using the
[Flow Map runbook](flow-map-real-run-runbook-2026-11-28.md). New uploads use Flow Map by default and need OpenAI credit.

Earlier the same day (one pipeline built, kit business days fixed), the owner:
- looks at the example screens, <https://claude.ai/artifact/58jdAUXDaJKz99i6ju2z8D>;
- decides on the live pipeline run on NCT01852942, with
  `python -m app.flowmap.pipeline D:/NCT01852942__Prot_SAP_000.pdf --out .tmp/condition-inventory/nct01852942 --live`
  (it resumes the ci-1 list: about $0.25 for its 4 missing calls, then about $3.96 for the map; it needs OpenAI credit);
- decides when to start stage D, integration behind a switch (design sections 9–13).

The earlier list (stages A–C built; kit fix since done):
1. Whether to fix kit's business-day counting to the new standard (design section 11).
2. Whether to approve the live stage C run on NCT01852942. First the condition list is finished (about $0.25), then
   the map is drawn (about $3.96). Both need OpenAI credit.
3. When to start stage D: storage, real-trial screens and integration behind a switch.

To resume, paste:

```text
Read AGENTS.md and docs/flow-map-design-2026-11-28.md (sections 9-11). Stages A-C of the flow map are built
(backend/app/flowmap, flowmap_routes.py, frontend/src/features/flowmap). My decisions: <kit fix yes/no>,
<live stage C run yes/no>, <stage D now/later>. Keep protocol_v3 and S-103 unchanged; no paid AI calls beyond
what I approved here.
```

Earlier next action (28 November 2026, later): the owner reviews the keyword list
[flow-map-keywords-v0-2026-11-28.md](flow-map-keywords-v0-2026-11-28.md) and answers its three questions.** Can run
in parallel: the ChatGPT v2 prompt below, whose replies cross-check the list.

Before that list existed, the next action was for the owner to send the v2 prompt in
[flow-map-pieces-chatgpt-prompt-v2-2026-11-28.md](flow-map-pieces-chatgpt-prompt-v2-2026-11-28.md) to ChatGPT,
replies `continue` until it writes ALL COMPLETE, and saves the replies under `docs/building-blocks/chatgpt/`.** The
plan (phases 0–6) is in [flow-map-pieces-chatgpt-prompt-2026-11-28.md](flow-map-pieces-chatgpt-prompt-2026-11-28.md).
Then paste:

```text
Read AGENTS.md, docs/flow-map-pieces-chatgpt-prompt-2026-11-28.md (the plan) and
docs/audits/system-capability-audit-2026-11-27.md. The ChatGPT replies are in docs/building-blocks/chatgpt/.
Do phase 1: check every test case with Python, merge duplicate pieces, compare the library with the v3 schema, the
schedule catalogue (docs/audits/kit-catalogue-schema-v3-coverage-2026-11-25.csv) and the NCT01852942 requirement
map, then write the flow-map design for my review. No code changes, no paid AI calls.
```

Earlier next action (27 November 2026, after the catalogue review, superseded): the owner runs the six ChatGPT messages in
[building-blocks-chatgpt-prompt-2026-11-27.md](building-blocks-chatgpt-prompt-2026-11-27.md) and saves the replies
under `docs/building-blocks/chatgpt/`.** Then paste:

```text
Read AGENTS.md, docs/audits/system-capability-audit-2026-11-27.md and
docs/building-blocks-chatgpt-prompt-2026-11-27.md. The ChatGPT replies are in docs/building-blocks/chatgpt/.
Review them against the v3 schema, the schedule catalogue (docs/audits/kit-catalogue-schema-v3-coverage-2026-11-25.csv)
and the NCT01852942 requirement map, check every test case's arithmetic, and propose the final building-block set
as a design document for my review. No code changes, no paid AI calls.
```

The kit-vs-v3 decision below is folded into that review: the proposed direction is one fixed set of tested parts
(v3's model), with AI-written formulas and new-block requests going through review.

Earlier next action (27 November 2026, after the system capability audit): the owner reviews
[audits/system-capability-audit-2026-11-27.md](audits/system-capability-audit-2026-11-27.md) and decides the target
engine for generated rules.** The choices are the kit engine the app runs today, extended where it falls short, or the
v3 engine connected to the app. To resume, paste the Issues 5–10 continuation prompt below, then add: "Also read
docs/audits/system-capability-audit-2026-11-27.md; I have decided: <kit | v3 | ...>."

Earlier launcher (27 November 2026, after the Issues 5–10 phases 1–2 build): paste the prompt in
[protocol-v3-executable-rules-continuation-prompt-2026-11-27.md](protocol-v3-executable-rules-continuation-prompt-2026-11-27.md).
**Current next action: you authorize (or not) finishing the NCT01852942 inventory (about $0.25) and then the
phase 3 live rule-generation run (about $2.7).** Both need OpenAI credit. What is built is in the
[build record](protocol-v3-executable-rules-build-record-2026-11-27.md).

Superseded launcher (27 November, before the design was approved): paste the prompt in
[protocol-v3-condition-inventory-continuation-prompt-2026-11-27.md](protocol-v3-condition-inventory-continuation-prompt-2026-11-27.md),
then add: "Also read docs/protocol-v3-executable-rules-requirement-2026-11-27.md and
docs/protocol-v3-executable-rules-design-2026-11-27.md. That design (Issues 5–10) is awaiting my approval;
the Issues 1–3 work is committed as 3252e86."
The launcher text below for the same work is kept for reference.

Updated 27 November 2026. **Current next action: the owner reviews the first NCT01852942 condition-inventory
run and decides on finishing it, the proposed cost and instruction changes, and any further runs.** The stage
is built (`backend/app/protocol_v3/conditions/`); the one approved live run stopped at 32 of 35 calls when the
OpenAI credit ran out. No further paid calls (finishing the run, more NCT01852942 runs, Syneos, ARENA) without
the owner's approval.

```text
Read AGENTS.md and docs/audits/nct01852942-condition-inventory-evaluation-2026-11-27.md (including "Changes
applied after the evaluation"), then docs/protocol-v3-condition-inventory-design-2026-11-27.md (revision 3.1).
The cost and instruction changes are in the code (explicit cache breakpoints, shared review titles, ci-2
wording); the pathway/summary switches are off until tested. Ask me whether to finish the first run
(--instructions ci-1, about $0.25) and whether to make a ci-2 test run (estimate $2.38 for NCT01852942,
--plan; ci-2 also asks for compact JSON). Both need OpenAI credit. Do not make paid AI calls without my approval.
Artifacts: .tmp/condition-inventory/nct01852942/.
```

- [Evaluation of the first run](audits/nct01852942-condition-inventory-evaluation-2026-11-27.md)
- [NCT01852942 reference set](audits/nct01852942-condition-reference-2026-11-27.json)

Previous launcher text for this work (design approval, now done):

```text
Read AGENTS.md, docs/protocol-v3-condition-inventory-requirement-2026-11-27.md,
docs/protocol-v3-condition-inventory-simplification-request-2026-11-27.md,
docs/protocol-v3-condition-inventory-caching-request-2026-11-27.md and
docs/protocol-v3-condition-inventory-design-2026-11-27.md (revision 3.1). Check with me that revision 3.1 and its
section 14 decisions are approved, then build phases 1-3 in order (no paid AI calls; the phase 4 NCT01852942
and ARENA runs need separate approval). Check git status yourself. Keep the existing v3 tests passing.
```

- [Requirement, saved unchanged](protocol-v3-condition-inventory-requirement-2026-11-27.md)
- [Simplification request, saved unchanged (current direction)](protocol-v3-condition-inventory-simplification-request-2026-11-27.md)
- [Caching request, saved unchanged](protocol-v3-condition-inventory-caching-request-2026-11-27.md)
- [Design, revision 3.1 (current)](protocol-v3-condition-inventory-design-2026-11-27.md);
  superseded: [revision 3](protocol-v3-condition-inventory-design-2026-11-27-rev3.md),
  [revision 1](protocol-v3-condition-inventory-design-2026-11-27-rev1.md),
  [revision 2](protocol-v3-condition-inventory-design-2026-11-27-rev2.md) and its
  [revision request](protocol-v3-condition-inventory-revision-request-2026-11-27.md)
- [v3 PDF preservation handover](protocol-v3-pdf-preservation-handover-2026-11-27.md)

## Previous launcher: CBS offline corpus, 15 November 2026 (superseded as the next action)

Updated 15 November 2026. **Current next action: source-completeness and independent review after the
eleven-protocol offline CBS batch.** Use assistant intelligence without paid LLM API calls. Keep CBS separate.

```text
Read AGENTS.md, prototypes/cbs/README.md, docs/cbs-eleven-protocol-offline-results-2026-11-15.md and
docs/cbs-offline-corpus-continuation-2026-11-15.md. The eleven-protocol batch passed 401 focused checks;
complete coverage and independent acceptance remain unfinished. Keep provider calls disabled.
Do not integrate CBS into kit or treat historical app-integration approvals as CBS blockers.
```

- [Current offline corpus continuation](cbs-offline-corpus-continuation-2026-11-15.md)
- [Eleven-protocol results](cbs-eleven-protocol-offline-results-2026-11-15.md)
- [Previous CBS testing prompt, preserved](cbs-testing-continuation-prompt-2026-11-15.md)
- [CBS implementation status](cbs-implementation-status-2026-11-15.md)
- [CBS setup and guardrails](../prototypes/cbs/README.md)

## Previous launcher: protocol as code, 14 November 2026 (superseded for current CBS scope)

The text below is historical. Its kit-integration direction and pending seven decisions are not the
current independent CBS task.

Updated 14 November 2026. **Current next action: protocol as code, Phase 2 onward, only after the owner approves the
design.** Phase 1 (read and plan) is done. Do not start Phase 2 until the owner has answered the seven decisions in
section 9 of the design.

```text
Read AGENTS.md, docs/protocol-as-code-prompt-2026-11-14.md and docs/protocol-as-code-design-2026-11-14.md.
Phase 1 is done. Check with me that the design and the decisions in its section 9 are approved, then
continue from Phase 2 as the design's build order says. Check git status yourself.
```

- [Protocol as code prompt](protocol-as-code-prompt-2026-11-14.md)
- [Protocol as code design](protocol-as-code-design-2026-11-14.md)
- [Kit schema element inventory](kit-schema-element-inventory.md)

## Previous launcher (10 November 2026, superseded as the next action; preserved)

Updated 10 November 2026. Next action then: any protocol in, correct patient schedule out (goal, approach and
problem stated; the solution left to the session). Its work was committed as `766d933`.

```text
Read AGENTS.md and docs/kit-schedule-fidelity-prompt-2026-11-10.md, then carry out the prompt in that
file from the actual working tree. Check git status yourself; do not commit unless asked.
```

- [Kit schedule fidelity prompt](kit-schedule-fidelity-prompt-2026-11-10.md)
- [Kit schedule fidelity log](kit-schedule-fidelity-log.md)

## Previous launcher (28 October 2026, superseded as the next action; preserved)

Updated 28 October 2026. Next action then was to add schedule atoms to the kit system without changing
current behaviour.

```text
Read AGENTS.md and docs/claude-code-kit-schedule-atoms-implementation-2026-10-28.md, then carry out the
prompt in that file from the actual uncommitted tree. Check git status yourself; nothing was committed.
```

- [Kit schedule atoms implementation prompt](claude-code-kit-schedule-atoms-implementation-2026-10-28.md)

## Previous launcher (19 October 2026, superseded as the next action; preserved)

Updated 19 October 2026 after the second implementation slice. Preserve the current uncommitted work.

```text
Read AGENTS.md, docs/claude-code-continue-after-pdf-slice-2026-10-19.md and
docs/pdf-requirements-acceptance-matrix.md, then continue the PDF work from the actual
uncommitted tree. Check git status yourself; nothing was committed.
```

- [Current continuation prompt](claude-code-continue-after-pdf-slice-2026-10-19.md)
- [70-row matrix](pdf-requirements-acceptance-matrix.md)
- [Execution checkpoint](pdf-execution-checkpoint-2026-10-19.md)
- [Earlier short handoff report](claude-handoff-report-2026-10-19.md) and [earlier continuation prompt](claude-code-continue-current-tree-2026-10-19.md): superseded as starting points, preserved for scope.
- [Remaining-PDF master](claude-code-p6-p14-remaining-pdf-prompt.md)
