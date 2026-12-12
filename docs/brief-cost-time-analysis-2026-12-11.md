# Brief pipeline: cost and time, step by step (2026-12-11)

Measured on CG03-EOC (run `.tmp/flowmap-uploads/62dda7e9…/brief`, 100 pages): `costs.jsonl` (every call's tokens and
seconds), the saved requests under `hand/requests/`, `template/request.json`, and the code in `backend/brief_engine/`.
Prices: OpenAI Standard, gpt-6.2-sol $2.00 in / $0.10 cached / $10.00 out per 1M (over 272k input tokens: $4.00 /
$0.20 / $15.00), cache write 1.25x input; gpt-6.1-terra half of sol. Output is 5x input and is also what takes the time
(about 75-80 tokens a second on CG03).

Already changed today (commit 869b0b6): working prompt cache, narrative 8 at a time, paths + where together, one owner
per rule, fewer questions. The numbers below are CG03 as it ran, before those changes, unless marked.

## The chain and where the minutes go

```
parse (LlamaParse) -> skeleton -> [tables | sweep] -> merge A -> merge B1 -> merge B2 -> fix-up -> QUESTIONS (person)
-> apply answers -> rules -> [paths | where] -> handoff -> test patients (2) -> template + fix rounds -> check
```
Every arrow is a wait: a step starts only when the one before it is done. The person answering questions is the
longest single wait; after that, the long single answers (merge, apply, template) decide the clock.

## Step by step

| # | Step | Calls | Input / output tokens | Cost | Time | What decides it |
|---|---|---|---|---|---|---|
| 1 | Skeleton | 1 strong | 118k / 8.5k | $0.65 (Claude) | 69 s | whole protocol once |
| 2 | Tables | 5 strong | 62k / 17k | $0.63 (Claude) | 148 s summed, parallel | one per schedule table |
| 3 | Sweep | 33 cheap | 482k / 74k | $1.40 (Claude) | 422 s summed, parallel | 4 pages per call, 1 page overlap |
| 4 | Merge A | 1 strong | 62k / 20.5k | $0.33 | 265 s | 20k tokens of output |
| 5 | Merge B1 | 1 strong | 83k / 20.5k | $0.37 | 302 s | waits for A |
| 6 | Merge B2 | 1 strong | 117k / 20.3k | $0.44 | 230 s | waits for B1 |
| 7 | Fix-up | 1 strong | 66k / 2.7k | $0.16 | 32 s | up to 2 rounds |
| 8 | Questions | person | 34 questions | $0 | longest wait | |
| 9 | Apply answers | 1 strong | 74k / 24.7k | $0.40 | 280 s | 24.7k tokens of edits for 34 answers |
| 10 | Rules | 25 strong | 830k / 130k | $2.95 | 1,927 s summed, 3 at a time | 930 rules written |
| 11 | Paths | 7 strong (6 paid) | 922k / 19k | $2.04 | 324 s summed | 153k-token prefix per call |
| 12 | Where | 9 (by hand) | ~1.3M / ~25k est. | ~$2.8 est. | ~5 min est. | same 153k prefix |
| 13 | Test patients | 2 (by hand) | ~88k + ~73k in | ~$0.6 est. | ~3-5 min est. | whole protocol each, one after the other |
| 14 | Template + fix rounds | up to 7 (by hand) | **316k prefix** + code each round | **~$8-12 est.** | **~1-2 h est.** | whole program rewritten every round |

