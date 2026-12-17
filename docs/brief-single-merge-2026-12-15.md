# Single-call and parallel merge for the coder brief (`BRIEF_MERGE=single|parallel`), 2026-12-15

This adds a new way to run the brief pipeline's merge step, turned on with `BRIEF_MERGE=single`. The existing path stays the default:
- three merge calls (A, B1, B2);
- one model call to apply the reviewer's answers;
- the narrative, written by the model.

Nothing has run with a paid model yet. The numbers below come from a free replay on CG03's saved files. They are not a benchmark.

## What changes

| Step | Staged (default) | Single (`BRIEF_MERGE=single`) |
|---|---|---|
| Skeleton, tables, page sweep | unchanged | unchanged |
| Merge | 3 strong calls in sequence: A → B1 → B2 | 1 strong call, `merge_single`, streamed. Code builds everything the extraction already holds. |
| Checks | `checks.check` | `checks.check` plus `single_merge.single_issues`, plus a meaning check (cheap model, about 80 rules per call, calls run in parallel) |
| Fix | fix-up call with the whole brief | `single_repair` call with only the issues, the rules and items concerned, and the ID index; at most 2 rounds |
| Reviewer answers | `apply_decisions` call with the whole brief | A picked option applies the patch the merge wrote for it, with no model call. A typed answer, or a patch that no longer applies, goes to one `single_apply` call. That call gets only those conflicts and leaves activities out of the brief it sends. |
| brief.md Part A | AI narrative: 25 + 7 + 9 calls | rendered by code (`single_merge.render_md`) |
| Coder request | instructions, brief.md, brief.json, protocol pages | the same, plus `handoff/extraction.json` (skeleton, tables, every sweep rule) and the coverage manifest |

### Built by code (`single_merge.assemble`)

Code builds these from the saved extraction. The model never writes them:
- protocol information;
- schedules;
- every table visit's week, day, window, mode and period;
- every activity row;
- every `src` (pages and blocks), worked out from the rule IDs the model cites.

### Written by the model, once

- **Time convention.**
- **Visits:** for each visit, its anchor, its dose, and `set_json`, which holds only the fields the table lacks or gets wrong.
- **Inputs**, including `asked_at`.
- **Decisions and events:** only what they are (id, values, cases); what they change goes in `logic`.
- **Relations.**
- **`logic`:** one item per scheduling rule, in whatever form fits it: WHEN → THEN prose, compact JSON, a formula or pseudocode. Each item has `applies_to`, `case`, `inputs`, `if_missing` and `sources` (the sweep rule IDs it comes from).
- **`structures`** (optional): decision tables, state machines and other forms the model picks.
- **`paths`:** one line each, listing the logic IDs the path follows.
- **Conflicts,** each with an edit patch for every option.
- **`accounted`:** every rule ID it does not cite. Each one is either `table`, meaning a table cell holds it, or `not_scheduling` with the reason.

Code fills in decision `effect` and event `effects` from the logic items.

### Coverage and meaning checks

These are errors, and they go to a targeted repair:
- `unplaced_rule`
- `value_without_rule`: a decision value with no logic item
- `case_without_rule`: an event case with no logic item
- `missing_input`
- `logic_unknown_ref`
- `bad_json`: a field that starts like JSON but does not parse
- `visit_without_timing`
- `no_paths`
- `decision_not_in_path`, `event_not_in_path`
- `number_lost`: a date-changing rule states a "N days/weeks…" or "±N" value that no citing item contains
- `meaning_lost`: from the cheap meaning check

These are warnings only:
- `unknown_source`: an invented rule ID, which is removed;
- `unsourced_logic`.

The manifest, `handoff/coverage.json`, gives each rule one status:
- `represented`
- `represented_text`
- `table_reference`
- `not_applicable` (with the reason)
- `unresolved` (waits for a reviewer)
- `missing`

It also records, for every decision value, event case and input, the logic items that cover it.

