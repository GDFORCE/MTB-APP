# System capability audit — patient visit scheduling

27 November 2026. Answers the [capability audit request](../system-capability-audit-request-2026-11-27.md), saved
unchanged.

**This is an investigation only.** No engine, app, database, template or patient record was changed. No paid AI
call was made and the inventory was not regenerated.

**Evidence files** are in [capability-audit-2026-11-27/](capability-audit-2026-11-27/):
- the requirement-by-requirement map: [table](capability-audit-2026-11-27/nct01852942-requirement-capability-map.md)
  and [CSV](capability-audit-2026-11-27/nct01852942-requirement-capability-map.csv);
- the script that builds the map;
- the v3 engine experiments: [script](capability-audit-2026-11-27/v3_engine_probes.py) and
  [results](capability-audit-2026-11-27/v3-engine-probes.json).

## How to read this

**The application has three scheduling engines.** They do not share code:

| Engine | Where | Used for patients today? |
|---|---|---|
| **Kit engine** (the live app) | Model: `backend/app/kit/normalize.py`, `backend/kit_routes.py`. Engine: `frontend/src/features/kit/schedule.ts` (`computeSchedule`, line 181). Screens: Add Trial, Add Patient, `KitPatientView` | **Yes.** Every patient enrolled through Add Patient is scheduled by it (`clinical/add-patient.tsx` reads only the kit model) |
| **v3 engine** (the new pipeline) | `backend/app/protocol_v3/engine/` (`compute_schedule`, `__init__.py:41`); schema `docs/schemas/kit-protocol-schedule-v3.schema.json` | **No.** No backend route, screen or database collection uses it; outside its own package only two scripts import it. Issues 5–10 generate for this engine |
| **UCTSM** (older plane) | `backend/app/domain/schedule/`, Postgres `uctsm_*` | Only for patients on that plane (visit reminders, amendments). New enrolment does not use it |

The audit covers the kit engine and the v3 engine in depth. UCTSM is described briefly in B.3: it is not on the path
from a protocol PDF to a patient's schedule.

**Status words** follow the request:
- **Fully supported:** represented, recorded by staff in the app and executed, with test evidence;
- **Supported through composition:** works by combining existing generic parts;
- **Partially supported:** some parts exist, the whole does not;
- **Schema only:** can be written down, but nothing acts on it;
- **Not supported:** the generic capability is missing;
- **Unverified:** the evidence is not enough to say.

The audit adds **Outside scheduling scope** for requirements with no effect on a schedule (laboratory methods,
statistics, document handling). These are counted apart, so they do not inflate coverage.

**For v3, "Fully supported" is impossible today:** staff cannot record any v3 input in the app. The best v3 status is
"Supported through composition (engine only)".

## A. Executive summary

**What the live app (kit engine) does well:**
- **Visit schedules in days:**
  - asymmetric windows;
  - visits counted from other visits or from actual dates;
  - repeats with stages, counts, open-ended runs, "until a check is met", every-nth extra or dropped procedures,
    and minimum gaps and maximum delays.
- **Event-driven changes:**
  - a logged event adds visits;
  - a rule stops visits, pauses them until a resume date (shifting or skipping), adds or stops procedures,
    changes dose levels or switches arm answers (crossover);
  - an ending event (withdrawal, death) keeps the visits the protocol keeps, dated from the last dose.
- **Dose decisions at visits:**
  - a yes/no check with measured values (number or grade 0–5);
  - limits against a fixed value or a multiple of baseline, the worst value so far, or "lasting N days";
  - a dosing table (give, reduce, skip, hold).
- **Special date patterns:** calendar months, business days and weekdays (pattern rules), checked calculations,
  history-based intervals, and study-wide events confirmed by the study team.
- **Evidence:** 185/185 frontend kit tests and 229/229 backend kit tests pass (section 12).

**What the live app cannot do:**
- **A fixed menu of inputs.** Staff can enter:
  - answers: one choice, yes/no or a number;
  - protocol dates;
  - logged events with choice or yes/no questions;
  - visit dates, bookings and times;
  - check values, dose levels, history-based findings and baselines.

  There is no text, date or multi-select answer. A number question attached to an event can never be answered,
  so such an event cannot be logged at all (code reading: `KitPatientView.tsx:645`, `:665`).
- **Narrow rule triggers.** Rules fire only when a protocol date becomes known or an event is logged (`KitRule.when`,
  `index.ts:150`). Measured values act only through a visit's check. Nothing fires because time passes or because
  two inputs compare in a certain way.
- **No tasks or notifications.** There is no reporting, notification or decision task type. A reporting duty can
  only be faked as an extra "visit" dated in days. Nothing is ever sent: there is no push sending at all, and visit
  reminders read only the UCTSM plane (`server.py:6081`).
- **Engines don't resolve conflicts.** No rule priority. The order of procedures within a visit is shown, not
  enforced. Restrictions such as prohibited medications are text only.
- **Role limits** per question or event apply only in the newer "workflow" mode (`kit_routes.py:966`).
- **Corrections** overwrite the record. The audit log names the changed fields but not the old values.

**What the v3 engine can do, as an engine:**
- **A much richer language:**
  - typed inputs with several fields, roles, scope and five kinds of time;
  - 15 condition kinds and 8 value kinds, including math, history metrics, durations and ranges;
  - 6 trigger kinds, including "a condition became true" and "a track event";
  - 14 actions, including cancel, reschedule, change interval, substitute, set an anchor, set a value, request an
    input and end participation;
  - 19 kinds of time expression, including calendar months, hours, business days and weekdays.
- **Evidence:** 27 engine tests, plus 21 of my 25 offline experiments, behave as expected.

**What the v3 engine cannot do:**
1. It is **not connected to the app**. Nothing can be recorded, stored or shown.
2. **Calculated ("derived") inputs are never computed.** The engine never reads `calculations` or `derivedBy`.
3. **"Nothing happened within N days" is decided only when some other record is entered after the period.** Time
   passing alone does not decide it. Then "no record" counts as "did not happen".