The template estimate: the writer's prefix is 315,649 tokens (`template/request.json`): brief.md 202,510,
brief.json 63,084, protocol pages 46,797, instructions 3,203. That is over the 272k long-context line, so every
template call is billed at the higher rate. A round sends the whole schedule.py back (tens of thousands of tokens) and
gets the whole file again (CG03's hand version: 368k characters).

## What makes the late steps big

brief.md is 750 KB (about 200k tokens):
- "Scheduling rules for the programmer": about 110k tokens, 930 rules of 475 characters on average. Inside them,
  "if input missing" is 21%, "inputs:" 14% and "source:" 13% of the text.
- "Part B - YAML": about 40k tokens. This is the same content as brief.json (63k), and the template writer gets both.
- Paths 15k, where 15k, the rest small.

Everything after the rules carries this text again: paths and where (153k prefix), test patients, every template
round. So the size of the rules section sets the cost of the second half of the run.

Where the 930 rules came from: activities 198 (from 69 records), visits 130 (22), conflicts 128 (50), relations 125
(42), events 116 (26), decisions 96 (12), dosing 95 (1). Conflicts write their resolution again as rules, although
apply-answers has already written it into the records it changed.

## Waste found, by step

**Merge A / B1 / B2 (13 min, one after another).** B1's prefix includes A's whole output and B2's includes A's;
they cannot overlap as written. Their time is output: ~20k tokens each. No cheap fix without changing what the model
sees; the Fast tier (2x price, ~$1.5 more per protocol) is the only time cut here.

**Apply answers (280 s, 24.7k output).** All 34 answered conflicts are sent, although 20 of the 34 answers were the
assumption the brief already used (options[0]). The edits it writes replace whole records.

**Rules (step 10).** Fixed today: one owner per rule. Not yet: conflicts still write rules for what apply-answers put in
the records; the format repeats "if input missing: do not infer" and the same page list on most lines.

**Paths and where (steps 11-12).** Fixed today: cached prefix (about $4.90 -> ~$0.70 for CG03), run together.

**First call goes alone (all parallel steps, added today).** Correct for cost, but every other call waits for the
whole first answer (a rules batch: ~70 s; a paths call: ~50 s). OpenAI's documented `prewarm` writes the cache without
an answer in a few seconds; the others could start after that instead.

**Run memory (every call).** About 18k characters (~4.5k tokens) of ids and answers appended after the task, so it is
never cached: ~90 calls x 4.5k = ~400k input tokens a run (~$0.80). It is the same for a whole stage (it changes only
when a stage finishes), and the stages that need ids most (narrative, template, fix-up, apply) already carry the whole
brief.

**Test patients (step 13).** The two readings run one after the other; the second does not need the first.

**Template (step 14).** The largest cost and time of a paid run:
- the prefix carries the brief twice (brief.md's YAML part and brief.json) and goes over 272k (double price);
- each fix round returns the whole file;
- a run keeps going until the same failures repeat 3 times.

## Improvements, ranked

Accuracy: "none" = the model sees the same facts and the same checks decide; "check" = needs one comparison run.

| # | Change | Saves (CG03-sized) | Accuracy |
|---|---|---|---|
| T1 | Template fix rounds return edits (replace this exact code with that), applied by code; round 1 still writes the whole file | ~$4-7 and ~1 h | none |
| T2 | Template prefix: send the brief once (drop brief.md's YAML part, keep brief.json) -> under 272k | ~half of every template call | none |
| T3 | Template: stop after 2 rounds in a row with no improvement (now: same failures 3 times) | 1-3 rounds | small: a late fix is cut off |
| C1 | Cache prewarm instead of "first call goes alone" | ~1 min per parallel step | none |
| C2 | Run memory goes into the cached prefix (same text for a whole stage) | ~$0.80 | none |
| P1 | Test-patient readings run together | ~2-4 min | none |
| R1 | Rule format: write "if input missing" and the page list only when they say something specific | ~25-35% of rule output, and of every later prefix | check |
| R2 | Conflicts: covered by the records apply-answers changed (same strict check as today's covered_by) | up to ~100 rules | check |
| A1 | Apply answers: answers equal to the assumption are sent as "check only, change if the brief differs" | part of 24.7k output, ~2 min | check |
| F1 | Fast tier for the single long calls (merge A/B1/B2, apply, template round 1) | ~10-15 min | none; costs ~2x for those calls |

Not recommended: a cheaper model or lower reasoning effort for merge, rules or template (that is where accuracy comes
from); Batch or background requests (hours of waiting).

## Expected result (estimates until one paid run measures them)

| | Cost | AI time on the clock |
|---|---|---|
| CG03 as it ran, all on OpenAI incl. template | ~$18-24 | ~2.5-3.5 h |
| With today's commit | ~$13-17 | ~2-3 h |
| + T1-T3, C1, C2, P1 | ~$6-8 | ~50-70 min |
| + R1, R2, A1 | ~$5-7 | ~45-60 min |
| + F1 | +$1.5-3 | ~35-45 min |

## How to measure

One paid run on a new protocol after the changes; `costs.jsonl` now records cached and cache-write tokens per call,
`machine_time.jsonl` the stages, `template/status.json` the rounds.
