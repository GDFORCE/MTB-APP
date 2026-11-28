# Prompt for ChatGPT: the building blocks for any protocol's schedule and rules

> **Superseded on 28 November 2026 for messages 2–6** by the single prompt in
> [flow-map-pieces-chatgpt-prompt-2026-11-28.md](flow-map-pieces-chatgpt-prompt-2026-11-28.md), which follows the
> flow-map direction. Message 1 and the area 1 reply stay in use. This file is kept for reference, including
> Appendix B.

**Purpose.** Ask the ChatGPT account that has seen many uploaded protocols (and the G1.01–G7.39 schedule catalogue)
for the complete set of generic building blocks that can represent every schedule and every "if X happens, Y
changes" rule, plus test cases for each. The result is checked here against the v3 schema, the catalogue and the
NCT01852942 inventory audit before anything is designed or built.

**Why this order.** Message 1 asks for ChatGPT's own list before it sees ours (Appendix A), so it is not anchored on
our design. Our list is shown only in message 4, for comparison.

**Saving the replies.** Save each reply as a file under `docs/building-blocks/chatgpt/`, named by message
(`01-index.md`, `02-area-01-inputs.md`, ...), then tell Claude Code they are there. Nothing is built from them until
they have been reviewed.

This prompt does not authorize any implementation, deployment, data migration or paid API call.

---

## Message 1: the index (send first)