4. **Rule precedence is only an order.** Both conflicting rules still act.
5. **`combine_appointments`** is logged as applied, but showed no effect in my experiment.
6. **Procedure order is not enforced**, and a visit waiting on an unknown prerequisite shows as "overdue" (S‑103
   probes).
7. **A study-wide event works only if it is copied into every participant's record**, and nothing does that.

**Against the NCT01852942 Condition Inventory** (748 requirement ids from 394 conditions; the inventory itself is
unfinished):
- **234 (31%) have no scheduling effect.**
- **Of the 514 that do, through the live app:**

  | Status | Requirements | Share |
  |---|---:|---:|
  | Fully supported | 188 | 37% |
  | Supported through composition | 219 | 43% |
  | Partially supported | 93 | 18% |
  | Unverified (the inventory entry itself is unresolved) | 14 | 3% |
- **Of the same 514, through the v3 engine:**

  | Status | Requirements | Share |
  |---|---:|---:|
  | Supported through composition, engine only | 459 | 89% |
  | Partially supported | 35 | 7% |
  | Schema only | 6 | 1% |
  | Unverified | 14 | 3% |
- **Nothing is "Not supported" outright.** Every in-scope requirement has at least some generic representation.
- **Accuracy:** sorting requirements into categories is about 90% accurate (method, section D).

**The main decision for you:** Issues 5–10 currently generate rules for the v3 engine, which the app cannot use.
Before continuing, choose one:
- (a) connect v3 to the app (inputs, screens, storage, patient records);
- (b) generate into the kit model the app already runs, and extend kit only where it falls short.

The protocol requirements fit the v3 language better: 89% by composition, against 80% fully or by composition in
kit. Only the kit engine reaches patients.

## B. Capability matrix

### B.1 The live app (kit engine)

Columns:
- **Schema:** the kit model or patient record can hold it;
- **Frontend:** a staff screen shows or records it;
- **Backend:** `clean_participant` accepts and checks it, or normalize keeps it;
- **Engine:** `schedule.ts` acts on it;
- **Tested:** existing kit tests cover it.

**Inputs**

| Capability | Schema | Frontend | Backend | Engine | Tested | Overall | Limitations |
|---|---|---|---|---|---|---|---|
| Yes/no answer | Yes | Yes (buttons) | Yes | Yes | Yes | Fully supported | |
| Single choice | Yes | Yes | Yes (must be an option) | Yes | Yes | Fully supported | |
| Multiple choice (several at once) | No | No | No | No | – | Not supported | One value per question |
| Number answer | Yes | Yes for participant and decision questions | Yes | Yes (`=`, `<`, `>`, ...) | Yes | Fully supported | **Not answerable on an event: blocks logging the event** |
| Lab or assessment value with unit | Yes (`measures`, value or grade, unit) | Yes, at visit checks | Yes (grade 0–5) | Yes (limits, baseline factor, worst so far, lasting N days) | Yes | Fully supported at visit checks | Only inside a visit check; unit shown, never converted |
| Free text | Only the "withheld" reason | Yes | Yes | Not evaluated | – | Not supported as a rule input | |
| Date | Protocol dates (anchors) only | Yes | Yes (range checks) | Yes | Yes | Partially supported | No date answers to questions or events (one date per event) |
| Time of day | Dose / check-in time per visit | Yes (HH:MM) | Yes | Yes (check-in before dose, PK clock times) | Yes | Partially supported | Only those two uses |
| Clinical decision by staff | Decision questions, `if_indicated` procedures | Yes (shown at the visit) | Yes | Yes | Yes | Supported through composition | Roles per question enforced only in workflow mode |
| Calculated values | `last_visit` anchors, generated calculations (dates only) | Read only | Yes | Yes | Yes | Partially supported | No calculated input values (BMI, CrCl) |
| Event with several fields | Event questions | Yes (choice, yes/no) | Yes | Yes (`event_question`) | Yes | Partially supported | No number, date or text fields that work |
| Repeated assessments, history | Check entries per occurrence; repeatable events | Yes | Yes | Yes (worst so far, lasting N days, nth occurrence) | Yes | Fully supported for check values | History only within checks and events |
| Conditional visibility | Decision questions asked at a visit (`ask_at`) | Yes | Yes | – | Yes | Partially supported | No general "show if" for inputs |
| Mandatory / optional | Participant questions required at enrolment; the rest optional | Yes | Yes (`clean_participant:697`) | – | Yes | Fully supported (fixed policy) | Policy not configurable per input |
| Validation | Types, options, grades, ranges, unknown keys refused | Partly | Yes | – | Yes | Fully supported | |
| Scope | Participant, decision, event, study (site dates) | Yes | Yes | Yes | Yes | Partially supported | Cohort and arm only as participant answers; no site or cohort inputs |
| One input reused by many rules | Answers referenced by id anywhere | – | – | Yes | Yes | Fully supported | |
| Missing or unknown information | yes / no / unknown states | Yes ("Pending input") | – | Yes (rules wait; visits show "stops if") | Yes | Fully supported | |
| Event date vs effective / awareness date | One date per event | Yes | Yes | Yes | Yes | Partially supported | No separate awareness or effective date |
| Correcting recorded data | Edit, clear, remove event | Yes | Yes (whole record replaced) | Recomputed | Partly | Partially supported | Audit log names changed fields, not old values |
| Staff permissions | `PUT /patients/{id}/kit` for PI/CRC; finding roles; workflow-mode PI-only questions and events | Partly | Yes | – | Yes | Partially supported | Normal mode: any PI or CRC can answer any decision |
| New protocol-specific inputs without code changes | Yes, within the kit menu (questions, events, measures, doses, findings, study event fields) | Yes | Yes | Yes | Yes | Supported through composition | A new kind of input needs code |

**Rule language**

