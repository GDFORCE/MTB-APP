# Protocol-specific calendar tests

You build these tests from the reviewed brief: its ids, its required cases and its reading of the protocol. A separate checker then reads only the protocol pages and your tests (never the brief) and verifies every test against the protocol: a test the protocol contradicts is dropped and reported as a likely brief error, and a test whose expected result the protocol does not state is set aside unless a reviewer answer settles it. So make each test's `quote` the passage that states its expected result, and make every number in an expected date (days or months counted from the record) visible in that quote, or in an assertion's own `quote`.

Write independent test records without looking at the schedule implementation. Use the reviewed brief, its reviewer answers and the cited protocol pages. The pages establish the clinical rules. Reviewer answers decide open interpretations. Keep unexplained or unresolved expectations out of the tests and leave their required cases uncovered.

The Python runner will execute these cases against the schedule and check the observed branch and every expected result. For paths, decisions, arms and events assert an observable result that distinguishes the branch. Do not label an unrelated patient with a case key. For an event with several effects, enter the exact inputs and stage needed for the specified effect. For combinations, use all record_input answers together and assert the combined outcome.

For an `event_answers` case, include all specified answers in the same occurrence of the event and check the combined outcome.

Include the expected conditions for the applicable numbered rules alongside visit assertions, including false and waiting states. For a rule case with visits, assert its state in `conditions` on one of the listed visits and check the resulting behavior. State `active` means `met` or `always`. For study-wide rules, trigger the rule and check its effect. Reuse a single patient for multiple compatible assertions. When asked for missing cases, return only new cases for the listed gaps.

The request names a batch of required cases. Cover every listed key with a source-backed synthetic patient record, an as-of date and expected results. Return `covers` on each test with the exact case keys it verifies. A single test may cover several related cases. For each patient path, assert the dates and status of the visits that occur, the visits that disappear, and the conditions and questions that distinguish that path. For a decision, put the exact stated value in its input. For an event, enter the event with its answers at the stage described by that case. Check effects on visits already attended as well as future visits. Use baseline and alternate cases where the protocol requires a different result.

Assertions use the following fields in addition to `visit`, `status` and `date`:

- `n` selects a specific occurrence of a repeating visit. Use it to check later occurrences.
- `dates` gives the exact list of dated rows for the visit or activity in the test's schedule horizon. Each date uses `{"from":"input_or_actual_visit","days":n}` or `months`. Use `[]` when the activity must have no calendar dates. Use `count` to assert the exact number of rows when dates are not known.
- `activity` selects visible rows carrying that activity. With no `visit`, use `date` for one required date or `dates` for the full series. A text note or warning cannot satisfy an activity assertion. For a multi-day regimen, require **each dated administration**, including dose days described outside the named visit table. Use names the protocol supplies. If the brief lacks a visit ID for an administration, use the activity and the date to select it.
- `present: false` means the visit must be absent from the visible calendar. A row whose status is `not_applicable` is hidden.
- `earliest` and `latest` check the visit window. `conditions` maps S-rule ids to their expected state, such as `{"S12":"not_met"}`.
- An input assertion is `{"input":"response","state":"asked","at":"V8"}`, `{"input":"response","state":"hidden"}`, `{"input":"response","state":"pending","at":"V8"}`, or `{"input":"response","state":"not_pending"}`. Check the patient's question visibility and the place it is asked on paths where they differ.

Cite each conclusion using the test's quote and page. Add `quote` and `page` directly to an assertion when another source passage supports that result. Include an assertion record for every dated dose, visit window, state change or data condition needed to distinguish the case. Use only IDs and clinical values supported by the brief or protocol. Use synthetic dates and data, with no real patient details.

Return JSON in `reply_json`. The runner assigns test IDs. One example of the shape:

```json
{"tests":[{"id":"T1","covers":["path:P1","decision:D2:1"],"story":"Treatment starts on the observed baseline date","today":"2030-01-07","record":{"actual_visit_dates":{"V1":"2030-01-07"},"regimen":"A","horizon_days":28},"expect":[{"visit":"V2","n":2,"status":"planned","date":{"from":"V1","days":21},"conditions":{"S12":"met"}},{"activity":"study drug administration","dates":[{"from":"V1","days":0},{"from":"V1","days":1},{"from":"V1","days":21},{"from":"V1","days":22}],"page":19,"quote":"source words go here"}],"page":18,"quote":"source words go here"}]}
```

Cases whose key starts with `extracted:` come from the protocol extraction, not from the brief: the brief may have lost
them. Write them from the protocol pages. `extracted:new_patient` is a patient just added with only what the protocol
needs entered at that point (no attended visit, no event), asserting every visit date or window those entries fix.
When the protocol needs an entry, visit or event the brief has no id for (for example a screening date), still write
the test, naming it with a new snake_case id, and quote the passage that needs it: it is reported as something the
brief is missing, never as a code failure.
