# Flow-map protocol scheduling: detailed debug, every protocol and every stage (2026-11-28)

Follows [flowmap-offline-runs-debug-2026-11-28.md](flowmap-offline-runs-debug-2026-11-28.md) (how the offline runs
were made, and the first four engine fixes). This pass checks each map against the protocol's own text: schedule
tables, visit definitions and follow-up sections, read independently of the map. It runs patient scenarios the
fixtures never tried (early stop, progression, explant, a late visit, no site calendar). It runs the page reader on
14 protocols nobody had prepared, and checks each stage of the pipeline.

## How to read this

Every defect below has:
- **Sees:** what staff or a patient would see;
- **Protocol:** what the protocol says, with page;
- **Stage:** which part caused it;
- **Now:** fixed, flagged, or still open.

Stages:
1. **Pages:** reading the PDF.
2. **Conditions:** listing every "if/when" requirement (AI).
3. **Drawing:** turning them into lanes, steps and arrows (AI; hand-written by Codex in these runs).
4. **Checker:** the deterministic checks before approval.
5. **Follower:** the engine that computes each patient's dates.
6. **Screens.**

## ChemoID CG03-EOC (100 pages, `.tmp/chemoid-flowmap-test`)

| # | Sees | Protocol | Stage | Now |
|---|---|---|---|---|
| 1 | Cannot approve the trial: 13 blockers | "continue chemotherapy until there is a documented progression, or unacceptable toxicity" (p49); cycles "at the treating physician's discretion" | Checker: a CYCLE lane needed a numeric count | **Fixed.** `repeat.until` is accepted (0 blockers once the map uses it) |
| 2 | A patient past cycle 5 loses cycles 6+ and nothing more is planned | same | Follower: open-ended lanes were capped at `showAhead` cycles in total | **Fixed** |
| 3 | **A patient who progresses never gets the survival calls**; the screen just says "waiting" | "6 and 12 months following Visit F10 there will be a phone call to assess survival status" (p84) | Drawing: progression stops F1–F10, while the calls count from the F10 that took place. Follower: waited silently | **Flagged two ways.** Checker `anchor_can_be_stopped` on `lanes.survival`; at runtime the study team gets the question "Does Survival call still happen, and from which date?". Needs a redraw or a reviewer answer, because the protocol does not say what anchors the calls when F10 never happens |
| 4 | F1–F10 dates count from the first chemo day | "imaging assessment every 8 weeks (+/- 7 days) for the first year" (p43); Table 3.1 "w8 … w96" (p22). Neither says counted from what | Drawing **guessed** the anchor | **Open.** No deterministic check can tell which anchor is right. It should be a reviewer question; see "What the checker cannot judge" |
| 5 | Progression cancels every imaging visit | "Imaging assessments **can** be discontinued if disease progression is confirmed" (p48): optional, not required | Drawing: "can" drawn as a STOP | **Open** (modality; same as 4) |
| 6 | Imaging visits F2–F9 have dates and windows with no supporting text | quoted from the table title "SCHEDULE OF STUDY PROCEDURES" | Drawing: weak evidence | **Flagged:** `value_not_in_quote` (10 items) |
| 7 | Arm 2 regimens follow Arm 1's days | §7.5 headers contradict their own bullets: Regimen 3 header "on day 1" vs bullet "days 1, 8, 15"; Regimen 1 header "PLD and carboplatin" vs bullet PLD only (p52–53). Only Regimen 13 was flagged | Conditions consolidation (faked in this run) | **Open.** Needs the real consolidation call |
| 8 | The schedule shows visit names only | Table 3.1 lists the procedures for each visit: exams, vitals, CA125 labs, CT, HRQOL, AE assessment, drug dispensing (p22–23) | **Engine capability gap:** a step has no list of the procedures done at it | **Open: decision needed** (see below) |
| 9 | Screening rules exist only as a question | "Physical exam and Vital signs only if they haven't been performed within 30 days"; "Lab values are acceptable within 60 days of enrollment" (p23) | Drawing | Open (LOOKBACK conditions exist; not drawn) |
| 10 | Day 8 / Day 15 doses show an exact day | "±24 hour window … for 'Day 1' treatment of weekly treatment or 21- or 28-day cycles" (p50): unclear whether Day 8/15 of weekly regimens count | Drawing did not ask | Open (should be a question) |
| 11 | "Last tamoxifen day" turns overdue as soon as C1D1 is recorded | "Tamoxifen should continue until the day prior to IV chemotherapy" (p23) | Drawing: counted from the C1D1 actually given, a date that is only known afterwards | **Flagged:** `before_its_anchor` |
| 12 | – | Codex typed the study-design diagram and signature page into the page reading, and fitz tables are labelled "llamaparse" | Pages (fixture) | Not a product bug; a provenance error in the fixture |

