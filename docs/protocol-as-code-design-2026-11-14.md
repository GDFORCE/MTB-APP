# Protocol as code: design

Written 14 November 2026 for Phase 1 of [protocol-as-code-prompt-2026-11-14.md](protocol-as-code-prompt-2026-11-14.md). No app code was changed. Phases 2 to 6 wait for the owner's approval.

Everything here was checked against the code on branch `kit/protocol-rules` at commit `766d933` (the working tree is clean apart from log files).

## Summary

- **The idea fits the app, with four changes to the prompt's design.** They are listed in section 7. The largest: a generated program cannot run on a phone, so schedules for these trials are worked out on the server, not on the device as today.
- **Most of the reading side stays.** PDF reading, table reading, the model client, the quote lookup, version history and the stored protocol file are reused as they are.
- **Saved trials are not touched.** The kit model and its engine stay for every trial already saved. A trial only uses a program after a new analysis.
- **We have a measure.** The bench from the 10 November work scores any schedule against independent expected answers. The current system passes 1,162 of 1,196 checks. The new pipeline is scored on the same bench, so we will know whether it is better.
- **The evidence supports trying this.** With a model written by hand (no AI), the kit engine still fails 12 of 31 checks on the fixture built from rules its fields cannot hold (calendar months, business days, weekday rules, missed-visit consequences). No amount of better reading fixes those.
- **The checks cannot prove a schedule right.** They show that every sentence was looked at, every quote exists, two readings agree and the test patients pass. A person's review stays necessary. Section 8 says what each check does and does not show.
- **Seven decisions are needed from the owner** before Phase 2. They are in section 9.

## 1. The current pipeline

"Model" below means the kit model: one JSON document in a fixed set of fields (anchors, visits, repeats, procedures, events, rules, checks, measures, doses).

| # | Stage | Goes in | Comes out | File |
|---|---|---|---|---|
| 1 | Upload | PDF or text file, up to 25 MB | A job id; work runs in the background. Jobs are held in the server's memory for 2 hours and are lost on restart | `backend/kit_routes.py` (`start_analysis`, `_jobs`) |
| 2 | Read the PDF | File bytes | Text of every page with page markers, pages that hold schedule tables, table grids, page images, symbol legend, pages with hidden content | `backend/app/kit/pdf_input.py` |
| 3 | Read tables without ruled lines | Page images | The table as a grid, checked by counting marks per row and column; rows still off become a review question | `backend/app/kit/tables.py` |
| 4 | Build the model | Protocol text, images, the field list | The kit model as the AI wrote it | `analyze.py`, `prompts.py`, `_prompt_text.py`, `llm.py` (OpenAI); `summarize.py` for oversized protocols |
| 5 | Clean-up | The AI's model | A valid model. Anything in a form the app cannot read is removed or changed; since 10 November each such change becomes an "open point" for the reviewer | `normalize.py` (1,082 lines), `ledger.py` (the before/after comparison) |
| 6 | Table cross-check | The model, the table pages | Corrections applied to visits; rules found in footnotes added | `analyze.py` (`apply_corrections`), `prompts.py` |
| 7 | Events check | The model, the whole protocol | What logging each event changes, with page quotes | `events.py` |
| 8 | Quote check | Quotes on rules and open points | Each quote marked found or not found in the PDF text | `analyze.py` (`check_quotes`), `events.py` (`verify_quote`) |
| 9 | Review | Model, review questions, open points | The reviewer's answers; the model patched with them | `sponsor/add-trial.tsx`, `KitQuestionsModal.tsx`, `OpenPointsList.tsx`, `POST /kit/models/patch` |
| 10 | Save | Reviewed model, site answers | Stored in Mongo `trial_kit_models` with a version number; the replaced one goes to `trial_kit_model_history`; the file to GridFS `kit_protocol_files` | `kit_routes.py` (`save_kit_model`) |
| 11 | Enrol a patient | The saved model, the patient's start date, dates and answers | The patient's record in `patients.kit`, checked by `clean_participant`; pinned to the model version | `clinical/add-patient.tsx`, `kit_routes.py` |
| 12 | Work out the schedule | Model + site answers + patient record | Dated visits with windows, assessments, checks, dose levels, warnings. **Worked out on the device**, every time a screen opens or a value changes | `frontend/src/features/kit/schedule.ts` (994 lines), `describe.ts`, `index.ts` (`computeKitSchedule`) |
| 13 | Show it | The worked-out schedule | Staff and patient screens | `KitPatientView.tsx`, `PatientTimeline.tsx`, `ProtocolTimeline.tsx`, `patientVisits.ts`, `clinical/patients.tsx`, `clinical/trial-summary.tsx` |

