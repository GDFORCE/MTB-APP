# Brief pipeline optimization plan

Updated 15 December 2026. Changes 1–3 are planned. The default brief engine now implements the parallel generation and missing-case loop from Change 4. End-to-end timing and cost with a live model remain unmeasured.

The goal is to reduce elapsed time and model cost while preserving every verified scheduling detail. Keep the current pipeline as the comparison baseline.

## Change 1 — One Sol writing pass and independent verification

Keep the skeleton, table extraction and page sweep. Give Sol all three outputs with their original IDs and source references. Have it write a unified brief covering structure, scheduling logic, conflicts and exclusions in one primary pass.

1. Python accounts for every extracted rule, table row, footnote, visit, decision and event. Retain links to supporting evidence, duplicate references, reasons for exclusions and unresolved questions.
2. A separate model reading checks the draft against the extraction outputs and original protocol evidence for omissions, contradictions and unsupported claims. Check meaning as well as ID coverage.
3. Request targeted corrections and repeat the checks. Use Change 3 to identify the few decisions that require human review and apply the answers before handing the brief to the coder.
4. If the draft is cut short or coverage cannot be established, retain the existing staged process as a fallback. Never drop details to meet a time or token target.

## Change 2 — Explain how patient paths and conditions interact

Include this work in Change 1's brief and verification passes. Preserve numbered scheduling rules and patient paths. Link each path to its rules, inputs, source evidence and any reviewer decisions.

| The brief must explain | What the coder needs |
|---|---|
| Entry and exit conditions | What starts, pauses, resumes or ends a path and when each change takes effect |
| Transitions | Which path follows a decision or event and which visits remain, move, appear or disappear |
| Dependencies | Which earlier answers, dates or events a rule needs and where each input is collected |
| Precedence | Which rule applies when conditions overlap, with the supporting source or reviewer decision |
| Combined events | How simultaneous or sequential events interact, including when a different order changes the result |
| Missing or unresolved information | What stays pending, what can still be scheduled and which question needs review |

Describe the general rules alongside worked examples so the coder can handle valid patient histories beyond the listed examples. Resolve unclear precedence through Change 3. Do not invent a priority or a path.

## Change 3 — Ask only essential scheduling questions and update affected sections

### Decide whether a question is necessary

After the initial detailed brief and verification, ask the reviewer only when **both** conditions hold.

1. The schedule cannot be determined reliably without an answer. It changes whether a visit occurs, its date, window, repeat or dose schedule, or the patient path. Record the specific consequence of each interpretation. A fact that site staff will enter later belongs in the patient inputs.
2. The applicable protocol text, tables, footnotes, definitions, timing arithmetic and conflict rules below cannot settle the question.

Compare passages about the same population, arm, visit and circumstances. Treat a possible exception as a claim to verify. Check the exact wording, table headers, footnotes and cross-references to confirm what it changes, who it applies to and what triggers it. A more specific sentence alone does not establish an override. Apply a verified exception only within its stated scope. If the trigger is unknown, keep it pending. If applicable sources genuinely disagree, use the conflict rules below. Count each distinct supporting passage once, even if the skeleton, table reader and sweep all extracted it. Group equivalent wording and equivalent date calculations together.

Example with fictional dates. Five passages put Visit 3 on Day 28. A footnote says that participants in Arm B attend Visit 3 on Day 21 instead of Day 28. This explicitly replaces the visit date for Arm B only. If the footnote instead says that Arm B completes a questionnaire on Day 21, it changes only the questionnaire timing. Keep Visit 3 on Day 28. If the footnote simply says “Arm B, Day 21”, check what the footnote refers to before changing any dates.

- If five applicable passages support one reading and one supports another, use the five-passage reading without asking. Preserve both readings, page and block citations, counts and the reason for the decision.
- For a tie, prefer the applicable detailed provision over a summary. If the evidence still leaves a scheduling decision unresolved, ask once for that decision, including all affected visits and paths.
- Keep resolved issues and nonblocking uncertainties in the review record. Generate questions and answer options only for unresolved scheduling blockers. If there are none, continue directly to the coder.

### Apply the smallest consistent edit

Save the initial brief with stable IDs and links between questions, evidence, rules, visits, inputs and paths. Record each answer once. If the answer confirms the draft and all linked sections already agree, save the decision without a model edit.

For a changed interpretation, collect the affected records and their dependent sections. Give the model only the answer, relevant evidence and linked context needed for a targeted edit. Expand the context if a dependency is unresolved. Apply validated edits to the corresponding structured records and narrative sections together. Reuse unaffected text and IDs without regenerating the whole brief.

For example, if a reviewer changes a visit's timing anchor, update the timing rule, every path and later date calculation that depends on that anchor, and any affected site questions. Keep unrelated arms and visits unchanged.

Run the full reference, coverage and consistency checks against the assembled brief. Verify that the answer is reflected everywhere it applies and unrelated sections are unchanged. Keep the original draft and a record of the edits. Pass the complete reviewed brief to the coder.

## Change 4 — Generate the schedule and independent Python tests in parallel

Freeze a revision of the reviewed brief, reviewer answers and protocol evidence. Start the two writers immediately, using the same revision and schedule interface. The test writer can make several batched requests plus an independent second reading.

