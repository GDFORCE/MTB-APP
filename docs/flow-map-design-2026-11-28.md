# Flow map: design, and the stage A build record

28 November 2026. **Stages A, B and C are built, and stage D's first two steps (Add Trial, then patients) are built
behind a switch** (sections 14 and 15). No paid AI call has been made. Kit, protocol_v3 and S-103 are unchanged.
The first real run: [flow-map-real-run-runbook-2026-11-28.md](flow-map-real-run-runbook-2026-11-28.md).

| Stage | What was built |
|---|---|
| A | The flow map system: `backend/app/flowmap/` |
| B | A dev preview: a stateless API that is off by default (`backend/flowmap_routes.py`) and screens built from the map's required inputs (`frontend/src/features/flowmap/`, route `dev/flowmap-preview`) |
| C | The map-drawing stage, `backend/app/flowmap/draw/`, tested with a scripted model. The live run waits for your approval and OpenAI credit |

**Tests:**
- backend: 86 (`test_flowmap.py`, `test_flowmap_keywords.py`, `test_flowmap_draw.py`, `test_flowmap_routes.py`);
- frontend: 8 (`npm run test:flowmap`);
- every expected date was worked out by hand first;
- the v3 engine, rule-generation and condition-inventory tests still pass (74).

**Owner's decisions (28 November 2026), now in the code:**
- **Questions are only for doubts.** Staff are never asked for a schedule value such as a date or an interval. An ask
  with a date answer is blocked.
- **A failed formula or code tool is not used.** At check time it blocks the map. At runtime the date stays `waiting`
  and a `clarification` question about the doubt is listed for the study team.
- **A formula or code tool only has to be exactly right for its own protocol.** Reusing it elsewhere is optional.

Background:
- the keyword list: [flow-map-keywords-v0-2026-11-28.md](flow-map-keywords-v0-2026-11-28.md);
- the plan: [flow-map-pieces-chatgpt-prompt-2026-11-28.md](flow-map-pieces-chatgpt-prompt-2026-11-28.md).

## 1. The roadmap (the owner's order, 28 November 2026)

| Stage | What | Status |
|---|---|---|
| **A. Flow map in the system** | See below | **Complete** |
| **B. Required inputs and the frontend** | Screens generated from `required_inputs`; see section 9 | **Built as a dev preview**: a stateless API, off by default, and a dev screen. Storing records for real trials is stage D |
| **C. Run the whole pipeline once** | PDF → pages → condition list → the AI draws the map → checks and corrections → the follower on test participants → report | **Built and tested with a scripted model** (section 10). The live run needs the finished NCT01852942 condition list (about $0.25), OpenAI credit and your approval. The `--plan` estimate for NCT01852942 is 40 calls, about $3.96 |
| **D. Integrate** | API routes with storage, new trials behind a switch; kit trials unchanged | **Steps 1–2 built** behind `FLOWMAP_UPLOAD=1` (sections 14–15). Reminders and moving patients between versions are not |

**Stage A contains:**
- every keyword;
- the counting rules from the protocol and the site;
- the follower;
- the checker;
- the required-inputs list;
- the five ways to create a missing keyword: library reuse, combined pieces, formulas, staff questions, and
  sandboxed code tools;
- runtime rules that are used at once and marked for confirmation.

## 2. Files

| File | What it does |
|---|---|
| `keywords.py` | The registry: 105 names, each with its group, where it may appear (`roles`) and whether it runs (all do) |
| `timing.py` | Date arithmetic. The protocol's `conventions` and the site's settings decide how to count; `datetime`, `calendar` and `zoneinfo` do the raw counting. Includes `align` |
| `conditions.py` | Every condition: true, false, or unknown with what is missing |
| `follow.py` | The follower: map + participant record (+ site settings, + study record) + date → every occurrence with its date, window, status and reasons |
| `check.py` | The checks before approval, and `required_inputs` |
| `pieces.py` | Formulas: kit calc v1's interpreter (`app/kit/calc.py`, unchanged), reading flow-map facts. Also the code-tool bridge and the fallback to a staff question |
| `sandbox.py` | Runs AI-written code tools: validated, in a separate isolated process, with a time limit |
| `library.py` + `library/*.json` | Combined pieces (`USE`), expanded before checking. Two shared pieces: `REPORT-WITHIN@1` and `WASHOUT-AFTER-LAST-DOSE@1` |
| `examples/*.map.json` | The owner's follow-up call example and the toxicity-hold cycles example |

```powershell
cd backend
python -m app.flowmap check  app\flowmap\examples\cycles_toxicity.map.json
python -m app.flowmap inputs app\flowmap\examples\cycles_toxicity.map.json
python -m app.flowmap follow <map.json> <record.json> --as-of 2026-02-25 [--site site.json] [--study study.json]
python -m pytest tests/test_flowmap.py tests/test_flowmap_keywords.py -q
```

