# Compact CG03 brief pilot

The pilot starts from a saved CG03-EOC extraction. It covers Arm 1 after eligibility clearance, regimen selection at T4, the R1 and R3 treatment calendars, the first two follow-ups, and withdrawal at three points in the schedule.

Run from the repository root with the brief engine's Python environment.

```powershell
$run = Join-Path (Get-ChildItem .tmp/flowmap-uploads -Directory -Filter '62dda7*' | Select-Object -First 1).FullName 'brief'
python -B -X utf8 backend/brief_engine/tools/run_cg03_compact_pilot.py --run $run --out .tmp/compact-cg03-pilot
```

The runner checks the brief's quotes against the saved protocol pages and confirms its referenced reviewer answers. It then builds ordered paths with shared steps, locks the expected outcomes, and checks the local template and any archived attempts through the existing isolated schedule evaluator.

| File | Contents |
|---|---|
| [cg03_compact_brief.json](cg03_compact_brief.json) | The scoped behavior, inputs, date rules, and protocol evidence. |
| [cg03_compact_schedule.py](cg03_compact_schedule.py) | The local schedule implementation. The exporter fills in its rule data from the brief. |
| `paths.json` | Ordered paths referencing shared steps. |
| `coder_request.txt` | The brief, recorded reviewer answers, paths, and derived test expectations. |
| `locked_tests.json` | The derived cases plus separate source-reviewed scenarios held out of the coder request. |
| `report.json` | Quote count, test results, estimated prompt tokens, and local check times. |

The undated-withdrawal case exercises the schedule runner directly. The app requires a date when staff log an event. The token report includes the current full-protocol prefix and the compact slice request. Those figures cover different amounts of protocol logic. The report measures offline execution. Model latency, billed cost, and live repair counts require a run through a configured model.
