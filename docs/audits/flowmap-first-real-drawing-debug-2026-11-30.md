# The first real flow-map drawing failed: why, and what was fixed

30 November 2026. NCT02365467 (50 pages) uploaded in Add Trial and analysed with real model calls, on the Flex tier.
This was the first time a real model drew a flow map. Every earlier map was hand-written behind fake clients
(see `docs/audits/flowmap-offline-runs-debug-2026-11-28.md`).

## What happened

| Stage | Result | Cost |
|---|---|---|
| Pages | read (LlamaParse) | billed separately |
| Condition list | 356 conditions, 33 calls, all complete | $0.90 |
| Flow map: frame and 24 groups | 26 calls, all complete | $1.11 |
| Checking | **crash**: `'pending' is not in list` | none |

The job failed after every paid drawing call, before any correction call.

## Why

### 1. The crash

The protocol does not state working days, so the model correctly made them a question. It wrote
`{"value": {"pending": "Q15"}}` instead of `{"pending": "Q15"}`. `timing.Calendar.build` iterated that dict as weekday
names, so `WEEKDAYS.index("pending")` raised. `check._check_pieces` builds the calendar before the convention checks
report anything.

### 2. The map behind the crash: 569 problems, 558 of them blocking

With the crash fixed, the saved map checked to 569 problems. Most were not protocol questions. The model was never
told what fields the program reads:

- **The instructions named keywords but not their fields.** The keyword reference lists names and groups. Most notes
  are empty.
- **The only example map** (`cycles_toxicity`) has 4 steps, no asks, no ADD-target steps, no CHECK, END, EPISODE or
  BRANCH, and no `appliesTo`.
- **The map summary sent in every task taught invented fields.** `map_index` labelled steps with `"from"` and
  `"onlyIf": true`. The model copied both onto its own steps: 71 steps had `"from"` and 16 had `"onlyIf"`. Nothing
  reads either.
- **Fields the model invented, which the program does not read:**
  - an ask's `"role"` and `"name"` instead of `"roles"` and `"text"` (59 asks);
  - `"answerType"`;
  - `"atVisit"` and `"atVisits"`;
  - `"values"` for a choice list (the app reads `"choices"`; two test fixtures used `"options"`, also unread);
  - `"valueType": "enum"` and `"category"`.
- **Silent failures that no check caught:**
  - 48 of 75 ANSWER conditions used `"value"`. The follower reads `"equals"` or `"in"`, so they were never true.
  - 31 of them had no `"ask"`.
  - 37 `appliesTo` were sentences. The follower crashed on them (`'str' object has no attribute 'get'`), so no
    participant could be followed.
- **Roles nobody in the app has:** "investigator", "neurologist", "Clinical Events Committee". `record.py` lets only
  the roles an ask names answer it, and staff log in as `pi` or `crc`. Nobody could have answered those asks.
- **Admin duties drawn as steps:** "retain the signed consent" and "use the discharge CTA as baseline" became 128
  TASK steps with no timing.

Correcting this would have taken 59 correction batches per round, 118 calls in total. Each carried a 22,600-token map
summary, uncached, which is about $4 more. Many problems would have repeated, because the same slip recurred in
every group.

## What was fixed

| Fix | Where |
|---|---|
| Unreadable conventions and site settings count as not stated (dates wait), never a crash | `timing.py` `Calendar.build`, `convention` |
| A condition that is not an object returns Unknown instead of crashing the follower | `conditions.py` `cond` |
| **ITEM SHAPES**: the fields the program reads for inputs, asks, conditions, spans, steps, lanes and arrows; the app roles; what is NOT DRAWN | new `shapes.py` `SHAPES_TEXT`, in the instructions (rule 9) |
| A second example map with exactly the patterns that went wrong, checked to zero problems and followed in a test | `examples/patterns.map.json` |
| The map summary uses real field names (`timing.anchor`, `start`, `startEach`, `appliesTo`), never `from`/`onlyIf` | `draw/run.py` `map_index` |
| Lossless renames on merge: `role`→`roles` (investigator→`pi`, coordinator→`crc`), an ask's `name`/`question`→`text`, `answerType`→`answer.valueType`, `values`/`options`/`answers`→`choices`, value-type synonyms, ANSWER `value`→`equals`, the ask from the arrow it fires on, pending inside `value`. Nothing is inferred | `shapes.canonical`, `draw/merge.py` (reported as `normalized`) |
| New checks: `condition_not_object`, `answer_condition_incomplete`, `role_not_in_app`, `choice_without_choices` (blocking); `field_not_read` (warning, sent back in corrections) | `check.py` `_check_shapes` |
| A correction round sends the map summary once, as a cached block, instead of in every request | `draw/run.py`, `prompts.map_so_far` |
| Instructions version | `fm-5` |

`field_not_read` compares every field with the names the program's code reads (`shapes.read_keys()`: string literals in
the reading modules and the app's flow-map screens). It is generous on purpose: a field is reported only when its name
appears nowhere in that code.

## Measured on the saved NCT02365467 map

| | Blocking problems |
|---|---|
| As drawn (new checker) | 558 |
| After the lossless renames alone | 399 |

The remaining 399 need the model to write the missing information. Guessing it would mean inventing schedule facts.
The largest groups are:
- 178 steps without timing;
- 76 inputs without `recordedBy`;
- 37 sentence conditions;
- 16 CHECKs without `guards`.

These are what the new instructions and example address. Only a redraw with the model can confirm them.

## Cost of a redraw

Free plan with fm-5 (`python -m app.flowmap.draw <step1> --plan`):
- 36 calls, about **$1.62** on Flex, including about 8 correction calls;
- the condition list ($0.90) is reused;
- the instructions grew by about 3,700 tokens, which are cached (about $0.01 a run).

## Tests

- `tests/test_flowmap_shapes.py` (13 tests): renames, each new check, the merge report, the instructions content, the
  cached correction block, and the patterns example followed on a sample record.
- `tests/test_flowmap.py`: the crash, unreadable conventions, and the patterns example in the example-map test.
- Fixtures corrected to fields and roles the app reads:
  - `options` → `choices`;
  - `answers` → `answer.choices`;
  - `"randomization system"` and `"sponsor"` → `crc` and `pi`.
- 202 flow-map and condition-list tests pass.

## Not done

- **The live redraw.** It needs the owner and about $1.60.
- **Correction batching.** Corrections are still batched 12 problems at a time per owner. If a redraw still produces
  hundreds of problems, raise the batch size or group problems by code.