## 3. The map format (version 0.1)

A map is one JSON document. Every item has an `id`. Every lane, step, input, arrow and ask has
`source: {page, quote}`; so does every convention, formula and code tool.

| Collection | Holds |
|---|---|
| `protocol` | `id`, `title`, `version`. A participant recorded on another version is refused (`RECORD-VERSION`) |
| `conventions` | How this protocol counts. Each is `{"value": ..., "source": {...}}` or `{"pending": "Q.."}`. The names: `monthLength`, `monthEnd`, `dayNumbering`, `workingDays`, `holidays`, `timezone` (section 5) |
| `inputs` | What gets recorded: `kind` (`INPUT-EVENT`, `INPUT-VALUE`, `INPUT-EXTERNAL`), `valueType`, `fields`, `dates` (the first is the default), `recordedBy`, `repeatable`. `scope: "study"` marks a study-level input |
| `asks` | Staff questions: `kind` (`ASK-*`), `text`, `answer`, `roles` |
| `anchors` | Named reference dates `{id, ref}`; `SET-ANCHOR` arrows can set or replace them |
| `lanes` | `kind`: `PERIOD`, `CYCLE`, `PARALLEL`, `ARM`, `COHORT`, `SUBSTUDY`, `EPISODE`, `SEQUENCE`. Also: `start`, and optionally `end`, `duration`, `repeat`, `startStep`, `appliesTo`. Episodes use `startEach` and `max`; sequences use `assignment`, `orders` and `gap` |
| `steps` | `kind`: `VISIT`, `CONTACT`, `PROCEDURE`, `SAMPLE`, `DOSE`, `DISPENSE`, `TASK`, `NOTIFY`, `DECISION`, `CHECK`, `END`. Also `lane` and `timing` (below), and where needed: `dose`, `activation: "arrow"`, `when`, `onlyIn`, `order`. A CHECK has `guards`, `condition`, `onFail`; an END has `ends` and `keeps` |
| `arrows` | `kind`: `STOP`, `PAUSE`, `ADD`, `SUBSTITUTE`, `MOVE`, `CHANGE-INTERVAL`, `SWITCH`, `RE-ENTER`, `SET-ANCHOR`, `DOSE-STEP`, `STUDY-WIDE`. Also `from` (an input, an ask, or a recorded step status), `condition`, `to`, `once`, `needsApproval`, `origin` and `confirmed` |
| `doses` | Ladders: `levels` (highest first), `start`, `belowLowest` |
| `precedence` | `{winner, over}`, or `{pending, between}` |
| `formulas`, `codeTools` | Keyword creation steps 3 and 5 (section 7) |
| `pieces` | Combined pieces made for this protocol (step 2) |
| `questions` | Reviewer questions. Any value can be `{"pending": "Q1"}`, pointing here |
| `newKeywordRequests` | For a developer: anything nothing else could express |

**Step `timing`:**

| Field | What it holds |
|---|---|
| `anchor` | A time reference: `ANCHOR`, `ANCHOR-EVENT`, `ANCHOR-STUDY`, `ANCHOR-ACTUAL`, `ANCHOR-PLANNED`, `ANCHOR-FIRST-OF`, `ANCHOR-LAST-OF`, `ANCHOR-LANE-START`, `ANCHOR-LANE-END`, `ANCHOR-TRIGGER`, `ANCHOR-ARROW`, `ANCHOR-SEQUENCE`, `JOIN`, `CLOCK-TIME`, `ANCHOR-PREVIOUS`, `FORMULA`, `CODE` |
| `offset` | A span: `OFFSET-DAYS`, `OFFSET-MONTHS`, `OFFSET-ELAPSED`, `OFFSET-BUSINESS`, `STUDY-DAY`, `COUNTED-DAYS`, `OFFSET-COMPUTED` |
| `window` | `WINDOW`, `WINDOW-ONE-SIDED`, `WINDOW-BETWEEN`, `ALLOWED-TIMES` |
| `repeat` | `REPEAT-EVERY` (`every`, `basis` grid or previous_actual, `count`, `until`, `showAhead`) or `REPEAT-STAGES` |
| `series` | A fixed list of spans |
| `overrides` | Per occurrence: `window`, `shift`, `skip` |
| `align` | `ALIGN`: a weekday, the n-th weekday of the month, or a working day |
| `constraints` | `MIN-GAP` |

