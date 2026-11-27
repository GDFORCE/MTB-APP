# Kit schema v3: one schema for every rule in the schedule catalogue

**Status:** design proposal, 25 Nov 2026. No application code reads or writes v3 yet. The kit model in `frontend/src/features/kit/index.ts` is still what the app uses.

The schedule catalogue lists **10,942 scheduling rules** in **192 families** (G1.01 to G7.39), each with a title, a description and an example. Schema v3 was designed from those rules: every family, and every requirement found in an entry's own text, has a defined place in the schema. Worked examples written in the schema prove the parts work, and a script checks this automatically.

| File | What it is |
|---|---|
| [kit-protocol-schedule-v3.schema.json](schemas/kit-protocol-schedule-v3.schema.json) | What a protocol PDF says about timing, saved with its source quotes (JSON Schema 2020-12) |
| [kit-participant-record-v3.schema.json](schemas/kit-participant-record-v3.schema.json) | What happened to one participant: actual times, statuses, corrections, bookings |
| [examples/v3/catalogue-fragments.json](schemas/examples/v3/catalogue-fragments.json) | 212 catalogue rules written in v3, each validated |
| [examples/v3/showcase-protocol.json](schemas/examples/v3/showcase-protocol.json) | One complete synthetic protocol in v3, with an id reference check |
| [examples/v3/showcase-participant-record.json](schemas/examples/v3/showcase-participant-record.json) | One participant record for that protocol, including a correction |
| [kit_catalogue_schema_v3.py](../backend/scripts/kit_catalogue_schema_v3.py) | Maps every catalogue entry to schema parts and runs every check below |
| [kit-catalogue-schema-v3-coverage-2026-11-25.csv](audits/kit-catalogue-schema-v3-coverage-2026-11-25.csv) | One row per catalogue entry: its text, layers, requirements found, schema parts, worked example |

v3 keeps the expression model of `docs/schemas/kit-protocol-schedule-v2.schema.json` (untracked, created earlier on 25 Nov) and the design rules of [kit-final-extraction-schema-2026-11-25.md](kit-final-extraction-schema-2026-11-25.md). It adds what the catalogue showed was missing. Both earlier files are left unchanged; v3 replaces them as the design to build towards.

## How the catalogue was used

1. **All 10,942 entries were read**: title, description and example for each, from the saved shared conversation (19 Level 3 batches). The importer in `kit_catalogue_audit.py` checks that every ID is present once and in sequence.
2. **Every family was mapped by hand** to the schema parts that hold it (192 lines, in `FAMILIES` in the script and in the table at the end of this document).
3. **118 requirement patterns** were matched against each entry's own text. Each pattern names the schema parts it needs and a layer (next section). For example, "any two of five findings" needs `Condition:at_least`, "Day 0" needs `DayNumbering`, and "corrected onset date" needs a superseding record in the participant record.
4. **Every part named in steps 2 and 3 must exist** in the schemas. 166 distinct parts are named, and the script stops if one is missing.
5. **Worked examples**: 212 catalogue rules are written out in v3 and validated against the schema. Every one of the 192 families has at least one, and so does every requirement pattern except the calendar-view one, which is UI with nothing to store. A complete protocol document and a participant record also validate, and every id they use is defined.

**Limits:**

- **What "represented" means.** The schema has a defined place for the rule. It does not mean an engine computes the dates; the kit engine (`schedule.ts`) does not read v3.
- **Pattern tags are approximate.** A spot check of 30 random rows found about 1 tag in 15 wrong (for example, "extended" read as an extension phase). The hand-written family mapping is the reliable part. 438 entries match no pattern and rely on their family mapping alone.
- **The examples are synthetic.** They show the schema can hold each rule. They say nothing about how well a model extracts it from a real PDF.

## Main finding: the catalogue mixes three kinds of rule

Every entry needs the protocol definition. Some also describe a participant's data, how the engine should behave, or a decision made outside MTB. Keeping these apart is what keeps the PDF schema generic.

| Layer | Entries | What it is | Where it lives |
|---|---:|---|---|
| Definition | 10,942 | What the protocol says: timing, windows, structure, conditions, rules | Protocol schema, filled from the PDF |
| Record | 326 | Corrections, audit history, date-only or estimated times, bookings, deviations, contact attempts | Participant record schema. Append-only; a correction supersedes a record and gives a reason. |
| Engine | 181 | Recalculating dependents after a change, dependency order, circular dependencies, conflict detection, reminders, a unified calendar | Not stored. The engine derives these from the two schemas. |
| External | 115 | Adaptive randomization, model-based dose finding (CRM, BOIN), externally validated algorithms | `Calculation:external` names the system. The schedule reads the recorded outcome, such as the assigned arm. |
| Calculation | 104 | Protocol-specific or new patterns (G7.39 and others) | `Calculation:calc_v1`, a reviewed program with tests, or an `OpenItem` that blocks |

An entry can belong to more than one layer. For example, "Missed Visit With Corrected Completion Status" is a definition (the missed-visit policy) and a record (the correction).

## The schema in one page

A v3 document is one protocol revision. Every collection is keyed by id, so rules can refer to anything by name.