Tests and measures that exist:

- Backend: 10 files `backend/tests/test_kit_*.py` (run one file at a time).
- Frontend: 16 files run by `npm run test:kit`, including frozen schedules for 14 models and 54 patient records (`frontend/tests/golden/`).
- Bench: 7 protocols (the real BP11-301 and 6 constructed fixtures), 38 patient cases, about 1,196 checks, each with an expected answer written independently of the app. `backend/scripts/kit_bench.py` records every model request so a run can be replayed without spending credits; `kit_bench_compare.py` scores a schedule against the expected answer by words, not ids.

Latest bench results (files in `D:/mtb_tmp/kit-bench/`):

| Case | Whole pipeline (run 3) | Hand-written model, engine only |
|---|---|---|
| BP11-301 (real, 100 pages) | 424 / 436 | no hand model |
| SYN-01 parallel, ruled table | 172 / 173 | 173 / 175 |
| SYN-02 oncology cycles | 141 / 141 | 141 / 141 |
| SYN-03 vaccine, prose only | 80 / 82 | 86 / 86 |
| SYN-04 crossover, table without lines | 99 / 101 | 101 / 101 |
| SYN-05 long two-part | 226 / 234 | 234 / 235 |
| SYN-06 rules beyond the fields | 20 / 29 | 19 / 31 |
| **Total** | **1,162 / 1,196** | **754 / 769** |

What this says. The plain visit grid is right today. What fails is of two kinds: the AI misread or did not raise something (most of the 34 pipeline failures), and rules the fields cannot hold (SYN-06: 12 of the 15 engine-only failures). The new approach removes the second kind by design. It only reduces the first kind if the new checks (second reading, completeness, placement) work, and that has to be measured.

## 2. What stays, what is replaced, what is wrapped

"Program trial" means a trial analysed with the new pipeline. Everything in the "replaced" row is replaced for program trials only; the old code stays for trials already saved.

**Stays as it is**

- Upload and stage progress (`kit_routes.py`).
- PDF reading, table grids, symbol legend, crop handling (`pdf_input.py`, `tables.py`).
- The model client and provider (`llm.py`, OpenAI, model from `KIT_EXTRACTION_MODEL`).
- Quote lookup (`verify_quote`: word by word, tolerant of line breaks and ligatures).
- Version numbers, history, the stored protocol file, patients pinned to a version, "move to latest".
- The patient record (`patients.kit`): start date, answers, entered dates, logged events, recorded visit dates, times, check answers.
- The screens that draw a schedule (`PatientTimeline`, `KitPatientView`, `ProtocolTimeline`).
- The bench, the fixtures and the frozen schedules.

**Replaced (for program trials)**

| Today | Becomes |
|---|---|
| The AI fills the fixed field list (`_prompt_text.py`, `prompts.py`) | The AI writes the rule list: one record per rule, with page, quote and state |
| Clean-up removes what does not fit (`normalize.py`) | Nothing has to fit a shape, so nothing is removed. A rule the system cannot code stays in the list as an open DOUBT and blocks release |
| Table cross-check and events check as passes that edit the model | Second reading, completeness check and placement check, which never edit: every difference becomes a DOUBT. Their know-how is kept: the table grids feed the completeness check, and the events checklist (pregnancy, withdrawal, early stop, death and so on) becomes part of what both readers must answer |
| The schedule engine on the device (`schedule.ts`) | The generated program plus the trusted core, run on the server |

**Wrapped**