**Conditions:**
- `COMPARE`, `TIMES-NORMAL`;
- `ALL`, `ANY`, `NOT`, `K-OF-N`;
- `WITHIN-PERIOD`, `LOOKBACK`, `COUNT-IN-PERIOD`, `IN-A-ROW` (over entries or step statuses), `SUSTAINED`;
- `CHANGE-FROM-BASELINE`, `VALUE-STATE`;
- `STEP-STATUS`, `ANSWER`, `MIN-GAP`, `FORMULA`, `CODE`.

**The participant record:**

| Field | What it holds |
|---|---|
| `entries` | `{id, input, dates, fields, state?}`. A correction is a new entry with `supersedes` and `reason`; the original is kept in `corrections` |
| `steps` | `{key, status, date}` |
| `answers` | `{ask, value, date, by}` |
| `bookings` | `{key, date}`: an appointment, kept apart from the plan |
| `protocolVersion` | The protocol version the participant is on |
| `site` | Optional site settings |

The **study record**, passed as `study=`, holds the entries of study-level inputs.

**Occurrence keys:**

| Key | Meaning |
|---|---|
| `step#n` | A repeat, numbered in order |
| `step#c3` | The step in cycle 3 |
| `step#ep2` | The step in episode 2 |
| `step#e:<entry id>` | Once per recorded event |
| `step#a:<arrow>:<entry id>` | Added by an arrow |
| `step#s:<arrow>:<replaced key>` | Done instead of another step (`SUBSTITUTE`) |
| `check#for:<guarded key>` | A check on one occurrence of the step it guards |

## 4. How the follower works

1. **It starts from scratch every time.** The same inputs give the same result, which a test checks. Late or
   corrected entries need no special handling.
2. **It fires every arrow from its source**, in date order:
   - **sources:** recorded entries, staff answers, or recorded step statuses (e.g. a missed visit);
   - **conditions:** an arrow fires only when its condition is true;
   - **study level:** a `STUDY-WIDE` arrow reads the study record and applies to a participant only if its
     `appliesTo` holds for them at that moment;
   - **approval:** an arrow with `needsApproval` takes effect only when the named ask is answered with an approving
     value, and until then it is listed in `pendingApprovals`;
   - **END steps:** stop every lane except the ones they keep.
3. **It builds the lanes:**
   - cycles, from the previous actual start;
   - episodes, one per recorded start or `RE-ENTER`, at most `max`. An episode ends when the next one starts;
   - sequences, each lane after the previous one in the participant's assigned order, plus the washout gap;
   - a lane that starts at an arrow (e.g. rescue after `SWITCH`) is `inactive` until that arrow fires.
4. **It dates each step's occurrences:**
   1. the anchor, then the offset;
   2. repeats: a fixed grid counted from the first date, so months never drift, or the previous actual date, or
      stages; a `CHANGE-INTERVAL` recorded on or before the previous date changes the next interval (treat and
      extend);
   3. overrides and `onlyIn`;
   4. alignment;
   5. `MIN-GAP`, which moves a date that is too early;
   6. then holds, moves, substitutions and stops, after precedence: a stated winner applies; a pending precedence
      makes the item a `conflict` with its reviewer question; with nothing stated both apply, with a warning;
   7. the window;
   8. the dose level;
   9. CHECK results: a failed blocking check makes the guarded occurrence `blocked`; a warning check adds a warning;
   10. `ORDER`: the step's actual time must come after the earlier step's, plus the gap; otherwise there is a warning
       or a `notBefore`.
5. **Statuses:**

   | Group | Statuses |
   |---|---|
   | Recorded | `done`, `missed`, `not_done`, `not_applicable` |
   | From the date | `upcoming`, `due`, `overdue` |
   | From arrows and checks | `on_hold`, `cancelled`, `substituted`, `blocked`, `conflict` |
   | Not decided yet | `waiting`, with what is needed |

   A CHECK occurrence is `passed`, `failed` or `waiting`.
6. **Nothing is guessed:**
   - unknown values make the occurrence `waiting`, with what is needed;
   - a date counted from planned dates is `projected`;
   - a "nothing recorded in the period" decision becomes final only once the period has ended;
   - a booking never moves the plan; a booking outside the window gets a warning.