| Collection | Holds | Entries that use it |
|---|---|---:|
| `protocol`, `revision`, `documents`, `evidence` | Identity, version, approval hash, source PDF, and verbatim quotes with page, table, row, column and footnote | all |
| `coverage` | One line per checklist topic (53 topics: windows, cycles, washout, pregnancy, SAE reporting, ...): captured, verified absent, unreviewed, unreadable or conflict | all |
| `calendars`, `conventions` | Time zone basis (participant or site local), non-working days, holidays, daylight-saving handling; how Day N and Week N count from each anchor | 326 |
| `facts` | Everything recorded that the schedule reads: events (with fields such as grade or causality), results with units, assignments, decisions (with who may make them), attributes, and site, cohort or study facts | 5,478 |
| `anchors` | Named reference times, with allowed ranges and their own day numbering | 1,151 |
| `tracks` | Arms, cohorts, periods, phases, cycles, courses, episodes, streams, substudies, regimens, drug components and crossover sequences, with entry/exit conditions, durations, repeats, numbering, branches and availability | 6,160 |
| `activities` | Visits, procedures, samples, administrations, contacts, observations, diaries, obligations and decisions, each with a `schedule` | 2,326 |
| `doses` | Dose-level ladders per drug: start level, order, below-lowest policy, intra-participant escalation | 771 |
| `rules` | Trigger, condition and actions, with which occurrences are affected, how often a rule may apply, who must authorize it, and which participants it applies to | 2,729 |
| `precedence` | Which of two rules or bounds wins when both apply, or `pending` when the protocol contradicts itself | 295 |
| `calculations` | Reviewed calc v1 programs, and external decision systems | 276 |
| `openItems` | Anything unstated, ambiguous or contradictory. A blocking item prevents approval. | 104, plus any pending value |

### Building blocks

| Part | Kinds | Catalogue need it answers |
|---|---|---|
| `Span` (a length of time) | `elapsed` (second to week, exact), `calendar` (day to year; months must state month-end handling), `business` days, `percent_of_offset`, `computed` from recorded values | "+24 hours across a clock change" (G6.21.53), "15 Jan → 15 Feb" (G1.03.08), "±10% of the interval" (G6.33.36), "interval by clearance category" (G3.09.25) |
| `Time` (a point in time) | `anchor`, `fact_time`, `occurrence_time`, `track_time`, `shift`, `choose` (earliest, latest or first available, with per-candidate conditions and a missing-candidate policy), `estimate`, `study_day`, `local_clock` (fixed or copied clock time), `calendar_date`, `align_weekday`, `weekday_in_month`, `align_business_day`, `counted_days`, `trigger_time`, `date`, `instant`, `as_of`, `candidate_time` | C3D8 (G2.15.01), "earlier of A+7 and B+14 while B is pending" (G6.25.35/48), "first Monday of every month" (G1.15.13), "same clock time as baseline" (G6.31.40), "count treatment days only" (G7.39.06) |
| `Timing` (when one occurrence may happen) | `target` + `window` (early and late both stated), `bounds` from other times (inclusive or exclusive), disjoint `ranges`, `exclude` intervals, allowed `days` with holiday adjustment, `clock` hours, `windowStatus`, `onConflict` | "Jan 1–3 or Jan 8–10" (G7.32.44), "no dosing during an interval" (G7.32.45), "before 10 AM" (G7.32.48), "more than 24 h after" (G6.22.43), "minimum exceeds maximum" (G6.22.55) |
| `Schedule` | `once`, `series` (a list of offsets: Day 1, 7, 14, 28 or PK times), `repeat`, `triggered` (exists only when a rule activates it), `booked` | |
| `Repeat` | `basis` (fixed grid, previous target, previous actual or previous end), `step`, `stages`, `count`, `until`, `stopAt`, `maxSpan`, `openEnded` + `showAhead`, `pattern` (A-B-A-C), `overrides` (first cycle longer, Cycle 3 window ±7), `align` | "first six weekly, then monthly" (G2.11.18), "W4 missed, W8 unchanged" (G5.12.32) versus "next visit from the actual one" (G5.12.33) |
| `Condition` | `all`, `any`, `not`, `at_least` (k of n), `compare`, `in`, `between`, `time_compare`, `occurrence_status`, `event_presence`, `fact_state` (known, pending, invalid, ...), `holds_for` (over a span or n consecutive assessments), `track_state` | "any two of five" (G5.29.07), "two consecutive normal CBCs" (G5.31.40), "indeterminate result" (G7.22.23) |
| `Value` | `literal`, `fact_value` (with a field such as `uln`, or the value at baseline), `metric` (count, consecutive, sum, min, max, average), `duration`, `math` (including percent change), `case`, `dose_level` | "ALT > 3 × ULN" (G5.03.24), "improvement ≥ X% from baseline" (G5.06.32), "compliance ≥ X%" (G5.14.04) |
| `Trigger` | `fact_recorded` (by occurred, confirmed, effective, recorded or awareness date), `activity_status` (including window closed), `time_reached`, `condition_became_true`, `track_event`, `first_of` | "PD or death, whichever first" (G6.25.10), "SAE awareness" (G5.17.22) |
| `Action` | `activate`, `cancel`, `change_timing`, `change_interval`, `pause` (on resume: shift, skip, unchanged, restart the cycle, continue its remaining days, or next cycle), `resume`, `track_transition` (enter, exit, switch, open, close, reopen; current or new episode), `set_anchor` (set, replace, restore), `substitute` (another activity or modality), `request_input`, `set_fact`, `dose_plan`, `combine_appointments`, `end_participation` with `keep` | G2.19.34/35/36, G7.31.55, G5.12.25, G5.21.39 |
| `EffectTarget` | An activity, track or dose; which occurrences (this one, the next n, all future, until a time, listed, every nth, matching a condition); which drug components | "Drug B only; Drug A unchanged" (G7.15.59), "omit this Day 8 dose only" (G5.32.06) |

Two rules apply throughout:

- **Rules only affect what they target.** Anything a rule does not target keeps its schedule. This is how "imaging keeps the randomization anchor" (G2.19.29) and "survival follow-up unchanged" (G6.25.55) are represented.
- **Nothing is guessed.** An unstated value is a `pending` node pointing at an open item. The schema refuses some guesses outright: a calendar month without month-end handling, a stated window with no target and no bounds, and a study-level rule that does not say which participants it applies to.

## What the catalogue added beyond the earlier designs

Everything below was missing from v2 and from the morning proposal. Counts are entries that use the part.

