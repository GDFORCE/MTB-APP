# Executable rules from the Condition Inventory — design (Issues 5–10)

27 November 2026. Response to the [requirement](protocol-v3-executable-rules-requirement-2026-11-27.md).
**Status: approved with decisions** ([approval](protocol-v3-executable-rules-approval-2026-11-27.md)). **Phases 1–2
are built** (`backend/app/protocol_v3/rulegen/`, 27 November; no paid calls). What was built, what was added
while building and the test results are in the [build record](protocol-v3-executable-rules-build-record-2026-11-27.md).
Phase 3 and every paid call still need explicit approval.

## 0. Approved decisions (27 November 2026)

| Topic | Decision | How the design applies it |
|---|---|---|
| Existing system | Preserve everything that works; reuse the schema, input types, operators, triggers, actions and timing; no engine, database or app changes without separate approval | New code only in `app/protocol_v3/rulegen/`. The v3 schema and engine are unchanged. Before and after the build: 75 v3 tests, and the S‑103 engine probes (96/105, all 9 failures from the two known engine gaps) |
| App support for generated inputs | Confirm the frontend and backend can show, record and evaluate them; name limitations instead of generating unusable inputs | **Finding:** the app does not use the v3 engine yet; no route or screen reads v3 definitions or facts. v3 inputs are consumed today only by the backend engine through the participant record (`kit-participant-record-v3`). The stage therefore checks every generated input against the record format and runs the engine on a record that fills them; it does not claim staff can enter them in the app. Connecting v3 to the app is a separate change for your approval |
| 25 November visit schedule | Reuse it, but reconcile it against the new protocol text and the inventory; regenerate only missing or wrong parts, and only when paid generation is approved | Section 3.6: a deterministic reconciliation report, followed by targeted patches through the normal correction mechanism. The old 21 rules are not reused (8 cannot fire); their activities, facts, tracks and anchors are |
| Inventory | The completed, consolidated inventory is the starting point; finishing it (about $0.25) still needs your go-ahead | The stage reads `inventory.json` as it is and records whether it is complete (`run.complete`). R23, the 4 missing links and the incomplete review stay visible in the reports |
| Groups | Run in order; about 15 as a guideline, not a limit; group by logical relationships | Section 3.1: groups follow inventory links and shared passages within a section, closing a group at about 15–20 conditions. A **global integrity check** over all groups runs after the last one |
| Corrections | At most **2 rounds**; **no dollar cap**; no call when there are no problems; never retry an unsupported operation; correction cost recorded separately | Section 3.4 |
| Protocol context | Inventory first, original text when needed, no new retrieval system | Each group request carries the full text of the pages its quotations come from. A correction can add pages, by page number only |
| Cost | Clarify the $2.5; give the Issues 1–10 total | Section 5 (built `--plan`: $2.69 for NCT01852942, reasoning included) |

The Issues 1–3 work is committed separately (`3252e86`). The inventory's open points stay visible:
- the run is incomplete (two reviews and consolidation missing, duplicates not merged);
- R23 is missing; 4 of 18 links are missing;
- the reference set is not yet reviewed.

## 1. What already exists (questions 1, 2, 10)