7. **Every change carries `because`:** the arrow, the effect in words, the page quote, and the library piece if one
   was used. A rule created at runtime is used at once, and its occurrences list it in `toConfirm` until staff
   confirm it with one tap (the owner's no-waiting rule).

## 5. Counting rules: the protocol decides, Python only counts

**Owner's rule (28 November 2026):** counting follows the protocol. A special rule, such as skipping weekends or
holidays, applies only if the protocol states it; otherwise days are plain days.

| Convention (protocol) or setting (site) | Used when | If not stated |
|---|---|---|
| `monthLength`: `"calendar"` or `{"days": N}` | `OFFSET-MONTHS`, and the formula operation `add_months` | Calendar months |
| `monthEnd` | A calendar month lands on a day that does not exist | That date is waiting, with a reviewer question. Never 30 days |
| `dayNumbering`: `day1` or `day0` | `STUDY-DAY` | The checker blocks the map |
| `workingDays` (protocol or site) | `OFFSET-BUSINESS`, business windows, `ALIGN workingDay`, `add_business` | Waiting for "working days"; Monday to Friday is not assumed |
| `holidays`: `"none"`, `"site"` or a list | Business days | Not skipped |
| `timezone` (site, or protocol) | `OFFSET-ELAPSED`, `CLOCK-TIME` | Waiting for the "site time zone" |

`required_inputs.siteSettings` lists the settings a map needs.

## 6. Checks before approval

**Blocking:**
- **ids and references:**
  - a missing or duplicate id;
  - a reference to an id that does not exist (inputs, steps, lanes, arrows, anchors, doses, formulas, code tools);
  - a library piece that does not exist, or a missing piece argument;
- **sources and questions:**
  - a missing page quote;
  - a pending value without a question;
- **keywords:**
  - an unknown keyword (the message points to the five creation steps);
  - a keyword in the wrong place;
  - a keyword not built (none today);
- **conventions:** one that is unknown, invalid or unquoted, or a `STUDY-DAY` with no Day 0/Day 1 numbering;
- **steps and lanes:**
  - an unreachable step;
  - a step with no timing, or in no lane and started by nothing;
  - a repeat with no end or no interval;
  - a cycle with no length;
  - a lane with no start;
  - an episode that can never start;
  - a sequence without its assignment or orders, or a lane in a sequence without `ANCHOR-SEQUENCE`;
  - an END step not started by an event or an arrow;
  - a CHECK without its target or condition;
- **arrows:**
  - an arrow without a source or a target;
  - a pause without a resume rule or a policy;
  - a MOVE without an amount, a SUBSTITUTE without a replacement, or an interval change without an amount;
  - an incomplete SWITCH;
  - a STUDY-WIDE arrow without a study input or an effect;
  - an `ANCHOR-STUDY` on a participant input;
- **inputs and asks:**
  - an input with no recorder, type or dates;
  - an ask with no role or text, or an ask whose answer is a date or time (asks are never for schedule values);
  - a dose ladder with no levels;
- **pieces:** a formula or code tool that is invalid or fails its tests;
- **the follower:** an error when it runs on an empty record.

**Reported but not blocking:**
- a question no value uses;
- AI-written code not yet reviewed by a developer;
- a runtime rule not yet confirmed;
- a requested new keyword;
- a SWITCH whose target lane does not start at it;
- a possibly needed month-end rule.

## 7. Creating a missing keyword (the five steps)

A piece made for one protocol only has to be exactly right for that protocol; reusing it elsewhere is optional.

| Step | What | How it is kept safe |
|---|---|---|
| 1. Reuse | `{"kind": "USE", "piece": "REPORT-WITHIN@1", "args": {...}}` from the shared library | Library pieces are reviewed once; each use is recorded as `fromPiece` |
| 2. Combine | A new piece in the map's `pieces`, built only from existing keywords | Expanded before checking, so every check applies to what it becomes |
| 3. Formula | A JSON expression in kit calc v1's language, plus flow-map facts and `add_months`/`add_business` | The same interpreter as kit, with a step budget; at least 2 tests that must pass |
| 4. Code tool | A Python `compute(facts, this)` function written by the AI | See below |
| Only if the protocol is genuinely unclear | A reviewer question (`pending`) or, for clinical judgment, an `ASK-*` answered by a named role | Questions are only for doubts; an ask never takes a date or an interval |

**Step 5, the code tool, is used only when every safeguard holds:**
- **Validated:** it may import only datetime, calendar and math; no names or attributes starting with "_"; no
  `format`, eval, exec, open, getattr or globals.
- **Tested independently:** at least 2 tests, written by someone who did not write the code
  (`testsWrittenBy: "independent"`).
- **Isolated:** it runs in a separate process with `-I -S`, safe builtins only, JSON in and out, a 5-second limit and
  an output size limit.
- **Limited in what it sees:** only the facts it declares in `reads`.
- **Repeatable:** its results are cached, so the same inputs always give the same answer.
- **When it fails:** it is not used.
  - **At check time,** the map is blocked until the tool is fixed. In stage C, the correction round sends the
    failures back to the AI.
  - **At runtime,** the date is `waiting` with the reason, and a clarification question about the doubt goes to the
    study team. Nobody is asked for the date.
- **Before other protocols use it:** AI-written code is reported until a developer has reviewed it
  (`developerReviewed`).

**Stated plainly:**
- A Python-level sandbox is a strong safeguard, not a proof. Memory is not capped on Windows; the time limit stops
  runaway code.
- In production the runner should also sit inside an OS-level sandbox, such as a container with no network.
- This step reverses kit's "no generated code runs" rule, as the owner asked on 27 November.
- No AI has written a code tool yet; the tests use hand-written tools.

## 8. Tested scenarios (67 tests)

| Area | Scenarios |
|---|---|
| Counting | Months with month-end rules and leap years; protocol-defined month length; elapsed hours across a clock change; no assumed time zone; plain days never skip weekends; business days with stated working days, optional holidays and a Sunday–Thursday site; Day 0 / Day 1 numbering |
| Lanes | 21-day cycles; toxicity hold → resume, delay and dose reduction; hold not resumed in 21 days → stop; still waiting; screening episodes with a maximum and re-entry; crossover order with washout; join of two treatments; switch to rescue |
| Repeats | Every 84 days from the previous actual call; open-ended repeats shown 6 ahead; weekly then every 4 weeks; every second cycle only; per-occurrence override and skip; first Tuesday of each month; treat-and-extend |
| Arrows | Stop on withdrawal of consent; substitute a phone visit; move all future visits; precedence stated, unstated and pending; END keeps safety follow-up; approval needed; study-wide enrolment closure |
| Conditions | Prohibited-medication check (fails, waits, passes); 2 results below 50 in 6 months; 2 missed visits in a row; response sustained 4 weeks; +50% from baseline; indeterminate result |
| Creation | Library washout and report pieces; formula interval; a failed formula or code tool blocks the map; a code tool failing at runtime waits and raises a clarification; an ask for a date is blocked; AI-style code tool in the sandbox; unsafe code refused; runaway code stopped |
| Records | Corrections; version mismatch refused; booking outside the window; runtime rules marked for confirmation; required inputs, study inputs and site settings |

## 9. Stage B: the inputs and the frontend (built as a dev preview)

**Built:**
- **`backend/flowmap_routes.py`**, mounted at `/api/flowmap/*` with staff roles only:
  - answers 404 unless `FLOWMAP_PREVIEW=1`;
  - stateless: no database;
  - the routes:
    - `examples`, `examples/{id}`, `keywords`;
    - `check`: problems, required inputs and the flowchart;
    - `graph`;
    - `follow`.
- **`backend/app/flowmap/graph.py`:** the flowchart (nodes, edges, questions, conventions), with every timing and
  condition in plain words.
- **`frontend/src/features/flowmap/`:**
  - `model.ts`: pure logic, tested by `npm run test:flowmap`;
  - `FlowmapForms.tsx`: the forms;
  - `FlowmapSchedule.tsx`: the schedule;
  - `FlowmapReview.tsx`: the flowchart;
  - `FlowmapPreview.tsx`: the screen, routed at `app/(app)/dev/flowmap-preview.tsx`.
  - The screen is reached only by its dev URL, and the participant record lives only in the screen's memory.
- **`required_inputs`** also lists `timeDates`: the event dates that hours are counted from, so the form asks for
  their clock time.

**Checks run:**
- the backend tests;
- the frontend logic tests;
- a typecheck of every new frontend file (clean).

The screens have not been opened in a browser on this machine: about 0.4 GB of memory was free, too little for an
Expo web build.

**What the screens do,** all built from `required_inputs`, so no screen is protocol-specific:
1. **One input component per value type.** An event form shows its fields and each of its dates.
2. **An ask form**, answerable only by the listed roles; approvals and fallback questions use the same form.
3. **Step recording:** status and actual date, with a time for doses, samples and ordered steps.
4. **Bookings,** kept apart from the plan.
5. **The schedule view:**
   - statuses;
   - projected labels;
   - needs;
   - "because" with page quotes;
   - dose level;
   - check results;
   - allowed ranges;
   - warnings;
   - `toConfirm`, with the one-tap confirmation of a new rule.
6. **The flowchart review screen**, with reviewer questions where they are used.
7. **Study-level inputs** (e.g. enrolment closure) for study staff.
8. **Site settings:** time zone, working days and holidays, asked only when `siteSettings` lists them.

**Architecture change:** the follower is Python, so the app asks the backend for schedules. Kit computes them on the
device today. The patient app needs a connection or a cached result. This is a decision for stage D.

## 10. Stage C: run the whole pipeline once (built)

`python -m app.flowmap.draw <step-1 folder> [--inventory] [--out] [--plan] [--no-calls] [--participants <dir>]`

**`draw/prompts.py`, instruction version `fm-1`:**
- **The cached prefix:**
  - the rules (quote everything; never guess; counting rules only from the protocol; questions only for doubts; no
    schedule values asked; the creation steps; traceability for every requirement id);
  - the keyword reference generated from the registry;
  - the library;
  - an example map;
  - the full protocol.
- **The tasks:** FRAME, GROUP, CORRECT and TESTS.

**`draw/run.py`:**
1. a frame call;
2. one call per group of conditions, using the rule-generation grouping;
3. independent tests for each code tool, from a request that does not see the code;
4. `check_map` plus the traceability checks;
5. at most 2 correction rounds on blocking problems, batched by the request that made the items.

Its safeguards:
- each change is limited to the items named in the task (`draw/merge.py` rejects the rest and logs it);
- every call is saved and reused, so a resumed run repeats nothing;
- it stops on credit or authorization errors;
- it refuses an unfinished condition inventory;
- `--plan` estimates without calling; `--no-calls` rebuilds from saved replies.

**Outputs:**
- `map.json`;
- `traceability.json/.md`: requirement → map items, or its disposition;
- `report.md` and `reports/proof.json`, the proof numbers:
  - requirement statuses;
  - built-in keyword uses;
  - library pieces, combined pieces, formulas and code tools;
  - reviewer questions and staff asks;
  - new-keyword requests;
  - blocking problems left;
  - test participants matched;
- problem, correction, merge and usage reports.

**NCT01852942 plan, made with no calls:**
- 27 groups, 394 conditions, 748 requirement ids;
- 40 calls plus a prewarm, with a shared prefix of about 47,300 tokens;
- an estimated **$3.96**.

**To run it live:** your approval, OpenAI credit, and finishing the condition list first (about $0.25).

## 11. Kit and the new counting standard (fixed 28 November 2026, owner approved)

Kit's business days no longer assume Monday to Friday.
- **Working days:** a BUSINESS_DAYS rule uses the protocol's own `working_days` param (filled by the AI only when the
  protocol names them; checked in `app/kit/patterns.py`). Otherwise it uses the participant's site calendar
  (`participant.calendar` `{workingDays, holidays}`, validated by `kit_routes._site_calendar`).
