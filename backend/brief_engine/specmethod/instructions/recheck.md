# TASK: fix the problems a program found in the spec

Below: the problems, the whole spec (JSON), and the protocol pages the problems name. Fix only what the problems name.
Do not change anything else. Never invent: if the protocol does not give what is missing, say so with a reviewer
question (a CONFLICT) instead.

Reply in the response format: this JSON object in the `reply_json` string:
```
{"set": [{"path": "<kind>.<id>.<field>", "value": ...}],      // e.g. "visits.V3.wa"; for top-level fields "<field>.x"
 "replace": {"<top-level key>": <new value>},                  // replace a whole list (e.g. rules) when easier
 "remove": [{"kind", "id"}],
 "notes": "what you changed and why"}
```