```text
I want your help designing the core of a clinical-trial scheduling system. You have seen many protocols I uploaded
over time, and the schedule pattern catalogue we built (Level 1 G1–G7, Level 2 families G1.01–G7.39, about 10,900
Level 3 variations). Use all of that.

GOAL
Give me the complete, minimal set of GENERIC BUILDING BLOCKS that can represent, by combining them, every visit
schedule and every "if X happens, Y changes" rule in any protocol — including protocols you have not seen.

HOW THE SYSTEM WILL USE THEM
- An AI reads a protocol PDF once and writes the protocol's schedule and rules using ONLY these blocks.
- A deterministic engine (no AI at run time) computes each participant's dates and tasks from those blocks plus
  what staff record. Same inputs must always give the same result.
- Staff record inputs through generic screens: one screen element per input type, never one per protocol.
- When no combination of blocks fits a requirement, the AI escalates in this order:
  (1) a small formula in a safe, limited expression language, with tests, approved by a person;
  (2) a "new block request" — the protocol stays blocked until a developer adds that block once, for everyone.
- Clinical judgment is never automated. A decision that needs an investigator, sponsor or committee is an INPUT that
  an authorized person records; the schedule reacts to the recorded answer.

WHAT COUNTS AS A BUILDING BLOCK
- A generic piece with a fixed, testable meaning: e.g. "a length of time in calendar months", "k of n conditions
  true", "pause these occurrences until a condition holds, then shift".
- NOT a protocol-specific rule ("hold Drug A at grade 3" is a combination of blocks, not a block).
- Minimal: if two candidate blocks differ only by a parameter, merge them. A block is justified only if it cannot be
  expressed by combining others, or if the combination would be unsafe or unreadable.

COVER EVERY ONE OF THESE AREAS (add areas if you find more)
1. Inputs: what gets recorded (value types, events with fields, decisions with authorized roles, external results,
   device or participant-reported data, precision such as date-only vs time, corrections).
2. Points in time: protocol anchors, planned vs actual, earliest/latest of several, study-day numbering
   (Day 0 / Day 1 / no Day 0), clock time.
3. Lengths of time: calendar days/weeks/months/years, elapsed hours/minutes, business days, lengths computed from
   recorded values.
4. Calendars and conventions: time zones, daylight saving, holidays, month-end handling, weekday alignment.
5. Windows and timing constraints: target ± window, one-sided, bounds measured from other events, inclusive vs
   exclusive ends, several allowed ranges, excluded intervals, allowed clock hours, minimum gaps, empty or
   conflicting windows.
6. Schedules and repeats: once, a list of offsets, repeats counted from the grid vs from the previous actual visit,
   changing frequency in stages, counts, "until", open-ended, per-occurrence overrides, alternating patterns.
7. Structures: periods, phases, cycles, arms, cohorts, crossover sequences, episodes, parallel streams, substudies;
   entry, exit, transitions, return, re-screening and re-entry.
8. Conditions and values: comparisons, k of n, sustained or consecutive results, history counts and totals, change
   from baseline, multiples of a normal limit, unknown/pending/indeterminate states.
9. Triggers: what makes a rule fire.
10. Actions: add, cancel, move, change an interval, pause and resume, switch structure, set or replace an anchor,
    substitute an activity, request an input, change a dose, end participation while keeping some follow-up.
11. Targeting: which occurrences an action affects (this one, next n, all future, every nth, until a time) and which
    treatment components.
12. Dose levels: ladders, reductions, re-escalation limits, below-lowest policy.
13. Tasks and obligations: reporting deadlines (e.g. report within 24 hours of awareness), notifications to whom,
    reminders, follow-up contacts with attempt limits.
14. Restrictions and checks: prohibited medications, required washouts of other medications, fasting, eligibility
    re-checks before dosing — things the system checks or warns about rather than schedules.
15. Order and dependencies inside a visit (e.g. ECG before blood draw), result validity windows, reuse of a recent
    assessment, combining two visits into one appointment.
16. Study, site, cohort and cross-participant level: study-wide events, enrolment closure, committee decisions,
    sentinel dosing, cohort escalation that depends on other participants.
17. Rule interaction: which rule wins, conflicts, rules that may apply once / per episode / every time,
    authorization before an action takes effect.
18. Versions: protocol amendments, which version a participant follows, consent versions.
19. Participant record: corrections that supersede earlier entries, missed vs not done vs not applicable,
    deviations, audit history.
20. External decisions and algorithms (adaptive randomization, CRM/BOIN dose finding): how their outcome enters.

ALSO SEPARATE THESE LAYERS for every block: definition (what the protocol says), participant record (what happened),
engine behaviour (what the engine derives), external decision, formula.

RULES FOR YOUR ANSWER
- Generic names only. No drug, disease, sponsor or protocol names in block names.
- Never let a block guess. If the protocol does not state a value the block needs, the block's value is "pending"
  with an open question for a reviewer — say for each block what can be pending.
- Be honest about sources. Do not invent quotes or protocol identifiers. Mark every example as one of:
  QUOTED (with protocol and section if you know them), PARAPHRASED (from a protocol you saw), or TYPICAL
  (common practice, not from an uploaded protocol).
- Do not include any participant data.
- If you run out of space, stop at a clean break and write CONTINUE NEEDED; I will reply "continue".

WHAT I WANT IN THIS REPLY (index only; details come later, one area at a time)
A. The full list of blocks, grouped by area, each with: a stable id (e.g. BB-TIME-03), name, one-line meaning,
   layer, and one line on why it is not just a combination of other blocks.
B. A list of things that LOOK like blocks but are combinations, with the combination for each.
C. Which protocols (or protocol types) you actually drew from, and any area where your experience is thin.
D. Anything you think the 20 areas above miss.
```

---

## Message 2: one area in full detail (repeat for each area)

Send the full message once, with `<AREA>` set to `1 — Inputs`. After that, send the short follow-ups below in order,
one per reply. Related areas are grouped so that each reply stays a manageable size. If a reply ends with
CONTINUE NEEDED, send `continue` before moving on. If ChatGPT's index used different headings, use its headings.

| Send | Areas |
|---|---|
| Full message 2 | 1 — Inputs |
| Follow-up 1 | 2–4 — Points in time, Lengths of time, Calendars and conventions |
| Follow-up 2 | 5 — Windows and timing constraints |
| Follow-up 3 | 6 — Schedules and repeats |
| Follow-up 4 | 7 — Structures (periods, phases, cycles, arms, cohorts, crossover, episodes, streams, re-entry) |
| Follow-up 5 | 8–9 — Conditions and values, Triggers |
| Follow-up 6 | 10–12 — Actions, Targeting, Dose levels |
| Follow-up 7 | 13–15 — Tasks and obligations, Restrictions and checks, Order/validity/combining within a visit |
| Follow-up 8 | 16–17 — Study, site, cohort and cross-participant level; Rule interaction |
| Follow-up 9 | 18–20 — Versions, Participant record, External decisions and algorithms |
| Follow-up 10 | Any areas ChatGPT added in part D of its index |