| Added in v3 | Entries | Example catalogue rules |
|---|---:|---|
| Tracks with `repeat`, `next` (branch, switch, return), `sequences`, `maxOccurrences`, `numbering`, `availability`, `concurrency`, `duration` min/max | 4,697 | Crossover AB/BA (G3.04), 7–14-day washout (G3.08.01), at most three screenings with new IDs (G3.24.02/34), one-way switch (G4.14.34), arm opened by amendment (G4.22.39) |
| `track_time` (cycle and period start or end) | 490 | C3D8 (G2.15.01), Period 1 completion + 14 days (G7.07.01) |
| `series` schedules | 436 | Day 1, 7, 14, 28 (G1.01.02); PK at −60, −30 and −5 minutes (G6.32.02) |
| Repeat `stages`, `overrides`, `pattern`, `align`; a count that can be pending | 630 | G2.11.18, G2.07.05, G2.09.01, G1.15.13, G1.05.03 |
| Timing `window`, `ranges`, `exclude`, `days`, `clock`, `onConflict` | 579 | G1.11.02, G7.32.44/45/47/48, G6.22.55 |
| Span `percent_of_offset` and `computed` | 19 | G6.33.36, G3.09.25, G4.13.16 (corrected gestational age), G7.10.03 |
| Time `calendar_date`, `counted_days`, `choose` with candidate conditions, `local_clock` with `clockOf` | 396 | G1.15.09, G7.39.06, G6.25.35, G6.31.40 |
| Condition `at_least`, `in`, `between`, `fact_state`, `holds_for`, `track_state` | 2,263 | G5.29.07/08, G7.22.23, G5.31.40, G3.15.03 |
| Value `case`, `dose_level`, `percent_change`; `fact_value` with `field` and `at` | 306 | G5.03.24, G5.06.32, G4.12.01 |
| Fact `subject`, `fields`, `precision`, `approvalRoles`, single or multiple occurrences | 1,076 | Partner pregnancy (G5.15.16), causality (G5.16.10), date-only versus timestamp facts (G6.33) |
| Activity `occursIn`, `order`, `alternatives`, `validity`, `combine`, `attempts`, `prep`, `subject`, `dose`, `requirement` | 1,653 | Every fourth cycle (G2.06.12), V3 after V2 (G7.32.29), CBC valid 72 h (G7.32.56), at most three contact attempts (G5.12.45), meal + 2 h (G6.33.13) |
| `doses` ladder | 771 | Intra-participant escalation prohibited (G7.19.69), at most two reductions (G5.09.44) |
| Trigger `first_of`, `track_event` | 337 | G6.25.10, G3.14.02 |
| Actions `set_anchor`, `substitute`, `set_fact`, `end_participation` with `keep`; resume modes | 697 | G7.31.55, G5.12.25, G5.21.39, G2.19.35 |
| Rule `appliesTo`, `maxApplications`, `authorization`, `effective`, `once` per episode or participant | 1,363 | "New participants only" (G4.22.41), committee-approved escalation (G7.19.33), one EOT visit for two triggers (G6.25.54) |
| `calculations` (calc v1 or external) and `Design.allocation` | 322 | Response-adaptive randomization (G7.18.11), G7.39 discovery entries |
| `coverage` topics checklist | all | Makes "the protocol has no pregnancy section" different from "nobody looked" |
| Participant record schema | 326 | Corrections (G7.31.04), date known but time unknown (G6.17.60), device versus manual source (G6.33.59), replacement visit (G5.12.60), deviation (G5.11.63) |

## Pipeline: PDF to v3

A new pipeline in [backend/app/protocol_v3/](../backend/app/protocol_v3/) fills v3 directly. It is separate from the kit pipeline, has no converter to the kit model, and nothing in the app calls it yet.

1. **`parse.py`** turns the PDF into markdown with LlamaParse (agentic tier, tables as markdown, continued tables merged). `<!-- Page N -->` marks the start of each page. It needs `LLAMA_CLOUD_API_KEY`.
2. **`pipeline.py`** makes four model calls, in order:
   - frame: protocol, calendars, conventions, tracks, anchors, facts;
   - activities;
   - rules, doses and precedence;
   - coverage.

   Each prompt starts with the same protocol text and schema, so the provider can cache them, and ends with that stage's task ([prompts.py](../backend/app/protocol_v3/prompts.py)).
3. **Every reply is checked before the next stage:**
   - each item is valid against its schema definition;
   - every id it uses exists, or a later stage owns it;
   - every quote is found in the page text after markdown is stripped, and the page number is corrected if the quote is on another page.

   Problems go back to the model with the previous reply, up to `PROTOCOL_V3_MAX_REPAIRS` times (2 by default).
4. **What still does not fit** is left out of the document and replaced by a blocking open item. The model's version stays in `report.json`.
   - Ids that no stage defined are resolved at the end: dead evidence links are pruned, and other items are left out with an open item.
   - Topics the model did not report are saved as `unreviewed`.
   - The finished document is validated against the whole schema.

Run it from `backend/`:

```powershell
python -m app.protocol_v3 path\to\protocol.pdf --out runs\NCT123
python -m app.protocol_v3 path\to\protocol.pdf --out runs\NCT123 --replay runs\NCT123\calls   # rerun the checks without the model
```

It writes these files:

- `protocol.md`: reused on the next run unless you pass `--reparse`.
- `protocol.v3.json`.
- `report.json`: per-stage problems, what was left out, quote checks, coverage states, validity.
- `calls/`: every prompt, without the protocol text, and every reply.

The model is `PROTOCOL_V3_MODEL`, else `KIT_EXTRACTION_MODEL`, using the same OpenAI client and key as the kit. Tests with a scripted model: `tests/test_protocol_v3_pipeline.py`. It has not yet been run against a real protocol.

## The steps end to end

| Step | What it does | Status |
|---|---|---|
| 1. PDF to markdown | LlamaParse, with page markers (`parse.py`) | Built |
| 2. Markdown to v3 definition | Four checked model calls (`pipeline.py`). The output is draft structured rules (timing expressions, tracks, triggers, conditions and actions), not text. | Built; not yet run on a real protocol |
| 2b. Review and approve | A person goes through the open items, unverified quotes and coverage, then sets `revision.state` to `approved` with the content hash. | **Missing.** Nothing does this yet. The engine refuses a definition that is not approved or has blocking open items; `--draft` overrides this for testing. |
| 3. Definition and participant record to dates | Deterministic engine (`engine/`) | Built |
| 3b. AI helper at runtime | Suggests answers at decision points ("is this grade 3 neutropenia?") with the protocol quote, and explains dates from the engine's reasons. A person confirms every suggestion; it never computes a date. | Not built |

