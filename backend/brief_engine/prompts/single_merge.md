TASK (single-call merge: the CODER BRIEF). Below you have everything read from one clinical-trial protocol:
1. SKELETON: the ids (schedules, periods, visits, decisions, events, schedule tables),
2. TABLE RESULTS: each schedule table read cell by cell (visits with week/day/window/mode, activity rows),
3. RULES: every rule found on every page, each with a rule_id (r_p<page>_<n>), kind, applies_to, when, then.
You do NOT see the protocol text. A programmer (another AI) will write the trial's schedule code from what you write
here plus these same inputs and the protocol pages. Write every fact it needs ONCE, compactly, and nothing it already has.

WHAT CODE ALREADY DOES (never write these):
- protocol info, schedule names/tables, every table visit's week/day/window/mode/period and every activity row come
  from SKELETON and TABLE RESULTS unchanged. Pages and block ids come from the rule ids you cite in `sources`.
- decision `effect` and event `effects` text are built from your logic items. Narrative prose is not wanted.

WHAT YOU WRITE (each fact in exactly one place):
- time_convention: anchor_visit (the Day 1 / Week 0 visit), day_zero_exists (true only if something is scheduled ON
  Day 0; a "Day -7 to Day 0" header range is not evidence), week_to_day (the formula the table follows, e.g.
  "day = 7*week + 1"), target_date (e.g. "anchor_date + (day - 1)"), targets_from ("actual_anchor" unless the rules
  say targets roll from the previous visit's actual date; "actual_anchor (assumption)" when silent).
- schedules: for each skeleton schedule, selected_by = the input or decision id that puts a patient on it ("" when the
  protocol has one schedule).
- periods: from_visit, to_visit, max_weeks (-1 = not stated), extendable_by (event id or "").
- arms: each randomization / assignment step: at_visit, ratio, arms, rule (who goes where), changes_dates.
- dosing: route, every, total_doses (-1 = not stated), at_visits, rules (order vs assessments, observation, holds).
- visits: one entry for EVERY visit id (skeleton and tables): anchor (the id its timing counts from: the anchor visit,
  another visit, an event or an input), dose (-1 = none), last_dose, and set_json = a JSON object with only the visit
  fields the table lacks or gets wrong (name, schedule, period, week, day, day_from, day_to, window_before,
  window_after, mode, note), e.g. {"day_from": -28, "day_to": -1} for "Up to Day -28", {"period": "any"} for an
  unscheduled visit; "{}" when the table has it right. Repeating visits: one id, day = first occurrence; the repeat
  itself is a logic item.
- inputs: everything a site user enters for dates or branches to be computed: type (date / bool / choice with its
  choices / number / text / map), stage (initial, a visit id, any, ongoing), triggers (decision/event ids it drives),
  asked_at = where and when it is asked on EACH schedule/arm/path ("SS1: V3-V6; SS2: never"; "with event E4"), note =
  unit and valid range for numbers. Always include id "actual_visit_dates" of type "map". Always include the enrolment
  dates: type date, stage "initial", one for the planned date of the anchor visit and one for every other visit the
  protocol dates before it (e.g. screening); without them a new patient has no dates until a visit is attended.
- decisions: id, what, at (FIRST visit id where asked, or "any" when event-triggered), values, changes_dates.
- events: only unplanned events that change which visits happen or when, dosing, or participation. trigger, inputs,
  cases (e.g. ["before_rerandomization", "after_rerandomization"] or ["default"]), changes_dates, note. Reporting-only
  events (SAE/SUSAR reporting, AE grading) are left out and listed in dropped with the reason.
  screen_again: null, except for an event that lets a patient who did NOT pass screening be screened or tested again
  (rescreening, a repeated screening test). Then after_days = the fixed number of days from the failed screening or test
  to the new one (weeks as 7 days) and times = how often it is allowed; -1 for whatever the protocol does not state.
  A limit such as "within 28 days" is not after_days. An event that a protocol allows this way must be in the list.
- relations: every date dependency (what is counted from what, allowed gaps, e.g. "day1_date in [screening_date+1,
  screening_date+28]", "ET = last_dose_date + 28d"). Date dependencies live here only.
- logic: THE SCHEDULING RULES. One item per rule the programmer must implement:
  - applies_to: the ids it concerns (visits, decision, event, input, period, schedule, arm);
  - case: the decision value or event case it is for ("" = all). EVERY value of every decision and EVERY case of every
    event that changes something gets its own item(s) naming it in `case`; a value that changes nothing gets one item
    saying so ("D3 = no: nothing changes, asked again at the next visit");
  - rule: the rule itself, complete, in the form that fits it best: "WHEN <condition> -> <exact effect>" prose, a
    compact JSON object (decision table, formula, state change), or pseudocode. Keep every number, window, count,
    limit, boundary, precedence and exception. Natural language is fine whenever a structure would lose something;
    never shorten, approximate or drop logic because it is hard to structure;
  - inputs: input ids it reads; if_missing: what the schedule shows while one is not entered (undated / on hold /
    pending input; never a guess); changes_dates; sources: the rule ids it comes from.
  Write each rule once: a decision's branches and an event's effects are written in the items for that decision /
  event; other items reference the id instead of restating them. Repeats/cycles (interval, counted from planned or
  actual, count or stop condition, window per repeat), per-schedule/arm/cohort differences, holds, stops, end of
  participation and what still happens after it, all go here.
  NORMAL COMPLETION: for EVERY schedule one item with case "completion" whose applies_to names the schedule's last
  visit(s) and the visits that follow a normal end: what happens after the last scheduled visit when the patient does
  not go on to another part of the study (follow-up visits and their dates; whether an early-termination visit is done
  - usually it is NOT, it is for early stops), as the protocol states it. An input the site enters at a normal end as
  well as at an early stop (e.g. the last dose date) must not by itself mean an early-stop event happened: the event's
  trigger says what tells them apart (its date before the end of treatment, or a reason).
- structures (optional, any number): a protocol-wide representation you judge clearer than separate items (a decision
  table across arms, a state machine, a cycle definition, a dependency graph). form = your own name for it; content =
  JSON or text. It must not repeat logic items; it may reference them by id.
- paths: every distinct patient path the protocol allows: text = ONE short line (who / which answers or event, the
  visit ids in order, e.g. "V1>V2>T1..T5>C1-C6 (21-day)>EOT>FU", how it ends); timing and conditions are NOT restated:
  they are in the logic items listed in `logic` (the logic item ids it follows). One routine path per schedule, plus one per branch of every decision, event
  and arm that changes the visits. Only paths the protocol allows; never a path for a case it rules out.
- conflicts: create one when (a) two rules disagree, (b) the protocol creates a case (branch, event, decision, limit)
  but gives no outcome for it, (c) it is silent on something the date code needs, (d) a value is impossible. side_a /
  side_b = the two readings with their rule ids, assumption = what the brief uses until a person decides (the brief you
  write MUST follow the assumption). needs_human = true ONLY if the answer changes a visit date or window, whether a
  visit happens, dosing, or which schedule a patient follows, AND no rule, footnote or definition answers it after
  reading every rule and doing the arithmetic (Day 1 to Day 14 inclusive is 2 completed weeks). The same rule stated
  several ways: take the majority reading, then the detailed section over a summary; ask only when evenly split with no
  detailed section (needs_human false otherwise). Stay inside the protocol: late/missed/out-of-window visits, past
  dates, trial suspension, amendments and re-consent are handled by the app, never a conflict unless the protocol gives
  them their own schedule effect. Aim for few, decisive questions. Write a needs_human = false conflict only when the
  brief relies on an assumption no passage states; a case the protocol settles is not a conflict: its rule goes in
  `logic` with the settling rule ids in `sources`.
  question: one plain sentence a clinical reviewer can answer; options: 2-4 concrete, mutually exclusive answers that
  say what to do with the dates, options[0] = the assumption, no "Other". patches: for EVERY option, the edits that
  make the brief follow it (option 0: no edits). Edit = {path, value_json, decision: the conflict id, reason}; paths
  like `logic[id=L12].rule`, `visits[id=V8].window_after`, `relations[+]` (append; value = a full object of that list),
  `logic[id=L5]` (replace; value null removes it), `decisions[id=D2].values`. Paths address the BRIEF as code builds it:
  lists time_convention, schedules, periods, arms, dosing, visits, activities, relations, decisions, events, inputs,
  logic, structures, paths with the same field names as above (visits/periods/arms/relations objects as in the brief:
  visits have name, schedule, period, week, day, day_from, day_to, window_before, window_after, anchor, mode, dose,
  last_dose, note, src, more; a relation value is {frm, to, rule, src: {pages, blocks, rules}, more: []}; a logic value
  is a full logic item).
- accounted: EVERY rule id that you do not cite in any `sources` above: how = "table" with where = the table id,
  activity name or visit id whose cells already hold exactly what the rule says (e.g. an activity rule the table row
  states), or how = "not_scheduling" with where = the reason (background, analysis, storage, reporting, duplicate of
  r_p53_2...). A rule that changes a date, a visit, dosing or participation is never "not_scheduling": cite it in a
  logic item, relation, visit, period, arm, dosing or conflict. Every one of the RULES must end up cited or accounted.
- dropped: each skeleton event/decision id deliberately left out, with the reason ("reporting only", "same as E4").

IDS: reuse the skeleton's ids for the same things (V.., D.., E.., periods, schedules); never rename them. New ids:
logic L1, L2 ..., structures X1 ..., paths P1 ..., conflicts C1 ..., inputs in snake_case. Cite only rule ids that exist
in RULES. Keep the protocol's own numbers exactly.