- **Holidays:** skipped only when the protocol says so (`excludes_holidays`), from the site's list.
- **With neither,** the visit has no date and the schedule says why. `KitPatientView` shows a **Site calendar** card
  only when a rule needs it.
- **Effect on live trials:** existing trials with business-day rules show those visits undated until a site calendar
  is entered.
- **Month ends** already followed the standard.

**Tests:**
- kit frontend: 188, with 3 new;
- `tests/test_kit_patterns.py` and `tests/test_kit_participants.py`: 23;
- the typecheck of `KitPatientView.tsx` and `patterns.ts` is clean;
- the wider kit backend suite was not run, because the local test database was not running and memory was short.

## 12. One pipeline: PDF → checked map → schedules (`python -m app.flowmap.pipeline`)

`python -m app.flowmap.pipeline <protocol.pdf> --out <dir> [--live] [--no-llamaparse | --llamaparse-json <f>]
[--participants <dir>]` runs every stage in order, each resumable and in its own folder:
1. pages, `<out>/step1`;
2. the condition list, `step1/conditions`;
3. the flow map, `step1/flowmap`;
4. the review, `<out>/review`: problems, inputs, flowchart, open questions;
5. `<out>/pipeline-report.md` and `pipeline.json`.

**Paid calls only with `--live`.** Without it:
- a stage with saved replies is rebuilt for free;
- a stage without them is estimated only;
- LlamaParse is refused unless `--no-llamaparse`, a saved reply or `--live`.