## Step 3: the schedule engine

[backend/app/protocol_v3/engine/](../backend/app/protocol_v3/engine/) turns one approved v3 definition and one participant record into that participant's dated schedule. The same inputs always give the same output, and nothing is guessed: a date that depends on something not recorded or not stated is shown as **waiting**, with what it waits for.

```python
from app.protocol_v3.engine import compute_schedule
schedule = compute_schedule(definition, participant_record, as_of="2028-03-10")
```

Or from the command line, in `backend/`:

```powershell
python -m app.protocol_v3.engine protocol.v3.json participant.json --as-of 2028-03-10 [--draft] [--out schedule.json]
```

Order of work, recomputed from scratch on every change so corrections and delays carry through:

1. Load the definition and the latest version of each record.
   - A record that supersedes another replaces it.
   - Several records with the same index are observations over time, such as an adverse event re-graded later.
2. Work out the participant's arms, periods, cycles and episodes. Sources, in order:
   - recorded entries and exits;
   - rule transitions;
   - entry conditions (from when they first held);
   - stated start timing;
   - `next` from a predecessor.

   Containers (arm, cycle, stream, ...) start with their parent. A phase without any start information waits rather than starting with its parent.
3. Resolve anchors and reference dates.
   - Dates are ranges when not exact: Day 1 "within 7 days after randomization" stays a range, and so do the dates that count from it.
   - A loop between dates is reported.
4. Generate occurrences: `once`, `series` (study-day numbering from the conventions), `repeat`, `triggered` and `booked`.
   - Repeats can count on a fixed grid, from the previous planned date, or from the previous actual date.
   - Repeats support stages, overrides, rotating templates, alignment (first Monday), until/count/maxSpan/stopAt, and showAhead for open-ended repeats.
   - Cycle entry criteria are checked before each cycle starts.
   - `occursIn` and `when` decide which occurrences exist.
5. Apply rules in date order:
   - Triggers: `fact_recorded`, `activity_status` (including "window closed"), `time_reached` (future ones are listed as upcoming checks), `condition_became_true`, `track_event`, `first_of`.
   - Limits on each rule: conditions, precedence, once/maxApplications, authorization (waits for the decision fact), and new or existing participants for study rules.
   - Actions change only what they target.
   - Then the schedule is rebuilt and the rules applied again, until nothing changes (at most 12 rounds).
6. Work out windows and limits: target and window (including a percentage of the interval), bounds from other dates (inclusive or exclusive), permitted ranges, working days with adjustment, excluded periods and clock limits. Dates that cannot satisfy every limit are flagged.
7. Lay recorded visits over the plan. A visit whose window closed with nothing recorded is `overdue`, and counts as missed for rules.
8. Give each occurrence a status and its reasons:
   - status: planned, due, overdue, waiting, on hold, cancelled, or a recorded status;
   - `waitingFor`, `onlyIf`, `why`, `changedBy` and conflicts.

   The output also lists decisions needed, upcoming checks and rules waiting for data.

**Simplified in this version:**

- The resume modes `restart_occurrence`, `continue_remaining` and `next_occurrence` currently behave like `shift`.
- `once: per_episode` counts episodes from the trigger record.
- Clock limits are shown, not enforced.
- An excluded period is flagged as a conflict, not moved around.
- Holidays from a site or country calendar are not loaded, only listed ones.
- `calc_v1` calculations are not run.
- Study-level facts must be copied into the participant record.

Tests: `tests/test_protocol_v3_engine.py` has 23 scenarios with hand-calculated dates. They cover:

- study-day numbering and an unstated numbering;
- calendar months from the 31st, and the first Monday of the month;
- cycles counted from actual starts, and a fixed grid after a missed visit;
- frequency changes, and earliest/latest of two dates;
- last actual dose + 30 days, and a toxicity hold then resume;
- two consecutive missed visits, and withdrawal with a kept follow-up;
- daylight saving, weekend adjustment, PK clock times, and next-occurrence-only rules;
- upcoming checks, loops, refusal of an unapproved definition, and determinism;
- the showcase;
- all 58 catalogue entries whose examples the audit script dates independently.

## Filling it from a PDF

These rules matter for extraction prompts. The same schema can also be the `response_format` JSON Schema, which today's `llm.py` does not use.

- Quote the source for every element (`source` → `evidence` with page and verbatim quote). An unfound quote is a review item, as today.
- Write unstated values as `pending` and add an open item. Do not use 0, null or a "usual" value.
- Fill `coverage` for every topic, including `verified_absent`.
- State day numbering once in `conventions`. Use `series` for listed days and `repeat` for "every N".
- Use `calendar` spans for dates and `elapsed` spans for clock durations ("24 hours", "30 minutes").
- Give a window as early and late together. Use `bounds` for one-sided limits ("no later than Day 14").
- Put branches on `Track.next` with conditions. Put event consequences in `rules`, targeted at the occurrences they change.
- Make anything the schema cannot hold a `Calculation:calc_v1` (reviewed program) or a blocking open item. Do not drop it.

## Today's kit model and v3 (approximate, to confirm when implementing)