**Alternative used on 27 November 2026: one prompt for all remaining areas.** After area 1, send the prompt below
once, then reply `continue` each time a reply ends with CONTINUE NEEDED.

```text
Good. Now complete ALL remaining areas in this order, without waiting for me to name them:
2–4 (Points in time, Lengths of time, Calendars and conventions) → 5 (Windows and timing constraints) →
6 (Schedules and repeats) → 7 (Structures) → 8–9 (Conditions and values, Triggers) →
10–12 (Actions, Targeting, Dose levels) → 13–15 (Tasks and obligations, Restrictions and checks,
Order/validity/combining within a visit) → 16–17 (Study, site, cohort and cross-participant level; Rule interaction)
→ 18–20 (Versions, Participant record, External decisions and algorithms) → any areas you added in part D of your
index.

Same card format and the same requirements as area 1, plus these:
1. Start each area with one line: AREA <number> — <name>. Then one line listing any block you merged, split,
   renamed or dropped compared with your index, and why (or "No changes to the index").
2. Write a card for every block in your index for that area. Do not skip or shorten cards to save space.
3. Examples: in area 1 every example was TYPICAL. For each block, give at least one PARAPHRASED or QUOTED example
   from the protocols you have actually seen, if you have one. Use TYPICAL only when you do not, and say so.
4. Write "meaning" in plain language that a study coordinator would understand.
5. Dates: show the working for every expected date. Say the weekday whenever weekdays, business days or holidays
   matter. Count month ends, leap days and daylight-saving changes explicitly.
6. Keep block ids stable across areas. If a card refers to a block id that is not in your index yet, list it at
   the end of that area under NEW IDS.
7. Each reply's JSON must be a complete, valid array on its own. Never cut a card in half. When you are near your
   length limit, finish the current card, close the array and write:
   CONTINUE NEEDED — next: <area> <block id>
   When I reply "continue", resume exactly there, with no recap and no repetition.
8. When every area is done, write ALL AREAS COMPLETE, then a table with these columns: area, number of blocks,
   block ids, and ids changed compared with the index.
```

Follow-up text, if sending area by area instead (change only the area line):

```text
Now area(s) <AREA>. Same card format and the same requirements as before: every block from your index for these
areas, at least 2 test cases each with concrete dates and the working shown, including one edge case.
```

```text
Now give the full detail for area <AREA>, for every block in it from your index.

For each block, give a card in this exact JSON shape (one JSON array for the area), followed by a short plain-English
note on anything uncertain:

{
  "id": "BB-...",
  "name": "...",
  "area": "...",
  "layer": "definition | record | engine | external | formula",
  "meaning": "1–3 plain sentences",
  "parameters": [
    {"name": "...", "type": "...", "required": true, "allowed": "...",
     "ifUnstated": "pending + the open question a reviewer must answer"}
  ],
  "runtimeInputs": [
    {"input": "...", "valueType": "...", "recordedBy": "role or system", "when": "...",
     "precision": "date | time | ...", "canBeCorrected": true}
  ],
  "behaviour": ["step 1 ...", "step 2 ...", "exact arithmetic, inclusive/exclusive ends, rounding"],
  "edgeCases": {
    "inputMissing": "...", "inputArrivesLate": "...", "inputCorrected": "...",
    "partialDateOrTime": "...", "monthEndOrLeapDay": "...", "timeZoneOrDaylightSaving": "...",
    "holidayOrWeekend": "...", "twoRulesTargetSameThing": "...", "triggerHappensTwice": "..."
  },
  "neverGuess": ["values this block must never assume"],
  "showsWhileWaiting": "what the schedule shows staff when an input is still missing",
  "examples": [
    {"source": "QUOTED | PARAPHRASED | TYPICAL", "protocol": "... or null", "text": "..."}
  ],
  "testCases": [
    {"name": "...", "setup": "...", "inputs": "dated inputs",
     "expected": "dates/tasks/statuses", "working": "the arithmetic step by step"}
  ],
  "combinesWith": ["BB-..."],
  "composedExample": "one realistic rule written as a combination including this block",
  "catalogueFamilies": ["G?.??"],
  "openQuestions": ["..."]
}

Requirements:
- At least 2 test cases per block, with concrete dates and the arithmetic shown, including one edge case.
- Work the expected dates out yourself step by step; do not just state them.
- Keep every block generic. If while writing the detail you find a block is really a combination, say so and drop it.
```