- The review step: the questions modal and open-points list become the question screen, with the source page beside each question.
- Save: gains DRAFT and RELEASED states and the sign-off.
- Every place that calls `computeKitSchedule` (8 call sites): goes through one function that uses the device engine for kit trials and asks the server for program trials.
- Add Patient: today it reads its questions from the model; for program trials it reads them from the program's input sheet (section 3.3).

## 3. The design, adjusted to the code

### 3.1 The six parts, as they would be built

Proposed home: `backend/app/pac/` ("protocol as code"), tests in `backend/tests/test_pac_*.py`, screens in `frontend/src/features/pac/`. Names can change.

1. **Rule list.** As in the prompt: id, statement, page, quote, state (STATED, DOUBT, JUDGMENT, CLARIFIED), plus for a DOUBT both quotes and the question, and for a CLARIFIED the answer, who, when and why. Stored in Mongo, one document per trial and version. It is called the rule list in the app, because `backend/app/kit/ledger.py` already exists and means something else (the clean-up comparison).
2. **Trusted core** (Python, written by hand, fully tested). Dates and durations (days, weeks, calendar months, business days, hours and minutes); dates that are not known yet; anchors; windows; events with a stable key; periods; the patient's inputs; the three separate kinds of stopping (treatment, visits, safety follow-up); the output format.
3. **Protocol program.** One per rule-list version. Python, generated, stored with its hash. Every event it produces names the rule ids behind it.
4. **Helpers.** Local to a protocol at first, stored with its program.
5. **Question loop.** Each DOUBT is a question with the quotes, the pages, the possible readings, and what each reading changes. "What it changes" is worked out, not described: the program is built once per reading and the test patients' schedules are compared.
6. **Release gate.** DRAFT until checks a to g pass and a named person signs.

### 3.2 Differences from the prompt, and why

**D1. Programs run on the server, not on the device.** Today the device works out every schedule from the model. A program written by an AI cannot be sent to staff and patient phones to run: there is no sandbox there. So for program trials the server runs the program and returns the schedule. Consequences:

- A new endpoint returns the schedule in the same shape `computeKitSchedule` returns today (`KitSchedule` in `index.ts`), so the screens need no redesign.
- `PatientTimeline` works the schedule out three times (as recorded, without events, without recorded dates) to show what moved. The endpoint returns all three in one call.
- `KitPatientView` recalculates on every edit. That becomes a call to the server (a preview that saves nothing). Results are cached by program hash and record.
- A side benefit: the server can at last see these patients' dates. Today server-side reminders cannot, because dates exist only on the device.

**D2. The adapter gives a kit-shaped schedule, not a kit model.** The prompt asks for kit-shaped data from the program's output. There are two kit shapes: the model (fields) and the schedule (dated rows). A program can always produce the rows. It cannot in general produce the model, since programs exist to hold what the fields cannot. So the adapter targets the rows.

**D3. Each program comes with an input sheet.** The model is also what tells the app which questions to ask at enrolment, which dates staff enter, which events can be logged and what is recorded at a visit (`clean_participant` checks the record against it). A program trial needs the same list. It is generated from the rule list with the program, and the patient record is checked against it. The record keeps its present shape.

**D4. The output format is kit-shaped from the first day.** The prompt puts the adapter in Phase 6. I propose the core writes `KitSchedule`-shaped rows from Phase 2, because that is what lets the existing bench score hand-written programs before any AI is involved. Phase 6 is then only the wiring into the screens.

**D5. The core is small, but helpers are seeded by people.** The prompt has the system write every helper. The kit engine already does several hard things correctly and is tested for them: cycles counted from the previous actual date, days within a cycle, holding a dose until a lab value recovers, dose levels, "30 days after the last dose". I propose to write these few helpers by hand from that proven behaviour and test them against the same fixtures. The AI writes new helpers only for what is beyond them.

**D6. A helper becomes shared through a code change, not automatically.** Shared helpers are trusted code that every later program can call, so they live in the repository and enter it by a reviewed commit. The system reports "this helper has passed on three protocols"; a developer reviews and moves it. Local helpers stay in the database with their protocol.

**D7. The sandbox needs more than an import check.** Python cannot be made safe by checking imports alone. Two layers, no new dependency:

