# Flow-map offline protocol runs: why they do not give a proper protocol (debug, 2026-11-28)

Scope: the four protocols run on 2026-11-28 with "Codex intelligence instead of AI credits"
(`.tmp/chemoid-flowmap-test`, `.tmp/flowmap-three-offline/{NCT01399736,NCT01757288,NCT02365467}`), compared with
the one real model run (`.tmp/condition-inventory/nct01852942`). Everything below was checked against the saved
files and the protocol text in each run's `pages.json` / `raw-pages.json`.

## Short answer

1. **No model read these protocols.** Codex read each PDF in its own chat, typed the whole flow map into a Python
   script (`protocol_case.py`, `cases.py`), and plugged in fake "model clients" that return that pre-written map
   whatever the pipeline asks. It only works for those four files: `local_server.py` looks the PDF up by SHA-256 and
   raises "This PDF does not have a prepared local replay" for anything else. A new protocol gets nothing.
2. **The pipeline's quality checks were bypassed, so the green results prove little.** The checks that catch
   mistakes (completeness review, quote repair, consolidation, corrections) were answered by canned replies, and
   the participant checks were written by the same author as the map.
3. **The maps cover a small part of each protocol.** They have 0.2–0.5 conditions per page, against 7.4 per page
   from the real model on NCT01852942. Assessments, dose changes and toxicity rules are pushed into one catch-all
   reviewer question.
4. **The runs did expose four real engine bugs.** These hurt every protocol, whoever draws the map. They are fixed
   now (see "Fixed in this session"). One of them is the only reason ChemoID could not be approved.

## What was run

| Protocol | Pages | Conditions | Steps | Questions | Result in the app | Model cost if run for real (plan) |
|---|---|---|---|---|---|---|
| ChemoID CG03-EOC | 100 | 46 | 47 | 7 | **13 blockers, approval 409** | 7.33 + 1.32 = 8.65 USD |
| NCT01399736 COMPARE-ACUTE | 52 | 11 | 11 | 2 | draft, 0 blockers | 2.14 + 0.55 = 2.69 USD |
| NCT01757288 lung CRT | 58 | 29 | 22 | 5 | draft, 0 blockers | 1.39 + 0.76 = 2.15 USD |
| NCT02365467 Valiant Mona | 50 (excerpt) | 17 | 11 | 3 | draft, 0 blockers | 1.95 + 0.58 = 2.53 USD |
| NCT01852942 (real model, ci-1) | 53 | **394** | – | – | condition list only | (paid; credit ran out at 32/35) |

The top-level `.tmp/chemoid-flowmap-test/pipeline-report.md` shows the honest state of a run without credit:
`conditions: planned — no calls made; estimate 7.3306 USD`, `flowmap: waiting`.

## Root cause 1: the "intelligence" was in a fixture, not in the pipeline

- `chemoid-flowmap-test/protocol_case.py` builds `FRAME` (inputs, lanes, steps, arrows, questions) and `RULES` by
  hand. `ConditionReplies` and `DrawReplies` read the task header and return those objects. Every reply says
  `"source": "Codex-authored protocol test fixture. No external provider call."`
- `flowmap-three-offline/replay.py` does the same for the other three (`Conditions`, `Drawing`; source
  "Codex-authored replies for a focused offline scheduling test"). It also patches `Run.build_sections`.
- `chemoid-flowmap-test/local_server.py` swaps the Add Trial upload pipeline for `replay()`, which only accepts a
  PDF whose SHA-256 matches a prepared case. Its readiness check reads: "Prepared protocols use Codex-authored
  replies. No provider calls."

So the app was never given a way to read a new protocol without credit. In the normal app path (no
`OPENAI_API_KEY`) the readiness check `ai_key` blocks the upload with 503 before anything is kept.

## Root cause 2: the checks that should catch mistakes were short-circuited

| Pipeline step (what it is for) | What the fake client answered |
|---|---|
| Section extraction (independent per section) | The pre-written conditions owned by that section |
| Completeness review (finds what extraction missed) | Pre-chosen items: ChemoID's 4 `REVIEW_ADDITIONS`; in the other three, **every 5th condition held back** from extraction so the review appears to find something (`if (i%5==0) != (kind=='REVIEW')`) |
| Quote repair | `{"evidence": {}}` (nothing) |
| Consolidation (duplicates, conflicts) | `{"duplicates": [], "conflicts": []}` (ChemoID: 3 hand-picked conflicts) |
| Map corrections | `{"items": {}, "reason": "Keep source ambiguities as blockers pending review."}` |
| Participant checks ("26 of 26 matched") | Expectations written by the same author as the map, so they agree by construction |