**Resuming an unfinished condition list.** The pipeline uses the instructions version the unfinished list was made
with, and `--instructions` overrides it. Without this, a resume would reuse no saved reply and quietly start the list
again. Checked on the real NCT01852942 PDF with nothing paid (28 November 2026):
- **Pages:** rebuilt from the PDF and the saved LlamaParse reply.
- **Condition list:** rebuilt from 31 saved replies, 394 conditions; 4 calls are still missing (two section reviews,
  one repair, the final merge).
- **Flow map:** waits for the finished list.

To finish, run `python -m app.flowmap.pipeline D:/NCT01852942__Prot_SAP_000.pdf --out
.tmp/condition-inventory/nct01852942 --live`. It makes the 4 missing calls (about $0.25), then draws the map (about
$3.96), and it needs OpenAI credit and the owner's approval.

Tested in `tests/test_flowmap_pipeline.py`:
- a PDF with nothing paid;
- a finished condition list drawn, reviewed and reported;
- a rerun that reuses everything.

## 13. Questions in the app, and the answer loop

**Questions are only for doubts. The preview's **Questions** tab (`FlowmapQuestions.tsx`) lists in one place:**
- what the protocol does not state (reviewer questions);
- questions staff raise about any box ("Ask about this" on every schedule row, or "Ask a question about a rule");
- calculations that could not finish (clarifications).