| Capability | Overall | Evidence or limitation |
|---|---|---|
| AND / OR / NOT, nesting | Fully supported | Condition list = AND; `any`, `not`, nested (`schedule.ts:70`, `kit-rule-conditions` tests) |
| Thresholds and ranges | Fully supported | Comparison operators on answers; limits on measures; a range = two conditions |
| Several branches | Supported through composition | Branches = separate rules told apart by `if` |
| Exceptions | Supported through composition | `not` / `if` on the rule or procedure |
| Compare two inputs | Partially supported | Only a measure against a multiple of its baseline |
| History | Partially supported | Worst so far, lasting N days, nth occurrence, event before a visit, visit done/missed |
| Repeated events | Partially supported | A rule acts on the first logged event that meets its conditions (`occurrence` picks the nth); event visits are added for every logged event |
| Rule dependencies, sequential decisions | Partially supported | A rule's date can come from an anchor another event sets; `blocks` and `allowed` give warnings only |
| Several actions from one condition | Fully supported | Stop, pause, dose changes, add or stop procedures, set answers in one rule |
| Conditions that change over time | Partially supported | Visit and procedure conditions are judged per occurrence date; rules at the trigger date |
| Triggers | Partially supported | A date becoming known or an event logged; no trigger on a value, a condition becoming true, or time passing (except a check's timeout) |
| True / false / unknown / not applicable | Fully supported | yes / no / unknown; blocked pattern rules stop enrolment |
| Rule priority, conflicts | Not supported | None |

**Visits and activities**

| Capability | Overall | Note |
|---|---|---|
| Regular visits, asymmetric windows | Fully supported | `offset_days`, `window_before` / `window_after`; an unstated window is shown as "not stated" |
| Screening; rescreening | Fully supported; rescreening Partially | No second enrolment episode |
| Conditional visits | Fully supported | `include_if` |
| Event-triggered visits | Fully supported | Event visits; `kit-event-visits` tests |
| Unscheduled visits | Supported through composition | An event with a visit |
| Repeated visits | Fully supported | Repeat with stages, count, chain, open-ended, until check met, overrides |
| Conditional procedures at a visit | Fully supported | Procedure `if` / `need`, every-nth overrides |
| Activities independent of visits | Partially supported | Everything is a visit |
| Alternative pathways (arms) | Supported through composition | Answers + `include_if`; crossover by `set_answers` |
| Visit dependencies | Fully supported | `follows`, `min_gap`, `last_visit` anchors |
| Procedure order within a visit | Partially supported | `within_before` (test N days or hours before dosing), instructions of kind "order" shown; order not checked |
| Reporting, notification and decision tasks | Partially supported | Only decision questions; reporting as a pseudo-visit in days; nothing sent |
| Treatment vs non-treatment visits | Fully supported | Doses linked to visits |

**Timing**

| Capability | Overall | Note |
|---|---|---|
| Days and weeks; planned vs actual | Fully supported | Recomputed from recorded dates |
| Calendar months and years | Supported through composition | Only through the `CALENDAR_MONTHS` pattern rule (`patterns.ts`); the plain fields count days |
| Business days, weekdays | Supported through composition | `BUSINESS_DAYS`, `WEEKDAY` patterns |
| Hours and minutes | Partially supported | Time points within a visit (minutes), check-in hours before dosing, test within N hours before; never for visits or event items |
| Event, visit and treatment anchors | Fully supported | Anchor set by visit or event; last dose (`last_visit`) |
| Treatment cycles | Supported through composition | Repeat + doses |
| Minimum and maximum intervals | Fully supported | `min_gap`, `max_days`, `max_delay_days`; history-based min/max |
| Conditional recurrence, termination | Fully supported | `until_check`, `until_anchor`, count, stop rules |
| Delayed, missed visits; rescheduling | Partially supported | Missed status and delay effects; bookings are entered by hand |
| Reporting deadlines | Partially supported | Only as days on a pseudo-visit |
| Several constraints on one activity | Partially supported | Window + min gap + test-before-dose; no general constraint set |

**Changing an existing schedule**

| Operation | Overall | What happens to the schedule |
|---|---|---|
| Add visits | Fully supported | Event visits appear from the event date; a study event adds one visit |
| Cancel or stop visits | Fully supported | `stop_visits` / `stop_all`; occurrences after the date are dropped, recorded ones stay |
| Suspend and resume | Fully supported | `pause` until a resume date: later visits shift or the paused ones are skipped. The resume date must be entered |
| Reschedule | Partially supported | Through shifts and bookings, not by a rule naming a new date |
| Change a visit window | Not supported | |
| Add or remove procedures | Fully supported | `add_procedures` / `stop_procedures` from the rule's date |
| Change applicability or pathway | Supported through composition | `set_answers` (crossover) |
| Start follow-up | Fully supported | Ending event + `keeps_visits` + last-dose anchor |
| Generate reporting tasks or notifications | Not supported | |
| Update patient status | Partially supported | Ending events end the schedule; phases are read from facts; no status field |
| Cohort- or study-level changes | Partially supported | `study_events`: confirmed by the study team, applied by the server to a phase or field audience; only supersede visits or add one visit |
| Keep completed activities | Fully supported | |
| Repeated triggering events | Partially supported | See rule language |
| Prevent duplicates | Fully supported | Non-repeatable events refused twice; event keys idempotent |
| Re-evaluate when data changes | Fully supported | The whole schedule is recomputed on every view |
| Conflicts, exceptions, priorities | Exceptions by composition; priorities not supported | |

### B.2 The v3 engine (backend only)

The frontend column is "No" for every row: no screen or route uses v3. Backend support = the engine function and
schema checks only; there is no storage or API.

| Capability | Schema | Engine | Tested | Overall | Limitations |
|---|---|---|---|---|---|
| Inputs: boolean, choice, decision, number, quantity with unit, date, instant, event, text | Yes | Yes | Yes (showcase, probes) | Supported through composition (engine only) | Not recordable in the app |
| Multi-select | No (one value per record) | – | – | Not supported | Several records can stand in for it |
| Events with fields | Yes (`fields`) | Yes | Yes | Supported through composition | |
| Repeated records, history | Yes (`occurrences: multiple`, select first/last/nth/triggering, metrics count/consecutive/min/max/avg) | Yes | Yes (probe `history_metric`) | Supported through composition | |
| Calculated (derived) inputs | Yes (`capture: derived`, `derivedBy`, `calculations`) | **No: never computed** | Probe `derived`: stays unknown | Schema only | Root cause: missing engine operation |
| States known / pending / unknown / not applicable / invalid | Yes | Yes (unknown waits) | Probe `missing_waits` | Supported through composition | |
| Occurred, effective, confirmed, awareness, recorded times | Yes | Yes | Yes | Supported through composition | |
| Corrections | Yes (`supersedes`) | Yes | Probe `correction` | Supported through composition | |
| Roles and authorization | Yes (`captureRoles`, `approvalRoles`, rule `authorization`) | Asks for the decision before acting | Showcase test | Partially supported | Nothing checks who records a value (no app) |
| Scope participant / site / cohort / arm / study | Yes | Per participant only; `appliesTo` new / existing | Probe `study_scope` | Partially supported | A study fact must be in each participant's record; nothing copies it there |
| AND / OR / NOT / at-least-n, nesting | Yes | Yes | Probes `any`, `not_nested`; catalogue | Supported through composition | |
| Thresholds, ranges, two-input comparisons, math, case | Yes | Yes | Probes `between`, `compare_inputs`, `duration` | Supported through composition | |
| "Nothing happened within N days" | Yes (`event_presence` absent) | **Decided only when another record is entered afterwards** | Probe `absence` | Partially supported | Missing engine operation (no re-check at the end of the period); `confirmedCompleteBy` is not read |
| Triggers: fact recorded, activity status, time reached, condition became true, track event, first of | Yes | Yes | Tests and probes | Supported through composition | |
| Actions: activate, cancel, change timing, change interval, pause, resume, track transition, set anchor, substitute, request input, set fact, dose plan, end participation | Yes | Yes | Tests and probes (all pass) | Supported through composition | |
| Action: combine appointments | Yes | Recorded as applied; no change seen | Probe `combine` | Partially supported | Code only adds a note; `when` and `keepTimeFrom` are not used (`build.py:962`) |
| Rule chains (one rule's result triggers another) | – | Yes | Probe `rule_chain` | Supported through composition | |
| Repeated triggers: every time / once / per episode / limit | Yes | Yes | Probe `repeat_trigger` | Supported through composition | |
| Rule priority on conflict | Yes (`precedence`, 4 modes) | Order only; both rules act | Probe `precedence` | Partially supported | Modes other than ordering are not implemented (`rules.py:121`) |
| Visits and activities: 12 kinds incl. obligation, decision, staff task; once / series / repeat / triggered / booked | Yes | Yes | Tests | Supported through composition | No screen to show tasks; nothing is sent |
| Procedure order within a visit | Yes (`order`) | Not enforced | S‑103 probe "order-gap" fails | Schema only | |
| Waiting on an unknown prerequisite | – | Shows "overdue" | 8 S‑103 assertions fail | Partially supported | |
| Calendar months (incl. the 31st), years, hours across daylight saving, business days, weekdays, n-th weekday of a month, counted days | Yes | Yes | Engine tests; probe `business_days` | Supported through composition | Month spans must state what happens to a missing day (`missingDay`) |
| Windows: symmetric, asymmetric, one-sided bounds, ranges, allowed days and clock hours | Yes | Yes | Probe `asymmetric_window`; tests | Supported through composition | |
| Reporting deadlines in hours | Yes | Yes | Probe `hours_deadline` (24 h from awareness) | Supported through composition | No notification is delivered |
| Re-evaluation when data changes | – | Yes (recomputed from scratch) | Test `same_inputs_give_the_same_schedule` | Supported through composition | |

### B.3 UCTSM (brief)

UCTSM has its own executable language with a capability registry (`app/domain/schedule/capabilities.py`). It reports
any expression it cannot execute as `UNSUPPORTED_OPERATOR` and blocks approval of rules that depend on it. It powers
the UCTSM patient screens and is the only source of visit reminders (`server.py:6081`). Its rule capability was not
audited in depth: new enrolment does not use it, and AGENTS.md forbids switching it on as authoritative. Its
registry is a design worth reusing (section G).

## C. Supported rule language reference

### C.1 Kit (the live app)

**Inputs:**
- **Question** (`choice` | `boolean` | `number`; scope `participant` | `decision` | `study` | `event`):
  - "Arm: A or B" (choice);
  - "Age ≥ 65?" (number compared with 65);
  - "Investigator decides to continue?" (decision).
- **Protocol date** (anchor: `start` | `relative` | `ask` | `last_visit`), for example "Randomisation date", or
  "30 days after the last dose" (`last_visit` + rule).
- **Logged event** with its date and questions, for example "Pregnancy — confirmed? yes/no".
- **Visit record:** actual date, booking, dose or check-in time, withheld reason.
- **Visit check:** yes/no or measured values, for example "ANC ≥ 1.0? (enter ANC)".
- **Measure** (`value` | `grade`) with a unit and a "worse" direction, and **baseline** values.
- **Dose level** set by staff.
- **Finding / recommendation** at a visit (history-based intervals), with roles.

**Triggers** (rule `when`):
- `{anchor}`: a protocol date becomes known;
- `{event}`: an event is logged.

Visit checks act on their own visit.

**Conditions:**
- `{question, in}`: the answer is one of the listed values;
- `{question, op, value}`: compare an answer;
- `{any}`, `{not}`;
- `{event, happened, before}`: an event logged, before a visit or date;
- `{visit, n, status}`: done, missed or not done;
- rule only:
  - `{event_question}`;
  - `{timing: {anchor|visit, min_days, max_days}}`;
  - `{occurrence: n}`.

**Operators:** `=`, `!=`, `<`, `<=`, `>`, `>=`, `in`. For limits on measures: `<`, `<=`, `>`, `>=`, with `of`
(`latest`, `worst_here`, `worst_so_far`), `baseline_factor`, `for_days`, `any`, and `held_days`.

**Actions** (on a rule):
- `stop_visits`; `stop_all` (with `keeps_visits`);
- `same_day` (keep or cancel a visit on the trigger day);
- `starts` (the anchor the rule starts); `blocks`;
- `pause {visits, resume, mode shift|skip}`;
- `set_answers`;
- `dose_changes {dose, step|to|stop}`;
- `add_procedures`, `stop_procedures`.

Check actions: `give`, `reduce` (percent), `skip`, `hold`, `dose_changes`, `on_timeout: stop`.

**Timing:**
- days: `offset_days`, `window_before` / `window_after`;
- repeats: `repeat.every_days`, `stages`, `count`, `chain`, `open_ended`, `until_anchor`, `until_check`, `max_days`,
  `max_delay_days`, `overrides {n | every, from, to}`;
- visit constraints: `min_gap`, `follows`;
- hours and minutes: `within_before {days|hours}`, `arrive_before {hours}`, `timepoints` (minutes);
- pattern rules: `CALENDAR_MONTHS`, `BUSINESS_DAYS`, `WEEKDAY`;
- generated calculations (calc v1) for dates.

**Scopes:** participant answers; study dates entered by the PI; study events applied to a phase or field audience.

**Workflow operations:**
- Add Trial review: open points, blockers, review questions;
- versioned models, with patients pinned to their version and moved one at a time;
- workflow mode with role-restricted inputs.

### C.2 v3 (complete list from the schema, all with engine handlers unless marked)

**Inputs** (`Fact`):
- `valueType`: boolean, choice, number, quantity, date, instant, event, text, decision;
- `fields` with their own types;
- `occurrences` single | multiple;
- `capture`: staff, participant, device, external, derived (**derived is not computed**);
- `captureRoles`, `approvalRoles`, `visibility`;
- `scope`: participant, site, cohort, arm, study.

Example: `ae` (event) with fields grade (number), term (choice) and causality (choice).

**Triggers:**

| Trigger | Means |
|---|---|
| `fact_recorded` | An input is recorded; `basis` occurred / confirmed / effective / recorded / awareness; optional `qualifier` |
| `activity_status` | A visit or task becomes completed, missed, ... |
| `time_reached` | A computed time arrives |
| `condition_became_true` | Example: "the second AE" |
| `track_event` | A phase is entered or exited |
| `first_of` | Whichever happens first |

**Conditions:**

| Condition | Means |
|---|---|
| `literal`, `all`, `any`, `not`, `at_least` | True/false, AND, OR, NOT, at least n of |
| `compare` | `eq` `ne` `lt` `lte` `gt` `gte` |
| `in` | One of a list |
| `between` | Within a range; `inclusive` sets which ends count |
| `time_compare` | Compare two times |
| `occurrence_status` | A visit's status |
| `candidate_status` | Status of the occurrence being judged |
| `event_presence` | An event happened (or not) in a period (see the limitation) |
| `fact_state` | known / unknown / ... |
| `holds_for` | True for N assessments or a span |
| `track_state` | In a phase or not |

**Values:**

| Value | Means |
|---|---|
| `literal` | A fixed value |
| `fact_value` | From a record: first / last / nth / triggering |
| `candidate_value` | The record being tested |
| `metric` | count, consecutive, sum, min, max, average, first, last |
| `duration` | Time between two times |
| `math` | add, subtract, multiply, divide, percent change, min, max |
| `case` | Pick a value by conditions |
| `dose_level` | The current dose level |

**Actions:**

| Action | Means |
|---|---|
| `activate` | Start a triggered visit or task, or a phase |
| `cancel` | With a reason |
| `change_timing` | Example: move the next CT to 14 days after the event |
| `change_interval` | Example: CT every 12 weeks from now |
| `pause` / `resume` | With a resume time or condition; held visits shift or are skipped |
| `track_transition` | Enter, exit or switch a phase |
| `set_anchor` | Set, replace or restore a reference date |
| `substitute` | Another activity, or another modality such as phone |
| `request_input` | Ask a role for a decision, with a deadline |
| `set_fact` | Record a value, which can trigger other rules |
| `dose_plan` | Step down, discontinue, ... |
| `combine_appointments` | **No visible effect** |
| `end_participation` | With `keep` |

**Schedules:** `once`, `series` (offsets), `repeat` (fixed grid or from the previous occurrence, stages, until, stop
at, maximum span, alignment, overrides), `triggered`, `booked`.

**Spans:**
- `elapsed` (seconds to weeks);
- `calendar` (days to years; month and year spans need `missingDay`);
- `business`;
- `percent_of_offset`;
- `computed`.

**Times:**

| Time | Means |
|---|---|
| `as_of` | Now |
| `date`, `instant` | A fixed date or moment |
| `anchor` | A reference date |
| `fact_time` | When an input happened, by its basis |
| `occurrence_time` | Planned or actual time of an occurrence |
| `candidate_time` | Time of the occurrence being judged |
| `track_time` | When a phase started or ended |
| `trigger_time` | When the rule's trigger happened |
| `shift` | A time plus or minus a span |
| `choose` | Earliest or latest of several times |
| `estimate` | An estimated time |
| `study_day` | A numbered study day |
| `local_clock` | A clock time on a day |
| `calendar_date` | A calendar date |
| `align_weekday` | Move to a weekday |
| `weekday_in_month` | Example: first Monday |
| `align_business_day` | Move to a business day |
| `counted_days` | The nth day that meets a condition |

**Rules:**
- `once`: every_time, per_episode, per_participant, per_scope;
- `maxApplications`, `appliesWhen`, `appliesTo`, `authorization`, `effective`;
- `precedence`: **order only**.

## D. Condition Inventory coverage matrix

**Inventory used:** `.tmp/condition-inventory/nct01852942/step1/conditions/inventory.json`. It is **incomplete**
(`run.complete: false`):
- two reviews and consolidation are missing;
- duplicates are not merged, so some requirements appear twice;
- 9 conditions are marked ambiguous and 3 unresolved;
- R23 of the reference set is missing.

**Contents:** 394 conditions and 748 requirement ids: 643 actions, 43 branch actions, 38 branches and
24 exceptions. 346 of them state a timing.

**Method:**
1. Every id is placed in one capability class by a script (`inventory_capability_map.py`):
   - 102 frequent action types, covering 437 of 686 actions, are mapped by hand;
   - the rest are sorted by wording;
   - modifiers handle calendar months, business days, absence ("not recovered", "no further"), counting and
     investigator decisions.
2. Each class has a status per engine, from the evidence in B.
3. Statuses are **category-level**: no rules exist yet for these requirements, so no individual requirement was
   executed.
4. **Accuracy:** hand checks of random samples while tuning found 12/60, 22/60 and 9/60 errors that changed a
   status. The final sample, drawn after tuning stopped, found **6/60 (about 90% correct; rough 95% range 79–96%)**.
   After that sample, three defects in the script's own patterns were fixed:
   - two patterns had lost their word boundaries;
   - the bare word "without" set off the absence flag.

   These fixes remove errors; they add none.
5. **Ambiguous or unresolved conditions:** the inventory has 12. The 14 in-scope ids of 8 of them are kept and marked
   Unverified: C020, C022, C152, C209, C244, C341, C345 and C379. The other 4 (C032, C063, C267, C296) have no
   scheduling effect.

**Full table** (748 rows, with required inputs, triggers, conditions, actions, kit status, v3 status, missing
capability and root cause): [nct01852942-requirement-capability-map.md](capability-audit-2026-11-27/nct01852942-requirement-capability-map.md).

**Summary by class:**

| Class | Ids | Example | Kit (live app) | v3 engine | Missing capability |
|---|---:|---|---|---|---|
| Visit procedure | 176 | C016.A01 "Undergo inguinal lymph-node biopsy" (baseline, month 12, month 30) | Fully 151, composition 21 (months via pattern), unverified 4 | Composition 172, unverified 4 | Kit: plain fields count months as days, so the calendar-month pattern rule is needed |
| Eligibility and enrolment | 89 | C095.A01 "Meet the CD4 measurement criterion" | Composition 86, partial 2 (counted criteria), unverified 1 | Composition 88, unverified 1 | None for scheduling: criteria are a staff decision by design |
| Reporting and communication | 55 | C265.A01 "expedited report to the IRB" (5 working days); C274.A03 "ask the participant to report the pregnancy outcome" | **Partial 52**, unverified 3 | Composition 52 (obligation with a deadline), unverified 3 | A task type (kit); notification delivery (both) |
| Treatment change | 49 | C131.A01 "Increase losartan to 100 mg at week 2 based on tolerability"; C194.B01.A01 "May resume or increase the dose at investigator discretion" | Composition 48, unverified 1 | Composition 45, partial 3, unverified 1 | |
| Event follow-up | 29 | C223.A03 "Return for assessment after two weeks"; C192.A03 "A full visit ... at investigator discretion" | Fully 25, composition 4 | Composition 29 | |
| Branch | 38 | C217.B03 "Criteria are not met" | Composition 38 | Composition 38 | |
| Exception | 24 | C100.X01 "Brief oral corticosteroids ... are permitted" | Composition 20, unverified 4 | Composition 20, unverified 4 | |
| Study-level | 21 | C283.A01 "Suspend further trial interventions ... at a site"; C387.B02.A01 "Recommend early termination" | **Partial 21** | **Partial 21** | Kit: only supersede/add-visit effects; v3: no distribution to participants |
| Withdrawal and end | 15 | C287.A01 "PIs withdraw the participant"; C173.B02.A01 "Withdraw subjects taking the affected ARV" | Fully 12, composition 2, partial 1 (C294.A02: counting 5 calls and 3 letters) | Composition 15 | |
| Prohibition and restriction | 12 | C149.A01 "Do not permit rifampin" (while on study) | **Partial 11**, unverified 1 | **Partial 11**, unverified 1 | A restriction check (input + rule) in both |
| Order within a visit | 6 | C165.A02 "Bowel regimen the night before the procedure"; C222.A01 "Schedule an MRI within two weeks of biopsy" | Partial 6 | Schema only 6 | Order enforcement in both |
| Recording and documentation | 46 | C238.A01 "Document the laboratory abnormality as an AE" | Outside scope | Outside scope | |
| Outside scheduling | 188 | C003.A01 "Conduct the trial in compliance with ...", specimen transport, statistics | Outside scope | Outside scope | |

**Timing requirements in this protocol** (346 stated):
- **Hours:** all 15 hour timings are time points within a visit (PK samples at hours 1–24, observation 4 hours after a
  procedure, fasting 4 hours before an MRI). Both engines represent these.
- **Months:** 41 use calendar months. Kit needs the `CALENDAR_MONTHS` pattern rule; v3 has calendar spans (tested,
  including the 31st).
- **Reporting deadlines** are stated as "within three reporting days", "5 working days", "promptly" or "as soon as
  possible". None needs an hour deadline. "Reporting day" is itself an open item in the base definition
  (`oi_reporting_day_calendar`).
- **Windows:** no explicit "±" window appears in the inventory's own timings. Windows live in the visit schedule (the
  base definition), not in the conditions.

## E. Capability coverage summary

Percentages are of requirements **with** a scheduling effect. Out-of-scope rows are not counted as implemented.

**Through the live app (kit):**

| Part | In scope | Fully | Composition | Partial | Schema only | Not supported | Unverified |
|---|---:|---:|---:|---:|---:|---:|---:|
| All requirement ids | 514 | 188 (37%) | 219 (43%) | 93 (18%) | 0 | 0 | 14 (3%) |
| Actions | 424 | 179 (42%) | 151 (36%) | 84 (20%) | 0 | 0 | 10 (2%) |
| Branch actions | 28 | 9 (32%) | 10 (36%) | 9 (32%) | 0 | 0 | 0 |
| Branches | 38 | 0 | 38 (100%) | 0 | 0 | 0 | 0 |
| Exceptions | 24 | 0 | 20 (83%) | 0 | 0 | 0 | 4 (17%) |
| With a stated timing | 262 | 96 (37%) | 106 (40%) | 56 (21%) | 0 | 0 | 4 (2%) |
| Conditions (weakest part decides) | 285 | 80 (28%) | 127 (45%) | 70 (25%) | 0 | 0 | 8 (3%) |

Out of scope and not counted above: 234 ids (219 actions, 15 branch actions); 84 timed ids; 109 conditions.

**Through the v3 engine (engine only; nothing recordable in the app):**

| Part | In scope | Fully | Composition | Partial | Schema only | Not supported | Unverified |
|---|---:|---:|---:|---:|---:|---:|---:|
| All requirement ids | 514 | 0 | 459 (89%) | 35 (7%) | 6 (1%) | 0 | 14 (3%) |
| Actions | 424 | 0 | 379 (89%) | 29 (7%) | 6 (1%) | 0 | 10 (2%) |
| Branch actions | 28 | 0 | 22 (79%) | 6 (21%) | 0 | 0 | 0 |
| Branches | 38 | 0 | 38 (100%) | 0 | 0 | 0 | 0 |
| Exceptions | 24 | 0 | 20 (83%) | 0 | 0 | 0 | 4 (17%) |
| With a stated timing | 262 | 0 | 230 (88%) | 22 (8%) | 6 (2%) | 0 | 4 (2%) |
| Conditions (weakest part decides) | 285 | 0 | 247 (87%) | 26 (9%) | 4 (1%) | 0 | 8 (3%) |

**Caveats:**
- These figures rest on a classification that is about 90% accurate. They cover the unfinished inventory, which
  likely still has duplicates.
- "Composition" means the parts exist and are tested. **It does not mean the rule has been written or checked for
  this protocol**; that is what generation (Issues 5–10) and the next stage's scenario tests must show.

## F. Missing generic system capabilities

Each is listed once. Counts are NCT01852942 requirement ids that depend on it (about ±10%).

1. **Connection between the v3 engine and the app.**
   - **Missing:** an API, storage for v3 definitions and participant records, and screens to record v3 inputs and
     show v3 schedules.
   - **Why:** without it, no v3 rule reaches a patient.
   - **Depends on it:** all 514 in-scope ids if v3 is the target.
   - **Reuse:**
     - the kit screens show how answers, events and checks are entered;
     - `ParityService.set_read_mode` (a tested per-trial switch) is a model for moving trials over;
     - the participant record schema already exists.
   - **Minimum:** routes to save and load a v3 definition and record; a generic input form driven by the fact
     definitions; a schedule view of the engine output.
   - **Affected:** backend routes, a new collection, frontend clinical screens.
   - **Risk:** a third engine beside kit and UCTSM, unless it replaces one; data migration if existing kit patients
     move.
   - **Complexity:** high. **Clinical impact:** everything.
   - **Alternative:** generate into the kit model instead, and close the kit gaps below.
2. **Task type with deadline and completion** (kit).
   - **Missing:** a reporting, notification or decision task that is not a visit.
   - **Depends on it:** about 55 reporting ids. Example: C265.A01 "expedited report to the IRB within 5 working days".
   - **Reuse:** the event visit machinery and the business-day pattern; v3 already has `obligation` and `staff_task`.
   - **Minimum:** a visit-like item flagged as a task (no attendance, a deadline, done/not done), dated by the
     existing rules.
   - **Affected:** kit model, normalize, `schedule.ts`, timeline screens.
   - **Risk:** low; additive. **Complexity:** medium.
   - **Clinical impact:** regulatory deadlines become visible on the schedule.
3. **Notification delivery** (both).
   - **Missing:** anything that sends reminders. There is no push sending, and kit patients get no reminders.
   - **Depends on it:** the 55 reporting ids, plus all visit reminders for kit patients.
   - **Reuse:** the reminder worker (`server.py:6081`, UCTSM only), the `POST /push/register` endpoint and the admin
     broadcast scheduler.
   - **Minimum:** a reminder sync that reads kit schedules, plus a push provider.
   - **Risk:** medium (external service, consent). **Complexity:** medium-high.
4. **Study-wide events applied to all participants.**
   - **Missing:**
     - v3: nothing copies a study fact into each participant's record;
     - kit: study events can only supersede visits or add one visit, and are confirmed by hand. There is no
       enrolment or site suspension.
   - **Depends on it:** about 21 ids. Examples: C283.A01 "Suspend further trial interventions at a site"; C284.A01
     "Suspend additional enrollment".
   - **Reuse:** kit `study_events` and `kit_study_effects` (server-side, replay-safe).
   - **Minimum:** for v3, a study-level fact store merged into each record (like `participant.studyEffects`); for
     kit, effects such as "stop dosing" and "pause" in study events, and an enrolment hold.
   - **Complexity:** medium.
5. **Restriction checks.**
   - **Missing:** a record of a prohibited medication or exposure, and a rule that flags it.
   - **Depends on it:** about 12 ids. Example: C149.A01 "Do not permit rifampin while on study".
   - **Reuse:** v3 facts and conditions can hold the record and the rule; kit needs an input type.
   - **Minimum:** a generic "recorded exposure" input and a warning action.
   - **Complexity:** low-medium.
6. **Order of procedures within a visit** (both).
   - **Missing:** order is shown, never checked.
   - **Depends on it:** about 6 ids, plus the S‑103 "order-gap" probe.
   - **Reuse:** v3 `order`, kit instructions of kind "order".
   - **Minimum:** a warning when recorded times break the stated order.
   - **Complexity:** low-medium.
7. **Re-check "nothing happened within N days" when the period ends** (v3).
   - **Missing:** the engine re-checks only when data changes. It also ignores `confirmedCompleteBy`.
   - **Depends on it:** 3 ids flagged by wording: C273.A01, C273.A02, C280.A01 (heuristic). It is a general need for
     any "if nothing happens by ..." rule.
   - **Minimum:** treat the end of the period as a check time, and wait for a completeness confirmation where one is
     named.
   - **Affected:** `rules.py` `decide` (re-check times).
   - **Risk:** low. **Complexity:** low.
8. **Run calculations for derived inputs** (v3).
   - **Missing:** `calculations` and `derivedBy` are never executed.
   - **Depends on it:** no NCT id directly; general need (BMI, creatinine clearance, body surface area dosing).
   - **Reuse:** kit `calc.ts` / `calc.py` (calc v1, validated, with test vectors).
   - **Minimum:** evaluate calc v1 in the v3 engine.
   - **Complexity:** medium.
   - **Note:** the rulegen check built this week accepts derived inputs as recordable; it should not until this
     exists. That is a fix to the new code, not to the engine.
9. **Conflict resolution between rules** (both).
   - **Missing:** v3 precedence is only an order; kit has none.
   - **Depends on it:** few NCT ids; general need (toxicity table against footnote).
   - **Minimum:** implement "wins on overlap" (the lower rule does not act on occurrences the higher one changed).
   - **Complexity:** medium.
10. **`combine_appointments` effect** (v3).
    - **Missing:** a visible merge.
    - **Minimum:** apply `when` and `keepTimeFrom`.
    - **Complexity:** low.
11. **Kit input gaps:** number answers on events (a frontend fix), date and text answers, multi-select, separate
    awareness and effective dates for events, per-question roles outside workflow mode, and a history of corrections.
    - **Depends on it:** number event questions block any event that has one. The others affect AE and pregnancy
      details.
    - **Complexity:** low to medium each.
12. **Kit triggers beyond dates and events:** a rule on a measured value outside a visit check, on "a condition
    became true", or on time passing; counting attempts (C294.A02 "at least 5 phone calls and 3 letters" before lost
    to follow-up; two exclusion criteria that count events).
    - **Reuse:** v3 trigger kinds as the model.
    - **Complexity:** medium.