---

## Message 3: composition, the formula language and new-block requests

```text
Now three things.

1. COMPOSITION TEST. Take 20 of the hardest real requirements you have seen across the protocols (mix: dose holds
   with resume conditions, earliest-of-two-events anchors, consecutive missed visits, crossover with washout,
   treat-and-extend intervals, SAE reporting deadlines, study-wide events such as enrolment closure, prohibited
   medication checks, procedure order within a visit, re-screening with a new ID, amendments mid-study).
   For each: the requirement (marked QUOTED/PARAPHRASED/TYPICAL), then its full composition using only block ids
   and parameters, then the inputs staff must record. If one cannot be composed, say whether it needs a formula
   or a new block, and why.

2. THE SAFE FORMULA LANGUAGE (escalation step 1). List exactly what it needs:
   data it may read, operations (arithmetic, date arithmetic, comparisons, list operations such as count/min/max/
   first/last, conditionals), output kinds (a date, a set of occurrences, a length, a yes/no), limits that keep it
   safe (no loops without a bound, no outside access, no hidden state), and how its tests are written.
   Give 5 example formulas for requirements no block covers, each with tests.

3. NEW BLOCK REQUEST (escalation step 2). Define the record the AI writes when nothing fits: fields such as the
   protocol quote and page, the proposed meaning, parameters, inputs, example dates, why existing blocks and a
   formula are not enough, and how a reviewer decides. Give one filled-in example.
```

---

## Message 4: compare with our current set

Paste Appendix A below this message.

```text
Below is the set of parts our current design (called "v3") already has. Compare it with your index:
1. A mapping table: your block id → our part(s) → SAME / MEANING DIFFERS (explain) / WE ARE MISSING IT.
2. Our parts that you have no block for: are they needed, redundant, or wrongly split/merged?
3. Places where our design would force a guess or cannot express something you have seen in protocols.
4. Your recommended final list: what to add, merge, rename or remove, each with the reason.
Do not soften findings. If our design is wrong somewhere, say so plainly.

[paste Appendix A here]
```

---

## Message 5: coverage check against the catalogue and beyond

Paste Appendix B below this message if ChatGPT no longer has the catalogue in context.

```text
Coverage check.
1. For every Level 2 family G1.01–G7.39, list the blocks (your final list) that represent it. Mark any family that
   needs a formula or a new block.
2. G7.39 lists 66 directions a NEW pattern can come from (new anchor, new event type, new recurrence, new window
   interaction, cross-participant dependency, external data, authorization structure, ...). For each, name the block
   or parameter that is the extension point, or say there is none.
3. List requirements you have seen in real protocols that the catalogue does not contain at all (for example
   reporting deadlines, notifications, restrictions, procedure order, study-wide events), and the blocks for each.
4. List honestly what your final set still cannot represent.

[paste Appendix B here if needed]
```

---

## Message 6: the final consolidated set

```text
Give the final consolidated block set as one JSON array of cards in the Message 2 shape, including every change
from the comparison and coverage steps, ordered by area. If it does not fit in one reply, give it area by area and
write CONTINUE NEEDED between parts. Then give a one-page plain-English summary: number of blocks per area, the
formula language, the new-block request, and the open questions that need a clinical or product decision.
```

---

## Appendix A: the parts the v3 design already has

Source: `docs/schemas/kit-protocol-schedule-v3.schema.json` and
`docs/schemas/kit-participant-record-v3.schema.json` (27 Nov 2026). Paste this block into message 4.