| Request | Deliverable | Responsibility |
|---|---|---|
| Schedule writer | `schedule.py` | Implement the reviewed scheduling logic without seeing the generated tests. |
| Test writer | `test_schedule.py` | Write executable Python tests that simulate synthetic patients. Derive expected results from the protocol and reviewed decisions without seeing the schedule implementation or its outputs. Cite the source or reviewer decision for each expectation. |

### Current implementation and how to measure it

The AI supplies structured test records, expected results and evidence. The engine validates them, saves them to `template/protocol_tests.json` and emits a Python test module using a fixed runner. From `backend/brief_engine`, run `python -m pytest -q <run>/template/test_schedule.py` to replay the saved patients and coverage checks without model calls. The CLI's `recheck` command updates the saved verdict.

Inspect `template/status.json` under `tests.coverage` for verified cases, failures, missing cases and simulation limits. A case reached with a wrong result is a repair target. Missing cases go back to the independent writer for up to two additional requests per case. The suite keeps accepted tests and IDs. Unresolved gaps or simulation limits prevent a passing check. The existing app policy on template use is unchanged.

The `timing_seconds` fields separate the first draft, initial test generation, elapsed time while they ran together and later gap rounds. `template_total` measures the complete template stage, including validation and repairs. Use `batches_per_round` in the suite and `costs.jsonl` for the actual model work. Compare the same protocol on fresh runs with the same reviewer answers. A smaller initial batch count does not by itself establish lower overall cost.

In an offline replay of the saved CG03 schedule, 200 walks produced 200 distinct answer histories across both arms. The stored baseline had 13 distinct histories, all in Arm 1. The replay still hit the 200-path cap and checked 6 of 13 combinations for each of E8 and E9. Coverage remains incomplete. Across 24 saved briefs the initial test plan still totaled 91 batches, including a decrease from 20 to 17 for CG03. These counts exclude the independent reading, follow-up cases and repairs.

### Remaining goals for the wider plan

Use shared simulation helpers and parameterized cases to avoid writing the same patient history repeatedly. Save each completed output independently. If one request fails, retry only that request. Run the tests once both outputs match the same revision. Keep the existing independent source checks, locked expectations and simulation checks.

### Verify what the tests exercise

1. Build a checklist from every documented path, rule, arm, decision value, event case, input and transition. Include the interactions and precedence rules from Change 2. Check each applicable condition when true, false and waiting for information.
2. Simulate the patient from enrolment onward. Enter only facts known at each step, advance the date, record attendance, answers and events, then call `generate_schedule` again. Assert the expected dates, windows, activities, visit and condition states, next questions, and preservation of completed visits after each change.
3. Exercise all reachable finite branches, including valid alternative event orders. For continuous values and open-ended repeats, test boundaries, representative values and stopping rules. Record bounds, untested combinations and reasons for unreachable cases. A limit such as the current 200-path cap must surface as incomplete coverage when required cases remain.
4. Credit a case only when the simulation reaches the intended branch and checks its expected effect. Check distinct input histories and coverage per arm. A path label, repeated assignment to the same field or a run without a crash is insufficient. Request only missing tests when coverage is incomplete.

### Repair only the failed behavior

Validate generated test code before execution. Run it with a restricted interface in isolated, time-limited processes without network, credentials or access to real patient records. Lock validated tests and expected results for that revision before evaluating the candidate.

For each failure, capture the smallest reproducing history, failing step, expected and actual results, rule and path IDs, and evidence. Distinguish a template defect from a broken test or unresolved source conflict. Send the coder only the failure details and relevant code and dependencies. Apply the smallest justified edit to `schedule.py`. Keep passing behavior, the brief and the locked tests unchanged. Route a suspected test error or source conflict to independent review and version any justified correction separately.

Rerun the failed cases first, then the entire locked suite and existing checks. Reject regressions. Report failed, untested and disputed cases separately. A passing result requires all required checks to pass and no unexplained coverage gaps.

## Combined evaluation

- Use the same source documents, extraction outputs, reviewer decisions and independent expected results for the baseline and candidate. Include CG03 and protocols with different scheduling structures.
- Check individual branches and supported combinations. For example, where permitted, follow a delay, treatment discontinuation and later withdrawal. Check the schedule after each event and compare alternative orders when valid.
- Test a five-to-one conflict, repeated extraction of a single passage, a specific exception, a tie, a nonblocking difference and a genuinely missing scheduling rule. Verify which cases prompt the reviewer. Check that confirming an existing interpretation requires no model edit and that changing one updates all dependencies while preserving unrelated sections.
- Verify the two writers overlap in time and never see each other's draft. Introduce a known error in one branch of a test fixture, verify that the independent suite catches it, then check that the repair leaves the locked tests and unrelated behavior unchanged. Confirm missing coverage is reported even if all executed tests pass.
- Compare dates, windows, activities, condition states, pending inputs, preserved completed visits and branch transitions. Count distinct input histories and coverage by arm. Report any untested combinations.
- Investigate every lost detail or behavioral difference against the source. Preserve all verified outcomes and record corrections to baseline errors separately.
- Measure elapsed time, model calls, tokens, cache usage, retries and cost for both the merge and the full pipeline. Report reviewer waiting time separately.