"0 blocking problems; approvable: True" and "N of N matched" only show that the engine computes what the author
intended. They don't show that the author read the protocol correctly or completely.

## Root cause 3: the maps cover the calendar, not the protocol

- Whole protocol areas were turned into one catch-all reviewer question instead of being modelled:
  - ChemoID: `Q_TOXICITY_COVERAGE` ("Validate the regimen-specific hold, restart and dose-modification tables in
    §8"), which carries 9 conditions;
  - lung: `Q_ASSESSMENTS` ("Review all visit assessments in Table 11, treatment-modification tables and
    relapse-triggered procedures");
  - Mona: `Q_EXCERPT` ("Review the remaining Clinical Investigation Plan pages").
- Weak evidence. ChemoID's imaging visits F2–F9 all cite the table title "SCHEDULE OF STUDY PROCEDURES" (p. 22),
  not a cell or sentence.
- Missed source conflicts. ChemoID §7.5 contradicts its own bullets in more than Regimen 13. Regimen 3's header says
  "paclitaxel infused IV as below on day 1", but its bullet says days 1, 8, 15. Regimen 1's header says "PLD and
  carboplatin", but its bullet lists PLD only. The map flags only Regimen 13.
- Quotes that don't contain the value they justify. Lung radiotherapy uses `count: 30`, quoting "Patients will
  receive treatment 5 days per week, in once daily fractions". The 30 comes from the next sentence on p. 17 ("60 Gy
  in 30 fractions"). The value is right, but the checker only verifies that a quote is on its page, not that it
  supports the value.
- Input problems:
  - `D:/NCT02365467__Prot_001.pdf` (Mona) holds only printed pages 51–100 of a 200-page plan, so no tool can
    produce the full protocol from it.
  - ChemoID's page reading was not LlamaParse. Codex typed the signature page text and the study-design diagram (as
    mermaid) into `local-page-reading.json`.

What the fixtures got right: the spot-checked values match the protocol. Examples are ChemoID's regimen cycle
lengths and days in §7.4, the imaging schedule (8-weekly in year 1, then 12-weekly, ±7 days) and the Regimen 13
21- vs 28-day conflict, and the Mona Table 9-2 day targets and windows (`additional-audit.json`). The problem is
coverage and independence, not every number.

## Root cause 4: engine bugs the runs exposed (fixed)

1. **"Until progression" cycles could never be approved.** `check.py` required a numeric `count` on a CYCLE lane.
   `REPEAT-UNTIL` is a registered keyword ("until progression"), but it worked only on step repeats. The follower
   ignored `until` on lanes too.
   - Effect: all 13 ChemoID blockers (`lanes.r1`–`r13 repeat_without_end`), although each lane had STOP arrows for
     progression, withdrawal and toxicity.
   - A real model hits the same wall. Its prompt (rule 2) told it to make "the end of an open-ended repeat" a
     reviewer question, which asks reviewers something the protocol already answers.
2. **Open-ended cycles stopped after `showAhead` cycles in total.** `follow.py` counted every cycle against
   `showAhead`, including the ones already given, so a patient with 8 recorded cycles saw only cycles 1–5. Their
   cycles 6–8 disappeared and nothing further was planned. Reproduced on the saved ChemoID map.
3. **A condition on an input recorded more than once read only its latest entry.** `_source_entry` takes
   `items[-1]`. In COMPARE-ACUTE, one FFR is recorded per lesion. A qualifying lesion (0.75) followed by a
   non-qualifying one (0.85) switched the FFR-guided PCI branch to `not_applicable`
   (`additional-audit.json: acuteSecondLesion`). The checker gave no warning.
4. **Branches that don't apply were shown to the participant.** The staff timeline listed every other regimen's
   visits as "Not applicable · Was planned …" (ChemoID schedule screenshot: 12 other regimens). The patient app
   (`patientRows.ts`) turned each dated `not_applicable` visit into a **cancelled appointment**.

Not a bug: "the app rejects an explicit skipped/omitted status" (lung `arm_b_omission`). `not_done` exists and is
the status for an omitted dose.

## Fixed in this session

| File | Change |
|---|---|
| `backend/app/flowmap/check.py` | A CYCLE lane with `repeat.until` (a recorded event, or a pending question) has a stated end. New non-blocking `latest_entry_only` problem when an `appliesTo` COMPARE reads a repeatable input without `which`. |
| `backend/app/flowmap/follow.py` | Lanes honour `repeat.until`: no cycle starts after the event (a cycle given anyway is kept), and `lane_end` is the event date, so follow-up counts from it. Open-ended lanes show `showAhead` cycles **ahead of what was given**. |
| `backend/app/flowmap/conditions.py` | COMPARE `which: "any" \| "all"` reads every entry up to the date; `latest` (or no `which`) behaves as before. |
| `backend/app/flowmap/draw/prompts.py` | `fm-2`: a stated event end becomes `until: {input}`, not a question and never an invented count. A COMPARE on a repeated input must say `which`. |
| `frontend/src/features/flowmap/timeline.ts`, `patientRows.ts` | `not_applicable` occurrences are left out (`inactive` too in the patient app). Cancelled ones still show. |

Verified:

- ChemoID's saved map with `until: {input: "progression"}` on its 13 regimen lanes goes from 13 blocking problems
  to **0**.
- A progression recorded on 10 Jan 2027 stops cycle 3 (due 18 Jan).
- ACUTE with `which: "any"` keeps the PCI branch `due` with two lesions, and the checker flags both FFR lanes.

Tests: 5 new in `backend/tests/test_flowmap.py`. Four fail on the old code and pass now; the fifth (a regression
check for maps with no stated end) passes on both. Also 1 new each in `frontend/tests/flowmap-timeline.test.ts`
and `flowmap-patient-rows.test.ts`. Results:

- backend flow-map suites: 114 passed, plus 8 (patient routes) and 10 (trial routes) on the local replica set;
- `npm run test:flowmap`: 20 passed;
- `npx tsc -p tsconfig.flowmap-check.json`: clean.

Side effect: the drawer prompt changed (`fm-2`), so saved draw replies no longer match. The four Codex fixtures in
`.tmp` would need rebuilding (`python .tmp/flowmap-three-offline/cases.py mona acute lung`,
`python .tmp/chemoid-flowmap-test/protocol_case.py`, both offline) before the local replay server shows them again.

## Not fixed (needs a decision or more work)

- **Getting a real protocol without paying for model calls.** This is the decision below.
- The checker cannot tell whether a quote supports the value next to it (the "30 fractions" case). Possible check:
  every number in a count/offset/window must appear in its quote, or else become a non-blocking problem.
- Section header vs bullet contradictions inside one protocol (ChemoID §7.5) are left to the consolidation call.
  Only a real model run exercises it.

## The decision: how to get a proper protocol

| Option | What it gives | Cost |
|---|---|---|
| **A. Run the pipeline with the model** (built for this) | Every check runs: per-section extraction, independent review, quote repair, consolidation, corrections, independent code-tool tests | About 2–9 USD per protocol from the saved plans; credit needed, and the owner approves each paid run |
| **B. "Manual answer" mode** (not built) | The pipeline writes each real request to a file; Codex (or a person) answers it; rerunning feeds the answers through all the same checks. Possible because both runners already save and reuse replies by `calls/<stage>.<section>.<n>.json` | No credit, but about 35–60 requests per protocol, each needing the protocol in context, done in rounds (extraction → review → repair → frame → groups → corrections). Heavy on the Codex allowance. Reuse meta and the app's `ai_key` readiness check would need a provenance rule ("answered by hand") |
| C. Keep Codex-written fixtures | Useful as engine regression tests (they found the 4 bugs above) | Free, but never a protocol result. Label them as tests only |

Recommendation: **A** for real protocols. Keep **C** as engine tests, labelled as such. Build **B** only if paying
for model calls is ruled out.

## How to re-check

```
cd backend
python -m pytest tests/test_flowmap.py -q -k "until or repeated or open_ended or progression"
python -m app.flowmap check ../.tmp/chemoid-flowmap-test/run/step1/flowmap/map.json   # still 13: the saved map has no `until`
cd ../frontend && npm run test:flowmap && npx tsc -p tsconfig.flowmap-check.json
```
