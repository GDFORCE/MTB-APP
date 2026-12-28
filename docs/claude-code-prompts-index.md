# Saved Claude Code prompts

## Numbers 101 to 319 of the screens PDF, in one prompt (28 December 2026)

- **Ready to use, after the prompt for 71 to 100:** [screens-101-to-319-prompt-2026-12-28.md](screens-101-to-319-prompt-2026-12-28.md). Three parts (101 to 131, 132 to 200, 201 to 319), each with its own check, one list of all numbers, and one list of what needs the owner. It replaces the three prompts below.

## The screens PDF from number 201 on (28 December 2026)

- **Replaced by the one prompt for 101 to 319:** [screens-from-201-prompt-2026-12-28.md](screens-from-201-prompt-2026-12-28.md). Numbers 201 to 319, the end of the PDF: MTB admin pages as drawn, "Approved and saved" by name instead of a separate approval (232), a typed reason for changed and out-of-window visits (260, 261), automatic sign-out for staff (287), the whole-trial download only for the sponsor (314).

## Numbers 132 to 200 of the screens PDF (28 December 2026)

- **Replaced by the one prompt for 101 to 319:** [screens-132-to-200-prompt-2026-12-28.md](screens-132-to-200-prompt-2026-12-28.md). The old screen and one pop-up without internet (132), a PI who is not in the hospital's list (140), roles a CRO can invite (149), "Verify" for phone and email (150), a sponsor can remove a hospital that has patients (155), files up to 100 MB (162), the MTB admin pages (175 to 200).
- Replaced by it: [screens-132-to-174-prompt-2026-12-28.md](screens-132-to-174-prompt-2026-12-28.md), [screens-132-to-155-prompt-2026-12-28.md](screens-132-to-155-prompt-2026-12-28.md).

## The screens PDF from number 101 on (28 December 2026)

- **Replaced by the one prompt for 101 to 319:** [screens-101-to-131-prompt-2026-12-28.md](screens-101-to-131-prompt-2026-12-28.md). Numbers 101 to 131: the trial team and invitations onto a trial (103), no more sharing with other organizations, two hospitals with the same name told apart by location (113), no report, checks or regenerate (130, 131).
- Replaced by it: [screens-from-101-prompt-2026-12-28.md](screens-from-101-prompt-2026-12-28.md).

## Numbers 71 to 100 of the screens PDF, in one job (28 December 2026)

- [handover-another-account-2026-12-28.md](handover-another-account-2026-12-28.md). How to go on from another account: what is built, the local database, the test scripts.
- **Current:** [screens-71-to-100-prompt-2026-12-28.md](screens-71-to-100-prompt-2026-12-28.md). All of 71 to 100 with the owner's changes, plus 105, 109, 140 and trial documents. Built on 28 December 2026, not committed.

## Four places where organizations are still mixed (28 December 2026)

- **Replaced by the one prompt for 71 to 100:** [organizations-stay-separate-prompt-2026-12-28.md](organizations-stay-separate-prompt-2026-12-28.md). Trial documents, a PI of another hospital at a site, the patients on an SMO hospital's page, and handing over patients per hospital (screens PDF 140, 105, 109). Not built yet.

## Archiving a trial counts only for the organization that archives it (28 December 2026)

- **Replaced by the one prompt for 71 to 100:** [archive-per-organization-prompt-2026-12-28.md](archive-per-organization-prompt-2026-12-28.md). Every hospital, SMO, sponsor and CRO archives a trial for itself only; replaces the warning of audit no. 148. Not built yet.

## A trial is never saved without a visit schedule (28 December 2026)

- **Replaced by the one prompt for 71 to 100:** [trial-needs-schedule-prompt-2026-12-28.md](trial-needs-schedule-prompt-2026-12-28.md). Add Trial asks for the protocol instead of saving a trial without a schedule; replaces numbers 73 and 74 of the screens PDF. To be done with the other agreed screen changes. Not built yet.

## Screen-by-screen audit of every profile (26 December 2026)

- **Done (26 December 2026):** [profile-audit-continuation-prompt-2026-12-26.md](profile-audit-continuation-prompt-2026-12-26.md). Continued the audit by seven agent teams (PI, CRC, hospital, SMO, sponsor, CRO, MTB admin) from its saved state. The findings stay in a private folder outside the repository.