### Limits

Before the call is sent, the request is counted. Over `BRIEF_SINGLE_MAX_INPUT_TOKENS` (300000), nothing is sent and the run says to use `staged`.

The long answers are streamed on OpenAI too: `merge_single`, `single_repair` and `single_apply`. They have a `BRIEF_STREAM_TIMEOUT` limit, 1800 s by default. Claude answers were already streamed.

An answer that is cut off, or that does not fit the schema, is an error and is never used.

The model's answer is saved in `40_single_answer.json`. Re-assembling it after a code change costs nothing.

One run cannot mix the two methods. Switching needs `run_extract.py <run> --redo merge`.

## Free replay on CG03 (`tools/single_merge_replay.py`)

The replay turns CG03's reviewed staged brief into the single-call answer format, then runs the single path's code on it. That covers assembly, checks, coverage and the rendered brief.md.

It measures sizes only. It does not show what a model writes in one call, how long that takes, or whether the meaning is right.

| | Staged (logged 2026-12-10) | Single (replay) |
|---|---|---|
| Merge output | 61k tokens with thinking, 13.3 min, 3 calls | answer content **66k tokens**, before thinking |
| Apply answers | 25k tokens, 4.7 min | 0 for picked options |
| Narrative | 149k tokens, about 11 min at 3 calls at a time | 0 (code) |
| brief.md | 743 KB | 289 KB |
| Coder request | 273k tokens | 244k tokens, extraction included |
| Rule coverage | n/a | 474 rules: 349 represented, 23 table, 75 not applicable, 20 unresolved, **7 missing** |

### Findings

1. **One call does not make the merge itself faster.** CG03's content is about as long either way, because nothing is lost. The 66k comes from:
   - paths: 18.6k (152 paths at 123 tokens each, copied from the old narrative);
   - logic: 14k;
   - conflicts: 12k;
   - relations, inputs, visits and events: about 15k.

   With paths cut to one line each (about 35 tokens) and conflicts kept only when a person must answer (34, about 8k), the answer is about **49k tokens** plus thinking.

   At the 70–90 tokens per second the staged calls showed, that is about 10–13 minutes, close to today's merge. The time saved comes from dropping the narrative and the apply call: about 15 minutes on CG03.

   Projected time before the coder, not measured: about 15–20 minutes, against about 33. The 8–10 minute target is not reachable with one serial call.
2. **The output limit is a real risk.** About 49k of content plus thinking is close to Claude's 64k cap (`BRIEF_MAX_OUTPUT_TOKENS`). A cut-off answer fails the stage rather than being used. Raising the cap, or splitting the answer into parallel parts, is the next step if CG03-size protocols hit it.
3. **The new checks find gaps in the existing staged brief.**
   - 7 sweep rules are carried nowhere.
   - 15 decision values have an effect text that never names the value.
   - 6 date rules lost a day or week number.

   These are code findings and have not been reviewed by a person. They show what the single path's checks would send to repair.

## Parallel focused merge (`BRIEF_MERGE=parallel`)

This mode was added the same day because one call puts the whole brief on a single answer. That answer is close to the output cap, and a failure means paying for everything again. It keeps one final brief but writes it with several focused calls ([parallel_merge.py](../backend/brief_engine/parallel_merge.py)).

**1. Shared prefix.** Every call sends the same prefix: the instructions, skeleton, tables and all sweep rules. One tiny `parallel_warm` call writes it to the prompt cache, so the focused calls read it instead of each paying to write it.

**2. Focused calls, side by side.** There is one call per role. Each role is handed the sweep rules of certain kinds, and each one must either cite every rule it is handed or say why not (`accounted`).

