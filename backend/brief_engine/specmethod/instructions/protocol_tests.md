# Protocol-specific calendar tests

Write independent test records now, before any schedule code exists. Use the reviewed brief, its reviewer answers and the cited protocol pages. The pages establish the clinical rules. Reviewer answers decide open interpretations. Keep unexplained or unresolved expectations out of the tests and leave their required cases uncovered.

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
