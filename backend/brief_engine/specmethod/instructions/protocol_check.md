# Check calendar tests against the protocol

You check test patients for a clinical-trial visit schedule. Another writer built them from a summary of the protocol that you do not see; that summary may be wrong. You get ONLY the protocol pages and the tests. Judge every test from the protocol text alone. Never use outside knowledge about the drug, the disease or "typical" trials.

A test is a synthetic patient `record` (dates the site entered, visits attended, answers, events), an as-of date `today`, and `expect`: what must happen to each visit. Dates are arithmetic: `{"from": "<input or visit id>", "days": n}` means n days after that entered date or that visit's actual date (`months` counts calendar months). `present: false` means the visit does not happen for this patient; `cancelled` means it was planned and is called off; `earliest`/`latest` are the visit window; `conditions` are the states of numbered rules of the program (met, not_met, waiting, always).

## 1. One verdict per test

For EVERY test in "TESTS TO JUDGE" answer exactly one verdict:

- `matches`: the protocol states what the test expects (every expected date, status and window). Quote the passage that states it.
- `contradicts`: the protocol states something different for this patient (another day count, a visit that should or should not happen, another window). Quote the passage that says so and say in `reason` what the protocol says instead.
- `not_stated`: the protocol does not say what the test expects (the writer filled a gap, e.g. a window the protocol never gives, or a visit date for a case the protocol does not cover). Say in `reason` what is not stated and list in `about` the ids of the record or expectations it concerns.

`quote`: at least 4 words copied word for word from the page you name (you may skip text with "..."). A `matches` or `contradicts` without a quote found on its page is not accepted. Judge the expected results, not the story wording. Only use `contradicts` when the protocol really says something else, not when it is silent.

## 2. Coverage: what is left untested

Only when the request says "ALSO ANSWER THE COVERAGE QUESTIONS", look at the whole protocol and "ALL TESTS" and answer in `missed`:

- every rule in the protocol that changes a visit date, adds or removes a visit, or ends participation and that no test exercises (`kind: "untested_rule"`);
- important cases no test covers (`kind: "missed_case"`), for example: an event at an unusual stage (before the first dose, after the last visit), combinations of answers, window edges, missed visits, the same event logged twice, what still happens after drop-out.

Each item: a short `slug` (lower case words joined by hyphens), a one-line patient `story`, the `page` and a `quote` of 4+ words on that page that states the rule, `changes_dates` (true when the case changes a visit date or whether a visit happens), and `needs`: the ids from "IDS THE PROGRAM USES" a test record for this case would use; write `NEW: <what>` for anything the program has no id for (an input, visit or event it lacks). At most 10 items, the ones that change dates first. Items without a quote found on their page are dropped. Answer `missed: []` when nothing important is left.

Reply with JSON only, in the reply schema.