- Before running: the code is parsed and checked against a short allow-list of language features. No imports at all (the core is handed in), no file, network or system access, no access to Python's internals. Code that fails is rejected, never repaired.
- When running: a separate process with a time limit, killed if it overruns, with nothing but the patient record going in and the schedule coming out. A memory limit is straightforward on Linux; on this Windows machine it is weaker (the time limit and an output size limit still hold). I need to know what the production server runs on.

**D8. Analysis must be saved from the first step.** Today an analysis lives in memory for 2 hours. A question loop can take days. The draft rule list, the questions and the answers are stored in Mongo as they are produced.

**D9. The flowchart is drawn from the program, by code.** If a model wrote the flowchart separately from the program, the two could disagree. The flowchart is produced mechanically from the program's structure and the rule list's text and pages. (`FlowScreen.tsx` in the kit folder is a step-by-step page layout, not a flowchart; a new screen is needed.)

**D10. "Depends on" needs a rule in the core.** Today a visit whose condition is not answered yet is shown as "depends on…". A plain `if` in a program cannot be half true. Proposal: dates not known yet pass through the core as "not known"; for an unanswered yes/no or choice input, the program is run once per possible answer and events that differ are marked "depends on" that input. This keeps programs plain. It must be proven with a test in Phase 2 before anything is built on it.

**D11. Stable keys.** Recorded visit dates are stored under keys such as `c1d1#3`. A program must give every event a key that does not change when the program is rebuilt after an answer, or recorded dates would detach. The structure check enforces this.

### 3.3 The checks, and where each comes from

| Check | Built from | Note |
|---|---|---|
| a. Quote | `verify_quote` (exists) | Today a quote found on another page is accepted and the page corrected. Kept, with the correction recorded |
| b. Second reading | New | The second reader gets the protocol in a different order (tables first) and never sees the first result. The two are compared by building both programs and comparing the test patients' schedules, and by matching quotes. Any difference is a DOUBT |
| c. Completeness | Table grids from `pdf_input.py` (exist) + new | Every table row and footnote, and every sentence on the pages of the named sections, must be linked to a rule or marked "not about scheduling" with a reason. The count is checked by code |
| d. Placement | New | For every timed event the quote must contain the anchor. No anchor in the quote: DOUBT |
| e. Structure | New, by code | Also checks stable keys and that every rule id in the code exists |
| f. Test patients | New; same form as the bench cases | Stored with their schedules. Stated totals are asserted |
| g. No open DOUBT | By code | |
| h. Sign-off | New | |

Each known trap gets its own check:

| Trap | Check |
|---|---|
| Quote exists but rule is wrong | b, c, d together; never the quote check alone |
| Event counted from the wrong point of an infusion | d: anchor must be in the quote |
| Two sentences give different rules, one chosen silently | A pass that groups rules by what they govern; two STATED rules on the same thing with different values become one DOUBT |
| Withdrawal treated as the end of everything | The core has three separate stop actions. A program cannot call one "stop"; it must say which, each with a rule id |
| Two end dates drawn as a chain | The core's "earliest of" for independent dates; the structure check rejects an order no rule states |
| A restriction shown as absolute | Completeness: a rule whose sentence is followed by exception sentences must link them, or it is a DOUBT |
| Table and text disagree on a window | For every visit, the window from the table grid is compared with the window from the text rule |
| Something named loosely when there are two | Every thing a rule names (cannula, sample, visit) must match exactly one item in the protocol's list of such things, else DOUBT |

## 4. How saved protocols and schedules keep working

- Nothing is migrated. Every trial with a saved kit model keeps that model, the device engine and its frozen-schedule tests.
- `schedule.ts`, `normalize.py` and the kit routes are not deleted or rewritten. The new code is added beside them.
- A trial becomes a program trial only when someone runs a new analysis and it is released. That creates a new version, exactly as saving a model again does today. The earlier version stays in history.
- Patients stay on the version they were enrolled on. Nobody is moved automatically. Moving one patient uses the existing "move to latest" step, which refuses if the patient's record does not fit.
- A limit to know: a patient on a kit model will usually not fit a program version as they are, because the keys of their recorded visits differ. Moving such a patient means a person re-enters or maps their recorded dates. This is not built until asked for.
- The release gate applies to program trials only. Trials already saved are not put back into DRAFT (that would change how saved protocols behave; see decision 4).
- The protocol amendments feature on the other scheduling system (`clinical/amendment-review`, P6) is separate and is not touched.