13. **Waiting vs overdue** (v3): a visit waiting on an unknown prerequisite is shown as overdue.
    - **Depends on it:** 8 S‑103 assertions.
    - **Complexity:** low.

## G. Recommended development priorities

1. **Solved entirely by better AI generation** (no system change):
   - the 219 kit-composition and 459 v3-composition requirements;
   - branches, exceptions, eligibility gating, treatment changes, follow-up, withdrawal;
   - calendar months through the existing pattern rule (kit) or calendar spans (v3);
   - finishing the inventory (about $0.25, needs your authorization) to resolve the 14 unverified ids and the
     missing review and consolidation.
2. **Existing functionality combined differently:**
   - reporting duties as event visits in kit (an interim measure, days only);
   - study-wide effects with kit `study_events`;
   - business days with the kit pattern rule;
   - decisions through decision questions and `if_indicated`.
3. **Minor generic enhancements** (each a small, testable change; each needs your approval):
   - re-check absence at the end of the period (F7);
   - waiting instead of overdue (F13);
   - make `combine_appointments` act (F10);
   - number answers on kit events (F11);
   - the rulegen check on derived inputs (F8 note; my own code).
4. **Significant architectural work:**
   - **either** connect v3 to the app (F1) **or** move generation to the kit model;
   - a task type and notification delivery (F2, F3);
   - study-wide distribution (F4);
   - order enforcement and conflict resolution (F6, F9).
