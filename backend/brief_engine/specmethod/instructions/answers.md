# TASK: change the spec to follow the reviewer's answers

The reviewer answered questions about the protocol. Where an answer differs from the assumption the spec used,
change the spec so the schedule follows the answer (visits, days, windows, kinds, endings, holds, decision/event
lines, rules). Change nothing else. Keep every id.

Reply in the response format: this JSON object in the `reply_json` string:
```
{"set": [{"path": "<kind>.<id>.<field>", "value": ...}], "replace": {"<top-level key>": <new value>},
 "remove": [{"kind", "id"}], "notes": "what changed for each answer"}
```