```text
OUR CURRENT DESIGN ("v3") — parts by area

Document collections: protocol, revision, documents, evidence (verbatim quotes with page), coverage (checklist of
topics: captured / verified absent / unreviewed / unreadable / conflict), calendars, conventions, facts (inputs),
anchors, tracks (structures), activities, doses, rules, precedence, calculations, openItems (anything unstated,
ambiguous or contradictory; a blocking one prevents approval).

INPUTS (facts): valueType boolean | choice | number | quantity (with unit) | date | instant | event (with named
fields, e.g. grade, causality) | text | decision (with roles allowed to decide). capture staff | participant | device
| external | derived (derivedBy). scope (participant, site, cohort, study), subject (e.g. partner), single or
multiple occurrences, precision, captureRoles, approvalRoles, visibility. Participant record: append-only entries;
a correction supersedes an earlier entry and gives a reason; statuses, bookings, deviations.

ANCHORS: named reference times with allowed ranges and their own day numbering (Day 0 / Day 1).

POINTS IN TIME (Time): anchor, fact_time, occurrence_time (an activity's planned or actual time), track_time (start
or end of a cycle/period), trigger_time, shift (time + length), choose (earliest / latest / first available of
candidates, each with its own condition and a missing-candidate policy), estimate, study_day, local_clock,
calendar_date, align_weekday, weekday_in_month, align_business_day, counted_days (count only qualifying days),
date, instant, as_of.

LENGTHS (Span): elapsed (second to week, exact), calendar (day to year; months must state month-end handling),
business days, percent_of_offset, computed (from recorded values).

TIMING of one occurrence: target, window (early and late), bounds from other times (inclusive or exclusive),
several allowed ranges, excluded intervals, allowed days with holiday adjustment, allowed clock hours,
window status, onConflict, preferBound.

SCHEDULE kinds: once, series (list of offsets), repeat, triggered (exists only when a rule activates it), booked.
REPEAT: basis fixed_grid | previous_target | previous_actual | previous_end; step; stages (frequency changes);
count; until; stopAt; maxSpan; openEnded + showAhead; pattern (A-B-A-C); overrides (per occurrence); align.

STRUCTURES (tracks), kinds: study, arm, cohort, group, period, phase, cycle, course, episode, stream, pathway,
substudy, regimen, component, sequence, follow_up. Fields: parent, order, concurrency, entry, start, exit, end,
duration min/max, repeat, maxOccurrences, numbering, next (branch, switch, return), sequences (crossover),
availability (e.g. opened by amendment).

ACTIVITIES, kinds: visit, procedure, assessment, administration, sample, contact, observation, diary, dispensing,
obligation, decision, staff_task. Fields: occursIn, order (within a visit), modality, alternatives, prep (e.g.
fasting), dose, validity (a result stays valid for a time), combine, attempts (contact attempts), requirement,
completionFact, instructions.

CONDITIONS: all, any, not, at_least (k of n), compare, in, between, time_compare, occurrence_status,
candidate_status, event_presence (happened / did not happen within a period), fact_state (known, pending, invalid,
...), holds_for (over a length or n consecutive assessments), track_state.

VALUES: literal, fact_value (with a field such as ULN, or the value at baseline), candidate_value, metric (count,
consecutive, sum, min, max, average over history), duration, math (incl. percent change), case, dose_level.

TRIGGERS: fact_recorded (basis: occurred / confirmed / effective / recorded / awareness date), activity_status
(incl. window closed), time_reached, condition_became_true, track_event, first_of.

ACTIONS: activate, cancel, change_timing, change_interval, pause (on resume: shift, skip, unchanged, restart the
cycle, continue remaining days, next cycle), resume, track_transition (enter, exit, switch, open, close, reopen),
set_anchor (set, replace, restore), substitute (another activity or modality), request_input, set_fact, dose_plan,
combine_appointments, end_participation (with keep: what continues).

TARGETING: an activity, track or dose; occurrences all | first | last | current | triggering | next | all_future |
a list | a range | every nth | next n | up to a time | matching a condition; which drug components.

RULES: trigger, condition, scope, appliesWhen, appliesTo (which participants, e.g. new participants only), actions,
once (every_time | per_episode | per_participant | per_scope), maxApplications, authorization (who must approve),
effective, source.

DOSES: ladders per drug (levels, start level, order), below-lowest policy, intra-participant escalation rules.
PRECEDENCE: which of two rules or bounds wins, or pending when the protocol contradicts itself.
CALCULATIONS: calc_v1 (a reviewed formula with tests) or external (names an outside system; the schedule reads the
recorded outcome).
Every place a value can go also accepts "pending" pointing to an open item — nothing is guessed.

KNOWN LIMITS (from our own tests): the engine does not yet compute formulas or derived inputs; "nothing happened
within N days" is only decided when something else is recorded later; precedence only orders rules (both still
act); combine_appointments has no visible effect; procedure order is not checked; no reporting-task, notification
or restriction-check behaviour exists in the app; study-wide events cannot be applied to every participant.
```