| Kit model today | v3 |
|---|---|
| `anchors` start, relative, ask (`range`, `estimates`) | `anchors` with `Time` (`fact_time` for asked dates, `shift` for relative ones), `bounds`, `estimate` |
| `anchors` last_visit (`last_of`, `stop_is_last_dose`) | `occurrence_time` with `select: last` and `basis: actual_start`; a strict actual date stays pending until it is recorded |
| Visit `anchor`, `offset_days`, `window_before`/`after`, `window_stated` | Activity `schedule.once.timing`: `target` (`shift`), `window`, `windowStatus` |
| Visit `repeat` (every, count, stages, max_days, chain, overrides, adaptive) | `Repeat` (step, count, stages, maxSpan, basis `previous_actual`, overrides). Adaptive intervals use a `computed` step. |
| Visit `include_if`, `condition`, `procedures[].need`, `reuse_within_days`, `within_before`, `timepoints` | `Activity.when`, child activities (`parent`) with `requirement`, `validity`, `bounds`, `series` |
| Visit `min_gap`, `arrive_before`, `combine_with`, `prep`, `check` | `Activity.order` (minGap), `order` before with a gap, `combine`, `prep`, `Track.entry` or a rule |
| `events` (visits, `keeps_visits`, `sets_anchor`, `ends_schedule`) | `facts` (`valueType: event`) plus rules that `activate`, `set_anchor` or `end_participation` with `keep` |
| `rules` (when, if, stop_visits, stop_all, pause, set_answers, dose_changes, add/stop_procedures) | `Rule` trigger and condition; actions `cancel`, `end_participation`, `pause`, `set_fact`, `dose_plan`, `activate` |
| `measures`, `doses`, `questions`, `arms` | `facts` (quantity with `uln` field) and `doses`; `facts` asked of staff or participants; tracks of kind `arm` |
| `phases`, `study_events` | Tracks and study-scope facts, with rules where `scope: study` and `appliesTo` set |
| `pattern_rules` (with `program`) | `calculations` (`calc_v1`) |
| `open_points` | `openItems` |

## Not decided by the schema

- **Allocation algorithms and model-based dose finding.** The schema stores the outcome and names the system that decides it.
- **Automatic cross-participant milestones** ("first 100 participants reach Week 12"). These are study-scope facts recorded by the study team, as `study_events` are today.
- **Engine behaviour**: recalculation order, cycle detection, reminders and the participant calendar view. The schema makes every dependency explicit so the engine can do these, but they are not stored.
- **Exact evaluation semantics.** These still need an engine specification before code: the run that `metric: consecutive` counts, which gap a `stages[].fromIndex` step applies to (the gap that ends at that occurrence), and per-occurrence gating by `Track.entry` on a repeating track.

## Reproduce

```powershell
python -X utf8 backend/scripts/kit_catalogue_schema_v3.py C:/Users/hp/AppData/Local/Temp/mtb-shared-6b065f5f-messages.json docs/audits/kit-catalogue-schema-v3-coverage-2026-11-25.csv
```

The source can be the saved shared-conversation HTML or the extracted messages JSON; both are in the user's temp folder today. The script validates both schemas, all 212 examples, both showcase documents and their id references, and that every named part exists. It then writes the CSV and prints a summary.

## Family table

One line per Level 2 family: the hand-written mapping the script uses, and how many entries the family has. The CSV adds the parts found from each entry's own text.

