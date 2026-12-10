# TASK: check these pages against the spec

Below is the spec of a protocol's visit schedule (ids, one line each) and a few pages of the protocol. Read every
block on these pages. Report ONLY:
1. `add`: schedule content on these pages that the spec does not have: a visit, an input staff must enter, a decision,
   an event, a rule (timing, window, hold, ending, conditional visit, repeat), an ending or hold, a reviewer question.
   Use the spec's shapes (described below) and cite the blocks. Use the spec's existing ids when you refer to visits.
2. `disagree`: where these pages say something different from the spec (a day, a window, who gets a visit, what an
   event does). Quote the page word for word.
Do not repeat what the spec already has. Do not rewrite the spec. Pages with nothing new go in `pages_checked` only.

Shapes: VISIT {id, name, kind fixed|screen|month|entered|event, day, wb, wa, timing, rule, period, blocks};
INPUT {id, type date|bool|choice|number|text, stage initial|<visit>|any, choices, triggers, note};
DECISION {id, what, at, values, changes_dates, effect, blocks, lines}; EVENT {id, name, trigger, inputs, effects, changes_dates, blocks, lines};
LINE [[ids], WHEN, THEN, inputs, if-missing]; WHEN = always | <input> is <value> | <input> yes | <input> no | <input> entered;
RULE {blocks, kind (timing|window|condition|repeat|stop|event_effect|dosing|activity|screening|eligibility_timing|period|conflict_hint), applies, when, then, changes yes|no}; ENDING {input, value, why, after, after_all, keep, add}; HOLD {input, value, visit, note};
CONFLICT {id, issue, a: [quote, blocks], b, assumption, human, question, options}.

Reply in the response format: this JSON object in the `reply_json` string:
```
{"pages_checked": [page numbers], "add": {"visits": [], "inputs": [], "decisions": [], "events": [], "rules": [], "ends": [], "holds": [], "conflicts": []},
 "disagree": [{"item", "spec_says", "page_says", "block", "quote", "use", "question", "options"}]}
```