| Need in the requirement | Already in the code | Where |
|---|---|---|
| Inputs of every listed type | v3 **facts**:<br>- value types `boolean`, `choice`, `number`, `quantity` (with unit), `date`, `instant`, `event` (with fields), `text`, `decision`;<br>- scope `participant`, `site`, `cohort`, `arm` or `study`;<br>- `occurrences` for repeated records;<br>- `capture`: staff, participant, device, external, derived;<br>- `captureRoles` and `approvalRoles` for decisions;<br>- `derivedBy` (calculations) and `visibility` | `docs/schemas/kit-protocol-schedule-v3.schema.json` |
| Executable rules | v3 **rules**:<br>- triggers: `fact_recorded`, `activity_status`, `time_reached`, `condition_became_true`, `track_event`, `first_of`;<br>- 15 condition kinds: and, or, not, at least, compare, in, between, time compare, occurrence status, event presence, fact state, holds for, track state, …;<br>- 14 action kinds: activate, cancel, change timing or interval, pause, resume, track transition, set anchor, substitute, request input, set fact, dose plan, combine appointments, end participation;<br>- `appliesWhen`, `appliesTo`, `authorization`, `once`, `maxApplications` | same schema |
| An engine that runs them | **All** of those trigger, condition and action kinds are executed. Unknown information yields "waiting, needs X", never "false" (requirement 7's "pending is not negative") | `app/protocol_v3/engine/` (`rules.py`, `evaluate.py`, `build.py`) |
| Event-only visits and tasks | Activities with schedule `triggered`, timed from the trigger | schema `Schedule` |
| Timing | Covers the whole temporal list of requirement 9:<br>- spans: `elapsed` (hours, minutes), `calendar` (day, week, month, year, with a rule for the 31st), `business`, `percent_of_offset`, `computed`;<br>- windows early and late with inclusivity;<br>- `repeat` with planned or actual basis, count or until, stages, interval limits;<br>- `series`, `bounds`;<br>- anchors from facts or from planned or actual occurrences.<br>Four weeks (28 days) and one calendar month are different units | schema `Span`, `Timing`, `Repeat`, `Window`, `Anchor` |
| Reference checks and repair loop | Per-item schema validation, unresolved ids, quotation checks, problems sent back up to N times | `checks.py`, `pipeline.py` (the repair loop pattern) |
| Calls, caching, cost | Explicit cached prefix, saved replies reused, `--plan`, usage and cost per call, spending report | `conditions/client.py`, `usage.py`, `run.py` |
| A worked example | The hand-built S‑103 draft:<br>- 65 facts: 25 events, 20 booleans, 12 date-times, 7 dates;<br>- 25 rules, all started by a recorded fact, with `request_input` where staff decide;<br>- 11 triggered activities;<br>- 96/105 engine probes passed | `.tmp/s103-offline-v3/` |

**Visit definitions:** the v3 pipeline's first two stages (frame and activities) already produce tracks, anchors,
facts and the regular visit and activity schedule. For NCT01852942 a definition from 25 November exists, with
36 facts, 15 tracks, 4 anchors and 70 activities.

**Inventory (NCT01852942):**
- 394 conditions, holding 643 actions;
- 38 alternatives, holding 43 more actions;
- 24 exceptions;
- 333 actions with a stated timing.

## 2. Why rules stayed pending (question 3)

All 8 stalled rules of the earlier run hold a `pending` placeholder in their `condition`, or in `appliesWhen` for
one of them. The model wrote that placeholder because no input existed to express the check:
- an investigator decision ("reduce or stop");
- which agent a toxicity is attributed to;
- whether an event is reportable;
- an authorized study halt.

The engine treats a placeholder as "waiting for an open item" forever.

The 3 event-only activities had no rule naming them: suspected-pregnancy test, unscheduled visit and post-study
reporting.

So the fix is to **generate the missing input and bind the rule to it**, and **reject placeholders inside
executable rules**. The engine needs no change for this.

## 3. The design (questions 4–9, 12)

A new package `app/protocol_v3/rulegen/`, run as `python -m app.protocol_v3.rulegen <step-1 folder>`. It reuses
`conditions/` for the client, caching, usage, saved replies and plan mode, and `checks.py` and the engine for
validation.

```
inventory.json + base definition (frame and activities) + pages.json
  │
  1 Program: stable ids, groups, engine capability list ............................ no AI
  2 AI, one call per group: the group's inputs, rules, event-only tasks and a disposition for every
    action, branch and exception ........................................................ combined
  3 Program: deterministic checks → problem list ...................................... no AI
  4 AI, batched: targeted corrections for the problems only → program validates and merges, rechecks
    (at most 2 rounds, cost cap)
  5 Program: definition, input registry, traceability, reports ........................ no AI
```

### 3.1 Stable ids and groups (program)

**Ids:**
- conditions keep their `C###`;
- actions become `C###.A##`;
- alternatives become `C###.B##`, with their actions `C###.B##.A##`;
- exceptions become `C###.X##`.

Ids are assigned in inventory order and never change once given. Conditions merged as duplicates are carried as
"same requirement as C###".

**Groups:**
- **What a group is:** consecutive conditions of one inventory section, at most about 15. A section larger than
  that is split in order.
- **Run in order:** groups run **one after another** in document order. Each sees the input registry built so far,
  so the same information is not asked for twice; for example, one treatment-discontinuation event is reused by
  every rule that needs it.
- **Linked conditions:** conditions linked to a group from other sections come along as read-only context, with
  what was already generated for them.
- **Why not in parallel:** parallel groups would each invent their own inputs and need an extra AI merge. Running
  in order keeps it simpler and cheaper. About 27 groups for NCT01852942, roughly 25–30 minutes, once per
  protocol template.

### 3.2 One combined request per group (question 6: yes, combined)

Inputs and rules are generated in the **same request**: the input exists only because a rule needs it, and
generating both together keeps types, fields and ids consistent with one call instead of two.

**Shared prefix** (explicit cache breakpoint, identical for every group and correction call of a run):
- instructions;
- the rule-language guide, with schema excerpts and short examples;
- the **engine capability list**, derived by the program from the schema and engine, so the model only uses
  operations that run;
- the base definition in compact form (facts with types and fields, tracks, anchors, activities with ids,
  labels and schedule kinds).

**Varying part (uncached):**
- the group's inventory entries, with their ids, timings, alternatives, exceptions and **verified quotations**;
- the exact text of the pages those quotations come from;
- the registry delta from earlier groups.

The complete protocol is **not** resent; the inventory already holds the interpretation (requirement 2 and 12).
A correction may ask for more pages, and the program supplies them.

**The reply** (compact JSON):
- **new facts:** inputs with type, fields, scope, capture and roles; `requestedBy` gives the condition ids;
  `whenMissing` is either `wait` (the rule waits and is listed as waiting) or `ask` (the rule raises
  `request_input`);
- **new triggered activities** (event-only visits and tasks);
- **patches to existing activities**, limited to `when`, `schedule` timing and window, `occursIn`;
- **rules:** each carries `implements` with the action, branch or exception ids it covers;
- **a disposition for every id of the group:**
  - `rule`, `visit_applicability`, `activity_applicability`, `timing`, `workflow`, `reporting_task` or
    `manual_decision`, each naming the generated objects;
  - `not_scheduling` (with justification), `same_as` (C###), `unsupported` (naming the capability) or
    `unresolved` (with a reason).

`implements` and `requestedBy` are moved by the program into the traceability file. The v3 schema and engine are
not changed.

### 3.3 Deterministic checks (program; questions 5, 7, 8, 10)

Every check produces problems with:
- a category;
- the affected object;
- the source ids;
- the evidence quotation ids;
- the current implementation;
- what is missing;
- the relevant capability.

| Check | Catches |
|---|---|
| Schema validity per item; unresolved ids (reusing `checks.py`) | Undefined inputs, activities or anchors; invalid shapes |
| No `pending` node inside a rule's trigger, condition, `appliesWhen` or actions | Permanently pending rules (Issue 5) |
| Operator matches input type (`compare` and `between` need number, quantity or date; `in` needs choice; event fields exist in `fields`) | Type mismatches |
| Every input used by a rule can be recorded (`capture` set, roles for decisions) or derived (`derivedBy` exists); scope fits the rule's scope | Unrecordable inputs |
| Every triggered activity is the target of an `activate` or `substitute` in a rule whose trigger is reachable (its fact can be recorded, or its activity or time exists) | Event-only items without a trigger (Issue 6) |
| Every action, branch and exception id has a disposition; dispositions name existing objects; a rule claimed for an action has at least one action of a supported kind and its required parameters | Missing actions and branches (Issues 7, 8), false mappings (Issue 9) |
| Where an id's inventory timing states a number and unit ("within 2 weeks", "every 3 months", "±7 days"), the implementing object has a span or window, and its unit kind agrees (calendar month vs days or weeks, hours vs days) | Missing windows, months mistaken for 28 days (Issue 10) |
| Duplicate inputs (same type and same normalized name and fields) and duplicate rules (same trigger, condition and actions) | Duplicates, including ones introduced by corrections |
| Engine smoke run: `compute_schedule` on an empty participant record in draft mode completes | Definitions the engine cannot load |

Checks prove structure, not clinical meaning. Functional checks with patient scenarios belong to the next stage,
as the requirement says.

### 3.4 One targeted correction mechanism (question 8)

**Who gets corrected:**
- problems are batched by group, about 10 per request, and related ones together;
- one shared correction task in the same cached prefix handles every category (missing input, binding, trigger,
  action, branch, exception, mapping, timing, invalid reference, unsupported operation);
- the request carries only the affected objects, the source entries with their quotations, the relevant registry
  part and the problem list.

**The reply:**
- returns **patches**: new objects, replacements for the objects named in the problems, new dispositions;
- the program **rejects** any patch item touching an object not named in a problem, so successful components
  cannot change;
- a justified dependency change must be stated as such.

**The loop:**
1. Validate the patch with the same checks.
2. Merge it and log it: before, after, problem, source.
3. Rerun the checks for the affected objects and their dependants.
4. At most **2 rounds** (configurable). *Superseded by the approval: no dollar cap; correction cost is reported
   apart from generation.*
5. `unsupported` is never retried; it goes into the capability-gap report.
6. Whatever is still open goes into the unresolved report with its reason.

A template with unresolved **critical** items cannot be approved (the existing v3 approval guard: blocking open
items).

### 3.5 Outputs (question 9; requirement section 14)

**Files:**
- `definition.json`: a v3 schedule definition, with the frame and activities plus the generated facts, activities,
  rules and open items;
- `inputs.json`: the registry, with each input's associated conditions, evidence, source category, whether reused,
  new or derived, and missing-information behaviour;
- `traceability.json` and `.md`: quotation → condition → input → branch → action → rule → affected item, one row
  per action, branch and exception id, with its disposition and status;
- `reports/`: coverage (actions, branches, exceptions, temporal), problems, corrections history (requests,
  replies, merges), unresolved and unsupported, usage (estimated and actual).

**Saved replies and resume:** saved replies are reused by key, so a resumed run makes no successful call twice.

**Patient side:** enrolment, inputs, dates and rule execution stay deterministic in the engine, with no AI per
patient.

### 3.6 Reconciling the existing visit schedule (approval, section 3)

The program compares the base definition with the inventory and the preserved page text and writes
`reports/schedule-reconciliation.json`, which lists:
- activities whose schedule, window or anchor is still a `pending` placeholder;
- visit windows left `unstated` or `pending`;
- inventory actions with a stated timing or window (a number and a unit) that no activity or rule represents;
- spans whose unit family differs from the inventory's ("month" against day or week spans);
- triggered activities that no rule starts;
- inventory actions that name a visit or activity no definition item matches.

Every item becomes a normal problem for the correction mechanism. Only those activities are patched or added;
the rest of the schedule is left as it is. Nothing is invented: a window the protocol does not state stays
`unstated`.

## 4. Engine improvements to leave for later (question 11)

These are known but out of scope:
- a visit waiting on an unknown prerequisite is shown as `overdue` (S‑103 audit, 8 assertions);
- the order of steps within a visit is not enforced;
- anything the generation reports as `unsupported`, listed with its quotation for later engine work.

## 5. Cost (questions 13, 14)

Estimates for NCT01852942: 394 conditions, about 27 groups. Reasoning is not included; it was 5% of output in the
inventory run.

| Part | Calls | Estimate |
|---|---:|---:|
| Group generation:<br>- prefix about 20k tokens, cached;<br>- about 12k uncached per call (entries, cited pages, registry);<br>- about 4.5k compact output per call | ~27 | ≈ $2.1 |
| Targeted corrections (assumed about 20% of groups need one) | ~6 | ≈ $0.4 |
| **This stage** | ~33 | **≈ $2.5** |
| Visit definitions: reuse the 25 November definition | 0 | $0 |
| Visit definitions: regenerate frame and activities on the new text | 2 | ≈ $0.5 |

**Total per protocol template:**
- NCT01852942-size: inventory ≈ $2.4, visit definitions ≈ $0.5 and this stage ≈ $2.5, so **≈ $5.4**.
- ARENA-size: roughly 3–3.5× that, about $16–19.
- No cost per patient.

**Clarification (approval, section 10):**
- **What the $2.5 includes:** about $2.1 of group generation and about $0.4 of corrections (assumed one correction
  request for every fourth group, within the two-round limit).
- **What it leaves out: reasoning tokens.** They were 5% of output in the inventory run; at that rate they add
  about $0.1.
- **Total for Issues 1–10, one NCT01852942-size template, reasoning included:**
  - step 1 page reading: $0 with a saved LlamaParse reply (a new parse is billed by LlamaParse separately);
  - inventory: about $2.5;
  - visit schedule: $0 reusing it, or about $0.5 regenerating it;
  - this stage: about $2.6;
  - **total about $5.1, or about $5.6 if the schedule is regenerated.**
- **ARENA-size:** about $16–20.
- **Plan mode:** `--plan` prints the exact token counts per call, and the estimate with reasoning at the measured
  5%.
- **Reports:** actual generation and correction costs are reported apart.

`--plan` prints exact token counts and cost before any paid run; actual usage is reported apart.

## 6. Testing (question 15)

1. **Offline, on the existing NCT01852942 definition (free):** run the new checks on the 25 November rules. They
   must report the 8 pending rules and the 3 untriggered activities. This shows the checks catch the known
   failures before any generation.
2. **Offline, deterministic:**
   - a synthetic inventory and base definition with scripted replies, covering all 25 situations of requirement
     section 13;
   - examples: a new input; a reused input; one input shared by several rules; repeated assessments; a
     study-level event; an unlinked input; an untriggered event visit; a missing action repaired without touching
     the others; missing branches; a cohort exception; a missing window; month vs 28 days; missing vs negative; a
     correction adding an invalid reference or a duplicate; an unsupported operation; several problems in one
     request; a complete set needing no correction call; the retry limit; resume; preservation of successful
     rules.

   Existing v3 tests keep passing.
3. **Live (needs approval and credit):** one NCT01852942 generation run, first `--plan`, then the run. The report
   gives:
   - coverage: every id disposed, no pending rule, every event-only task triggered;
   - corrections made and what stayed unresolved;
   - a hand check of a sample of rules against their quotations;
   - estimated and actual usage.

## 7. Build order

| Phase | Content | Paid calls |
|---|---|---|
| 1 | Ids and groups; capability list; all deterministic checks; traceability and report builders; run the checks on the 25 November NCT01852942 rules | None |
| 2 | Group generation and the correction loop with scripted replies; the 25 tests; `--plan` | None |
| 3 | One NCT01852942 live run and its report | **Needs approval** (≈ $2.5) |

## 8. Decisions (answered 27 November; see section 0)

The original questions are kept below. Answers:
1. **Design and phases 1–2:** approved.
2. **Visit schedule:** reuse the 25 November schedule, with reconciliation.
3. **Inventory:** finish it before live generation, once you authorize the call.
4. **Groups:** in order, about 15 as a guideline.
5. **Corrections:** 2 rounds, no dollar cap.
6. **Traceability:** in a separate file.

1. Approve the design and phases 1–2.
2. **NCT01852942 visit definitions:**
   - reuse the 25 November definition: free, built from the older LlamaParse-only text (recommended for the
     first test);
   - or regenerate frame and activities on the new text: about $0.5.
3. **Inventory to feed in:**
   - finish the first run first (`--instructions ci-1`, about $0.25: the two reviews plus consolidation, so
     duplicates are merged). Recommended;
   - or use it as it is.
4. **Groups in order** (recommended: no duplicate inputs, no extra merge call) or in parallel with an AI merge.
5. **Correction limits:** 2 rounds and at most $1 per protocol, unless you set different limits.
6. **Traceability in a separate file**, leaving the v3 schema and engine untouched (recommended), or as new
   schema fields.