## COMPARE-ACUTE NCT01399736 (52 pages, `.tmp/flowmap-three-offline/NCT01399736`)

| # | Sees | Protocol | Stage | Now |
|---|---|---|---|---|
| 1 | With two lesions (FFR 0.75, then 0.85) the FFR-guided PCI branch disappears | FFR-guided treatment of every lesion with FFR ≤ 0.80 (p19, p39) | Follower: a condition read only the latest entry | **Fixed** (`which: any/all`); checker `latest_entry_only` flags both lanes |
| 2 | The 72-hour task waits for "time of day" when only a date is entered | "preferably within 72 hours" (p19) | Correct behaviour: hours need a time | Staff must enter the PCI time |
| 3 | Follow-up at Day 30, Day 360, 2 and 3 years | "Follow Up: 30 day, 12, 24 and 36 months" (p5) vs "at 30 and 360 days" (p41) | Drawing: asked as a question | OK (genuine conflict) |
| 4 | – | 11 conditions in 52 pages | Coverage | See "Coverage" |

## Lung chemoradiation NCT01757288 (58 pages, `.tmp/flowmap-three-offline/NCT01757288`)

| # | Sees | Protocol | Stage | Now |
|---|---|---|---|---|
| 1 | **The day after registration, every patient's pre-treatment labs, imaging and pregnancy test are red "Overdue"** | "a. Within 4 weeks prior to study entry; b. Within 6 weeks prior"; "g. … within 7 days prior to registration" (Table 11, p43) | Drawing: lookback rules drawn as visits the day before registration | **Flagged:** `before_its_anchor` (3 items) |
| 2 | **If treatment is stopped early, the 30-day and long-term follow-up never appear** | "A follow-up evaluation will be performed approximately 30 days following completion of all protocol treatment … a minimum of 30 days after the last dose" (p44) | Drawing: follow-up counts from a separate "therapy end" entry that the stop path never records | **Open.** No guard catches this pattern; an early-stop answer-key scenario does (see "The way to right schedules") |
| 3 | Missing visits | Chest CT "Recommended every 6 months for 2 years, then annually" (f); brain CT and labs "At relapse" (e); baseline and week 7 / 3 / 12 / 24-month QoL (p44 §10.3); consult approval before treatment (i) | Drawing: coverage | Open |
| 4 | 30 radiotherapy fractions with nothing supporting 30 | quoted "treatment 5 days per week, in once daily fractions"; the 30 is in the next sentence, "60 Gy in 30 fractions" (p17) | Drawing: the quote stops short | **Flagged:** `value_not_in_quote` |
| 5 | Fractions after the first wait for working days | "5 days per week" (p17) | Correct: business days need the site calendar (owner's rule) | Site calendar must be entered at enrolment |
| 6 | The 30-day visit is shown as "Exact day" | "approximately 30 days" (p44) | Drawing: an unstated window was not asked | Open (should be a question) |

## Valiant Mona NCT02365467 (50 pages, `.tmp/flowmap-three-offline/NCT02365467`)

| # | Sees | Protocol | Stage | Now |
|---|---|---|---|---|
| 1 | Only part of the protocol | The PDF is printed pages 51–100 of a 200-page plan | **Input** | Get the full PDF; no tool can recover it |
| 2 | 1- to 60-month visits backed only by a table title | quoted "Table 9-2: Required Post Operative Follow-Up Schedule and Windows" | Drawing: weak evidence (the values themselves match the table) | **Flagged:** `value_not_in_quote` (7 items) |
| 3 | After a secondary explant, visits stay scheduled to year 5 | "followed for 1 month subsequent to removal of the device" (p28) | Drawing: asked as a question | OK (a genuine doubt) |
| 4 | No assessments per visit | Table 9-1 | Engine capability gap (as ChemoID 8) | Open |

## Coverage: how much of each protocol the map holds

| Protocol | Pages | Conditions | Per page |
|---|---|---|---|
| NCT01852942, **real AI** (scored 94/94 against an independent reference) | 53 | 394 | 7.4 |
| ChemoID (hand-written) | 100 | 46 | 0.46 |
| Lung (hand-written) | 58 | 29 | 0.50 |
| Mona (hand-written) | 50 | 17 | 0.34 |
| ACUTE (hand-written) | 52 | 11 | 0.21 |

Whole areas became one catch-all question: ChemoID `Q_TOXICITY_COVERAGE`, lung `Q_ASSESSMENTS`, Mona
`Q_EXCERPT`.

## Stage by stage: why things fail on any protocol

| Stage | What was found | Status |
|---|---|---|
| 1 Pages | 14 unprepared PDFs, read offline (no LlamaParse): 5 clean; **8 have pictures or scanned pages that cannot be read without LlamaParse** (NCT00318643 has 8 scanned pages; S-100 ARENA has 8 pictures); 1 has letter-spaced words ("w ithin 42 days", numbers intact). The reader blocks rather than guessing | Correct behaviour; LlamaParse (paid, cheap) is needed for picture pages |
| 2 Conditions | The real AI found 94/94 reference requirements on NCT01852942. On the four tested protocols it **never ran**; Codex's lists were 15–35× smaller | Needs a real run |
| 3 Drawing | **Has never run with a real AI on any protocol.** Every map so far was hand-written. All the drawing defects above (wrong anchor, optional drawn as required, missing visits, wiring errors) come from here | The biggest unknown |
| 3b Corrections | Correction rounds fixed only blocking problems | **Fixed:** the 4 new warning types also go back to the AI within the same 2 rounds |
| 4 Checker | Could not see weak quotes, unreachable dates, dates before their own anchor, or latest-entry reads | **4 new warnings** (below) |
| 5 Follower | 4 bugs plus 1 silent wait | **Fixed** |
| 6 Screens | Other arms' visits listed; the patient app showed them as cancelled appointments | **Fixed** |

### New checks added in this pass

| Code | Catches | Found in |
|---|---|---|
| `anchor_can_be_stopped` | A STOP removes a step that others count from, and those others are not stopped too | ChemoID survival calls |
| `before_its_anchor` | A step whose whole window ends before the recorded event it counts from | Lung pre-treatment tests (3), ChemoID tamoxifen |
| `value_not_in_quote` | A day, week, month or count in a step's or lane's timing that its own quote does not show. Allows weeks, months and years, "Day N" numbering, ranges ("days 1 to 5", "12–16 weeks") and words (weekly, annually) | ChemoID 10, lung 1, Mona 7 |
| `latest_entry_only` | A COMPARE on an input recorded more than once, with no `which` | ACUTE 2 |
| Follower clarification `anchor_did_not_happen` | At runtime, a date that counts from a step that was stopped, replaced or missed. The study team is asked instead of seeing a silent "waiting" | ChemoID progression scenario |

All four are non-blocking (shown to the reviewer) and part of the AI's correction rounds. The two example maps get
none of them, so there are no false positives there.

### What the checker cannot judge (and nothing deterministic can)

- Which anchor a timepoint counts from when the protocol does not say (ChemoID 4).
- "Can" versus "must" (ChemoID 5).
- Whether a visit, procedure or rule is missing altogether (lung 3).
- Wiring that is only wrong on one path, such as early stop (lung 2).

These need three things: the AI reading the protocol, an independent review, and **scenario tests written from the
protocol by someone other than the map's author**. Lung 2 and ChemoID 3 were found only by such scenarios. The
fixtures' own scenarios never tried them.

## The way to right schedules for every protocol you accept

No software can promise that every schedule drawn from every PDF is right. The goal that can be met is **never
silently wrong**: every date shown is backed by a quote that states it, and checked by scenarios. Anything not proven
is a visible question, or the protocol is refused. The gates for that:

1. **Pages:** no unread page. Pages with pictures or scans go through LlamaParse.
2. **Conditions:** a real AI run with review and consolidation complete (`run.complete`).
3. **Map:** 0 blocking problems. Each of the 4 new warnings is fixed by the AI or answered by the reviewer.
4. **Answer key:** before approval, someone other than the map's author writes 6–10 patients from the protocol's
   schedule table: each arm or regimen, early stop, progression or withdrawal, a missed visit, a late visit, and the
   end of follow-up. Each patient lists the expected dates and windows. The follower must match all of them
   (`--participants` already runs these).
5. **Reviewer approval,** then enrolment.

A protocol that fails a gate is not scheduled. Today gates 1–3 and 5 exist in code. Gate 4 runs when the
participants files exist, but approval does not require them yet.

## Will a paid run capture 95%? (question of 2026-11-28)

| Part | Evidence today | Can 95% be promised? |
|---|---|---|
| "What happens when" (conditions) | One real run, NCT01852942: 94/94 reference requirements, 126/127 actions (99%). About 17% of the list is noise (objectives, logistics). The reference set was written before the output was read but has not been reviewed by the owner | Likely for this stage, but measured on **one** protocol |
| Links between requirements | 14/18 cross-section links (78%). The consolidation call that links them did not run (credit) | No; not yet measured with consolidation |
| Visits | **Not measured.** The whole base schedule is drawn in one request (`task_frame`), and **no check compares the drawn visits with the protocol's schedule table**. Conditions have full traceability; visits have none | **No.** A missed visit would pass silently |
| One schedule | Yes. The follower gives one date-ordered list per participant covering every lane (screening, cycles, follow-up, event-added visits, holds). The staff timeline and patient app show it as one schedule | Yes for dates. Not yet: procedures per visit, or a trial-level grid |

Schedule tables can be found **without AI** in 14 of 18 protocols tried (`kit.pdf_input.schedule_tables` /
`aligned_table`): ChemoID p22–23, lung p43, Mona p10–11, NCT01852942 p30 and p32, and others. Not found:
NCT01399736, NCT00129740 and NCT04641780 (schedule in text only), and NCT00179777 (aligned text only). Those
columns can be the answer key for visits. The drawer would have to account for every column (a step, or a reason
such as "unscheduled visit"), as it already must for every condition. The same table's marks could then fill
procedures per visit without AI.

### Found while checking this: scrambled text passed as readable (fixed)

NCT02088541 uses a font with no text mapping. Every character is shifted 29 code points ("Selinexor" reads
"6HOLQH[RU", "KPT-330" reads ".37\x10\x16\x16\x13"). The page reader passed **19 pages** as readable text,
including the schedule of assessments on pages 9–11. The old garbled-text check counted only replacement and
private-use glyphs, and only warned.

Now `parse._shifted_share` detects it:
- with a LlamaParse reading, the page uses that reading;
- without one, the page is an error, so it becomes a blocking open item.

The private-use case stays a warning, because Wingdings check marks are normal in schedule tables. Test:
`test_text_scrambled_by_a_font_with_no_mapping_is_detected` (parse tests: 15 passed). The four clean protocols
re-read with no new flags.

## Decisions for you

1. **Paid AI run** (about 2–9 USD per protocol, from the saved plans) on one of these four, to test the drawing
   stage for the first time. Or the "manual answer" mode from the first report.
2. **Procedures per visit:** should a step carry the list of procedures done at it (from the schedule table), so the
   schedule shows what to do at each visit, not only when? This is a schema, engine, drawing and screen change.
3. **Answer key required for approval** (gate 4), with someone named to write it per protocol.

## Changed in this pass

- `backend/app/flowmap/check.py`: `_check_lost_anchors`, `_check_before_own_anchor`, `_check_values_quoted`,
  `_shown`.
- `backend/app/flowmap/follow.py`: `DID_NOT_HAPPEN` / `GONE_NEED`, `_step_time`, and the clarification in
  `_finish`.
- `backend/app/flowmap/draw/run.py`: `SELF_CORRECTED_WARNINGS` in the correction rounds.
- Tests, 3 new in `backend/tests/test_flowmap.py`. Results:
  - flow-map suites: 117 passed;
  - patient routes: 8 passed; trial routes: 10 passed (local replica set);
  - frontend `npm run test:flowmap`: 20 passed.
- `test_flowmap_pipeline.py::test_without_live_nothing_paid_runs` failed once in a combined run and passed in three
  runs after. It exercises only the page reader and condition planning, which were not changed. It looks flaky.
