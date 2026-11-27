# NCT01852942 condition inventory — first live run, evaluated

27 November 2026. Design [revision 3.1](../protocol-v3-condition-inventory-design-2026-11-27.md); requirement and
amendments in [docs](../protocol-v3-condition-inventory-requirement-2026-11-27.md). **One live run, as approved. It
is incomplete:** the OpenAI account ran out of credit (`credit_balance_exhausted`) after 32 of 35 calls.
Missing:
- the completeness review of the last two sections (S15 "QA, publication, references", S16 "Appendix I");
- the consolidation call, so duplicates are not merged and only program-made links exist.

Everything else completed. All reports were written and are marked incomplete.

## What was run

- **Step 1** (`python -m app.protocol_v3 <pdf> --pages-only`): the public PDF (53 pages, SHA-256 `2767a3f7…`), with
  the LlamaParse markdown saved from the 2026-11-25 run reused as a markdown-only reply. No new parse cost. All 53
  pages were delivered in full.
- **Stage** (`python -m app.protocol_v3.conditions <step-1 folder>`):
  - `gpt-6-sol`, reasoning effort medium (the model's default, not lowered);
  - 16 sections from the protocol's own headings, no AI outline;
  - prewarmed 12-hour cache with the complete protocol as the shared prefix;
  - 4 parallel calls, at most 10 per minute.
- **Artifacts** (local, Git-ignored): `.tmp/condition-inventory/nct01852942/step1/conditions/`, holding
  `inventory.json`, `inventory.md`, `reports/`, `calls/` and `evaluation/`.
- **Reference set:** [nct01852942-condition-reference-2026-11-27.json](nct01852942-condition-reference-2026-11-27.json).
  - It has 94 requirements (127 actions) and 18 cross-section relationships, built from the 57 audited situations
    and the protocol text **before the run's output was read**.
  - All 151 of its quotations verify exactly on their pages.
  - It is not yet reviewed by you.

## Results

The scoring script (`backend/scripts/condition_inventory_score.py`) matches by evidence overlap. I then checked its
misses and mismatches by hand; the hand-checked figure is the one to use.

| Measure | Program | After hand check | Baseline (earlier v3 run, 21 rules) |
|---|---|---|---|
| Reference requirements present | 94/94 (100%) | **94/94** | 14/94 (15%) |
| … as a condition of their own | 81/94 (86%) | 81; the other 13 are branches or actions of a broader condition (e.g. the drug-interaction branches R35–R37 are alternatives of C173) | — |
| Reference actions present | 104/127 (82%) | **126/127 (99%)**. Missing: R23 "resume or increase dose after a reduction". R12's Day 7 call is present but its "day 7" timing was lost | not comparable (engine format) |
| Modality agrees | 67/104 | 29 of the 37 differences are "will" recorded as unstated: the instructions never say how to read "will". 4 are equivalent negations; 2 are scorer mismatches | — |
| Cross-section relationships connected | 14/18 (78%) | 14/18. Unconnected: X08, X10, X12, X15. Linking related conditions is the consolidation call's job, which did not run | 0/18 |
| Distinct requirements merged | — | **2**: post-biopsy and post-vaccine monitoring (R45+R46, in C171); seroma drainage and biopsy complications (R47+R48, in C164). Other flags were separate conditions sharing one long quotation | — |
| Quotations verified on their page | 623/623 (100%) | 4 needed only the source part corrected; none on a wrong page | — |
| Duplicates | 38 requirements matched by more than one condition | Mostly the protocol summary (pages 10–11) restating the body; not merged because consolidation did not run | — |

**Precision:**
- **Size:** the inventory has 394 conditions, 355 from extraction and 39 from review; 236 match no reference
  requirement.
- **Sample:** in a random sample of 25 of those 236, 18 are real pathway requirements, mostly control-arm and
  schedule details the reference set does not list. The other 7 are objectives, endpoints, pharmacy logistics or
  document retention: requirements, but not conditions on the participant's pathway.
- **Estimate:** roughly 17% of the inventory is that kind of noise.

**Review stage:** it added 39 conditions, but no reference requirement depended on them; extraction alone had
already covered the reference set. That is one protocol, and the review stays, as required.

**Caveat:** the 67 program-matched actions whose modality agreed were not individually re-read. The reference set
is incomplete by nature, and recall is measured only against it.

## API usage: estimated and actual

| | Estimated (`--plan`, before the run) | Actual (provider usage, 32 calls) |
|---|---:|---:|
| Calls | 37 + prewarm | 31 + prewarm (2 reviews and consolidation refused: no credit) |
| Input tokens | 1,788,487 | 1,592,127 |
| … cached reads | 1,645,131 | 1,378,570 (hit rate 89%) |
| … cache writes | 44,463 | 213,461 |
| … uncached | 143,356 | 96 |
| Output tokens | 140,000 (reasoning not included) | 169,636, of which reasoning 8,583 |
| **Cost (USD)** | **2.24** (3.64 if reasoning doubled output) | **3.04** |

**Actual cost breakdown:**
- output $1.70 (56%);
- cache writes $1.07 (35%);
- cached reads $0.28 (9%).

**By stage:**
- prewarm $0.22;
- 16 extractions $1.73;
- 1 quotation repair $0.01;
- 14 reviews $1.07.

The three missing calls would cost about $0.25 more.

**Why actual differs from the estimate:**
1. **The per-call task text was billed as a 12-hour cache write ($5 per 1M), not as uncached input ($2 per 1M).**
   The provider's implicit caching writes each whole request, including the variable last message. Of the 213k
   write tokens, 169k are task text, about **$0.51 more than estimated**.
2. **Output was 21% above the estimate** (one section produced 24k tokens), about $0.30.
3. **Reasoning added only 5% to output,** much less than the estimate allowed for.

## Changes applied after the evaluation (no paid calls; 27 November 2026)

| Change | Where | Status |
|---|---|---|
| Explicit cache breakpoints: `prompt_cache_options.mode: "explicit"`, and `prompt_cache_breakpoint: {"mode": "explicit", "ttl": …}` on the protocol message's `input_text` part (syntax from the provider guide and Responses API reference, read 27 November) | `conditions/client.py` (`body`, `_send`) | Default. If the provider rejects explicit breakpoints, the client falls back to implicit caching, then to no cache options, and records each step. A rejected prewarm is never resent as a paid call |
| The list of all conditions is one shared block for every review call (second breakpoint); the first review runs alone to write it | `conditions/run.py`, `requests.titles_message` | Default for ci-2 |
| Modality: "will", "shall", "is to be", "is required" → must; can, at the discretion of → may; will not, no further … → must_not | instructions **ci-2** | Default |
| Every action keeps its own timing (the R12 "day 7" loss) | ci-2 | Default |
| Different triggers stay separate conditions even in one sentence (the R45+R46, R47+R48 merges) | ci-2 | Default |
| Compact JSON replies: one line, no indentation. The first run's replies were indented; minified, the same JSON is 21% fewer output tokens. Replaying all saved replies minified gave an identical inventory (394/394), because the program parses replies and later steps read its own files | ci-2 | Default |
| Every action, including actions the review adds to existing conditions, always gets an explicit timing field (a gap found while testing the above) | `run.py` `_clean_action`, review additions | Default; scores unchanged |
| Leave out objectives, endpoints and logistics (`--option pathway`); summary sections do not repeat the body (`--option summary`) | ci-2 options | **Off by default**; to be measured in a test run before use |
| Not adopted: leaving out "not specified" fields (a missing field could mean "checked" or "forgot"; about 5% saving), and Flex processing (being retired by the provider) | — | Not adopted |
| Estimates use the output sizes measured on this run (8.5k per extraction, 2.5k per review, 22 conditions per section) and price cache writes by mode | `Settings`, `plan()` | Default |

**Check, without calls:** `--plan` for a ci-2 run on NCT01852942 estimates **$2.38**, reasoning not included.
- Explicit breakpoints alone: $2.77, against $3.19 in implicit mode; cache writes drop from $0.95 to $0.25.
- Compact JSON then cuts output from $1.90 to $1.50.

**ci-1 is kept word for word,** with its hash pinned by a test. Rebuilding this run with `--instructions ci-1
--no-calls` reused all 31 saved replies and made no calls.

**Tests:** 21 condition-inventory tests and 75 v3 tests in total pass.

**Not verified until a paid call:**
- that the provider accepts explicit breakpoints together with prewarm;
- that billing follows the guide.

The first run's `reports/usage.json` will show both (`cacheWrite` should then be about the prefix plus the titles
block only).

