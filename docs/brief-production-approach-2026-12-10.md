# Brief engine: production approach and input types (2026-12-10)

Status: direction agreed in discussion on 2026-12-10; nothing here is built yet except the CORONARY test prototype
in `.tmp/spec-method/`. Supersedes nothing; read with `docs/brief-engine-2026-12-07.md`.

## 1. Why the hand runs passed and the paid pipeline may not

The hand runs (`docs/brief-pipeline-hand-validation-2026-12-08.md`) ran the real pipeline, but no model answered it:

- **Way 1** (8 Dec, p03-p11): Claude wrote each stage's answer and a schedule program per protocol
  (`.tmp/hand-runs/p0N_schedule.py`), remembering earlier answers, retrying without limit.
- **Way 2** (q01-q12): Claude wrote one spec per protocol (`.tmp/hand-runs/specs/qNN.py`); `quick.py` built every
  stage answer from it by code, and the template was `generic_schedule.py` filled with the spec (or a hand-written
  program for MDMA, ARENA, NCT01074177, NCT00791154).

So the passing results came from:
- consistent ids (one author, one spec);
- code doing the hard parts (narrative format, schedule program);
- unlimited retries;
- partly from checks that test structure: MDMA passed 111/111 and still had about 12 real mistakes.

In the app, a model answers each stage separately (1-3 tries) and writes `schedule.py` from scratch. The two
templates a real model wrote so far failed: Valiant 56/172 rules, e6a4 81/152.

## 2. CORONARY test of reading into one spec (`.tmp/spec-method/`)

**Steps:**
- 1 spec call (whole protocol);
- table reads using the spec's visit ids;
- page sweeps (4 pages per call, only gaps and disagreements, quoted);
- code merge and code checks;
- at most 2 recheck rounds;
- the rest of the pipeline built by code from the spec, with `generic_schedule.py`.

**Results:**
- 15 calls; the template check passed (53/53 rules, 34 simulated patients, 0 problems).
- **Walk-through bugs the check missed** (both in `generic_schedule.py`, so earlier hand runs have them too):
  - an undated visit (discharge) is cancelled by any ending;
  - a later ending still adds the final visit after the patient discontinued.
- **Format gaps:**
  - a table column can't map to several visits ("Yrs 2-4");
  - rule kinds must use the pipeline's closed list;
  - a one-word quote passes the quote check.
- **Missed, compared with the earlier hand brief:**
  - the "visit by telephone" input;
  - DSMB stop as an event;
  - the question whether follow-up counts from surgery or from randomization.

## 3. Agreed direction

1. **Reading with memory:** spec, then table reads, then sweeps, then code checks, then rechecks, in one agent session or with a
   running record of ids and decisions, so ids never drift between steps.
2. **Expected results first:** before any code, the agent writes the expected result of every path (test
   patients with dates and statuses), each with a protocol quote, and these are locked. A change needs a new quote and
   a reason; every change is logged and shown to the reviewer.
3. **Second reading:** a separate call that sees only the protocol writes expectations for a sample of paths;
   disagreements become fixes (clear text) or reviewer questions (ambiguous text).
4. **Coder agent:** writes `schedule.py` as engine data (the spec) plus small hooks only for rules the engine
   can't express, each hook naming its rule, quote and page. Tools: check, simulation, locked expectations,
   walk-through. It loops within a budget (rounds or cost). It stops and reports when the same failure repeats 3
   times. Hooks are written for the uploaded protocol only, never generalised. "Engine problem" means only a bug in the
   shared engine (it does something wrong, not something it lacks): that is reported and a developer fixes it; a rule
   the engine lacks is a hook.
5. **Engine:** `generic_schedule.py` moves into the backend with tests, and its two bugs are fixed. It gains:
   - repeats and cycles;
   - several schedules or cohorts;
   - dose changes;
   - study-wide events.

   A developer may later move a hook pattern that recurs across many protocols into the engine; the agent never does.