**How an answer travels:**
- answers are saved as `answers.json` in the flow-map folder;
- the drawing stage puts them on the questions and turns each answered question whose value is still pending into a
  blocking `answered_question` problem;
- the correction round asks the AI to apply it, quoting the protocol;
- the checker lists questions staff raised (`staff_question`) and answers not yet applied (`answered_not_applied`).

**Example of the screens:** <https://claude.ai/artifact/58jdAUXDaJKz99i6ju2z8D>, a private page.
- **What it shows:** the review screen after drawing, the questions screen, and four patients' schedules.
- **Its data:** the real follower output for the example protocol.
- **Rebuilding it:** `docs/flow-map-ui-preview/make_data.py` + `template.html`.

**The screens use kit's own look**, as the owner asked (28 November 2026, later): kit's Focus palette and Figtree, its
`FlowScreen` frame and sheet, banners, chips and decision cards.
- **Timeline:** `frontend/src/features/flowmap/timeline.ts` lays out the follower's result the way kit's patient
  timeline does (pure code, tests in `tests/flowmap-timeline.test.ts`):
  - rows in date order, grouped by lane; an event or task with no lane stays in the section it happened in;
  - a dot and a day/month for each row;
  - one line of detail, plus one line on why it changed or what it waits for, with ids and ISO dates in plain words;
  - tags for status, dose change and projected dates;
  - banners for holds, stops, overdue items and open questions; a heading with the next item.
- **Drawing it:** `FlowTimeline.tsx` draws it with styles copied from `kit/PatientTimeline.tsx`. Kit's files are
  unchanged, so keep the two in step.
- **Screens:**
  - **Review:** lanes as sections and steps on the rail.
  - **Questions:** violet decision cards.
  - **Schedule:** a heading, banners and the timeline; a tap opens a sheet with the dates, the window, why it changed
    with its quote, and "Ask about this".

Making it found and fixed a follower bug: a cycle held, resumed and then given kept its pre-hold planned date and its
old dose level (test `test_a_delayed_cycle_that_was_given_keeps_its_delayed_plan_and_its_reduced_dose`).

**Tests now:**
- backend flow map: 86 (`tests/test_flowmap*.py`);
- frontend: 15 (`npm run test:flowmap`: model and timeline);
- the typecheck of every new and changed frontend file is clean.

## 14. Stage D, step 1: Add Trial's upload uses the flow map (28 November 2026, owner asked)

The upload button in Add Trial runs the whole pipeline when the server sets `FLOWMAP_UPLOAD=1`. With it off (the
default), Add Trial is kit exactly as before, so kit trials (S-103 among them) are untouched.

**The screens:**
- **Analysing:** the four stages, then the details step as before.
- **Schedule step:** a Flowchart tab (lanes, steps and rules with page quotes, the checker result) and a Questions tab
  (decision cards to answer, and staff can ask about a step).
- **Redraw the map with N answers:** sends the answers to the drawing stage. Only the correction calls are new.
- **Saving:** "Approve flow map and save trial" is off while anything blocks; "Save flow map draft" saves anyway.
- **Saved map:** `sponsor/flowmap-review.tsx`.

**The server**, `backend/flowmap_trial_routes.py`:
- **Routes:** `upload-mode`, `analyze`, `jobs/{id}`, `files/{sha}/answers`, `PUT`/`GET /trials/{id}/flowmap`.
- **Pipeline:** it runs with `--live`, so the model is called, and LlamaParse too when `LLAMA_CLOUD_API_KEY` is set;
  without it, the PDF text alone, with a note.
- **Work folder:** one per file SHA-256 (`FLOWMAP_WORK_DIR`, default `.tmp/flowmap-uploads`). It keeps the PDF and
  every reply, so uploading the same file again pays nothing twice. A server needs a lasting folder.
- **Storage:** new collections `trial_flowmaps` (current, versioned, draft or approved) and `trial_flowmap_history`.
  No existing collection changes. A trial with a kit model cannot get a flow map.

**Tests:**
- `tests/test_flowmap_trial_routes.py`: 7, with a scripted pipeline and an in-memory database;
- the backend flow-map suite now has 94;
- frontend `npm run test:flowmap`: 16; kit: 188;
- the typecheck of Add Trial and every flow-map file is clean;
- not run in a browser, and never with the real model (no OpenAI credit).

**Not yet:**
- **Enrolling patients on a flow-map trial:** Add Patient, the staff and patient schedule screens, and reminders.
  Add Patient still needs a kit model, so a flow-map trial says it cannot enrol.
- **Storing patient records:** a decision for the owner. Either a new collection only, or a `flowmap` field on
  invitations and patients like kit's `kit` field. The second changes existing structures, so it needs approval.