## Changes considered before more runs (original list)

| Change | Effect | Risk to accuracy |
|---|---|---|
| Explicit cache breakpoint after the protocol message, so task text is uncached input | about −$0.5 per NCT01852942-size run | none; but the parameter syntax must be confirmed from the docs first (that part of the guide was read in summary) |
| Cache the "titles of all other conditions" list as a second shared block for review calls | smaller review input | none |
| Define modality: "will", "shall", "is to be", "are required" → must | correct modality on about 29 actions | none expected |
| Tell the model that objectives, endpoints, pharmacy logistics and document retention are not conditions unless an event triggers them | fewer output tokens, better precision | could drop real conditions: needs a test |
| Ask the summary section to relate rather than repeat requirements stated in the body | fewer duplicates and output tokens | summary-only facts could be missed: needs a test |
| Keep per-action timing ("day 7") when folding several actions into one condition | fixes the R12 timing loss | none expected |

## To finish this run

Add credit to the OpenAI account, then run
`python -m app.protocol_v3.conditions ../.tmp/condition-inventory/nct01852942/step1 --instructions ci-1` from
`backend/`.
- `--instructions ci-1` is needed: saved replies are reused only with the instructions they were made with.
- It reuses the 31 saved replies and makes only the three missing calls, about $0.25.
- The cache from 27 November will have expired, so the prefix is written once more.

A new ci-2 run instead writes to a separate output folder (`--out`). Re-score with:

```
python scripts/condition_inventory_score.py ../docs/audits/nct01852942-condition-reference-2026-11-27.json <inventory.json> --baseline-v3 D:/mtb_tmp/protocol-v3-runs/NCT01852942-2026-11-25/live-run/protocol.v3.json
```

`--no-calls` rebuilds every report from saved replies without calling the model.