## 5. Protocols used for testing

| Protocol | Why | Where |
|---|---|---|
| SYN-01 parallel group, ruled table | The simplest in the bench. First end-to-end run (Phase 4) | In the repository |
| SYN-04 two-period crossover | Closest to the prompt's example: washout range, check-in hours before dosing, 48-hour blood samples | In the repository |
| SYN-03 vaccine, prose only | No table at all; tests the completeness check on sentences | In the repository |
| SYN-02 oncology cycles | Passes fully today. It is the guard that the new approach does not lose what already works (lab-gated dosing, dose levels) | In the repository |
| BP11-301 | The only real protocol with an expected answer. 100 pages, 10 known conflicts in the source | PDF at `D:/Copy of S-103 Syneos Health.pdf` (present; not in the repository and stays out) |
| SYN-05 long two-part | Table and text disagree; early escape; extension. 8 failures today | In the repository |
| SYN-06 beyond the fields | The case the kit cannot do even with a hand-written model. Hardest, last | In the repository |

All six SYN protocols are constructed fixtures, clearly marked, not real protocols. The crossover protocol quoted in the prompt's example (pages 39 to 64) is not in the repository. If the owner can provide it with the reviewer's eight findings, it is the best second real test (decision 6).

Order: SYN-01, SYN-04, SYN-03, SYN-02, BP11-301, SYN-05, SYN-06.

## 6. Build order

Each step ends with the kit tests still passing (`npm run test:kit`, the `test_kit_*.py` files one at a time) plus its own new tests. A new branch from `kit/protocol-rules`; one commit per step.

**Phase 2: core and rule list. No AI.**

1. Rule-list records, their states and validation; storage (after decision 1).
2. Core: dates, durations (including calendar months and business days), "not known yet", anchors, windows.
3. Core: events with stable keys, periods, output in `KitSchedule` shape.
4. Patient inputs and the three stop actions; the input sheet and record check.
5. "Depends on" by running each possible answer (D10), with its test.
6. Sandbox: the allow-list check and the separate process, tested with programs that try to break out.
7. Seed helpers (cycles, hold until a check passes, dose levels, last dose), each with tests.
8. **Proof before any AI:** programs written by hand for SYN-01, SYN-04, SYN-02 and SYN-06, scored on the bench. Targets: at least the hand-model scores for the first three (173/175, 101/101, 141/141), and clearly above 19/31 on SYN-06. If hand-written programs cannot reach this, the approach is not ready and I stop and report.

**Phase 3: the pipeline.** Each step records its model requests for replay, as the bench does now.

1. First reading: protocol to rule list, then the quote check.
2. Inventory of table rows, footnotes and section sentences; completeness check.
3. Second reading and the comparison.
4. Placement, overlap and table-versus-text checks.
5. Program and input sheet generated from the rule list; allow-list and structure checks.
6. Test patients and stated totals.
7. Question loop on the command line: questions out, answers in, rebuild.
8. Bench runner for the new pipeline against the same expected answers.

**Phase 4:** SYN-01 end to end; the owner answers its questions and reviews the rule list, flowchart and test patients. Faults found are fixed in the pipeline.

**Phase 5:** the other six in the order of section 5, with the per-protocol report the prompt asks for, beside the kit's result on the same case.

**Phase 6:** schedule endpoint and the switch in the 8 call sites; question screen with the source page; flowchart screen; release gate and sign-off; amendment comparison (rules changed, test patients changed).

After each phase this document gets a section: what was done, what failed, the numbers.

## 7. What in the prompt does not fit, and what I propose