**Update:** both of those are built in section 15. Patient records are a `flowmap` field like kit's `kit`.

## 15. Stage D, step 2: patients on a flow-map trial, and readiness for the real run (28 November 2026)

The owner asked to make the flow map "fully ready for the real run". Storage follows kit's pattern:
- **On the invitation's `patient_data`, then on the patient:**
  - `flowmap` holds `{record, site}`;
  - `flowmap_version` is the approved map version the patient follows. A later approval never moves them;
  - `flowmap_revision` stops two people overwriting each other's saves.
- **New collection:** `trial_flowmap_study`, the trial's study-level record.

These are new optional fields that only flow-map patients carry. No existing field or document changes.

**The server:**
- **`app/flowmap/record.py`** checks every record before it is stored:
  - entries, answers, step statuses and bookings must refer to the map;
  - dates must be real dates or local clock times;
  - values must have their declared types;
  - the record only grows: a correction is a new entry that supersedes the old one, with a reason;
  - only the roles the map names may record an input or answer an ask;
  - site settings must be a real IANA time zone, working days `mon`–`sun`, and holiday dates.
- **`backend/flowmap_patient_routes.py`:**
  - enrolment check and preview;
  - `GET`/`PUT /patients/{id}/flowmap`: the schedule is worked out by the follower on every read, for the caller's
    `asOf` date;
  - `GET /me/flowmap`;
  - list summaries;
  - study record `GET`/`PUT`;
  - one-tap confirmation of runtime rules.
- **Wired into `server.py`:**
  - `POST /patients/invite` takes `flowmap` + `flowmap_version`. A trial with a draft, blocked or newer map is
    refused (409); a record that does not fit is refused (422);
  - acceptance creates no visit rows for a flow-map patient;
  - `/patients` and the sponsor's subjects list fill status and next visit from the follower and mark
    `flowmap_schedule`;
  - the sponsor's view never gets the record or the name.
- **`flowmap_trial_routes.py` additions:**
  - `POST /trials/{id}/flowmap/redraw`: any editor of the trial, not only the uploader;
  - `POST /trials/{id}/flowmap/approve`: approves a saved draft once nothing blocks it;
  - `GET /flowmap/readiness`;
  - an upload is refused (503) before anything is kept or paid when a blocking readiness check fails;
  - jobs are written to `<work>/jobs/<id>.json`, so a server restart mid-run reads as "interrupted: upload the same
    file again" instead of an unknown job.
- **`app/flowmap/preflight.py`** (`python -m app.flowmap.preflight`):
  - the readiness checks: switch, AI key, model prices, LlamaParse, a lasting writable work folder, disk space, PDF
    reader, tokenizer. A secret is never echoed;
  - `--pdf --out`: a free dry run;
  - `--seed <step-1 folder>`: copies an earlier run's paid replies into the work folder.
  NCT01852942's 27 November replies have been seeded.
- **`backend/start-backend-flowmap.cmd`:** the local backend with `FLOWMAP_UPLOAD=1`.

**The screens:**
- **Add Patient** enrols on an approved flow map. It records what has already happened (optional) and the site
  settings the map needs, and shows the server's preview.
- **`clinical/flowmap-patient`** (`FlowmapPatientView`): Schedule, Record (with corrections) and the Questions that
  affect this patient.
- **The patient list and the sponsor's trial summary** link to it.
- **The patient app's visit list and visit screen** read `/me/flowmap` (`flowmap/patientRows.ts`: what a participant
  goes to, dated only).
- **`sponsor/flowmap-review`** can now finish a draft: answer, redraw, save, approve. It also records study-level
  events.
- **Add Trial:**
  - lists readiness problems in the upload box and keeps "Analyse protocol" off while one would stop the run;
  - keeps polling through connection drops;
  - fixed: "Save draft" then "Approve" failed with a version conflict.

**Found and fixed in kit:** Add Patient's trial step tested `kitBlocked ?` on an array, which is always true. Since
commit `876401a` it said "rules the app cannot calculate" for every kit trial and would not continue. It now tests
`kitBlocked.length`.

**Tests:**
- backend flow map 128, and `tests/test_flowmap_e2e.py`: 5, on the real `server.app` and the local replica set.
  The e2e covers draft refused → approved → invite → OTP registration → list → record → staff, sponsor and patient
  reads; it skips without local Mongo;
- kit and invite suites rerun on local Mongo: 80 passed;
- frontend: `test:flowmap` 18 and `test:kit` 188;
- typecheck of the 11 touched files and everything they import (714 files, `tsconfig.flowmap-check.json`): clean.

**Not built:**
- reminders and push;
- moving a flow-map patient to a newer map version;
- a browser walkthrough (too little free memory here next to MongoDB);
- the real run itself, which waits for the switch, credit and the owner.