6. **A person approves** (walk-through, expectations with quotes, changed expectations, open doubts) before any
   patient is enrolled; the version is locked and audited; patients stay on their version.
7. **Undecided:** whether the agent is built on the Claude Agent SDK (needs Anthropic API credits and a Claude provider)
   or on OpenAI tool calling (the branch is OpenAI-only today). Measure both on the hand-run protocols before choosing.

## 3a. Built (2026-12-10): `BRIEF_METHOD=spec`

Code: `backend/brief_engine/specmethod/`. Unset `BRIEF_METHOD` keeps the original pipeline exactly.

| Step | File | Model calls |
|---|---|---|
| Spec from the whole protocol (or the timing-richest pages above `SPEC_PROTOCOL_TOKENS`) | `reader.py`, `instructions/spec.md` | 1 strong |
| Each schedule table read against the spec's visit ids | `instructions/table.md` | 1 per table |
| 4-page sweeps: only gaps and disagreements, quoted | `instructions/sweep.md` | 1 per 4 pages (`SPEC_SWEEP_MODEL`) |
| Merge by code; disagreements become reviewer questions; code checks (ids, kinds, quotes on their page, every table read, every page swept) | `reader.merge`, `reader.check` | none |
| Recheck: problems go back with the pages they name | `instructions/recheck.md` | up to `SPEC_RECHECK_ROUNDS` |
| The original pipeline's stages (skeleton → narrative → handoff) answered by code from the spec | `answerer.py` | none |
| Reviewer questions (same screen); answers that differ from the assumption update the spec | `reader.apply_answers` | 1 only if an answer differs |
| Locked expectations from the protocol (test patients, statuses, dates as `{from, days/months}` worked out by code, quotes checked) | `expect.py`, `instructions/expect.md` | 1 |
| Second, independent reading (fewer tests) | same | 1 |
| Coder loop: shared engine (`engine_template.py`) + spec + hooks for this protocol; app check + simulation + both test sets; stop at 0 failures, same failures 3 times, an engine problem, or `BRIEF_CODER_ROUNDS` | `coder.py`, `instructions/coder.md` | 1 per round |

Output is the same as the original method (`handoff/brief.md`, `brief.json`, `template/schedule.py`,
`status.json`, `simulation.json`, `walkthrough.md`), so the app reads it unchanged. `status.json` also has `method:
"spec"`, the expectations and second-reading results, every changed expectation and spec field, disputes, hooks count
and the coder history; `template/expectations_used.json` keeps the tests so `engine_cli.py recheck` reruns everything
for free. A failed second-reading test the coder disputes (with a quote) does not block; it is listed to review.

Verified 2026-12-10 on CORONARY with every model request answered by hand (`.tmp/spec-method/hand_spec_run.py`, run
`runs/coronary2`): 1 spec + 1 table + 11 sweeps, 1 recheck round needed (a table row label quoted alone; short quotes
that are a whole table cell are now accepted), pipeline to the reviewer stop by code, 5 questions answered,
8 locked tests + 3 independent ones, coder round 1 failed T7 (not eligible: cancelled vs not applicable) and S3,
round 2 added one hook (S34) and disputed S3: check passed 53/53 rules, 34 simulated patients, 0 problems.
Tests: `brief_engine/tests/test_specmethod.py`.

Not built yet: engine support for repeats/cycles, several schedules or cohorts, dose changes and study-wide events (a
protocol needing them depends on hooks today); a cost budget (the budget is rounds); a live paid run.

## 3b. Owner's decision (2026-12-10): keep the current pipeline, add memory and the coding test

The one-spec reading (3a) missed details the multi-step pipeline found on CORONARY (the by-phone choice, the DSMB
early stop, surgery vs randomization counting). So the current pipeline's reading stays, and two things are added to
it, both on by default:
- **Memory** (`brief_engine/memory.py`): each request sees the ids earlier requests of the run decided and the
  reviewer's answers (`<run>/memory.json`). `BRIEF_MEMORY=0` turns it off.
