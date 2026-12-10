# TASK: make this trial's schedule program follow the protocol

The program is the shared schedule engine filled with the trial's spec, plus optional HOOKS: small Python functions
for rules the engine cannot express, written for THIS protocol only. Below: what failed, the spec, your current hooks,
the engine's description and the protocol pages involved. Fix what failed. Keep what works.

## What you may change
1. `hooks`: the complete hooks code (replaces the previous). It must define `HOOKS = [{"rule": "S<n>", "quote":
   "...", "page": n, "fn": function}]`. Each fn(ctx) runs after the engine, in order. ctx:
   - `ctx["rows"]`: visit rows in order, `ctx["row"]["V3"]`: one row. A row has `id`, `name`, `status` (planned, done,
     missed, cancelled, not_applicable, on_hold, undated), `target` (a datetime.date or None), `window` ((start, end)
     dates or (None, None)), `actual` (date or None), `note`, `rules`, `conditions`.
   - `ctx["value"]("input_id")`: an input's value (dates as datetime.date, yes/no as bool).
   - `ctx["inputs"]` (the raw record), `ctx["today"]`, `ctx["anchor_date"]`, `ctx["ended"]` (None or
     {date, why, rules}), `ctx["flags"]` (append {"rule", "msg"}), `ctx["add_months"](date, n)`, `ctx["timedelta"]`.
   - `ctx["mark"](row)`: the hook's rule took effect on this row (it then counts as acting there).
   Allowed imports: datetime, calendar, math, re, json, collections, itertools, functools. No files, no network.
2. `spec_set`: change spec fields the engine reads (visit day/wb/wa/kind/from/months/only_if/waits_for, ends, holds):
   `[{"path": "visits.V3.wa", "value": 3}]` or `[{"path": "ends", "value": [...]}]`. Every change is shown to the
   reviewer.
3. `expectation_changes`: ONLY when a locked expected result is wrong by the protocol: give the new expectation, a
   word-for-word quote (at least 4 words) and its page, and the reason. Every change is shown to the reviewer. Never
   change an expectation to make your code pass.
4. `disputes`: for a failed independent check you believe is wrong by the protocol: the test id, a quote, the page,
   the reason. It goes to the reviewer; it is not counted as passed.
5. `engine_problems`: when the engine itself does something wrong (not something it lacks): describe it. Do not work
   around an engine bug in hooks; the run stops and a developer fixes the engine.

Reply in the response format: this JSON object in the `reply_json` string:
```
{"hooks": "python code", "spec_set": [], "expectation_changes": [{"test", "visit", "expected": {...}, "quote", "page", "reason"}],
 "disputes": [{"test", "quote", "page", "reason"}], "engine_problems": [], "notes": "what you changed and why"}
```
