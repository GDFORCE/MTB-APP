# TASK: write the protocol's schedule spec

You read a clinical-trial protocol (every page below, each block tagged with an id like `[p12_b3]`) and write ONE JSON
object: the spec of its visit schedule. A program turns the spec into the patient schedule app, so every field is read
by code. Later steps check your spec page by page against the protocol and read the schedule tables with your visit
ids, so choose clear ids and cite blocks exactly.

Rules:
- Only what the protocol states. When the protocol leaves something open or contradicts itself, do NOT guess silently:
  take the most literal reading as the assumption and add a `conflicts` entry with a question for the reviewer.
- Every item cites the block ids it comes from (`blocks`). Quotes must be copied word for word from the cited block
  and be at least 4 words long.
- Cover the whole protocol: schedule tables AND text (visit windows, follow-up, early termination, withdrawal, holds,
  cohorts/arms that change visits, events that add/cancel visits, conditional visits).
- Reply in the response format: the whole spec as one JSON object in the `reply_json` string.

## The JSON object

```
{
 "protocol": {"id", "title", "version", "sponsor", "design": "one sentence on the visit plan", "max_duration_weeks": number|null},
 "trial": {"title", "protocol_id", "phase", "condition", "description", "sponsor_name", "drug", "duration", "total_visits": number},
 "time_hint": "how study days are counted, with a [block] cite",
 "anchor": "<visit id of Day 1 (or Day 0)>",
 "anchor_input": "<name of the date input that sets the anchor, e.g. randomization_date>",
 "screen_input": "screening_date" | null,      // the date input of a screening visit, if there is one
 "day_zero": true|false,                       // true when the anchor is Day 0 (then 'Day 7' = anchor + 7 days)
 "table_ids": ["<block id of each schedule table>"],
 "tables": {"<table block id>": {"cols": [visit id | [visit ids] | null, ...], "skip_rows": n}},   // optional: column -> visit(s); a column covering several visits (e.g. 'Years 2-4') lists them all
 "periods": [{"id", "name", "from": visit id, "to": visit id, "max_weeks": number|null, "desc", "blocks": [...]}],
 "visits": [VISIT, ...],                       // in time order
 "inputs": [INPUT, ...],                       // what site staff enter besides the dates below (see INPUT)
 "decisions": [DECISION, ...],                 // choices made at a visit that change the schedule
 "events": [EVENT, ...],                       // things that can happen at any time and change the schedule
 "rules": [RULE, ...],                         // every protocol statement about timing, visits, holds, endings
 "ends": [ENDING, ...],                        // what ends participation and what visits it adds/keeps
 "holds": [HOLD, ...],                         // what puts a visit on hold
 "arms": [{"id", "at_visit", "ratio", "arms": [names], "rule", "changes_dates": bool, "blocks"}],
 "dosing": {"route", "every", "total_doses", "at_visits": [visit ids], "rules": [text], "line": "one sentence", "blocks"},
 "conflicts": [CONFLICT, ...],
 "paths": [PATH, ...],
 "notes": "anything the reviewer should know"
}
```

The program always provides these inputs itself (do not declare them): the anchor input, the screen input,
`actual_visit_dates` (visit id -> date attended) and `missed_visits`.

### VISIT
```
{"id": "V3", "name": "Visit 3 Week 4", "kind": "fixed"|"screen"|"month"|"entered"|"event",
 "day": number|null,          // study day (fixed visits), counted as day_zero says
 "week": "4"|null,            // the week label if the protocol uses weeks
 "wb": number|null, "wa": number|null,   // window: days before / after the target
 "dfrom": number|null, "dto": number|null, // screen visits only: window in study days relative to the anchor (e.g. -28, -1)
 "months": number|null, "months_to": number|null, // month visits: target = anchor + months calendar months (window to months_to)
 "from": visit id|null,       // a fixed visit counted from another visit's actual date (not from the anchor)
 "only_if": [input id, [values]]|null,  // visit happens only for patients whose input has one of these values
 "waits_for": input id|null,  // event visits every patient will get once this input is entered (e.g. a final visit at a common end date)
 "dose": true|false,          // study drug given at this visit
 "period": period id,
 "timing": "the protocol's own words for when it happens",
 "rule": "one sentence: how the program dates it, e.g. 'V3 target = Day 1 + 27 days, window +/- 2 days'",
 "note": "short note shown to staff"|null,
 "blocks": [...]}
```
- `fixed`: has a study day. `screen`: the screening visit, dated by the screen input. `month`: given in months.
- `entered`: real visit with no stated day: staff enter its date. `event`: only happens when an event/ending adds it
  (early termination, unscheduled); it is listed in an ending's `add`.

### INPUT
```
{"id": "eligible", "type": "date"|"bool"|"choice"|"number"|"text", "stage": "initial"|<visit id>|"any",
 "choices": [values]|null, "triggers": [decision/event ids it drives], "note": "what staff enter"}
```
`stage`: `initial` = entered when the patient is added; a visit id = asked at that visit; `any` = entered whenever it happens.

### DECISION / EVENT
```
DECISION {"id": "D1", "what", "at": visit id, "values": [..], "changes_dates": bool, "effect": "what each value changes",
          "blocks", "lines": [LINE, ...]}
EVENT    {"id": "E1", "name", "trigger", "inputs": [input ids entered with it], "effects": [{"case", "effect"}],
          "changes_dates": bool, "blocks", "lines": [LINE, ...]}
LINE = [[ids it concerns], WHEN, THEN, "inputs it reads", "what happens while the input is missing"]
```
WHEN must be exactly one of: `always` | `<input> is <value>` | `<input> yes` | `<input> no` | `<input> entered`.
Write one LINE per value/case (every value of a decision gets its own line).

### RULE
```
{"blocks": [...], "kind": "timing"|"window"|"condition"|"repeat"|"stop"|"event_effect"|"dosing"|"activity"|"screening"|"eligibility_timing"|"period"|"conflict_hint",
 "applies": [visit/decision/event ids], "when": WHEN (same forms as above), "then": "what the protocol says happens",
 "changes": "yes"|"no"}       // does it change a visit, a date or participation?
```

### ENDING (participation ends or the remaining visits change)
```
{"input": input id, "value": value|null,      // null = any entry of the input (e.g. a date)
 "why": "early termination", "after": visit id|null, "after_all": bool,   // after_all: cancel every later visit
 "keep": [visit ids still done], "cancel": true|false (default true), "ends": true|false (default true),
 "add": [{"visit": visit id (kind event), "offset": days after the input's date|null (null = undated), "from": input id|null,
          "wb": n, "wa": n, "note"}]}
```

### HOLD
`{"input", "value", "visit": visit id put on hold, "note", "dependents": "note for visits counted from it"}`

### CONFLICT (a question for the reviewer)
```
{"id": "C1", "issue", "a": ["quote", [blocks]], "b": ["quote", [blocks]]|null, "assumption": "what the spec uses now",
 "human": true|false (false = harmless default), "question", "options": ["option used now", "other option", ...]}
```
Option 0 must be the assumption the spec uses.

### PATH
`{"src": "routine"|decision id|event id, "text": "the visits in order for this case", "if": [input, value]|[input]|null}`
One routine path plus one per decision value / event that changes the visits.

### Inputs for values (lab results, grades, scores)
When a rule depends on a value staff must enter (a lab value, a grade, a score), declare it as an INPUT with a `type`
of `number` (add the unit and the limit in `note`), `choice` (grades as ordered choices) or `bool` when the protocol
itself turns it into yes/no. If the app could not collect it in any of these forms, say so in `notes` and add a
CONFLICT marked human.