- **Coding test** (`brief_engine/code_tests.py`, in `template_writer.py`): locked tests written from the protocol
  before any code are given to the writer; a second set runs unseen; failures go back each round (default 6 rounds,
  stop when the same failures repeat 3 times); disputes only with a quote, listed to review. `BRIEF_CODE_TESTS=0`
  turns it off.

The person still reads `template/walkthrough.md` path by path against the protocol before patients are enrolled: the
tests and the check do not replace that.

## 4. Can every protocol be represented?

Any timing rule that can be worked out from facts can be written (engine or hook). The limits are elsewhere:
- **Facts the app doesn't collect:** a rule needs every value it reads entered somewhere (section 5).
- **What the protocol doesn't state:** becomes a reviewer question; the code follows the answer.
- **Investigator judgment:** the app lets staff add the visit and record why; it can't be computed.
- **Study-wide events:** common end date, enrolment closed, DSMB stop, cohort closed. These are entered once and
  applied to every patient (kit had this; the brief engine doesn't yet).
- **Amendments:** a new version, reviewed and approved; moving patients to it is a process decision.
- **Correctness:** the more hooks, the more the locked expectations, the second reading and the walk-through matter.

A rule needing an input type the app can't collect is marked **blocked: the app can't collect this**, never
turned into a yes/no question.

## 5. Input types

Today `backend/brief_engine/schema.py:266` allows `date | bool | choice | number | text | map` (`map` = internal
visit dates).

### Basic (exist)
| Type | Example |
|---|---|
| Yes / no | eligible, consented, tests done |
| One choice | arm; RECIST response CR / PR / SD / PD |
| Date | surgery date, death date, withdrawal date |
| Number | weight, ANC (no unit or range yet) |
| Free text | reason for withdrawal; recorded only, never decides anything |

### Needed
| Type | Example | Why plain types aren't enough |
|---|---|---|
| Number with unit | "ANC > 1.5 x 10^9/L", "creatinine > 1.5 mg/dL" | units differ between labs |
| Number relative to a limit | "ALT > 3 x ULN" | needs the lab's normal range (ULN/LLN) with the value |
| Change from baseline | "weight loss > 10%", "eGFR drop >= 25%" | needs the baseline and a calculation (derived input) |
| Grade / severity | CTCAE grade 1-5 | ordered choice: "grade >= 3" = 3, 4 or 5 |
| Several choices | which symptoms: fever, rash, nausea | today only one choice is allowed |
| Date and time | "PK 2 h after dose", "check in 12 h before dosing" | hours need the clock time |
| Duration | "held more than 14 days", "infusion over 30 min" | often derived from two dates or times |
| Count | "third occurrence of grade 2", "after 2 dose reductions" | counted from earlier entries |
| Repeated value over time | ANC each cycle, blood pressure each visit | one value per visit; rules read latest, worst so far, two in a row |
| Questionnaire score | MoCA total, EDSS, ECOG 0-4 | number or choice, sometimes derived from the answers |
| Answer with an event | SAE: grade? related to drug? | belongs to the event, not the patient |

### Study level
| Type | Example |
|---|---|
| Study date | common end date (CORONARY), enrolment closed |
| Study decision | DSMB stopped the study, cohort closed, dose level opened |
| Site settings | working days, holidays, time zone (business days, hours) |

### On every entry
- **When** it was measured: the date, and the time when needed.
- **Who** entered it, and when.
- **Status:** a value, "not done" or "unknown". "Not done" is not "not entered yet"; rules like "if not done by Day 7"
  depend on it.
- **Corrections** keep the old value with a reason (audit trail).

### Pipeline consequence
For each input, the reading step records:
- its type;
- its unit;
- its normal range;
- how often it is entered (once, every visit, with an event, study-wide).

The app needs a matching field for each. First to build, by protocols unblocked:
- numbers with unit and normal range;
- repeated values per visit;
- grades;
- change from baseline;
- study-level dates.