## Agent team for a new, separate project (24 December 2026)

- **Current:** [agent-team-setup-prompt-2026-12-24.md](agent-team-setup-prompt-2026-12-24.md). Prompt 1 builds the team (orchestrator plus 14 roles), prompt 2 gives it the requirements, prompt 3 continues after a break. Written for Claude Code cloud sessions with a private GitHub repository. Not for MTB-APP; not run yet.
- **Current project for that team:** [mtb-platform-project-prompt-2026-12-24.md](mtb-platform-project-prompt-2026-12-24.md). Prompt 2 filled in for the MTB website (version 1: modules 01, 02, 04 to 09, with a researched site ranking); requirement files are in the separate MTB-PLATFORM folder. Not run yet.

## Standalone Android APK and Render test release (19 December 2026)

- **Current app release task** [Android APK continuation prompt](android-render-apk-continuation-prompt-2026-12-19.md). Covers verified hosting, authentication, the EAS build and the phone test checklist.

## Protocol checker for the brief pipeline's single test — 16 December 2026

- **Current:** [brief-protocol-checker-prompt-2026-12-16.md](brief-protocol-checker-prompt-2026-12-16.md): a cheap-model checker reads only the protocol pages and the written tests (verdict per test, missed cases), one quote function everywhere, anchor from the anchor visit's `anchor` field, brief-id set-asides always in brief_gaps, the extra-round flag persisted. Hand-checked on NCT05686928 and NCT02728752; no paid calls.

## Brief in full detail, JSON as index, coder verifies — 9 December 2026

- **Current:** [brief-full-detail-coder-prompt-2026-12-09.md](brief-full-detail-coder-prompt-2026-12-09.md): brief.md carries all schedule logic, brief.json is an index with open `more`, the template writer gets brief.md + brief.json + cited protocol pages and lists `BRIEF_DISAGREEMENTS`, the app follows the template's per-patient output.

## Step 3 rebuilt as a schedule program — 1 December 2026 (evening)

- **Current:** [protocol-v3-schedule-program-design-2026-12-01.md](protocol-v3-schedule-program-design-2026-12-01.md); all code: [schedule-pipeline-code-2026-12-01.md](schedule-pipeline-code-2026-12-01.md).

## Visits and paths (step 2b), no closed lists — 1 December 2026

- **Current:** [protocol-v3-visit-path-inventory-design-2026-12-01.md](protocol-v3-visit-path-inventory-design-2026-12-01.md);
  the resume prompt is in [claude-code-next-prompt.md](claude-code-next-prompt.md).
  - Every visit, event, branch and link with quotes, and every complete path built by the program
    (`python -m app.protocol_v3.visits`, and in the pipeline after the condition list).
  - The condition list keeps what the AI writes (ci-3): no renaming to "other", no dropped fields.
  - Not run live yet.

## Add Trial uses Flow Map by default — 29 November 2026

- Add Trial's upload runs the pipeline, shows the flowchart and questions, and saves the map with the trial.
  [Flow Map design, section 14](flow-map-design-2026-11-28.md)
- Staff can enrol patients on an approved flow map. [Flow Map runbook](flow-map-real-run-runbook-2026-11-28.md)

## One pipeline, questions loop, kit business days, example screens — 28 November 2026 (evening)

- **Current:** [flow-map-design-2026-11-28.md](flow-map-design-2026-11-28.md), sections 11 to 13.
  - **The pipeline:** `python -m app.flowmap.pipeline`, with paid calls only with `--live`.
  - **Questions:** a Questions tab in the app; answers are applied through `answers.json`.
  - **Kit:** business days now follow the counting standard (site calendar card).
  - **Example screens:** <https://claude.ai/artifact/58jdAUXDaJKz99i6ju2z8D>.

## Flow map stages B and C built — 28 November 2026 (later still)

