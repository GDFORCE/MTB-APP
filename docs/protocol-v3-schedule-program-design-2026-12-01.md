# Step 3 rebuilt: the schedule program — design and build record

1 December 2026. Built at the owner's request after the step-3 review: the flow map asked one AI call to turn 15
free-text conditions at a time into 105 fixed keywords, threw away step 2b's visit map, and on its only real run
(NCT02365467) checked to 558 blocking problems. The owner's direction: build the schedule from the step-2b visit map;
no fixed set of operations ("we need to handle any type of thing"); keep it simple ("if the code passes all the cases
in the protocol, it is enough"); general for every protocol. All the code, numbered line by line:
[schedule-pipeline-code-2026-12-01.md](schedule-pipeline-code-2026-12-01.md) (regenerate with
`python scripts/pipeline_code_document.py`).

**Status:** built and tested with a stand-in program (no paid call). Not run with the real AI yet.

## How it works

```
visit map (step 2b) ──► cases (program, no AI) ──► AI WRITES one program ──► program runs every case
                                                          ▲                         │ failures
                                                          └──────── AI FIXES ◄───────┘  (at most 3 times)
saved program + a participant's record ──► that participant's dates (recomputed every time)
```

1. **Cases** (`schedule/cases.py`): one per complete path, and one per thing that can happen at any time (withdrawal,
   pregnancy...) applied in the middle of the longest path it reaches. Each case is a record (what staff would
   record) and what must come out: visits that must be there (with dates where the map states them plainly) and
   visits that must not. Dates are expected only when the wording needs no convention ("14 days", "6 months",
   "Months 3, 6, 9", "Day 14" counted from a visit named Day 0 or Day 1). Everything else is checked for presence
   only; nothing in the cases guesses.
2. **WRITE** (`schedule/requests.py`, instructions sp-1): the AI gets the complete protocol (cached), the visit map
   and the cases, and writes one Python function `compute(facts, this)` for the protocol. Counting rules are the
   project's: calendar months keeping the day, a missing day (31 April) waits for the protocol's month-end rule,
   weekends not skipped unless stated, unknown values "waiting", recorded facts win.
3. **Checks** (`schedule/checks.py`): the program runs on every case (in the existing sandbox, `app/flowmap/sandbox.py`,
   because it is AI-written code from an uploaded PDF running on the server). Each mismatch is one plain sentence
   ("V03 must be on 2027-02-11 (counted from V02: 1 month); the program gives 2027-03-11").
4. **FIX**: the failures and the program go back; at most 3 rounds. Complete when every case passes.
5. **A participant's dates**: `dates_for(<schedule folder>, record)` or
   `python -m app.protocol_v3.schedule <step-1> --record record.json`.

Nothing is protocol-specific in the code: each protocol gets its own program, generated on upload.

## Record and result

Record: `asOf`, `visits` (recorded occurrences with date, time, status, answers), `choices` (branch decisions, and
any-time events with their date), `events`, `answers`. Result: every visit on the participant's route with `status`
(done, planned, waiting, cancelled, not_applicable), `date`, `earliest`/`latest`, `waiting` (what it needs) and
`because` (the rule and page); `ended`; `notes`. Full shapes in `schedule/program.py` and the sp-1 instructions.

## Where it runs

- `python -m app.protocol_v3.schedule <step-1 folder> [--plan | --no-calls] [--rounds N] [--record r.json]`.
- Stage `schedule` of `python -m app.flowmap.pipeline` after `visits` (`--no-schedule` skips it). Not run by Add
  Trial yet (`schedule=False`): the app does not read its output, so it would be paid for nothing.
- The old flow map stage still runs beside it; nothing in the app changed.

## Changes to existing code

- `app/flowmap/sandbox.py`: `validate` and `run` take an optional `max_source` (a whole schedule is longer than a code
  tool); the default and every other check are unchanged.
- `app/flowmap/pipeline.py`: the `schedule` stage; the visits stage can now only estimate before a condition list
  exists (dry runs).
- `flowmap_trial_routes.py`: passes `schedule=False`.

## Tests

`tests/test_protocol_v3_schedule.py` (6): cases from a real visit map (built by the visit stage with its scripted
model) expect only plainly stated dates; offsets with a convention are not read; a program with a mistake (Month 1 as
two months) is fixed in one round until all 4 cases pass; a program importing `os` never runs; saved replies rebuild
with no call; a participant's dates. All flow-map, protocol_v3 and scorer tests: 326 passed.

## Not done

- A real AI run (needs approval and credit). The plan estimate for a protocol is printed by `--plan`.
- The app does not use it yet: enrolment, the patient screens and reminders still read the flow map or kit.
- The schedule stage needs a finished visit map, which needs a finished condition list.
