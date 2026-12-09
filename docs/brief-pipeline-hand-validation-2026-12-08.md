# Brief pipeline validation on 11 protocols, run by hand (started 8 Dec 2026)

Owner's request: run each uploaded protocol strictly through the brief pipeline, no LLM credits. LlamaParse reads the
PDF (paid, allowed); every model request (skeleton, tables, sweep, merge A/B1/B2, fix-up, apply answers, narrative,
template) is answered by Claude by hand through `.tmp/hand-runs/hand_llm.py`, which runs the real pipeline and
validates each answer with the pipeline's own schema. Reviewer questions are answered from the protocol through
`engine_cli.py answer`. Trials are saved as the local PI through the app's routes (`POST /api/trials`,
`PUT /api/trials/{id}/brief`) with `.tmp/hand-runs/save_trial.py`. All older PI trials were deleted first
(backup `D:\mtb_backups\mtb_local_dev-before-trial-cleanup-2026-12-08`).

## Results

| # | Protocol | Pages | Model requests | Reviewer questions | Extract | Template check | Local trial |
|---|---|---|---|---|---|---|---|
| 1 | CORONARY (CABG off/on pump) | 44 | 28 | 4 | done, 0 errors, 1 warning | **passed**: 55/55 rules act, 51/51 shown, 6/6 paths, dates 4/4, enrolment 4/4, 33 simulated patients 0 problems, repeats 1/1 | `eb82c9a4-ce0e-400a-9cc3-4921a8a23ec9` |
| 2 | CRD-09 (paclitaxel BE crossover) | 69 | 36 | 2 | done, 0 errors, 0 warnings | **passed**: 62/62 rules act, 58/58 shown, 9/9 paths, dates 8/8, enrolment 8/8, 71 simulated patients 0 problems (2 to review) | `c76b6f7e-7c1f-4a7b-976d-09eb2a01148b` |
| 3 | protocol.pdf (CR150-16, doxorubicin liposome BE crossover) | 77 | 45 | 2 | done, 0 errors, 0 warnings | **passed**: 79/79 rules act, 77/77 shown, 8/8 paths, dates 2/2, enrolment 16/16, 180 simulated patients 0 problems (1 to review) | `08bc4d69-394b-4e7c-b5ff-fd545262cebe` |
| 4 | Everolimus CR178-17 (steady-state BE crossover) | 77 | 46 | 3 | done, 0 errors, 0 warnings | **passed**: 69/69 rules act, 67/67 shown, 9/9 paths, dates 2/2, enrolment 14/14, 128 simulated patients 0 problems (1 to review) | `4c6ec8c3-3eca-4692-ae2f-9802a1b63b26` |
| 5 | NCS-CT-006 AL-Benz (acne, clinical endpoint BE) | 73 | 33 | 4 | done, 0 errors, 0 warnings | **passed**: 45/45 rules act, 42/42 shown, 12/12 paths, dates 4/4, enrolment 4/4, 76 simulated patients 0 problems (2 to review) | `d816ca94-337c-4d19-a8cc-b6835ceb8fc3` |
| 6 | CG03-EOC ChemoID (ovarian cancer, 13 regimens, cycles until progression) | 100 | 52 | 4 | done, 0 errors, 13 warnings (rule ids I mis-cited by hand) | **passed**: 103/103 rules act, 102/102 shown, 13/13 paths, dates 11/11, enrolment 11/11, 176 simulated patients 0 problems (3 to review), repeats 1/1 | `925a9b48-4e81-445e-88e0-e0e8df6f747b` |
| 7 | P16 Phase II (TRC160334, ulcerative colitis) | 100 | 47 | 3 | done, 0 errors, 0 warnings | **passed** (after 1 fix round): 58/58 rules act, 55/55 shown, 9/9 paths, dates 7/7, enrolment 7/7, 120 simulated patients 0 problems | `a5bd7d71-89f3-4745-8538-86c8b00c6772` |
| 8 | S-103 Syneos (BP11 vs Xolair, CSU) | 100 | 45 | 1 | done, 0 errors, 0 warnings | **passed** (after 1 fix round): 60/60 rules act, 57/57 shown, 10/10 paths, dates 10/10, enrolment 10/10, 190 simulated patients 0 problems (2 to review) | `845e521f-f480-4f60-a706-aaedee0ffa91` |
| 9 | Protocol Amendment 1 V2.0 (BP11-301, same study as S-103) | 100 | 45 (reused) | 1 | done, 0 errors, 0 warnings | **passed** first time: 60/60 rules act, 57/57 shown, 10/10 paths, dates 10/10, enrolment 10/10, 190 simulated patients 0 problems (2 to review) | `e426916a-22c4-4b7b-a961-cd4eba1775d2` |
| 10 | S-100 ARENA (APD334-202 etrasimod, Crohn's disease, 5 substudies) | 191 | 96 | 3 | done, 0 errors, 4 warnings (my merge slips, see below) | **passed** first time: 162/162 rules act, 144/144 shown, 22/22 paths, dates 14/14, enrolment 26/26, 374 simulated patients 0 problems (7 to review), repeats 2/2 | `38a1b7b0-cfdc-46cb-9d52-400652c1d854` (duplicate `735d8cc6-7faa-42d1-b603-3b91b1ef1c7d`, see below) |
| 11 | Ptc_PICN_V1 A2 (CLR_10_13, PICN vs Abraxane, metastatic breast cancer) | 249 (56 protocol + CTCAE) | 95 | 2 | done, 0 errors, 0 warnings | **passed** first time: 40/40 rules act, 32/32 shown, 9/9 paths, dates 2/2, enrolment 5/5, 88 simulated patients 0 problems (0 to review) | `1317e477-52a3-45a6-8a74-46295148877f` |

## Per protocol

### 1. CORONARY (work folder `.tmp/flowmap-uploads/3f9fe326…/brief`)
- Schedule (Table 4, p19): Pre-op (V1, entered) → OR Day (V2 = surgery, day 0) → Day 1 → Day 2 → Discharge (V5, entered)
  → Day 30 → 6 months (phone) → Year 1 → yearly phone calls from Year 2 → Final visit on the study's common end date.
- Reviewer answers: C1 follow-up ends at the common end date (the protocol says both 4-6 and 3-7 years);
  C2 no visit windows (none stated); C4 death/discontinuation cancel the rest, no early-termination visit;
  C6 an early study stop puts the final visit on the stop date.
- Pipeline findings: one report warning (a duplicate "average 5 years" rule marked not-scheduling but flagged as date-changing).
  No fix-up round was needed.

### 2. CRD-09 (work folder `.tmp/flowmap-uploads/e86f03d5…/brief`)
- Schedule (Annexure I, p64): Screening V1 (period I dosing − 10 days up to check-in) → Period I: check-in V2 (Day 0),
  dosing V3 (Day 1 = `period1_dosing_date`), 24 h V4, 48 h check-out V5 → Period II: dosing V7 at least 21 days after
  the actual V3 (no latest date), check-in V6 = V7 − 1, V8 = V7 + 1, end of study V9 = V7 + 2 → telephone call V10
  30 days after the last dose.
- Reviewer answers: C1 period II planned at the earliest allowed date (V3 + 21 days), no latest date; C2 after
  withdrawal only the 30-day telephone call remains. The pipeline resolved C3–C6 itself (pregnancy and termination
  handled like withdrawal, screening window, the call stays at 30 days).
- Withdrawal-type endings (withdrawal, needed dose change, pregnancy after randomization, investigator withdraws after
  non-protocol medication, study termination) keep only the V10 call, dated from the last dose given; none when no
  dose was given. Not eligible, screen failure and pregnancy before randomization cancel everything left.
- To review (simulator limit, not a template fault): the simulator answers yes/no inputs only with "yes", so the
  "investigator withdraws after non-protocol medication" branch (D5/E6 = no) is not tried by it; `PATH_EXAMPLES["P3"]`
  covers it.
- Process slip: `save_trial.py` was run twice, creating a duplicate trial; the duplicate (`2300f42c…`) was removed from
  Mongo (no delete route exists).

### 3. protocol.pdf = CR150-16 (work folder `.tmp/flowmap-uploads/0bec25c8…/brief`)
- Schedule (table of events p11-12, Tables 1-3 p37-39): Screening V1 (within the 20 days before randomization, or the
  same day) -> Day 0 V2 = `randomization_date` (check-in) -> Day 1 V3 dose 1 -> ambulatory PK visits V4-V9 at the actual
  dose 1 + 2, 4, 7, 10, 14, 20 days (49-504 h) -> V11 dose 2 exactly 28 days after the actual dose 1, check-in V10 the day
  before -> V12-V17 at the actual dose 2 + 2, 4, 7, 10, 14, 20 days; V17 (Day 49) is the end of study.
- Reviewer answers: C1 the withdrawal visit is on the withdrawal date (protocol only says end-of-study procedures are
  done on premature withdrawal); C2 Period II visits count from the actual Period II dose (samples are hours post dose).
  C3-C6 kept as assumptions (no day window on ambulatory visits; check-in and dosing separate visits; 20-day screening
  kept although the serum pregnancy test must be within 20 days of dosing; label dose-delay text does not apply).
- Withdrawal (any reason), infusion over 1 hour and sponsor termination cancel visits from that date and add the
  withdrawal visit on that date; not eligible / screen failure cancel everything after screening.
- Not calculable: nothing fixed is missing; V1 has a window only until `screening_date` is entered.
- Pipeline findings: none blocking. Simulator review item: D2 (same-day enrolment) is marked date-changing but gives the
  same visits once the screening date is entered (expected: the dates come from the entered dates). Model requests:
  skeleton 1, sweeps 26, tables 6, merges 3, apply 1, narrative 6 + paths 1, template 1.

### 4. Everolimus CR178-17 (work folder `.tmp/flowmap-uploads/714c973f…/brief`)
- Schedule (time and events p11-12, Tables 1-5 p38-44): Screening V1 (within 21 days before randomization, or the same
  day) -> Day 0 V2 = `randomization_date` (check-in at least 12 h before dosing) -> Day 1 V3 first dose at the clinic,
  then once daily at home -> Day 6 V4 (+/- 1 day) -> Day 11 V5 check-in -> Day 12-14 V6-V8 in-house dosing, full PK on
  Day 14 -> Day 15 V9 24 h sample and crossover (no washout) -> Day 20 V10 (+/- 1 day) -> Day 25 V11 check-in -> Day
  26-28 V12-V14, full PK on Day 28 -> Day 29 V15 end of study. Every Day n = actual first dose + (n - 1) days.
- Reviewer answers: C1 study days count from the actual first dose (the protocol's days are dosing days); C3 the
  withdrawal visit is on the withdrawal date; **C2 is a judgement call**: the protocol only says the drugs-of-abuse and
  alcohol tests "should be negative prior to dosing in each period"; answered Day 0 positive = not randomized (inclusion
  criteria 1-2), Day 11/25 positive = withdrawn with the withdrawal visit that day. Owner to confirm.
- Withdrawal, vomiting within 4 h after the Day 14/28 dose and sponsor termination cancel visits from that date and add
  the withdrawal visit; not eligible / screen failure cancel everything after screening.
- Not calculable: nothing fixed missing; V1 has a window until `screening_date` is entered.
- Pipeline findings: none. Simulator review: D2 same-day enrolment changes no dates once dates are entered (expected).
  Model requests: skeleton 1, sweeps 26, tables 9, merges 3, apply 1, narrative 6 + paths 1, template 1 (no fix round).

### 4. Everolimus CR178-17 (work folder `.tmp/flowmap-uploads/714c973f…/brief`)
- Schedule (p11-12, Tables 1-5 p38-44): Screening V1 (within 21 days before randomization) -> Day 0 V2 check-in and
  randomization -> V3 first dose Day 1 -> Day n = actual first dose + (n - 1) days: V4 Day 6 (+/- 1), V5 Day 11 check-in,
  V6-V8 Day 12-14 in house (full PK Day 14), V9 Day 15 crossover (no washout), V10 Day 20 (+/- 1), V11 Day 25 check-in,
  V12-V14 Day 26-28 in house (full PK Day 28), V15 Day 29 end of study.
- Reviewer answers: C1 study days count from the actual first dose; C2 positive drugs/alcohol test at Day 0 = not
  randomized, at Day 11/25 = withdrawn with the withdrawal visit that day; C3 withdrawal visit on the withdrawal date.
- Withdrawal, vomiting within 4 h after the Day 14/28 dose and sponsor termination cancel visits from that date and add
  the withdrawal visit; not eligible / screen failure cancel everything after screening.

### 5. NCS-CT-006-AL-Benz (work folder `.tmp/flowmap-uploads/6169a79a…/brief`)
- Schedule (section 8 p29, section 14 p45-49; no schedule table was found in the parsed text): Visit 1 Day 0 =
  `visit1_date` (screening, randomization, first dose at home) -> Visit 2, 3, 4 at the actual Visit 1 date + 28, 56,
  70 days, each +/- 4 days (counted from Visit 1, a late visit does not move the others) -> unscheduled visits on
  their entered dates.
- Reviewer answers: C1 Early Discontinuation Visit on the discontinuation date (protocol allows "at the time of
  discontinuation or at the subsequent visit"); **judgement calls to confirm**: C2 significant diarrhea ("the drug will
  be discontinued for that subject") is treated as discontinuation from the study; C3 "misses more than 1 scheduled
  visit" discontinues on the target date of the second missed visit; C4 lost to follow-up gets no early-discontinuation
  visit ("if possible").
- Not calculable: nothing fixed missing. The arm is blinded (randomization number is free text; same visits).
- Pipeline findings: the parser found no schedule-of-assessments table (the protocol's flow chart is an annexure not
  in the PDF), so there were no table requests; the visit plan came from the text. Simulator review: D2 free text not
  simulated; E5 (missed visits) is not tried by the simulator (it never records missed visits) - `PATH_EXAMPLES["P9"]`
  covers it. Model requests: skeleton 1, sweeps 24, merges 3, apply 1, narrative 4 + paths 2, template 1.

## Simulator change (8 Dec 2026, after protocol 5)
`backend/brief_engine/template_runner.py` `simulate()` now also:
- makes up patients who **miss** visits (one fixed visit missed, then two in a row, after each stage). A missed visit
  shown as `done` is a problem; shown as anything but `missed`/`cancelled` is a review item. Events driven only by the
  visit record (e.g. NCS-CT-006 E5 "misses more than 1 scheduled visit") are judged on these patients.
- answers yes/no event inputs **both ways** (was always "yes"; this hid the CRD-09 D5/E6 = no branch).
Re-check of protocols 1-5 with it: all pass, 0 problems. NCS-CT-006 E5 review item is gone. Remaining review items
are decisions whose answer alone does not move dates (D2 same-day enrolment, CRD-09 D5 needs the event date too) and
the blinded free-text arm in NCS-CT-006. The check reports stored with the saved trials are from the old simulator.

### 6. CG03-EOC ChemoID (work folder `.tmp/flowmap-uploads/62dda7e9…/brief`)
- Schedule (Table 3.1 p22-23, sections 6.1, 7, 9): Screening (`screening_date`) -> T1 pre-biopsy, T2 post-biopsy
  (tamoxifen starts), T3 randomization (1:1, may be by phone), T4 assay review and regimen choice (may be by phone):
  **no fixed days, the site enters them** -> T5 = Cycle 1 Day 1 (`treatment_start_date`, initial input, replaced by the
  actual date) -> cycles every 28 days (regimens 1, 3, 9, 10, 13) or 21 days (2, 4, 5, 6, 7, 8, 11, 12) from the actual
  previous Day 1, with Day 8 (3, 6, 8), Day 15 (3, 9) or Days 2-5 (7), until progression or treatment stop -> follow-up
  F1-F10 at T5 + 8, 16, 24, 32, 40, 48, 60, 72, 84, 96 weeks (+/- 7 days) -> phone calls 6 and 12 months after F10.
- Reviewer answers: C1 follow-up weeks count from the actual start of treatment ("every 8 weeks after therapies");
  C4 early termination visit on the withdrawal date. **Judgement calls to confirm:** C2 regimen 13 = 28-day cycles
  (regimen list and Arm 1 text; the Arm 2 paragraph says 21 days); C3 progression ends follow-up and cancels the survival
  phone calls (protocol: "follow-up continues until disease progression"; the calls are tied to F10).
- Not calculable: T1-T4 (no days in the protocol; entered); cycles beyond Cycle 1 until the regimen is chosen; dose
  reductions do not move dates. Holds (counts not recovered, E4) keep the planned date with status on hold and flag the
  regimen's maximum delay (14 days or 3 weeks).
- Pipeline findings: (1) the parsed schedule table is shifted one column after the wrapped label "Scheduling for Tumor
  Biopsy ... (at the same time)"; the visit text was followed (conflict C7, kept as an assumption). (2) 13 extract
  warnings are my own: I cited rule ids by guess in merge A/B1 (e.g. r_p50_6) - not a pipeline fault; the fix-up step
  placed the 34 unplaced date-changing rules (new reusable `.tmp/hand-runs/fixup_cite.py`). Simulator review: D6/E4
  holds keep dates until the actual dose date is entered; E2 patients built by the simulator have no cycles to stop.
  Model requests: skeleton 1, sweeps 33, tables 4, merges 3, fix-up 1, apply 1, narrative 7 + paths 2, template 1.

### 7. P16 TRC160334 (work folder `.tmp/flowmap-uploads/487237ce…/brief`)
- Schedule (activity chart p16, section 10.1): V1 screening Day -21 to 0 (endoscopy 5-7 days before randomization) ->
  V2 Day 1 = `randomization_date` (first dose) -> V3, V4, V5, V6 at actual V2 + 2, 4, 8, 12 weeks (+/- 2 days) -> V7 at
  + 13 weeks (+3 days) -> V8 at actual V7 + 24 weeks (+/- 7 days, by phone if needed); brought forward when the study
  closes the extension (only for subjects past V7); none for the last subject.
- Reviewer answers: C1 V8 = 24 weeks after the actual V7 ("24 weeks after completing Visit 7"); C3 early withdrawal
  visit on the withdrawal date. **Judgement call to confirm:** C2 after withdrawal/rescue only the early withdrawal visit
  happens (V7 and V8 cancelled); the protocol does not say whether follow-up continues.
- Not calculable: nothing fixed missing.
- Pipeline findings: none. The first template failed the new simulator (E3 extension close before V7 put V8 before V7);
  fixed in the one fix round. Model requests: skeleton 1, sweeps 33, tables 2, merges 3, apply 1, narrative 5 + paths 2,
  template 2.

### 8. S-103 BP11 vs Xolair in CSU (work folder `.tmp/flowmap-uploads/450635b8…/brief`)
- Parsed with the new LlamaParse key (the old plan ran out of credits after protocol 7).
- Schedule (Table 3 p49-50, section 10.2): V1 screening Day -28 to -1 -> V2 e-diary week Day -7 to 0 -> V3 Day 1 =
  `baseline_date` (randomization, dose 1) -> V4-V12 at actual Day 1 + 2, 4, 8, 12, 16, 20, 24, 32, 40 weeks (+/- 3 to
  Week 12, +/- 5 to Week 24, +/- 7 after; V11 by phone); doses every 4 weeks at Weeks 0-20; rerandomization at Week 12.
- Treatment discontinuation, pregnancy and unblinding stop the doses only; the visits continue to Week 40. Study
  discontinuation cancels later visits.
- Reviewer answer (**judgement call to confirm**): C1 the early termination visit is "4 weeks after the last study drug
  administration"; when that is already past at withdrawal, it is on the withdrawal date.
- Not calculable: nothing fixed missing; screening may exceed 4 weeks when the e-diary is repeated (no limit stated).
- Pipeline findings: none. Fix round: one rule (missed visit keeps later targets) names no visit and needed a flag.
  Simulator review: missed visits and e-diary repeats change no dates (expected). Model requests: skeleton 1, sweeps 33,
  tables 1, merges 3, fix-up 2, apply 1, narrative 5 + paths 2, template 2.
- Environment: local MongoDB crashed at 16:00 (memory allocation failure with C: full); restarted on D:\mtb_mongo\data
  with a 0.5 GB cache. All saved trials were intact; the first S-103 save failed with a 500 and saved nothing.

### 9. Protocol Amendment 1 V2.0 = BP11-301 (work folder `.tmp/flowmap-uploads/018c02df…/brief`)
- Same study as protocol 8: S-103 is "Protocol Amendment 1.1, Version 2.1 (India)", 14-Nov-2024; this PDF is
  "Protocol Amendment 1, Version 2.0", 17-Jan-2024. A text diff of the two parses shows no change to visits, windows,
  dosing, discontinuation or end of study; only the India share (200/33% here vs 300/50%), criteria numbering, sign-off
  dates and formatting differ.
- How it was run: the PDF went through LlamaParse and the whole pipeline again. My S-103 answers were reused through
  `.tmp/hand-runs/reuse_answers.py`, which matches each new request to the S-103 one (same stage and pages / table /
  assigned records) and translates every cited block id to the block with the same text in this PDF (same page
  preferred; 9 ids moved, none missing). The pipeline validated each answer with its own schemas and checks; the
  fix-up step ran once; the same reviewer question C1 got the same answer; the S-rules came out identical to S-103.
- Schedule, reviewer answer and judgement call: as protocol 8.
- Pipeline findings: none.

### 10. S-100 ARENA = APD334-202 etrasimod in Crohn's disease, Amendment 2.0 (work folder `.tmp/flowmap-uploads/95b01ec4…/brief`)
- Five substudies, each with its own schedule table: SSA-P2 (Table 30), SS1-P2b (Table 31), SS2-I (Table 32), SS3-M
  (Table 33), SS4-E (Table 34). Visit ids carry the substudy prefix (SSA_W20, SS3_M14 ...); 64 visits in all.
- How each date is calculated:
  - SSA-P2 / SS1-P2b / SS2-I: Day 1 = `baseline_date` (actual BL once attended); Week n = Day 7n+1. Windows: Week 1
    +/- 1 day, induction +/- 3, SSA Week 15 / 20 +/- 3, SSA Weeks 28-66 +/- 7. Screening Day -28 to -1.
  - Extended Induction (SS1/SS2 Week 14 nonresponders): EIFD on the actual Week 14 date, window to +10 days (C3);
    EI-W1 / EI-W6 = EIFD + 1 / 6 weeks +/- 3.
  - SS3-M: MFD on the parent's last visit date (Week 14 or EI-Week 6), window to +7 days (C3), or `baseline_date` for
    subjects entering from Study APD334-305; M-6 ... M-38 = actual MFD + 6/14/22/30/38 weeks (M-6 +/- 3, others +/- 7).
    LOR FD on the entered `lor_fd_date`; LOR DE = LOR FD + 7 days with no window (C5).
  - SS4-E: EFD on the SSA Week 66 or SS3 M-38 date, window to +14 days (C3); E-1 = EFD + 1 week +/- 3 (SS3 Responder
    Cohort, before dose selection or 3 mg); 12-weekly visits at Weeks 12, 24, 36, 64 ... 192 and annual visits at
    Weeks 52, 104, 156, 208 from the EFD, +/- 7, generated as time passes.
  - ET = last dose .. +7 days, target +7 (C1); FU1 / FU2 = last dose + 14 / 28 days +/- 3; SS4-E has no FU when ET is
    >= 28 days after the last dose.
  - Until the substudy is entered, all three induction schedules are shown (waiting for it); once it is, the others are
    returned as `not_applicable` (hidden on the patient screen).
- Decisions that change the path: eligibility, substudy, Week 14 response, EI improvement, enter SS3-M, SS3 cohort, LOR,
  enter SS4-E, SSA Week 20 improvement, Nonresponder Cohort improvement, Phase 3 dose selection (2 mg removes SS2 Week 1,
  SS2 EI-Week 1, LOR DE and E-1). Events: discontinuation (E1), lost to follow-up (E3), sponsor termination (E4),
  dose interruption (E5, no date change), rescreening (E6).
- Reviewer answers (**judgement calls to confirm**): C1 ET target = last dose + 7 days (latest day of the window);
  C2 the SSA "End of Week 15" visit is not dated (the protocol gives only a +/- 3 day window, no day); C3 EIFD / MFD /
  EFD targets are the parent visit's date with windows +10 / +7 / +14 days. Assumptions taken without a question
  (stated in the brief): C4 FU1/FU2 wait for `last_dose_date`; C5 LOR DE = LOR FD + 7 days, no window.
- Not calculable: SSA End of Week 15 (no day); the last dose date at normal completion (FU waits for it); LOR visits
  (site-entered, Responder Cohort after M-6); target enrolment 770 is my sum of the three induction substudies
  (50 + 225 + 495), SS3-M / SS4-E roll over.
- My slips (hand answers, not pipeline bugs): 4 extract warnings. I put r_p7_1 (overall 282 weeks) and r_p34_2 (EI
  summary) in not_scheduling although they are period summaries with dates (already expressed by the periods); I
  dropped E4 (sponsor termination) at merge and the fix-up step restored it as its own event; r_p72_1 (rescue steroid
  taper) is cited on E1 instead of the dropped E2. The narrative was run twice: my first narrative answers wrote
  "resolved: None" for the five conflict records, so I corrected the answer generator, moved the narrative cache to
  `D:\tmp_work\p10_narr_bak` and let the pipeline redo the narrative from the corrected answers (S-rule numbering
  unchanged, 162). Activity names keep some footnote letters from the table cells (e.g. `pk_samplingg`).
- Pipeline findings (to discuss, not changed):
  - The template check treats every fixed-day visit of every schedule as one patient's timeline (enrolment and the
    simulator date and attend all SSA, SS1 and SS2 visits together). With parallel substudies this only works because
    the template shows all three while the substudy is unknown; a protocol whose schedules have different Day 1 would
    not fit.
  - Decisions answered at a visit with no fixed day (D5, D9, D11 ...) are simulated at enrolment, before the substudy
    is known, so they show "gives the same visits" in review (7 review notes, 0 problems).
- Save: I ran `save_trial.py` twice by mistake, so the app has two identical APD334-202 trials. `38a1b7b0…` is the one
  to keep; `735d8cc6…` is the duplicate. The API has no delete route, so I left it for you to remove.
- Model requests: skeleton 1, sweeps 64, tables 5, merges 3, fix-up 2, apply 1, narrative 13 + paths 3 (x2 after the
  rerun), template 1.

### 11. Ptc_PICN_V1 A2 = CLR_10_13 PICN vs Abraxane (work folder `.tmp/flowmap-uploads/88696586…/brief`)
- 249 pages, but the protocol itself is pages 1-56; pages 56-249 are the CTCAE v4.02 appendix (no scheduling). The
  schedule table appears twice (synopsis p4 and Appendix I p42), with the same content.
- How each date is calculated: screening V1 Day -7 to -1 (randomization <= 7 days after screening); Cycle 1 Day 1 =
  `treatment_start_date` (randomization and first infusion). In every cycle IC1 = dosing visit + 7 days, IC2 = IC1 + 7,
  IC3 = IC2 + 7, each from the actual previous visit (its target when not attended); the next cycle's dosing visit =
  IC3 + 3 days, window IC3 + 1 .. + 3 (C1). Cycles repeat until progression or unacceptable toxicity and are shown up
  to today + horizon. Imaging at IC3 of cycles 2, 4 and 6.
- Branches: not eligible ends at screening; counts not recovered (D3) or a toxicity dose delay (E5) puts the next dose
  on hold with no end date (C3), and the cycle restarts from the actual dosing date; progression (E1), progressive
  disease at imaging (D4) or withdrawal (E2) cancel later visits and add an undated final study visit (C2); lost to
  follow-up (E3) and study termination (E4) cancel later visits.
- Reviewer answers (**judgement calls to confirm**): C1 next-cycle dosing visit target = IC3 + 3 days (window IC3 + 1
  .. + 3), so a cycle is 24 days on paper although dosing is "every 3-weekly"; C2 the final study visit is not dated
  (the protocol gives no timing). Assumption without a question: C3 no limit on a dose hold/delay.
- Not calculable: the final study visit; the end of treatment (open-ended); how long a dose may be held; IC visits have
  no window in the protocol.
- Pipeline findings: none. (I first thought list blocks were rendered empty in the requests; they are not, the list
  text is on the lines after the block id. My grep only showed the first line.)
- Model requests: skeleton 1, sweeps 83, tables 2, merges 3, apply 1, narrative 3 + paths 1, template 1.

## 9 Dec 2026: NCT00090064 (MAPS 63-384, MDMA-assisted psychotherapy in chronic PTSD), 50 pages
Run with `quick.py` + `specs/q10_mdma.py` (work folder `.tmp/flowmap-uploads/c4da274b…/brief`); trial `47578701-58df-4e9a-b1da-3986b05348c5`.
- Extract done, review answered (C1-C8), template **passed first time**: 111/111 rules act, 98/98 shown at their visits, 19/19 paths,
  dates 4/4, enrolment 6/6, 64 simulated patients 0 problems, 0 to review.
- Schedule: Day 1 = experimental session 1 (V5, `session1_date`); V2-V4 in the 14 days before it (window, site enters); V6 +1 day; V7
  +4 days (3-7); V11 session 2 Day 29 (Day 22-36); V12/V13 from V11's actual date; V17 = V11 + 2 calendar months. After V17 the blind
  is broken: MDMA -> third open-label session 1-18 (site enters) -> 1-19 +1 d, 1-20 +7, 1-21 +14, 1-22 +2 months, 1-23 +10 months;
  placebo -> Stage 2 (2-18 entered, 2-22 +4 weeks (3-5), 2-26 and 2-28 +5 weeks after 2-22 (4-6), 2-29..2-31 from 2-28; 17.1/17.2
  when Stage 2 starts > 1 month after V17). Long-term follow-up LT4 on or after the last study visit + 10 months.
- Judgement calls to confirm (all answered with option 0): C1 3-5 weeks -> target 4 weeks; C2 safety limits in session 1 end the
  participant's visits; C3 Stage 2 final visit 2 months (text) not 8 weeks (table); C4 "p v27" = the third session (2-28 column);
  C5 1-23 is the long-term follow-up after a third session; C6 the 10-month date goes on the CAPS step (LT4); C7 positive drug /
  pregnancy test -> session on hold until a new date; C8 months are calendar months from the actual visit.
- Not modelled as visits: daily phone contact for a week and weekly reassessment for 3 weeks after each session (kept as
  non-scheduling rules). No early-termination visit is stated for withdrawal.
- Tooling: `quick.py` now keeps every table's activities (was the first table only) and detects long "NEEDS ANSWERS" lists;
  `mdma_schedule.py` is a copy of `generic_schedule.py` adding visits counted from another visit (days or months), a pre-Day-1
  window, all-of `only_if` conditions and the long-term follow-up date.

### 9 Dec 2026 (later): NCT00090064 fixes after a visit-by-visit walk-through, trial version 2
Found while answering every decision on a test patient; all re-checked (111/111 rules act, 98/98 shown, 19/19 paths,
64 simulated patients, 0 problems) and saved as brief version 2 of trial `47578701…` (patients enrolled on version 1
stay on it; add a new patient to see the fixes). Old run kept in `brief.v1-2026-12-09/`, old spec/template as `.bak`.
- C2 answer changed to option 1: safety limits in session 1 cancel Visits 11-17 only; Visits 6-10 (care after
  session 1) stay and participation does not end (new spec key `cancels`).
- A positive drug/pregnancy test holds the session and every visit counted from it (dates kept, shown as waiting).
- Windows for visits with no stated day: 8-10 between V5 and V11, 14-16 between V11 and V17, 2-20/2-21, 17.1/17.2,
  2-24/2-25 within 3 weeks of 2-22 (p27_b2), 2-27 4-6 weeks after 2-22; 2-28 falls after 2-27 once it is entered.
- Long-term follow-up: consent asked at LT2 (the protocol's consent step), LT3/LT4 only with consent; after a third
  session (C5) LT1-LT4 are all not needed (before, LT1-LT3 still showed).
- "Stage 2 late" is worked out from the dates (2-18 more than 30 days after 17) when not answered.
- Entered dates outside their window or before an earlier visit, and windows closed with nothing entered, are flagged
  (note starts "⚠ "; the app tags the visit "Check date"). Nothing is moved or refused.
- Template output `inputs_not_needed` (optional, added to `template_writer.md`): the app hides another arm's/path's
  questions (`notAsked`); event-date inputs are never listed as visit questions (entered under "+ Something happened").
- App bugs fixed for every brief trial: `brief_service.STATUS` turned "not_applicable" into "waiting" (other arms'
  visits showed); the line kept visits in protocol order (undated and window-only visits stay in place).
- The check now catches these for every protocol (`template_runner.simulate`): whole paths with every decision
  answered in visit order, `template/walkthrough.md`, held-visit dependents, questions no answer changes, part of a
  phase removed. Rechecked: the v1 MDMA template now FAILS (1630 problems: holds; reviews for the Stage 2 questions
  asked of MDMA patients and LT4 removed without LT1-LT3); v2 passes with 4 review items, each confirmed against the
  protocol (no LT consent keeps LT1/LT2; no third Stage 2 session drops 2-27..2-31; 17.1/17.2 only for a late start).
  The 8 earlier hand-run protocols recheck clean. The old simulation test count (expected 10, got 13 since the
  missed-visit patients were added) is updated.


## APD334-202 (ARENA) before upload, 2026-12-09

Trial `38a1b7b0-cfdc-46cb-9d52-400652c1d854` (and its duplicate `735d8cc6-...`), work folder
`.tmp/flowmap-uploads/95b01ec4.../brief`, template `.tmp/hand-runs/p10_schedule.py` (v1 kept as `.v1-2026-12-09.py.bak`).

- New check: the whole-path walk now asks each decision where the template says this patient is asked it
  (`inputs_at`, else the input's stage) and in visit order. A decision that changes the schedule but is staged at a
  visit that is `not_applicable` or `cancelled` on that path is a PROBLEM (the app would never ask it).
- It found two real bugs in the ARENA template: SS2-I patients were never asked the Week 14 response or whether they
  enter SS3-M (both staged at SS1 Week 14), and SSA-P2 patients were never asked whether they enter SS4-E (staged at
  SS3-M M-38). Other substudies' questions were also still asked. Fixed with `inputs_at` / `inputs_not_needed`.
- Contract: `inputs_at` passed on by `brief_service.normalize` as `askedAt`; the app shows the question at that
  visit and not in the general list (`timeline.ts` `askedAt`/`generalInputs`, test in `brief-conditions.test.ts`).
- Recheck: passed, 725 made-up patients incl. 180 whole paths, 0 problems, 8 to review (7 single-decision notes:
  D5-D11 give the same visits alone, D8 not simulated; 1 path note: SS4-E's E-1 not needed on the SSA route while the
  12-weekly/annual visits stay undated until the extension first dose is entered, as the brief says).
- Open protocol question: D11 (Nonresponder Cohort improved?) is asked at SS3 M-14; the protocol says "by 8 weeks
  following the MFD". Left as is, raised with the owner.
- Saved through the app (version 2, check passed); live previews for SSA, SS1, SS2 and SS3 show the right
  `askedAt`/`notAsked`.