| Role | Writes | Rule kinds it is handed |
|---|---|---|
| timing | time convention, periods, visits (every visit: anchor and corrections), relations, and rules for date formulas and windows | timing, window, period, screening, eligibility_timing |
| decisions | which input or decision selects each schedule, arms, inputs (all of them, including where each is asked), decisions, and the outcome of every value of every decision | condition |
| paths | events and every case's effect, repeats and cycles, cancellations, early termination and end of participation, `dropped`, paths | event_effect, repeat, stop |
| activities | dosing, conditional activities, treatment dependencies | activity, dosing |

How the calls stay consistent without seeing each other:
- **ID letters.** Each role's rules are `L<letter><n>`: LT1, LD1, LE1, LA1. That keeps the parts apart when they are joined.
- **Input names.** Every call uses one convention: `dn_answer` is the answer to decision Dn, `en_date` is the date event En happens. If a part reads one that no part declared, code declares it from the decision or event itself: a choice with the decision's values, or a date.
- **Grouping.** `BRIEF_PARALLEL_GROUPS` sets which roles share a call. The default is four calls. For example, `timing+decisions,paths+activities` makes two calls. Every role must appear exactly once.

**3. Joining, by code.** No item is rewritten:
- The role that owns a record comes first. If another part writes a record with the same ID, it is reported and the owner's version is kept.
- If two parts use the same rule, structure or conflict ID, the later one is renamed (for example `LD1_A`) and the change is reported.
- After that, assembly is the same as in the single-call mode.

**4. Global review.** One call, `parallel_review`, uses the same cached prefix. It gets:
- the code's findings;
- the conflict-hint rules;
- the ID index;
- the joined brief, without activities or source references.

It returns only edits, new conflicts and `accounted` rules. Its job is to:
- link the parts (for example, add decision rules to the paths that follow them);
- correct contradictions between parts;
- turn conflict hints into reviewer questions.

**5. The rest is the same as the single-call mode:** checks, the meaning check, targeted repair, picked answers applied from their patch, and brief.md rendered by code.

