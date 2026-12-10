# TASK: read one schedule table against the spec's visits

Below are the spec's visits and one table from the protocol. Map every column after the first (activity) column to a
spec visit id, in order. A column that covers several visits (e.g. 'Years 2-4') is the list of their ids. A column that is not a visit (e.g. "Notes") is `null`. A column that is a visit the spec does
not have: add it to `new_visits` (same VISIT shape as the spec: id, name, kind, day, wb, wa, timing, rule, period,
blocks) and use its id in `cols`. If the table disagrees with the spec (a different day or window, a visit the spec
splits or merges), add a `disagreements` entry with a word-for-word quote. Count `skip_rows`: header rows at the top of
the table body that are not activities.

Reply in the response format: this JSON object in the `reply_json` string:
```
{"table_id", "cols": [visit id | [visit ids] | null, ...], "skip_rows": n, "new_visits": [...],
 "disagreements": [{"item", "spec_says", "page_says", "block", "quote", "use": "what to use now", "question", "options"}]}
```