5. **Further investigation:**
   - compare UCTSM's capability registry with v3 before building F1, as it may be the better base for validation;
   - scenario tests with expected outcomes (the next stage);
   - a second protocol (S‑103 inventory, ARENA) to see whether the gaps differ.

**Suggested sequence:**
1. **Decide the target engine.** Kit, which reaches patients today and is extended where it falls short, or v3,
   connected to the app. This decides whether Issues 5–10 continue as built or are retargeted.
2. **Fix the small engine issues of the chosen engine** (items 3 above) and the rulegen derived-input check.
3. **Finish the inventory, then generate rules** (paid runs only with your approval).
4. **Add the task type and notifications**, since reporting is the largest partially supported group.
5. **Add study-wide events and restriction checks.**
6. **Run scenario testing** with expected outcomes.

## 12. Evidence and verification (what was run)

| Check | Result |
|---|---|
| Kit frontend tests (`npm run test:kit`, 20 files) | 185 / 185 pass |
| Kit backend tests (16 `test_kit_*.py` files, local test replica set, database `mtb_capability_audit_test`) | 229 / 229 pass (they fail to collect against the default `.env`, which points at the shared cloud cluster) |
| v3 tests (parse, conditions, pipeline, engine, rulegen) | 105 / 105 pass; the engine's 27 include the catalogue test with independently computed dates (not skipped) |
| v3 engine experiments (`v3_engine_probes.py`, temporary, on the showcase definition) | 21 / 25 as expected; the 4 others are the findings `combine`, `absence`, `derived` and `precedence` |
| S‑103 v3 offline probes | 96 / 105 (8: unknown prerequisite shown overdue; 1: order not enforced) |
| Code reading | Kit input screens (`KitPatientView.tsx`), save route and validation (`kit_routes.py:666`, `:1013`), role checks (`:952`, `:966`), push (no sender; `POST /push/register` only), reminders (`server.py:6081`, UCTSM only) |
| v3 schema primitives without engine handlers | Only `calculations` (`calc_v1`, `external`) and `derivedBy`; every time kind is handled through `_t_<kind>` (`evaluate.py:97`) |

**Not verified by execution:**
- the kit event number-question problem (found by code reading; React Native screens were not run);
- UCTSM's rule capability;
- any individual NCT01852942 requirement (no rules exist for them yet).

**Additional examples:**
- **ARENA:** APD334-202's daily dosing with follow-up from the last dose is covered by kit tests (`kit-last-dose`,
  `test_kit_measures_doses`). Only ARENA's page text is saved for v3; there is no inventory.
- **S‑103:** the offline v3 draft and its 105 probes; its gaps are F6 and F13.