**6. Handover.** `handoff/coder_brief.json` is the one final JSON, with these sections:
- `protocol_metadata`
- `original_extractions`
- `timing_and_mappings`
- `inputs_and_decisions`
- `pathways_and_events`
- `activities_and_treatment`
- `cross_section_dependencies` (the review's LX rules)
- `structures`
- `conflicts`
- `reviewer_resolutions`
- `coverage_manifest`

It is the index the coder reads, in place of brief.json. brief.json stays as it is for the app and the template check.

**Failures.** Each part is saved as soon as it finishes (`41_part_<group>.json`). The other parts are allowed to finish even when one fails, so a rerun pays only for the part that failed.

### Free estimate on CG03

The figures below split the replay's answer by role. Paths are counted at one line each, and only the conflicts a person must answer are kept. They are estimates, not measurements.

| Part | Content tokens | Notes |
|---|---|---|
| timing | about 10k | |
| decisions | about 10k | |
| paths & events | about 16k | |
| activities | about 1–2k | The staged brief kept activity conditions in table rows, so this is low. |
| per part, all four | plus about 2k conflicts and 1k accounted | |
| review | about 3–6k | small output, large cached input |

The paths & events part is the slowest. At about 80 tokens per second, with thinking on top, it takes about 4–5 minutes. Projected merge stage:
- about 0.2 min warm-up;
- 4–5 min for the parts;
- about 2 min review;
- about 1 min meaning check;
- 1–2 min repair.

That is about 9–10 minutes. Time before the coder would be about **12–13 minutes, against about 33**. This is not measured.

The next lever, if needed, is splitting the paths & events role by events. Groups can join roles today but cannot split one.

Tests: `tests/test_parallel_merge.py`, 4 tests.

## Hand test of the parallel merge on CG03 (2026-12-15)

Every model request answered by hand (Claude) on CG03's real saved extraction (skeleton, 5 tables, 474 sweep rules),
run `.tmp/hand-runs/fresh/cg03-parallel`, answer scripts `.tmp/hand-runs/cg03par/`. Same code path as a paid run:
warm call, 4 parts, review, 7 verify calls, 1 repair, reviewer answers by patch, code-rendered brief.md.

- Coverage: 474/474 rules accounted: 56 represented, 320 represented as text, 33 on table cells, 65 not scheduling;
  0 missing, 0 unresolved (the staged brief's free replay had 7 missing, 20 unresolved).
- Every value of all 12 decisions and every case of the 22 kept events has its rule; 5 skeleton events dropped with a
  reason; 101 rules (S-lines), 12 paths, 60 inputs, 22 conflicts (8 questions, answered by patch: no AI apply call).
- report.md: 0 errors, 9 warnings (rules matched to table rows that apply to a decision too; 2 trial-level stops
  marked not scheduling).
- Hand answers (chars/4): timing 5k, decisions 7k, paths 10k, activities 3k, review 2k tokens.

What the steps caught: the parts cannot cite each other, so paths missed the decision items (6 decision_not_in_path,
1 event_not_in_path) and a duplicated rule appeared in two parts; the review fixed them by edits. The meaning check
caught one real error (regimen 13 given a discontinuation the protocol does not state); one repair fixed it.

Gaps found:
- Fixed: render_md did not name arm ids, so the shared check failed (`narrative_missing_id RAND`).
- Open: an option patch edits only its owner part's items. A fact restated in another part goes stale when the
  option is picked (the review removed one such copy here, by hand). Open: a patch can describe visits the brief has
  no id for (regimen 7 Days 2-5 visits exist only in the rule text).
- Not tested: the template writer on this brief, and real model behaviour (speed, adherence). The paid benchmark
  still needs approval.

## Paid benchmark (needs approval)

Run on the saved CG03 extraction so the extraction is not paid for again:

```
cd backend/brief_engine
# copy the CG03 run folder to a new folder, keeping 01_parse/10_skeleton/20_tables/30_rules only
BRIEF_MERGE=parallel python -X utf8 run_extract.py <copy>   # or BRIEF_MERGE=single
```

Then compare with the staged run:
- `costs.jsonl`: time, tokens and cost per stage;
- `handoff/coverage.json`;
- `44_verify.json`;
- the reviewer questions;
- after the template step, the template check, the simulation and the code tests.

Measure the coder step separately. CG03's staged template was written by hand, so there is no automated coder time to compare against. Before calling this reliable, repeat it on protocols with a different structure: several schedules (APD334-202), cycles (CG03) and decisions at a visit (NCT00090064).

## Files

- `backend/brief_engine/single_merge.py`: request, assembly, checks, meaning check, repair, answers, render, coverage
- `backend/brief_engine/prompts/single_merge.md`, `single_verify.md`, `single_repair.md`
- `schema.py`: `SingleBrief` and its parts; `Brief.logic/structures/paths`, empty on staged runs
- `run_extract.py` (branch on `BRIEF_MERGE`), `llm.py` (`STREAM_STAGES`), `stages.used_rule_ids` and `checks.rule_hosts` (read `sources`), `template_writer.request_prefix` (extraction and coverage), `prompts/template_writer.md` (one paragraph)
- `tests/test_single_merge.py` (11 tests); `tools/single_merge_replay.py`

## Hand test of the parallel merge on PICN CLR_10_13 (2026-12-15)

Fresh run `.tmp/hand-runs/fresh/picn-parallel/` (answer scripts `.tmp/hand-runs/picnpar/`). Saved LlamaParse output reused
(same sha256 `8869658644d9…`, no credits spent); every model step answered by hand from scratch: skeleton, 2 tables,
83 sweep chunks (pages 1-249; CTCAE appendix pages 57-249 give only the grade definitions the dose rules use, p163/p187),
warm, 4 parts, review, verify, 2 reviewer questions. Result: 79/79 rules covered (55 in text, 10 structured, 9 table,
5 not scheduling), 0 errors, 2 meaning warnings, 42 S-rules, 10 paths, 4 conflicts (2 asked: final-visit timing, visits
during a dose delay). No repair round needed.

### Coder step on the PICN parallel handoff (hand-run, 2026-12-15)

- The template request built from the parallel handoff (`.tmp/hand-runs/fresh/picn-parallel/hand/requests/template-ecbea5beb32e.md`, about 241 kB) was answered by hand (`.tmp/hand-runs/picnpar/schedule.py`).
- The check passed in round 1: 42/42 rules act, 31/31 are shown at their visits, 10/10 paths, nominal dates 2/2, 247 simulated patients and 49 whole paths with 0 problems and 0 to review, repeats 4/4, and both disagreement quotes were found on their pages.
- For comparison, the old staged PICN template (Dec 8) had 40/40 rules and 9 paths. It fails today's check only because it has no `BRIEF_DISAGREEMENTS`.
- Gap found:
  - The parallel brief has no enrolment date input (`stage: initial`). As a result, a new patient sees no dates until V2's actual date is entered, and the enrolment check is skipped.
  - The old brief asked for `screening_date` + `treatment_start_date` and dated 5/5 visits at enrolment.
  - The parallel merge's inputs role should declare the anchor's planned date.

### Missing enrolment dates: found after the hand run, fixed (2026-12-15)

The PICN parallel brief asked no date when a patient is added (the staged brief asked `screening_date` and
`treatment_start_date`), so nothing was dated until V2's actual date was entered. Nothing caught it: the merge had no
check for it, `template_runner.check_enrolment` reported "skipped" and passed, and the simulation accepted every undated
visit because a pending input (V2's actual date) named it. Fixed:
- `single_merge.single_issues` (single and parallel): `no_enrolment_date` error when visits have fixed days and no input
  is `type: date, stage: initial`; it is in `FIXABLE`, so the repair call adds it;
- the parallel inputs & decisions role and `prompts/single_merge.md` tell the model to declare the enrolment dates first;
- `check_enrolment` fails ("NO START DATE") instead of skipping. Rechecked: the PICN parallel template now fails on this.
- test fixtures that had the same gap were given a start date; tests in `test_single_merge.py`, `test_template_writer.py`.

### Audit of the PICN parallel brief.json for schedule-critical gaps (2026-12-15)

Field by field against the staged brief and protocol pages 22-24:
- missing everywhere (JSON and brief.md): the enrolment dates (`screening_date`, planned Day 1) - fixed above;
- duplicated: all 21 activities twice, because code copied both printed schedule tables (synopsis p4 + Appendix I
  p42). `assemble` now keeps one activity per identical row, citing every table (test
  `test_a_schedule_table_printed_twice_gives_each_activity_once`). The staged merge never had this: its model wrote
  the activities;
- held only as text, in both briefs: the cycle repeat (V6-V9 until progression or toxicity: logic LE1 and the visit
  notes, with no interval number, so `brief_repeats` finds nothing and `check_repeats` checks only what the template
  declares) and imaging only in cycles 2/4/6 (activity footnote + LA1). The coder reads both from brief.md;
- present and correct: the visit chain counted from actual dates (relations V1->V2 ... V9->V6), V6's +3-day window,
  every decision/event with its inputs, the end-of-study visit (timing a reviewer question, CT2). `missed_visits` is not
  declared, but `brief_service` always passes it to the template, so nothing is lost.

### Test cases from the extraction, not only the brief (2026-12-15)

The locked test suite listed its required cases from the brief only, and a test patient could only use the brief's
input ids, so a fact the merge lost never got a test (tests needing it were set aside and only counted).
`protocol_suite.extraction_requirements` (suite FORMAT 3) adds cases read from `10_skeleton.json` and `30_rules.json`:
`extracted:new_patient` (a patient just added, nothing attended), `extracted:visit:<id>` for every visit with timing
text, `extracted:rule:<rule_id>` for every sweep rule whose `changes_dates` is yes/unknown. They are asked in the first
round. A test written for one of them that is set aside only because it needs an input/visit/event the brief does not
have, with its quote on its page, becomes `brief_gaps` in `protocol_tests.json`: listed "FAIL BRIEF GAP (fix the
brief, not the code)" and the check fails. Tests `tests/test_extraction_cases.py`.
On the PICN parallel run: 148 brief cases + 51 extraction cases; a hand-written `extracted:new_patient` test from page
23 is reported as a brief gap for `screening_date` and `planned_day1_date`.

### The skeleton reads decision answers, event cases and site inputs (2026-12-15)

`schema.Skeleton` gained `inputs` (id, what, type, choices, asked = initial | <visit> | with <event> | ongoing | any,
decides, blocks); `DecisionStub.answers` and `EventStub.cases` (each with blocks). Skeletons saved before load with
empty lists. `prompts/skeleton.md` asks for them, including the dates entered when a patient is added.
`checks.skeleton_issues` runs right after the skeleton in every method (`10_skeleton_problems.json`, no call): decision
without 2+ answers, event without cases, decision/event no input records, timed visits with no `initial` date input,
choice without choices, unknown ids/blocks. `checks.skeleton_kept` (single/parallel merge checks, repairable): the brief
keeps every skeleton input (unless it only records a decision/event the brief `dropped` on purpose) and every decision
answer. `protocol_suite.extraction_requirements` adds a case per input, answer and case. Tests
`tests/test_skeleton_inputs.py`.
PICN by hand (`.tmp/hand-runs/fresh/picn-skel2`, same parse): old skeleton 37 issues (5 decisions with no answers and
not entered, 13 events with no cases and not entered, no enrolment date) -> new skeleton 0 (15 answers, 18 cases, 28
inputs incl. `screening_date`, `day1_date` asked initial). The earlier parallel brief checked against it:
`skeleton_input_lost` for exactly `screening_date` and `day1_date`. Extraction test cases 51 -> 112. Tables and sweep
requests change (their prefix holds the skeleton): the 85 table/sweep answers were not redone.

## Reviewer questions checked against the protocol (2026-12-16, owner)

Rule: a person is asked only what the protocol leaves open or contradicts AND what changes the schedule; never what
the protocol (or the app) already answers. The merge decides "not stated" from the extracted rules only, so a word the
sweep dropped makes an answered question look open (PICN CT2: r_p25_3 lost "immediately" from p25_b7).

In the meaning-check step (`single_merge.fix`), beside the meaning-check request(s) and at the same time, one cheap
request `single_verify_questions` (`prompts/question_check.md`, `QuestionCheckOut`) gets every open question, its
options and the protocol text concerned (blocks of the rules its sides and items cite, plus every block naming the
visits/events it is about; `BRIEF_QUESTION_BLOCKS`=30, 1500 chars each). Verdict per question: `answered` (option, quotes),
`app_handled`, or `needs_human` (quotes for each reading). Code (`close_questions`): a question is closed
(needs_human false, assumption carries the quote) only when every quote is found on its page (`quote_on_page`), or the
app handles it; the matching option's saved patch is applied; an answer that is no option goes to the targeted repair
(`question_answered_by_protocol`). `needs_human` with no passage is flagged `question_unsupported` (warn). Log in
`44_verify.json` `questions`. `BRIEF_QUESTION_CHECK=0` (or `BRIEF_SINGLE_VERIFY=0`) turns it off. Single and parallel
merge only. Cost estimate: ~3k input + ~0.3k output tokens per question on the cheap model (PICN 2 questions about
$0.01 on gpt-6.1-terra); not measured on a paid run.

PICN hand test (`.tmp/hand-runs/fresh/picn-skel2`, state before in `picn-skel2-before-qcheck`): CT2 closed by code
(p25 quotes found), only CE1 asked. Tests `brief_engine/tests/test_question_check.py`.