- **Current:** [flow-map-design-2026-11-28.md](flow-map-design-2026-11-28.md), sections 9 to 11.
  - **Stage B:** a dev preview. The API is stateless and off by default (`FLOWMAP_PREVIEW=1`); the screens are built
    from the required inputs.
  - **Stage C:** map drawing with a scripted-model test, and an NCT01852942 `--plan` of about $3.96.
  - **Owner's rules applied:** questions only for doubts; a failed piece blocks or waits; a piece only needs to be
    exact for its own protocol.
  - **Kit:** it still breaks the counting standard for business days; that needs the owner's decision.

## Flow map stage A complete — 28 November 2026 (later)

- **Current:** [flow-map-design-2026-11-28.md](flow-map-design-2026-11-28.md), rewritten.
  - **What runs:** all 105 keywords, plus formulas (on kit calc v1's interpreter), sandboxed AI code tools, library
    pieces, study-level events, approvals, precedence and runtime "new rule" marking.
  - **Tests:** 67, with hand-checked dates.
  - **Still open:** stages B to D, including the AI map-drawing run.

## Flow map stage A built — 28 November 2026

- **Superseded by the entry above:** [flow-map-design-2026-11-28.md](flow-map-design-2026-11-28.md), the design and
  build record.
  - **The owner's roadmap:** A, flow map in the system → B, required inputs and the frontend → C, run the whole
    pipeline once → D, integrate.
  - **Stage A core is built** in `backend/app/flowmap/`:
    - 100 keywords, 67 of which run;
    - Python date arithmetic;
    - the follower;
    - the checker;
    - `required_inputs`;
    - 2 example maps;
    - 23 tests with hand-checked dates.
  - **Counting rules** (owner's rule) come only from the protocol's quoted `conventions` and the site's settings.
  - **Nothing in the app calls it,** and it makes no paid calls.

## Flow map keywords, version 0 — 28 November 2026

- **Current, for review:** [flow-map-keywords-v0-2026-11-28.md](flow-map-keywords-v0-2026-11-28.md).
  - **87 keywords in 11 groups:** anchors, offsets, windows, repeats, steps, lanes, arrows, conditions, asks,
    inputs and records, and rule behaviour.
  - **For each keyword:** the protocol wording that signals it, a real NCT01852942 quote with its page (all 56
    quotes checked against the page text), and whether kit or v3 has it today.
  - **Section 12:** how new keywords are created at runtime, in order: reuse, combine, formula, ask, then a
    sandboxed AI-written code tool with independent tests and approval.

## Flow map plan and piece-library prompt (ChatGPT) — 28 November 2026

- **Current prompt:** [flow-map-pieces-chatgpt-prompt-v2-2026-11-28.md](flow-map-pieces-chatgpt-prompt-v2-2026-11-28.md).
  ChatGPT's index ([building-blocks/chatgpt/01-index.md](building-blocks/chatgpt/01-index.md)) designed engine
  internals instead of a vocabulary, so v2:
  - fixes 8 kinds of piece: STEP, LANE, ARROW, CONDITION, ASK, TIMING, INPUT, RECORD;
  - requires 3 protocol wordings per piece;
  - moves engine internals to an ENGINE NEEDS list;
  - includes a worked protocol map and a complete card, whose Python and dates were checked here.
- **Current plan; its prompt is superseded by v2:**
  [flow-map-pieces-chatgpt-prompt-2026-11-28.md](flow-map-pieces-chatgpt-prompt-2026-11-28.md).
  - **The plan:**
    1. The AI draws each protocol's flow map once, from a library of pieces.
    2. A person approves it.
    3. A deterministic program follows it per participant, with Python for dates.
    4. Arrow conditions are computed or asked of staff.
    5. Missing pieces are made in order: reuse, combine, formula, staff question, then sandboxed code with
       independent tests.
  - **Phases 0–6:** library → review and design → core build → protocol to map → code backup → app connection →
    runtime helper.
  - **The prompt:** one message for the owner's ChatGPT, covering:
    - groups A–L of pieces;
    - a card format with protocol wordings, Python computation and dated tests;
    - a composition test;
    - one complete map followed through 2 participants;
    - a comparison with v3;
    - catalogue coverage.

  It replaces messages 2–6 of the 27 November prompt below. Replies are saved under `docs/building-blocks/chatgpt/`.

## Building blocks for any protocol (ChatGPT prompt) — 27 November 2026

- **Superseded for messages 2–6** by the flow-map prompt above; message 1 and the area 1 reply
  (`docs/building-blocks/chatgpt/02-area-01-inputs.md`) stay.
  [building-blocks-chatgpt-prompt-2026-11-27.md](building-blocks-chatgpt-prompt-2026-11-27.md). Six
  messages for the owner's ChatGPT account (which has seen many uploaded protocols and the G1.01–G7.39 catalogue):
  - an index of generic building blocks;
  - full cards per area, with test cases;
  - a composition test, the safe formula language and the new-block request;
  - a comparison with the v3 parts (Appendix A);
  - a coverage check against the catalogue families (Appendix B);
  - the final set.

  Replies are saved under `docs/building-blocks/chatgpt/` and reviewed here before any design or build. It follows
  the capability audit and the catalogue review: the direction is a fixed set of tested parts, with AI-written
  formulas and new-block requests going through review.

## System capability audit — 27 November 2026

- **Current:** [request](system-capability-audit-request-2026-11-27.md), saved unchanged, and the
  [audit report](audits/system-capability-audit-2026-11-27.md), with evidence in
  [audits/capability-audit-2026-11-27/](audits/capability-audit-2026-11-27/) (requirement map, v3 engine
  experiments). Investigation only; nothing changed. It pauses Issues 5–10 until the owner decides the target engine:
  kit (the live app) or v3 (connected to the app).

## Executable rules from the Condition Inventory (v3, Issues 5–10) — 27 November 2026

- **Current:** [requirement](protocol-v3-executable-rules-requirement-2026-11-27.md), saved unchanged, and its
  [design](protocol-v3-executable-rules-design-2026-11-27.md):
  - combined input and rule generation per group of conditions, run in order;
  - deterministic checks (no `pending` in rules, recordable inputs, triggered tasks reachable, every action, branch
    and exception disposed, timing units);
  - one targeted correction loop;
  - traceability file;
  - about $2.5 per NCT01852942-size template.

  **Approved** with decisions ([approval](protocol-v3-executable-rules-approval-2026-11-27.md), saved unchanged).
  **Phases 1–2 built** without paid calls (`backend/app/protocol_v3/rulegen/`, 30 tests): see the
  [build record](protocol-v3-executable-rules-build-record-2026-11-27.md). The phase 3 live run (about $2.7) waits
  for your authorization, OpenAI credit and the finished inventory.
- **Current continuation prompt:** [protocol-v3-executable-rules-continuation-prompt-2026-11-27.md](protocol-v3-executable-rules-continuation-prompt-2026-11-27.md).
  The [launcher](claude-code-next-prompt.md) points to it. The Issues 1–3 work is committed as `3252e86`.

## Protocol Condition Inventory (v3) — 27 November 2026

- **Current continuation prompt:** [protocol-v3-condition-inventory-continuation-prompt-2026-11-27.md](protocol-v3-condition-inventory-continuation-prompt-2026-11-27.md):
  restores the context of issues 1-2 (page preservation, condition inventory, first NCT01852942 run and its
  evaluation, cost changes) and the open decisions. The [launcher](claude-code-next-prompt.md) points to it.
- **Requirement and design history (still the governing documents):** [Requirement: section-wise extraction of protocol conditions](protocol-v3-condition-inventory-requirement-2026-11-27.md),
  narrowed by the [simplification request](protocol-v3-condition-inventory-simplification-request-2026-11-27.md), both
  saved unchanged, then the [caching request](protocol-v3-condition-inventory-caching-request-2026-11-27.md). Response:
  [design revision 3.1](protocol-v3-condition-inventory-design-2026-11-27.md): one section per AI request, the complete
  protocol as a cached identical prefix with the section task last, configurable full-text limit (default 255k, under
  the 272K pricing boundary), usage and cost recorded per call, consolidation, per-section completeness review,
  programmatic quotation checks; measured on NCT01852942 (×2) and ARENA (×1, by page position and link distance).
  Superseded and kept: [revision 3](protocol-v3-condition-inventory-design-2026-11-27-rev3.md),
  [revision 1](protocol-v3-condition-inventory-design-2026-11-27-rev1.md) (structural division) and
  [revision 2](protocol-v3-condition-inventory-design-2026-11-27-rev2.md) (hybrid semantic division, written for the
  [revision request](protocol-v3-condition-inventory-revision-request-2026-11-27.md)). Revision 3.1 was approved
  with cost limits and is built (`backend/app/protocol_v3/conditions/`); the one approved NCT01852942 run and its
  [evaluation](audits/nct01852942-condition-inventory-evaluation-2026-11-27.md) (94/94 reference requirements
  present, 126/127 actions, 14/18 relationships, 623/623 quotations verified; $3.04 actual vs $2.24 estimated;
  stopped at 32 of 35 calls when the OpenAI credit ran out). The [launcher](claude-code-next-prompt.md) asks the
  owner to review it before any further paid call. Builds on the v3 page preservation finished the same day
  ([handover](protocol-v3-pdf-preservation-handover-2026-11-27.md)). The [launcher](claude-code-next-prompt.md)
  points here. Supersedes the CBS offline-corpus launcher below as the next action.

## CBS offline corpus — 15 November 2026

- **Current:** [Continue after the eleven-protocol offline batch](cbs-offline-corpus-continuation-2026-11-15.md).
  [Results](cbs-eleven-protocol-offline-results-2026-11-15.md):401 checks/98 scenarios, 4 rejected negative
  cases, 54 runtime/guard tests, zero provider calls. All eleven protocols were exercised sequentially.
  Full source coverage and independent review remain unfinished; all artifacts remain blocked from release.
  Supersedes the earlier CBS prompt's live-generation testing direction under the owner's no-API instruction.
  The [launcher](claude-code-next-prompt.md) points here. No kit integration or real-patient use.

## CBS independent experiment — 15 November 2026

- **Previous, superseded for the current offline batch:** [CBS testing continuation](cbs-testing-continuation-prompt-2026-11-15.md): test the separately built CBS lab against independent protocol scenarios, preserve its clarification/version and execution guardrails, and measure actual live-generation failures. [Implementation status](cbs-implementation-status-2026-11-15.md), [setup](../prototypes/cbs/README.md), [launcher](claude-code-next-prompt.md). The owner's latest instruction supersedes kit integration for this work; no production integration or migration is authorized by this prompt.

## Protocol as code - 14 November 2026

- **Historical; superseded for current CBS scope:** [Protocol as code](protocol-as-code-prompt-2026-11-14.md), saved unchanged, and its [app-integration design](protocol-as-code-design-2026-11-14.md). Its pending seven integration decisions do not block the separate CBS experiment requested afterward. No kit integration was performed.
- It changes the direction of the 10 November prompt below. That prompt's bench and results stay as the measure the new work is scored against.

## Protocol-generated scheduling code - 14 November 2026 (supporting assessment)

- [Current backlog and generated-code architecture assessment](protocol-generated-code-assessment-2026-11-14.md): re-scores the latest saved analysis models, distinguishes representation gaps from execution and benchmark problems, and proposes an experiment with versioned protocol programs. This is an assessment, not a new implementation prompt; it does not supersede the current fidelity prompt or change the launcher.

## ClinicalTrials.gov design-space study - 14 November 2026 (research prompt, changes no code)

- **Current for this study:** [Map every study design and protocol structure on ClinicalTrials.gov](ctgov-study-design-space-prompt-2026-11-14.md): counts every design combination across the whole registry (exact), estimates the design features that only appear in free text, reads uploaded protocols under fixed coverage rules (at least 150, every design several times, until 30 in a row add nothing new) and saves every scheduling rule per protocol, then reports the building blocks and their combinations, ranks what the kit model cannot handle, and proposes a test set. Revised the same day for full coverage: long run, resumable from a progress file. Runs in Claude Code or on claude.ai with a ClinicalTrials.gov connector. It runs alongside the 10 November implementation prompt below and does not replace it; the [launcher](claude-code-next-prompt.md) is unchanged.

## Kit schedule fidelity - 10 November 2026

- **Current:** [Make the kit schedule faithful to any protocol](kit-schedule-fidelity-prompt-2026-11-10.md): self-contained prompt for a fresh session (Fable 5.2 recommended). States the goal (any protocol in, correct schedule out), our approach, the problem and the output needed, and leaves the solution to the session. [Launcher](claude-code-next-prompt.md) updated.

## Kit representation gap - 6 November 2026

- **Superseded by the 10 November prompt above (kept; its three steps are included there):** [Where protocol meaning is lost before the schedule](kit-representation-gap-prompt-2026-11-06.md).

## Current Claude Code task - 28 October 2026

- [Kit schedule atoms implementation prompt](claude-code-kit-schedule-atoms-implementation-2026-10-28.md): add tracks, measures and recorded results, derived events, wait-until gates, calendar units, earliest-of/counters, doses and study-level events to the kit system as optional fields, behind a frozen-results test, without changing current behaviour. [Launcher](claude-code-next-prompt.md) updated.
- Website version (claude.ai, one step per chat, with the files to upload): [claude-website-kit-schedule-atoms-prompt-2026-10-28.md](claude-website-kit-schedule-atoms-prompt-2026-10-28.md).

## Protocol elements, fresh start - 29 October 2026 (chat prompt, not a Claude Code task)

- **Current:** [Fresh-chat prompt: discover protocol symbols](protocol-symbols-discovery-fresh-chat-prompt-2026-10-29.md): the output is a growing symbol list. It starts from a seed list of about 50 symbols (things, time, reading a value, comparison, logic, actions, rule/evidence); each protocol's rules are written in those symbols, rules that can't be written propose new symbols (not values, not combinations), the list is versioned, and a saturation file shows when protocols stop adding symbols. Approach discussion first, code on request.
- Superseded (preserved): [Fresh-chat prompt: basic elements of protocols](protocol-elements-fresh-chat-prompt-2026-10-29.md): for a new chat with no project knowledge. It describes the batch problem (upload ~10 protocols, capture the basic elements and conditions of each, see which repeat and whether the list stops growing) and asks for an approach discussion before any code. Version 2 (same day) fixes the output to one JSON format (allowed values, vocabulary, a per-protocol file and a combined summary) with a worked example and the reasons for fixing it. It deliberately doesn't use the v1–v4 study prompts below or the kit inventory, which remain as they were.

## Protocol element study - 28 October 2026 (chat prompt, not a Claude Code task)

- **Current:** [Protocol schedule atoms prompt v4](protocol-schedule-atoms-prompt-v4-2026-10-28.md): writes every scheduling rule as a combination of about 25 basic atoms (things, time, logic, actions, When-If-Then rules) and reports missing atoms; v3 pattern names stay as recipe labels.
- Superseded v3 (preserved): [Protocol design pattern prompt v3](protocol-design-pattern-prompt-v3-2026-10-28.md): v2 plus the 16 patterns from the 5-protocol pilot (N-16…N-31), primitive vs combination, and a saturation count per protocol.
- Superseded v2 (preserved): [Protocol design pattern prompt v2](protocol-design-pattern-prompt-v2-2026-10-28.md): collects only the patterns (anchors, timing, facts, conditions, reactions) that change when or whether something happens, in general form, with 15 named new patterns from the first pilot outputs. For chats or an agent run over a folder.
- Superseded v1 (preserved): [Protocol element extraction prompt](protocol-element-extraction-prompt-2026-10-28.md): paste into any chat AI (Claude, ChatGPT, Gemini) with 4-5 protocol PDFs to collect the building blocks those protocols use, mapped to the IDs in [kit-schema-element-inventory.md](kit-schema-element-inventory.md), plus a merge prompt for several chats. Current for the manual study; it does not change the Claude Code continuation below.


## Deferred backlog - 22 October 2026 (not a current prompt)

- [Extraction evidence verification backlog](extraction-evidence-verification-backlog-2026-10-22.md): design notes for a field-vs-quote check, OCR for scanned pages and a batched LLM meaning check. Deferred until the owner finishes reading the extraction code; it does not change the current continuation below.


## Current continuation - 19 October 2026 (after the second slice)

- [Current continuation prompt](claude-code-continue-after-pdf-slice-2026-10-19.md): state, ordered remaining work, decisions that need a named owner, and boundaries. It supersedes [claude-code-continue-current-tree-2026-10-19.md](claude-code-continue-current-tree-2026-10-19.md) as the starting point (preserved).
- Status: [checkpoint](pdf-execution-checkpoint-2026-10-19.md), [70-row matrix](pdf-requirements-acceptance-matrix.md).

## Current handoff and continuation ? 19 October 2026

- [Short handoff report](claude-handoff-report-2026-10-19.md): current changes, verified runs and remaining gaps.
- [Current continuation prompt](claude-code-continue-current-tree-2026-10-19.md): resume the current tree under the remaining-PDF master.
- [Historical partially executed launcher](claude-code-partially-executed-launcher-2026-10-19.md): retained; the current handoff supersedes its execution checkpoint.

The owner subsequently requested that work resume. The scope remains all remaining PDF work; no deployment, real migration or authority change is authorized.

Current execution status (19 October): [checkpoint](pdf-execution-checkpoint-2026-10-19.md) and [70-row matrix](pdf-requirements-acceptance-matrix.md). The current combined prompt is partially executed; resume from this checkpoint. This status record is not a new implementation prompt.

Updated 16 October 2026 after merging the P6 repairs into the full P7/P8 prompt at the owner's request. The P1-P5 prompts, the P6-P14 master prompt and the P6/P7-P8 slice prompts are saved as Markdown files below. Older prompts are retained for context; do not execute every historical prompt in sequence or treat an old pending decision as current.

## Start here

- [Next prompt to paste into Claude Code](claude-code-next-prompt.md).
- [Current focused continuation: combined P6 repairs + P7/P8](claude-code-p7-p8-after-p6-prompt.md): all four reproduced defects, integration triage, ten detailed PDF tasks, real-store/UI verification and quality gates in one file.
- [Independent P6 review](p6-end-to-end-independent-review.md) and [saved memory/Mongo reproduction](evidence/p6-review/reproduce_findings.py).
- [Historical standalone repair prompt](claude-code-p6-audit-repairs-before-p7-p8-prompt.md): incorporated into the combined prompt; do not execute it separately.
- [Earlier short P7/P8 prompt](claude-code-p7-p8-before-merged-repairs-2026-10-16.md): preserved before the detailed merge.
- [P6 completion record](p6-completion-record.md), [P6 implementation plan](p6-implementation-plan.md), [PDF remaining implementation plan](pdf-remaining-implementation-plan.md) and [70-task acceptance matrix](pdf-requirements-acceptance-matrix.md).
- [Previous P6 continuation (implemented; acceptance reopened)](claude-code-p6-domain-to-app-completion-prompt.md): repair mapping contracts, then complete persistence, simulation/adoption/reversal services, API and reachable UI. Preserved; its result is the completion record.
- [Current remaining-PDF master prompt](claude-code-p6-p14-remaining-pdf-prompt.md): all 45 P6-P14 tasks plus unfinished P1-P5 prerequisites.
- [P1-P5 prerequisite execution reference](claude-code-p1-p5-selected-decisions-prompt.md), including the latest native-pilot/registry review priorities.
- [Selected project decisions](p1-p5-project-decisions.md): architecture, synthetic pilot, target policy and authorized scope.
- [P6 domain review](p6-domain-review.md): order-dependent forward/inverse mappings under an unchanged fingerprint, review-readiness and verification gaps.
- [P1-P5 prerequisite findings](p1-p5-pilot-registry-review.md): F1-F5, reproductions and verification limits.

The current overall scope is the remaining PDF work: repair unfinished prerequisites, then execute P6-P14 in dependency-aware slices. Do not rebuild P3. Decisions do not establish implementation or acceptance. Read current source and preserve existing work.

## Current remaining-PDF prompt

| Prompt | Purpose / status |
|---|---|
| [P6-P14 remaining PDF work](claude-code-p6-p14-remaining-pdf-prompt.md) | **Current master prompt**: 45 numbered tasks, prerequisite repairs, dependency sequence, API/UI/storage/quality/recovery acceptance and honest operational gates |
| [Standalone P6 repair prompt](claude-code-p6-audit-repairs-before-p7-p8-prompt.md) | Historical; all repair requirements are included in the combined P7/P8 prompt |
| [Combined P6 repairs + P7/P8](claude-code-p7-p8-after-p6-prompt.md) | **Historical detailed scope, partly executed**: four repairs and integration triage, all P7/P8 tasks, acceptance tests, UI, corpus/scoring and CI gate |
| [Earlier short P7/P8 prompt](claude-code-p7-p8-before-merged-repairs-2026-10-16.md) | Historical version before the owner-requested detailed merge |
| [P6 domain-to-app completion](claude-code-p6-domain-to-app-completion-prompt.md) | Implemented slice (acceptance reopened by independent review): mapping repair plus every P6 layer; see [p6-completion-record.md](p6-completion-record.md) |

The [previous standalone-repair launcher](claude-code-p6-repair-launcher-2026-10-16.md) is preserved; execute the combined prompt now.

The [previous P7/P8 launcher](claude-code-p7-p8-launcher-2026-10-16.md) is preserved; its instruction to start P7 immediately is superseded.

The [previous P1-P5 launcher](claude-code-p1-p5-launcher-2026-10-15.md) is preserved as a historical snapshot.
The [previous remaining-PDF launcher](claude-code-p6-p14-launcher-2026-10-16.md) is also preserved.

## Complete P1-P5 prompt archive

| Prompt | Purpose / status |
|---|---|
| [P1 implementation](claude-code-p1-implementation-prompt.md) | Original P1-01 through P1-05 prompt; historical |
| [P1 completion](claude-code-p1-completion-prompt.md) | Original P1 API/store/verification follow-up; historical |
| [P2 implementation](claude-code-p2-implementation-prompt.md) | Original protocol-identity tasks; historical |
| [P3 implementation](claude-code-p3-implementation-prompt.md) | Original authorization tasks; historical, not an instruction to rebuild P3 |
| [P4 implementation](claude-code-p4-implementation-prompt.md) | Original dependency/recurrence tasks; historical |
| [P5 implementation](claude-code-p5-implementation-prompt.md) | Original tracks/commands tasks; historical |
| [P5 completion](claude-code-p5-completion-prompt.md) | Earlier five-findings repair and integration follow-up; historical |
| [Full P1-P5 closure contract](claude-code-p1-p5-final-closure-prompt.md) | All 25 task acceptance checks; decisions/scope overridden by the current decision record where applicable |
| [Remaining closure follow-up](claude-code-p1-p5-remaining-closure-prompt.md) | Earlier reopened R6/plane/lifecycle work; historical |
| [Authority/controller follow-up](claude-code-p1-p5-authority-controller-repair-prompt.md) | Earlier authority bypass and controller race/disposal work; historical |
| [Selected decisions and full execution](claude-code-p1-p5-selected-decisions-prompt.md) | Current P1-P5 prerequisite reference, with subsequent review clarifications; included by the broader P6-P14 master prompt |

## Supporting decision and review records

- [Independent P6 end-to-end review](p6-end-to-end-independent-review.md): F1-F4, both-store reproductions, regression-triage evidence and corrected progress interpretation.

- [P6 domain review](p6-domain-review.md), with its resolution table.
- [Foundations/P1-P5 consolidated audit](p1-p5-consolidated-repair-audit.md).
- [First closure follow-up](p1-p5-closure-followup-review.md).
- [Authority/controller review](p1-p5-latest-repair-review.md).
- [Selected P3 policy review](p3-selected-policy-followup-review.md).
- [Latest pilot/registry review](p1-p5-pilot-registry-review.md).
- [Project decisions](p1-p5-project-decisions.md).
- [Integration decision and scope](p1-p5-integration-decision.md).
- [Implementer's closure plan](p1-p5-closure-plan.md) and [closure report](p1-p5-closure-report.md). These are status evidence to verify, not a replacement for current source or an independent acceptance audit.

## Other existing prompt records in this repository

- [Adaptive Protocol Brain prompt](adaptive-protocol-brain-claude-prompt.md), a separate existing scope.
- [Existing project prompt change log](prompt-change-log.md).

## Future prompt-saving convention

At the user's explicit request, save every new full implementation/continuation prompt to a descriptive `.md` file under `docs/` **before** sharing it. Link that file in the response, add it here, and update the current launcher when the next action changes. Preserve earlier task prompts so the history is not lost. Mark superseded instructions clearly and retain the authoritative decision links. This convention is also recorded outside the managed block in root `AGENTS.md`.
