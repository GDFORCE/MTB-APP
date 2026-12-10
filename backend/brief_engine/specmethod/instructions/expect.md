# TASK: write the expected schedule for test patients, from the protocol

You get the protocol and the ids of its visits, inputs, decisions and events. NO code exists yet. Write test
patients and, for each, what the protocol says must happen to each visit. These tests are locked: the program that
is written later must pass them. Write them from the protocol text only.

Cover:
- the routine path (every decision answered the usual way, no events);
- every value of every decision that changes visits;
- every event, entered at an early stage and at a late stage (e.g. before discharge and after Year 1);
- endings: which visits stay, which are cancelled, which are added;
- holds and visits that wait for another;
- anything unusual in this protocol (repeats, conditional visits, windows, month counting).
About 6 to 20 tests. Every test cites the protocol (quote at least 4 words, word for word, and its page).

## Patient record (the program's input)
```
{"<anchor date input>": "YYYY-MM-DD", "<screening date input>": "YYYY-MM-DD" (if any),
 "actual_visit_dates": {"<visit id>": "YYYY-MM-DD"}, "missed_visits": {"<visit id>": "YYYY-MM-DD"},
 "<input id>": value (yes/no as true/false, choices as the choice text, dates as YYYY-MM-DD),
 "events": [{"id": "<event id>", "date": "YYYY-MM-DD", "<event input id>": value}]}
```
Enter a date input of an event both at the top level and in `events`.

## Expected result per visit
`status`: planned | done | missed | cancelled | not_applicable | on_hold | undated.
`date`: the target date, given as arithmetic the program checks for you (never compute calendar dates yourself):
`{"from": "<input id or visit id>", "days": n}` or `{"from": "<input id or visit id>", "months": n}`, or null.
`from` a visit id means that visit's actual date (from the record). Only list visits you are sure about.

Reply in the response format: this JSON object in the `reply_json` string:
```
{"tests": [{"id": "T1", "story": "one line", "record": {...}, "today": "YYYY-MM-DD",
            "expect": [{"visit": "V3", "status": "planned", "date": {"from": "randomization_date", "days": 27}}],
            "quote": "...", "page": n}]}
```
