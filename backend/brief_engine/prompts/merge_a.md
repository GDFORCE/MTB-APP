TASK (merge part A — STRUCTURE): Build the structural half of the Protocol Brief from:
1. SKELETON (ids),
2. TABLE RESULTS (visits, windows, activities from the schedule table),
3. RULES (records from reading every page; each has a rule_id).
You do NOT see the protocol text; everything you need is in these inputs.

Fill:
- protocol: from skeleton.
- time_convention:
  - anchor_visit: the visit that is Day 1 / Week 0.
  - day_zero_exists: decide it from the anchor and the screening days: if Week 0 / the anchor visit is Day 1 and the period before it ends at Day -1, there is NO Day 0 (false). A "Day 0" that only appears as the end of a range in a table header (e.g. "Day -7 to Day 0") is NOT evidence of a Day 0: keep day_zero_exists false and create a conflict about that range in part B. Set true only if the protocol schedules something ON Day 0.
  - week_to_day: the formula consistent with the table (e.g. Week 2 = Day 15 -> "day = 7*week + 1").
  - target_date: how to compute a visit's target date from the anchor date (e.g. "anchor_date + (day - 1)").
  - targets_from: "actual_anchor" unless rules say targets roll from the previous visit's actual date; if the protocol is silent, say "actual_anchor (assumption)".
- schedules: from the skeleton (+ any the tables add). id "main" if only one. who = who follows it. selected_by = the input or decision id that puts a patient on this schedule (e.g. "substudy" input, a randomization or response decision); null when there is only one schedule. src as usual.
- periods: from/to visit ids, max_weeks, extendable_by (event id) if a rule allows extension.
- arms: each randomization / re-randomization / assignment step: at_visit, ratio, arms, rule (who goes where), changes_dates = whether the assignment changes any visit date. Say false explicitly when all arms share the same schedule.
- dosing: route, interval, total doses, at_visits, rules (order vs assessments, observation time, pre-dose sampling, modifications allowed or not).
- visits: every visit from table results + skeleton (including ET/UNS/telephone ones), each with `schedule` (a schedules[].id). day / day_from / day_to: when the table is vague ("Up to -28 days", "Up to Week -4"), take the exact range from the rules (e.g. "Screening activities will take place between Day -28 and Day -1" -> day_from -28, day_to -1). A visit with no fixed timing (unscheduled) gets day null and period "any".
  Repeating visits (cycles, "every N weeks", "Cycle 2-6 Day 1", "until progression"): one visit id for the repeating column, day = its FIRST occurrence, and `note` MUST state the full repeat rule so a programmer can generate every date: interval, what it is counted from (planned or actual previous cycle start / anchor), number of repeats or the stop condition, window per repeat, and any day-within-cycle visits (e.g. "C2-C6 D1: every 21 days from the ACTUAL previous C_D1, 5 repeats, ±3 days; stop at progression or unacceptable toxicity (E4)"). With several schedules, keep visit ids unique across schedules (prefix with the schedule id) and never mix visits of different schedules. anchor = the id its timing is computed from (usually the anchor visit; ET visits often anchor on an event/input such as last dose). dose = dose number at that visit, last_dose = true on the final planned dose. note = anything special (attribution of pre-dose assessments, run-in, telephone).
- activities: from table results, keeping each row's `schedule` (its visits must belong to that schedule); you may merge identical rows; keep variants; keep conditions/notes. Add activities that rules mention but the table lacks.

Every object has src: pages, blocks, rules — fill it with what supports it (a table's block id counts, e.g. "p49_b4", as do footnote blocks like "p50_b7").

Consistency rules you must enforce:
- If a visit has week and day, day must match week_to_day; if it does not, keep the protocol's numbers and add a note.
- Visit ids must be unique and in study order.

MORE (every object has `more`, 2026-12-09): the fields above are an index, never the limit. Whatever a record's fields cannot hold - a question asked at different visits for different schedules or arms, a visit dated from whichever of two events comes first, an exception for one cohort, anything else - goes in that record's `more` as {what: your own short name for it, text: the full statement in the protocol's terms with its numbers, pages}. Never shorten or drop logic to make it fit a field; never move it to another record to make it fit. An empty list when everything fits.