| Family | Name | Entries | Schema parts |
|---|---|---:|---|
| G1.01 | Fixed-Day Schedule | 22 | `Schedule:series`, `Time:study_day`, `Conventions.dayNumbering` |
| G1.02 | Fixed-Week Schedule | 22 | `Schedule:series`, `Span:calendar`, `DayNumbering.anchorWeek` |
| G1.03 | Fixed-Month Schedule | 26 | `Schedule:series`, `Span:calendar` |
| G1.04 | Mixed Day/Week/Month Schedule | 22 | `Schedule:series`, `Span:calendar` |
| G1.05 | Equal-Interval Schedule | 24 | `Schedule:repeat`, `Repeat.step` |
| G1.06 | Unequal-Interval Schedule | 22 | `Schedule:series` |
| G1.07 | Screening-Anchored Schedule | 24 | `Anchor`, `Time:anchor`, `Time:shift` |
| G1.08 | Randomization-Anchored Schedule | 24 | `Anchor`, `Time:anchor`, `Time:shift` |
| G1.09 | Treatment-Start-Anchored Schedule | 26 | `Anchor`, `Time:occurrence_time`, `Time:shift` |
| G1.10 | Symmetrical Visit Window | 30 | `Timing.window`, `Window` |
| G1.11 | Asymmetrical Visit Window | 30 | `Timing.window`, `Window` |
| G1.12 | Variable Visit Windows | 28 | `Timing.window`, `Schedule:series`, `Repeat.overrides` |
| G1.13 | One-Sided Visit Window | 26 | `Timing.bounds`, `Bound` |
| G1.14 | Same-Day/Multi-Assessment Schedule | 32 | `Activity.parent`, `Activity.order` |
| G1.15 | Fixed Calendar-Date Schedule | 26 | `Time:date`, `Time:calendar_date`, `Time:weekday_in_month`, `Repeat.align`, `Timing.days` |
| G1.16 | Fixed Schedule With Optional Visits | 32 | `Activity.requirement`, `Schedule:triggered` |
| G2.01 | Fixed-Length Cycle Schedule | 36 | `Track.repeat`, `Repeat.step` |
| G2.02 | Variable-Length Cycle Schedule | 36 | `Repeat.stages`, `Repeat.overrides` |
| G2.03 | Fixed Number of Cycles | 32 | `Repeat.count`, `Track.maxOccurrences` |
| G2.04 | Indefinite Cycle Schedule | 40 | `Repeat.openEnded`, `Repeat.until`, `Repeat.showAhead` |
| G2.05 | Different Visits Within a Cycle | 38 | `Time:track_time`, `Activity.track` |
| G2.06 | Cycle-Specific Activities | 40 | `Activity.occursIn`, `OccurrenceSet` |
| G2.07 | First-Cycle Special Schedule | 34 | `Repeat.overrides`, `Activity.occursIn` |
| G2.08 | Last-Cycle Special Schedule | 34 | `Activity.occursIn`, `Trigger:track_event` |
| G2.09 | Alternating Cycle Schedule | 36 | `Repeat.pattern` |
| G2.10 | Nested Repeating Schedule | 38 | `Schedule:repeat`, `Time:track_time`, `Repeat.count` |
| G2.11 | Changing Visit Frequency | 38 | `Repeat.stages` |
| G2.12 | Fixed Long-Term Repetition | 38 | `Repeat.count`, `Repeat.maxSpan` |
| G2.13 | Repeating Until Clinical Event | 40 | `Repeat.until`, `Condition:event_presence` |
| G2.14 | Repeating Until Maximum Duration | 42 | `Repeat.maxSpan`, `Repeat.stopAt`, `Trigger:first_of` |
| G2.15 | Cycle-Start-Anchored Schedule | 34 | `Time:track_time` |
| G2.16 | Previous-Cycle-Anchored Schedule | 34 | `Repeat.basis` |
| G2.17 | Cycle With Visit Windows | 36 | `Timing.window`, `Repeat.overrides` |
| G2.18 | Cycle With Scheduled Rest Period | 36 | `Track.duration`, `Repeat.count` |
| G2.19 | Cycle With Delayed Restart | 40 | `Track.entry`, `Action:pause`, `Condition:holds_for` |
| G2.20 | Independent Repeating Assessments | 44 | `Activity.track`, `Schedule:repeat`, `Track.concurrency` |
| G3.01 | Two-Period Schedule | 40 | `Track.order`, `Track.next`, `Track.duration` |
| G3.02 | Three-Period Schedule | 42 | `Track.order`, `Track.next`, `Track.duration` |
| G3.03 | Multiple-Period Schedule | 46 | `Track.order`, `Track.next`, `Track.duration` |
| G3.04 | Two-Treatment Crossover | 48 | `Track.sequences`, `Track.sequenceFact` |
| G3.05 | Multiple-Treatment Crossover | 46 | `Track.sequences`, `Track.sequenceFact` |
| G3.06 | Replicate Crossover | 40 | `Track.sequences`, `Track.sequenceFact` |
| G3.07 | Fixed Washout Period | 38 | `Track.duration` |
| G3.08 | Variable Washout Period | 38 | `Track.duration` |
| G3.09 | Minimum Washout Period | 36 | `Track.duration`, `Bound`, `Activity.order` |
| G3.10 | Condition-Based Washout | 42 | `Track.exit`, `Condition:all` |
| G3.11 | Run-in Period Schedule | 46 | `Track.next`, `Track.duration` |
| G3.12 | Placebo Run-in Schedule | 40 | `Track.next`, `Track.visibility` |
| G3.13 | Active-Treatment Run-in | 46 | `Track.next`, `Activity.dose` |
| G3.14 | Dose-Titration Period | 62 | `Dose`, `Action:dose_plan`, `Repeat.stages` |
| G3.15 | Stabilization Period | 46 | `Track.exit`, `Condition:holds_for` |
| G3.16 | Treatment-to-Maintenance Transition | 48 | `Track.next`, `Trigger:track_event` |
| G3.17 | Induction/Consolidation Schedule | 48 | `Track.next`, `Track.order` |
| G3.18 | Treatment-to-Follow-up Transition | 50 | `Track.next`, `Time:occurrence_time` |
| G3.19 | Open-Label Extension | 50 | `Track.next`, `Track.entry` |
| G3.20 | Period-Specific Visit Schedules | 48 | `Activity.track`, `Schedule:repeat` |
| G3.21 | Period Transition Based on Fixed Time | 40 | `Track.start`, `Time:study_day` |
| G3.22 | Period Transition Based on Actual Event | 46 | `Track.start`, `Time:fact_time` |
| G3.23 | Conditional Period Transition | 62 | `Track.next`, `Track.entry` |
| G3.24 | Re-Screening/Re-Entry Schedule | 58 | `Track.maxOccurrences`, `Track.numbering`, `Action:track_transition` |
| G4.01 | Single-Arm Single-Pathway | 40 | `Track`, `Track.entry` |
| G4.02 | Two-Arm Identical Schedule | 40 | `Track.entry`, `Fact` |
| G4.03 | Two-Arm Different Schedule | 50 | `Activity.track`, `Track.entry` |
| G4.04 | Multiple-Arm Identical Schedule | 40 | `Activity.track`, `Track.entry` |
| G4.05 | Multiple-Arm Different Schedules | 54 | `Activity.track`, `Track.entry` |
| G4.06 | Randomization-Based Pathway | 54 | `Design.allocation`, `Fact`, `Track.entry` |
| G4.07 | Investigator-Selected Treatment | 52 | `Fact.captureRoles`, `Track.entry` |
| G4.08 | Assessment-Based Treatment Selection | 60 | `Condition:in`, `Value:case`, `Track.entry` |
| G4.09 | Biomarker-Stratified Pathway | 58 | `Fact.choices`, `Track.entry` |
| G4.10 | Disease-Severity-Based Pathway | 58 | `Fact.choices`, `Track.entry` |
| G4.11 | Cohort-Specific Schedule | 52 | `Track.entry`, `Track.availability` |
| G4.12 | Dose-Level-Specific Schedule | 52 | `Dose`, `Dose.levels`, `Track.entry` |
| G4.13 | Age-Group-Specific Schedule | 50 | `Value:duration`, `Track.entry` |
| G4.14 | Treatment Switching | 58 | `Track.next`, `Action:track_transition` |
| G4.15 | Rescue-Treatment Pathway | 52 | `Track.next`, `Rule`, `Action:track_transition` |
| G4.16 | Re-Treatment Pathway | 56 | `Track.maxOccurrences`, `Track.numbering` |
| G4.17 | Treatment Escalation Pathway | 56 | `Track.next`, `Rule` |
| G4.18 | Treatment De-escalation Pathway | 54 | `Track.next`, `Action:dose_plan` |
| G4.19 | Response-Based Pathway | 66 | `Track.next`, `Fact` |
| G4.20 | Multiple Regimens Within One Arm | 64 | `Track.parent`, `Fact.captureRoles` |
| G4.21 | Substudy/Nested-Study Pathway | 58 | `Track.concurrency`, `Track.entry` |
| G4.22 | Platform-Trial Pathway | 60 | `Track.availability`, `Rule.appliesTo`, `Design.masterProtocol` |
| G4.23 | Basket/Umbrella Subgroup Pathway | 58 | `Track.entry`, `Design.masterProtocol` |
| G4.24 | Participant Reassignment Pathway | 58 | `Action:track_transition`, `Calculation:external` |
| G4.25 | Multiple Simultaneous Pathways | 64 | `Track.concurrency` |
| G5.01 | Eligibility-Dependent | 66 | `Track.entry`, `Condition:all` |
| G5.02 | Screening Result-Dependent | 60 | `Rule`, `Action:activate` |
| G5.03 | Laboratory Result-Dependent | 68 | `Condition:compare`, `Value:fact_value` |
| G5.04 | Safety Assessment-Dependent | 66 | `Rule`, `Action:activate` |
| G5.05 | Toxicity-Grade-Dependent | 78 | `Fact.fields`, `Rule`, `Action:pause` |
| G5.06 | Treatment Response-Dependent | 70 | `Fact`, `Condition:in`, `Value:math` |
| G5.07 | Disease Progression-Dependent | 66 | `Trigger:fact_recorded`, `Action:track_transition` |
| G5.08 | Dose Hold-Dependent | 68 | `Action:pause`, `Action:dose_plan` |
| G5.09 | Dose Reduction-Dependent | 60 | `Action:dose_plan`, `Dose.levels`, `Rule.maxApplications` |
| G5.10 | Dose Escalation-Dependent | 64 | `Action:dose_plan`, `Dose.intraParticipantEscalation` |
| G5.11 | Dose Delay-Dependent | 64 | `Action:pause`, `Action:change_timing` |
| G5.12 | Missed Visit-Dependent | 60 | `Trigger:activity_status`, `Repeat.basis`, `Action:substitute`, `Value:metric` |
| G5.13 | Missed Dose-Dependent | 60 | `Condition:occurrence_status`, `Activity.when` |
| G5.14 | Treatment Compliance-Dependent | 66 | `Value:metric`, `Fact` |
| G5.15 | Pregnancy-Dependent | 76 | `Fact.subject`, `Trigger:fact_recorded`, `Action:activate` |
| G5.16 | Adverse Event-Dependent | 68 | `Fact.fields`, `Rule` |
| G5.17 | Serious Adverse Event-Dependent | 66 | `Fact.fields`, `Rule`, `Activity.attempts` |
| G5.18 | Investigator Decision-Dependent | 62 | `Fact`, `Activity.requirement` |
| G5.19 | Sponsor/Medical Monitor Decision | 58 | `Rule.authorization` |
| G5.20 | Independent Committee Decision | 64 | `Rule.authorization`, `Fact.scope` |
| G5.21 | Participant Withdrawal-Dependent | 60 | `Action:end_participation`, `Fact` |
| G5.22 | Treatment Discontinuation-Dependent | 66 | `Action:track_transition`, `Trigger:fact_recorded` |
| G5.23 | Study Discontinuation-Dependent | 60 | `Action:end_participation` |
| G5.24 | Disease Relapse-Dependent | 66 | `Trigger:fact_recorded`, `Action:track_transition` |
| G5.25 | Hospitalization-Dependent | 74 | `Fact`, `Action:pause`, `Activity.modality` |
| G5.26 | Concomitant Medication-Dependent | 64 | `Fact`, `Condition:event_presence` |
| G5.27 | Conditional Optional Procedure | 56 | `Activity.requirement`, `Activity.when` |
| G5.28 | Multiple Combined Conditions | 60 | `Condition:all` |
| G5.29 | Alternative Condition (OR) | 54 | `Condition:any`, `Condition:at_least` |
| G5.30 | Nested Conditions | 66 | `Condition:all`, `Rule.condition` |
| G5.31 | Conditional Repetition | 68 | `Repeat.until`, `Condition:holds_for` |
| G5.32 | Conditional Omission | 62 | `Activity.when`, `Action:cancel` |
| G5.33 | Conditional Rescheduling | 66 | `Action:change_timing`, `Action:pause` |
| G5.34 | Conditional Pathway Termination | 68 | `Action:cancel`, `Action:track_transition`, `Trigger:first_of` |
| G5.35 | Conditional Re-Entry | 72 | `Track.next`, `Action:resume` |
| G6.01 | Screening Event-Anchored | 48 | `Time:fact_time`, `Time:occurrence_time` |
| G6.02 | Randomization Event-Anchored | 52 | `Time:fact_time` |
| G6.03 | First-Dose-Anchored | 56 | `Time:occurrence_time` |
| G6.04 | Last-Dose-Anchored | 58 | `Time:occurrence_time`, `Time:estimate` |
| G6.05 | Actual-Dose-Anchored | 64 | `Time:occurrence_time` |
| G6.06 | Previous-Visit-Anchored | 54 | `Time:occurrence_time`, `Repeat.basis` |
| G6.07 | Previous-Procedure-Anchored | 58 | `Time:occurrence_time` |
| G6.08 | Surgery-Anchored | 62 | `Fact`, `Time:fact_time`, `Anchor.numbering` |
| G6.09 | Transplant-Anchored | 64 | `Fact`, `Time:fact_time`, `Anchor.numbering` |
| G6.10 | Infusion-Anchored | 68 | `Time:occurrence_time`, `Schedule:series` |
| G6.11 | Vaccination-Anchored | 62 | `Time:occurrence_time` |
| G6.12 | Device Implantation-Anchored | 64 | `Time:fact_time` |
| G6.13 | Device Removal-Anchored | 58 | `Time:fact_time` |
| G6.14 | Clinical Event-Anchored | 66 | `Time:fact_time` |
| G6.15 | Adverse Event-Anchored | 64 | `Time:fact_time`, `Schedule:triggered` |
| G6.16 | Hospital Admission-Anchored | 62 | `Time:fact_time` |
| G6.17 | Hospital Discharge-Anchored | 62 | `Time:fact_time` |
| G6.18 | Treatment Discontinuation-Anchored | 60 | `Time:fact_time` |
| G6.19 | Disease Progression-Anchored | 66 | `Time:fact_time` |
| G6.20 | Response Confirmation-Anchored | 66 | `Time:fact_time` |
| G6.21 | Event With Fixed Offset | 60 | `Time:shift`, `Span:elapsed` |
| G6.22 | Event With Time Window | 64 | `Timing.bounds`, `Bound` |
| G6.23 | Event With Minimum Interval | 56 | `Bound` |
| G6.24 | Multiple-Event-Anchored | 66 | `Anchor`, `Time:fact_time` |
| G6.25 | Earliest-Event-Anchored | 58 | `Time:choose` |
| G6.26 | Latest-Event-Anchored | 58 | `Time:choose` |
| G6.27 | Event-Triggered Repetition | 68 | `Schedule:triggered`, `Repeat.until`, `Action:activate` |
| G6.28 | Event-Triggered Schedule Reset | 70 | `Action:set_anchor` |
| G6.29 | Event-Triggered Schedule Termination | 68 | `Action:cancel`, `Trigger:fact_recorded` |
| G6.30 | Unscheduled Event-Triggered Visit | 72 | `Schedule:triggered`, `Activity.requirement` |
| G6.31 | Time-of-Day-Based Schedule | 68 | `Time:local_clock`, `Calendar.timezone`, `Timing.clock` |
| G6.32 | Relative-to-Procedure Sampling | 76 | `Schedule:series`, `Time:occurrence_time` |
| G6.33 | Actual-Time-Dependent Schedule | 68 | `Span:elapsed`, `Time:occurrence_time`, `Fact.precision` |
| G7.01 | Fixed + Window-Based | 60 | `Timing.window`, `Timing.bounds` |
| G7.02 | Cycle + Window-Based | 66 | `Time:track_time`, `Timing.window`, `Repeat.overrides` |
| G7.03 | Cycle + Conditional | 70 | `Track.entry`, `Rule`, `Repeat.until` |
| G7.04 | Cycle + Event-Based | 68 | `Schedule:triggered`, `Rule` |
| G7.05 | Cycle + Multiple Anchors | 70 | `Anchor`, `Time:track_time` |
| G7.06 | Period + Conditional | 72 | `Track.next` |
| G7.07 | Period + Event-Based | 74 | `Track.start`, `Time:fact_time` |
| G7.08 | Multi-Arm + Different Cycles | 70 | `Track.repeat`, `Track.entry` |
| G7.09 | Multi-Arm + Conditional | 72 | `Rule.appliesWhen`, `Condition:track_state` |
| G7.10 | Multi-Arm + Event-Based | 70 | `Rule.appliesWhen`, `Schedule:triggered` |
| G7.11 | Multi-Arm + Treatment Switching | 76 | `Track.next`, `Action:track_transition` |
| G7.12 | Multi-Arm + Regimen Selection | 78 | `Fact`, `Track.entry` |
| G7.13 | Multi-Arm + Response Assessment | 74 | `Track.next`, `Fact` |
| G7.14 | Cycle + Dose Modification | 80 | `Action:dose_plan`, `Dose` |
| G7.15 | Cycle + Dose Delay + Recalculation | 78 | `Action:pause`, `Repeat.basis` |
| G7.16 | Cycle + Treatment Interruption | 82 | `Action:pause`, `Action:resume` |
| G7.17 | Response-Adaptive Treatment Pathway | 90 | `Track.next`, `Rule` |
| G7.18 | Adaptive Randomization Schedule | 70 | `Calculation:external`, `Design.allocation` |
| G7.19 | Dose-Escalation Cohort Schedule | 80 | `Dose`, `Rule.authorization`, `Rule.appliesTo`, `Fact.scope` |
| G7.20 | Dose De-escalation/Re-escalation | 78 | `Action:dose_plan`, `Dose.levels` |
| G7.21 | Basket Trial Schedule | 68 | `Track.entry`, `Track.availability` |
| G7.22 | Umbrella Trial Schedule | 72 | `Track.entry` |
| G7.23 | Platform Trial Schedule | 82 | `Track.availability`, `Rule.appliesTo` |
| G7.24 | Master Protocol With Substudies | 74 | `Track.concurrency`, `Track.entry` |
| G7.25 | Multiple Simultaneous Schedules | 80 | `Track.concurrency`, `Activity.combine` |
| G7.26 | Treatment + Safety Follow-up Overlap | 72 | `Track.concurrency`, `Action:end_participation` |
| G7.27 | Treatment + Survival Follow-up | 76 | `Track.next`, `Schedule:repeat` |
| G7.28 | Treatment Switching + Follow-up | 82 | `Track.next`, `Rule` |
| G7.29 | Nested Conditional Pathways | 80 | `Condition:all`, `Rule.condition` |
| G7.30 | Multiple Independent Repetitions | 78 | `Schedule:repeat`, `Activity.track` |
| G7.31 | Dynamic Anchor Recalculation | 82 | `Action:set_anchor` |
| G7.32 | Complex Visit Window Interaction | 84 | `Timing.bounds`, `Timing.ranges`, `Timing.exclude`, `Precedence`, `Activity.order` |
| G7.33 | Conditional Repetition + Termination | 80 | `Repeat.until`, `Trigger:first_of` |
| G7.34 | Re-Screening + Re-Randomization | 80 | `Track.maxOccurrences`, `Action:track_transition` |
| G7.35 | Re-Treatment After Discontinuation | 78 | `Track.maxOccurrences`, `Track.numbering` |
| G7.36 | Multiple Treatment Sequences | 80 | `Track.sequences`, `Track.next` |
| G7.37 | Event-Driven Branching + Cycles | 80 | `Rule`, `Action:track_transition`, `Track.repeat` |
| G7.38 | Multiple Interacting Complexities | 100 | `Precedence`, `Rule` |
| G7.39 | Unclassified/New Scheduling Pattern | 66 | `Calculation:calc_v1`, `OpenItem` |