| # | The prompt says | The code says | Proposal |
|---|---|---|---|
| 1 | The program is given a patient and returns her events | Schedules are worked out on the device today | Run on the server; return the same shape (D1) |
| 2 | Produce kit-shaped data through an adapter | A program cannot be turned into a kit model | Adapt the schedule rows; add an input sheet (D2, D3) |
| 3 | Adapter in Phase 6 | The bench scores kit-shaped schedules | Kit-shaped output from Phase 2, so the bench measures every step (D4) |
| 4 | The system writes helpers itself | The engine already has tested logic for the commonest hard cases | Seed those helpers by hand (D5) |
| 5 | A helper moves to shared after three protocols and a review | Shared code is trusted code | Promotion is a reviewed commit, prompted by a report (D6) |
| 6 | Check imports before running | Not enough to make Python safe | Allow-list of language features plus a separate process (D7) |
| 7 | "The ledger" | `ledger.py` exists with another meaning | Call it the rule list; new package |
| 8 | All in the app's storage | Analysis jobs live in memory for 2 hours | Store drafts, questions and answers in Mongo from the start (D8) |
| 9 | Run the full test suite after each phase | AGENTS.md: the whole backend suite cannot run in one session on this machine | Kit files one at a time, the new files, `npm run test:kit`, and a bench replay |
| 10 | The simplest protocol in the benchmark set, reviewed against the protocol by the owner | The simplest is a constructed fixture; only BP11-301 is real | SYN-01 first as proposed, and a real protocol as soon as one with a human review is available |
| 11 | Same input, same output, always | True of a stored program. Not true of generating one: the same rule list can give different code on two runs | The stored program, by hash, is what is released. A rebuild is a new version and must pass the saved test patients again |
| 12 | Model requests are not mentioned | About 3 to 4 requests per protocol today | The new pipeline needs several times more (two readings, sentence mapping, generation). My estimate is 15 to 30 per protocol; Phase 3 will measure it. Needs a budget (decision 5) |

## 8. What the checks do and do not show

- **Quote check:** the words exist in the file. It does not show the rule was read correctly.
- **Second reading:** two independent readings agree. Both come from the same AI model unless a second one is allowed, so they can make the same mistake.
- **Completeness:** every sentence in the named sections was looked at and classified. It does not show each was classified correctly; a sentence wrongly marked "not about scheduling" passes.
- **Test patients:** the program does what the rule list says for those patients. They are invented by the same system, so they test consistency, not truth. The bench cases are the independent test, and they exist for seven protocols only.
- **Sign-off:** the one check that compares the result with the protocol through a person's eyes. It stays essential.

So the honest claim for a released schedule is: every quote verified, two readings agree, every sentence classified, all test patients pass, no open doubts, signed by a named person. Not "correct".

Two risks to state now:

1. **It may not beat the kit.** The kit passes 97% of the bench. Step 8 of Phase 2 and Phase 4 are the points where we find out, and the plan stops there if it does not.
2. **Reviewer load may rise.** Turning every difference into a question is safer but could produce many questions per protocol. Phase 4 will count them. If the number is unworkable, that is reported, not hidden by merging.

## 9. Decisions needed before Phase 2

1. **New database collections.** Rule lists, programs with their history, test patients and saved analysis drafts need new Mongo collections. No existing collection changes. Approve?
2. **Schedules worked out on the server for program trials** (D1). Approve?
3. **Who may sign a release.** The roles that can save a model today are sponsor, CRO and PI. Which of them may sign, and is one signature enough?
4. **Existing trials stay as they are, without the gate.** Confirm.
5. **Model spending.** The pipeline will use several times more model requests per protocol than today. Is there a limit I should work within? And may the second reading use a different model (for example through `KIT_FALLBACK_MODELS`), which makes it more independent?
6. **The crossover protocol from your example.** Can you provide the PDF and the eight findings from its review? It would be kept outside the repository.
7. **Production server.** Linux or Windows? This decides how strong the sandbox's memory limit can be.

The ClinicalTrials.gov study ([ctgov-study-design-space-prompt-2026-11-14.md](ctgov-study-design-space-prompt-2026-11-14.md)) is independent of this work. If it is run, its list of building blocks is a good source for which helpers to seed.