## Appendix B: the catalogue's Level 2 families

Paste into message 5 only if ChatGPT no longer has the catalogue in context. Counts are Level 3 variations.

```text
SCHEDULE CATALOGUE — Level 2 families (Level 3 variation counts in brackets)

G1 Sequential
G1.01 Fixed-Day Schedule (22)
G1.02 Fixed-Week Schedule (22)
G1.03 Fixed-Month Schedule (26)
G1.04 Mixed Day/Week/Month Schedule (22)
G1.05 Equal-Interval Schedule (24)
G1.06 Unequal-Interval Schedule (22)
G1.07 Screening-Anchored Schedule (24)
G1.08 Randomization-Anchored Schedule (24)
G1.09 Treatment-Start-Anchored Schedule (26)
G1.10 Symmetrical Visit Window (30)
G1.11 Asymmetrical Visit Window (30)
G1.12 Variable Visit Windows (28)
G1.13 One-Sided Visit Window (26)
G1.14 Same-Day/Multi-Assessment Schedule (32)
G1.15 Fixed Calendar-Date Schedule (26)
G1.16 Fixed Schedule With Optional Visits (32)

G2 Repeating and cycle-based
G2.01 Fixed-Length Cycle Schedule (36)
G2.02 Variable-Length Cycle Schedule (36)
G2.03 Fixed Number of Cycles (32)
G2.04 Indefinite Cycle Schedule (40)
G2.05 Different Visits Within a Cycle (38)
G2.06 Cycle-Specific Activities (40)
G2.07 First-Cycle Special Schedule (34)
G2.08 Last-Cycle Special Schedule (34)
G2.09 Alternating Cycle Schedule (36)
G2.10 Nested Repeating Schedule (38)
G2.11 Changing Visit Frequency (38)
G2.12 Fixed Long-Term Repetition (38)
G2.13 Repeating Until Clinical Event (40)
G2.14 Repeating Until Maximum Duration (42)
G2.15 Cycle-Start-Anchored Schedule (34)
G2.16 Previous-Cycle-Anchored Schedule (34)
G2.17 Cycle With Visit Windows (36)
G2.18 Cycle With Scheduled Rest Period (36)
G2.19 Cycle With Delayed Restart (40)
G2.20 Independent Repeating Assessments (44)

G3 Multi-period
G3.01 Two-Period Schedule (40)
G3.02 Three-Period Schedule (42)
G3.03 Multiple-Period Schedule (46)
G3.04 Two-Treatment Crossover (48)
G3.05 Multiple-Treatment Crossover (46)
G3.06 Replicate Crossover (40)
G3.07 Fixed Washout Period (38)
G3.08 Variable Washout Period (38)
G3.09 Minimum Washout Period (36)
G3.10 Condition-Based Washout (42)
G3.11 Run-in Period Schedule (46)
G3.12 Placebo Run-in Schedule (40)
G3.13 Active-Treatment Run-in (46)
G3.14 Dose-Titration Period (62)
G3.15 Stabilization Period (46)
G3.16 Treatment-to-Maintenance Transition (48)
G3.17 Induction/Consolidation Schedule (48)
G3.18 Treatment-to-Follow-up Transition (50)
G3.19 Open-Label Extension (50)
G3.20 Period-Specific Visit Schedules (48)
G3.21 Period Transition Based on Fixed Time (40)
G3.22 Period Transition Based on Actual Event (46)
G3.23 Conditional Period Transition (62)
G3.24 Re-Screening/Re-Entry Schedule (58)

G4 Multi-arm and multi-pathway
G4.01 Single-Arm Single-Pathway (40)
G4.02 Two-Arm Identical Schedule (40)
G4.03 Two-Arm Different Schedule (50)
G4.04 Multiple-Arm Identical Schedule (40)
G4.05 Multiple-Arm Different Schedules (54)
G4.06 Randomization-Based Pathway (54)
G4.07 Investigator-Selected Treatment (52)
G4.08 Assessment-Based Treatment Selection (60)
G4.09 Biomarker-Stratified Pathway (58)
G4.10 Disease-Severity-Based Pathway (58)
G4.11 Cohort-Specific Schedule (52)
G4.12 Dose-Level-Specific Schedule (52)
G4.13 Age-Group-Specific Schedule (50)
G4.14 Treatment Switching (58)
G4.15 Rescue-Treatment Pathway (52)
G4.16 Re-Treatment Pathway (56)
G4.17 Treatment Escalation Pathway (56)
G4.18 Treatment De-escalation Pathway (54)
G4.19 Response-Based Pathway (66)
G4.20 Multiple Regimens Within One Arm (64)
G4.21 Substudy/Nested-Study Pathway (58)
G4.22 Platform-Trial Pathway (60)
G4.23 Basket/Umbrella Subgroup Pathway (58)
G4.24 Participant Reassignment Pathway (58)
G4.25 Multiple Simultaneous Pathways (64)

G5 Conditional
G5.01 Eligibility-Dependent (66)
G5.02 Screening Result-Dependent (60)
G5.03 Laboratory Result-Dependent (68)
G5.04 Safety Assessment-Dependent (66)
G5.05 Toxicity-Grade-Dependent (78)
G5.06 Treatment Response-Dependent (70)
G5.07 Disease Progression-Dependent (66)
G5.08 Dose Hold-Dependent (68)
G5.09 Dose Reduction-Dependent (60)
G5.10 Dose Escalation-Dependent (64)
G5.11 Dose Delay-Dependent (64)
G5.12 Missed Visit-Dependent (60)
G5.13 Missed Dose-Dependent (60)
G5.14 Treatment Compliance-Dependent (66)
G5.15 Pregnancy-Dependent (76)
G5.16 Adverse Event-Dependent (68)
G5.17 Serious Adverse Event-Dependent (66)
G5.18 Investigator Decision-Dependent (62)
G5.19 Sponsor/Medical Monitor Decision (58)
G5.20 Independent Committee Decision (64)
G5.21 Participant Withdrawal-Dependent (60)
G5.22 Treatment Discontinuation-Dependent (66)
G5.23 Study Discontinuation-Dependent (60)
G5.24 Disease Relapse-Dependent (66)
G5.25 Hospitalization-Dependent (74)
G5.26 Concomitant Medication-Dependent (64)
G5.27 Conditional Optional Procedure (56)
G5.28 Multiple Combined Conditions (60)
G5.29 Alternative Condition (OR) (54)
G5.30 Nested Conditions (66)
G5.31 Conditional Repetition (68)
G5.32 Conditional Omission (62)
G5.33 Conditional Rescheduling (66)
G5.34 Conditional Pathway Termination (68)
G5.35 Conditional Re-Entry (72)

G6 Event-triggered
G6.01 Screening Event-Anchored (48)
G6.02 Randomization Event-Anchored (52)
G6.03 First-Dose-Anchored (56)
G6.04 Last-Dose-Anchored (58)
G6.05 Actual-Dose-Anchored (64)
G6.06 Previous-Visit-Anchored (54)
G6.07 Previous-Procedure-Anchored (58)
G6.08 Surgery-Anchored (62)
G6.09 Transplant-Anchored (64)
G6.10 Infusion-Anchored (68)
G6.11 Vaccination-Anchored (62)
G6.12 Device Implantation-Anchored (64)
G6.13 Device Removal-Anchored (58)
G6.14 Clinical Event-Anchored (66)
G6.15 Adverse Event-Anchored (64)
G6.16 Hospital Admission-Anchored (62)
G6.17 Hospital Discharge-Anchored (62)
G6.18 Treatment Discontinuation-Anchored (60)
G6.19 Disease Progression-Anchored (66)
G6.20 Response Confirmation-Anchored (66)
G6.21 Event With Fixed Offset (60)
G6.22 Event With Time Window (64)
G6.23 Event With Minimum Interval (56)
G6.24 Multiple-Event-Anchored (66)
G6.25 Earliest-Event-Anchored (58)
G6.26 Latest-Event-Anchored (58)
G6.27 Event-Triggered Repetition (68)
G6.28 Event-Triggered Schedule Reset (70)
G6.29 Event-Triggered Schedule Termination (68)
G6.30 Unscheduled Event-Triggered Visit (72)
G6.31 Time-of-Day-Based Schedule (68)
G6.32 Relative-to-Procedure Sampling (76)
G6.33 Actual-Time-Dependent Schedule (68)

G7 Complex and adaptive
G7.01 Fixed + Window-Based (60)
G7.02 Cycle + Window-Based (66)
G7.03 Cycle + Conditional (70)
G7.04 Cycle + Event-Based (68)
G7.05 Cycle + Multiple Anchors (70)
G7.06 Period + Conditional (72)
G7.07 Period + Event-Based (74)
G7.08 Multi-Arm + Different Cycles (70)
G7.09 Multi-Arm + Conditional (72)
G7.10 Multi-Arm + Event-Based (70)
G7.11 Multi-Arm + Treatment Switching (76)
G7.12 Multi-Arm + Regimen Selection (78)
G7.13 Multi-Arm + Response Assessment (74)
G7.14 Cycle + Dose Modification (80)
G7.15 Cycle + Dose Delay + Recalculation (78)
G7.16 Cycle + Treatment Interruption (82)
G7.17 Response-Adaptive Treatment Pathway (90)
G7.18 Adaptive Randomization Schedule (70)
G7.19 Dose-Escalation Cohort Schedule (80)
G7.20 Dose De-escalation/Re-escalation (78)
G7.21 Basket Trial Schedule (68)
G7.22 Umbrella Trial Schedule (72)
G7.23 Platform Trial Schedule (82)
G7.24 Master Protocol With Substudies (74)
G7.25 Multiple Simultaneous Schedules (80)
G7.26 Treatment + Safety Follow-up Overlap (72)
G7.27 Treatment + Survival Follow-up (76)
G7.28 Treatment Switching + Follow-up (82)
G7.29 Nested Conditional Pathways (80)
G7.30 Multiple Independent Repetitions (78)
G7.31 Dynamic Anchor Recalculation (82)
G7.32 Complex Visit Window Interaction (84)
G7.33 Conditional Repetition + Termination (80)
G7.34 Re-Screening + Re-Randomization (80)
G7.35 Re-Treatment After Discontinuation (78)
G7.36 Multiple Treatment Sequences (80)
G7.37 Event-Driven Branching + Cycles (80)
G7.38 Multiple Interacting Complexities (100)
G7.39 Unclassified/New Scheduling Pattern (66)

G7.39 directions a new pattern can come from: Scheduling Anchor; Event Type; Event Occurrence Selector; Timing Calculation; Calendar Convention; Time-Counting Convention; Relative Timing Relationship; Recurrence Pattern; Frequency-Change Mechanism; Visit Window Structure; Window Interaction; Timing Constraint; Activity Sequencing Rule; Conditional Input; Clinical Decision Structure; Composite Condition; Historical Dependency; Longitudinal Calculation; Cumulative Counter; Consecutive-Event Rule; Sustained-Condition Rule; Treatment Pathway Structure; Treatment Component Relationship; Cycle Structure; Period Structure; Treatment Sequence Structure; Transition Mechanism; Restart Mechanism; Termination Mechanism; Re-Entry Mechanism; Schedule Reset Mechanism; Recalculation Propagation Rule; Parallel Schedule Relationship; Branch Convergence Mechanism; Branch Divergence Mechanism; Cross-Participant Dependency; Cohort-Level Dependency; Cross-Cohort Dependency; Site-Level Dependency; Cross-Site Dependency; Arm-Level Dependency; Cross-Arm Dependency; Study-Level Dependency; Cross-Study Dependency; Participant Selection Rule; External Data Dependency; Device-Generated Trigger; Algorithm-Generated Trigger; Remote Monitoring Structure; Specimen Lifecycle Dependency; Clinical Assessment Scale; Authorization Structure; Consent-Dependent Pathway; Protocol Document Relationship; Protocol Version Dependency; Rule Precedence Mechanism; Assessment-Reuse Mechanism; Visit Combination Mechanism; Operational State; Scheduling Entity; Entity Relationship; Scheduling Workflow Structure; Combination of Established Mechanisms; Calculation With External Validated Algorithm; Manual Clinical Decision Requirement; Scheduling Behaviour Requiring Taxonomy Extension
```
