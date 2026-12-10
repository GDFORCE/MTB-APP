# Protocol Brief — CORONARY (Population Health Research Institute (McMaster University / Hamilton Health Sciences), Amendment 1.0, 7 June 2010)

CABG Off or On Pump Revascularization Study (CORONARY), final working protocol, Amendment 1.0 (June 7, 2010)

Part A is the narrative; Part B is the same content as YAML for the coder.

---

## Reviewer decisions (already applied in Part A and Part B)

| Id | Question | Answer |
|---|---|---|
| C1 | How long are participants followed: until the common end date (3 to 7 years) or 4 to 6 years? | **Until the common end date, up to 7 years (Section 5.3)** |
| C5 | Are the EuroQoL and neurocognitive tests optional or for every patient? | **Optional, decided before randomization** |
| C6 | After death or discontinuation of follow-up, are the remaining visits cancelled? | **Cancel every later visit** |
| C9 | Is Year 5 a clinic visit (with creatinine) or a telephone call when it is not the final visit? | **Telephone call; the final visit is the clinic visit** |
| C10 | Is an ECG done at the final follow-up visit? | **Yes, as the table shows (Pre-op, 30 Day, Final Visit)** |

---

## Part A — Narrative

### 0. How time works in this protocol

- Anchor visit: OR
- Day 0: present
- Week-to-day convention: day = 7 * week
- Target dates: surgery_date + day (actual_anchor (study days count from the anchor's actual date once attended))

### Schedules and study periods

- main — Schedule of assessments: all patients
- HOSP — Baseline and hospitalization: PRE to DIS
- FU — Follow-up: D30 to FINAL

### Scheduling rules for the programmer

S1 [OR] WHEN always -> Day 0 = surgery_date (OR, actual once attended); visit days count from it | inputs: surgery_date, actual_visit_dates | if input missing: waiting for surgery_date | source: p15, p19
S2 [OR] WHEN always -> the surgery on OR Day is the only intervention; it moves no other visit | inputs: none | if input missing: no effect | source: p15
S3 [main] WHEN always -> one schedule for all patients | inputs: none | if input missing: no effect | source: p19
S4 [HOSP, PRE, DIS] WHEN always -> Baseline and hospitalization from PRE to DIS | inputs: none | if input missing: no effect | source: p18
S5 [FU, D30, FINAL] WHEN always -> Follow-up from D30 to FINAL | inputs: none | if input missing: no effect | source: p18, p19
S6 [PRE, OR] WHEN always -> PRE has no stated day: staff enter its date (C3) | inputs: surgery_date, actual_visit_dates | if input missing: not shown | source: p18, p19
S7 [OR] WHEN always -> OR target = surgery_date (Day 0) | inputs: surgery_date, actual_visit_dates | if input missing: waiting for surgery_date | source: p15, p19
S8 [D1, OR, eligible] WHEN always -> D1 target = surgery_date + 1 day (C8) | inputs: surgery_date, actual_visit_dates | if input missing: waiting for surgery_date | source: p18, p19
S9 [D2, OR, do_tests] WHEN always -> D2 target = surgery_date + 2 days (C8) | inputs: surgery_date, actual_visit_dates | if input missing: waiting for surgery_date | source: p18, p19
S10 [DIS, OR] WHEN always -> DIS has no stated day: staff enter the discharge date (C4) | inputs: surgery_date, actual_visit_dates | if input missing: not shown | source: p18, p19
S11 [D30, OR] WHEN always -> D30 target = surgery_date + 30 days; no window stated (C2) | inputs: surgery_date, actual_visit_dates | if input missing: waiting for surgery_date | source: p18, p19
S12 [M6, OR] WHEN always -> M6 target = surgery_date + 6 calendar months (C7); no window stated (C2) | inputs: surgery_date, actual_visit_dates | if input missing: not shown | source: p18, p19
S13 [Y1, OR] WHEN always -> Y1 target = surgery_date + 12 calendar months (C7); no window stated (C2) | inputs: surgery_date, actual_visit_dates | if input missing: not shown | source: p18, p19
S14 [Y2, OR] WHEN always -> Y2 target = surgery_date + 24 calendar months; only until the common end date (E3) | inputs: surgery_date, actual_visit_dates | if input missing: not shown | source: p18, p19
S15 [Y3, OR] WHEN always -> Y3 target = surgery_date + 36 calendar months; only until the common end date (E3) | inputs: surgery_date, actual_visit_dates | if input missing: not shown | source: p18, p19
S16 [Y4, OR] WHEN always -> Y4 target = surgery_date + 48 calendar months; only until the common end date (E3) | inputs: surgery_date, actual_visit_dates | if input missing: not shown | source: p19
S17 [Y5, OR] WHEN always -> Y5 target = surgery_date + 60 calendar months; only until the common end date (E3, C1, C9) | inputs: surgery_date, actual_visit_dates | if input missing: not shown | source: p18, p19
S18 [Y6, OR] WHEN always -> Y6 target = surgery_date + 72 calendar months; only until the common end date (E3, C1) | inputs: surgery_date, actual_visit_dates | if input missing: not shown | source: p19
S19 [Y7, OR] WHEN always -> Y7 target = surgery_date + 84 calendar months; only until the common end date (E3, C1) | inputs: surgery_date, actual_visit_dates | if input missing: not shown | source: p19
S20 [FINAL, OR] WHEN always -> FINAL is added on common_end_date when it is entered (E3) | inputs: surgery_date, actual_visit_dates | if input missing: not shown | source: p18, p19
S21 [OR, D1] WHEN always -> D1 target = surgery_date + 1 day (C8) | inputs: actual_visit_dates | if input missing: planned dates used | source: p18, p19
S22 [OR, D2] WHEN always -> D2 target = surgery_date + 2 days (C8) | inputs: actual_visit_dates | if input missing: planned dates used | source: p18, p19
S23 [OR, D30] WHEN always -> D30 target = surgery_date + 30 days; no window stated (C2) | inputs: actual_visit_dates | if input missing: planned dates used | source: p18, p19
S24 [OR, M6] WHEN always -> M6 target = surgery_date + 6 calendar months (C7); no window stated (C2) | inputs: actual_visit_dates | if input missing: planned dates used | source: p18, p19
S25 [OR, Y1] WHEN always -> Y1 target = surgery_date + 12 calendar months (C7); no window stated (C2) | inputs: actual_visit_dates | if input missing: planned dates used | source: p18, p19
S26 [OR, Y2] WHEN always -> Y2 target = surgery_date + 24 calendar months; only until the common end date (E3) | inputs: actual_visit_dates | if input missing: planned dates used | source: p18, p19
S27 [OR, Y3] WHEN always -> Y3 target = surgery_date + 36 calendar months; only until the common end date (E3) | inputs: actual_visit_dates | if input missing: planned dates used | source: p18, p19
S28 [OR, Y4] WHEN always -> Y4 target = surgery_date + 48 calendar months; only until the common end date (E3) | inputs: actual_visit_dates | if input missing: planned dates used | source: p19
S29 [OR, Y5] WHEN always -> Y5 target = surgery_date + 60 calendar months; only until the common end date (E3, C1, C9) | inputs: actual_visit_dates | if input missing: planned dates used | source: p18, p19
S30 [OR, Y6] WHEN always -> Y6 target = surgery_date + 72 calendar months; only until the common end date (E3, C1) | inputs: actual_visit_dates | if input missing: planned dates used | source: p19
S31 [OR, Y7] WHEN always -> Y7 target = surgery_date + 84 calendar months; only until the common end date (E3, C1) | inputs: actual_visit_dates | if input missing: planned dates used | source: p19
S32 [A1, PRE] WHEN always -> assignment 1:1 (permuted blocks of 2, 4 or 6, stratified by centre): off-pump CABG, on-pump CABG; no date change | inputs: none | if input missing: no effect | source: p14, p15
S33 [D1, PRE, OR] WHEN eligible yes -> randomized (off-pump or on-pump); surgery and all follow-up visits as planned | inputs: eligible | if input missing: waiting; planned dates still shown | source: p18
S34 [D1, PRE] WHEN eligible no -> not eligible: not randomized; every visit after the baseline is cancelled | inputs: eligible | if input missing: waiting | source: p18
S35 [D2, PRE, DIS, D30, Y1, FINAL] WHEN do_tests yes -> EuroQoL, MoCA, Trail Making Test and DSST at baseline, discharge, Day 30, Year 1 and final visit; all must be completed once started | inputs: do_tests | if input missing: tests not shown | source: p18
S36 [D2, PRE] WHEN do_tests no -> no EuroQoL or neurocognitive tests; no date change | inputs: do_tests | if input missing: tests not shown | source: p18
S37 [E1, default] WHEN discontinued_date entered -> follow-up visits after discontinued_date are cancelled (C6) | inputs: discontinued_date | if input missing: no change | source: p24
S38 [E2, default] WHEN death_date entered -> every visit after death_date is cancelled (C6) | inputs: death_date | if input missing: no change | source: p20
S39 [E3, FINAL, Y2, Y3, Y4, Y5, Y6, Y7, default] WHEN common_end_date entered -> yearly calls after common_end_date are cancelled; the final follow-up visit is on common_end_date | inputs: common_end_date | if input missing: yearly calls shown up to Year 7 | source: p19
S40 [C1] WHEN always -> resolved: Until the common end date, up to 7 years (Section 5.3) | inputs: none | if input missing: as resolved | source: C1
S41 [C2] WHEN always -> resolved: No windows: each visit shows its target date only. | inputs: none | if input missing: as resolved | source: C2
S42 [C3] WHEN always -> resolved: Staff enter the baseline visit date; it is before surgery. | inputs: none | if input missing: as resolved | source: C3
S43 [C4] WHEN always -> resolved: Staff enter the discharge date. | inputs: none | if input missing: as resolved | source: C4
S44 [C5] WHEN always -> resolved: Optional, decided before randomization | inputs: none | if input missing: as resolved | source: C5
S45 [C6] WHEN always -> resolved: Cancel every later visit | inputs: none | if input missing: as resolved | source: C6
S46 [C7] WHEN always -> resolved: Calendar months after the surgery date (6, 12, 24, ... months). | inputs: none | if input missing: as resolved | source: C7
S47 [C8] WHEN always -> resolved: Surgery day is Day 0; Day 1 and Day 2 are the next two days. | inputs: none | if input missing: as resolved | source: C8
S48 [C9] WHEN always -> resolved: Telephone call; the final visit is the clinic visit | inputs: none | if input missing: as resolved | source: C9
S49 [C10] WHEN always -> resolved: Yes, as the table shows (Pre-op, 30 Day, Final Visit) | inputs: none | if input missing: as resolved | source: C10
S50 [surgery_date] WHEN surgery_date entered -> Day 0 (OR Day (CABG surgery)). | inputs: surgery_date | if input missing: as each rule states | source: brief
S51 [arm] WHEN arm entered -> Surgical allocation given by the IVRS at randomization | inputs: arm | if input missing: as each rule states | source: brief
S52 [actual_visit_dates] WHEN actual_visit_dates entered -> Actual visit dates. | inputs: actual_visit_dates | if input missing: as each rule states | source: brief
S53 [missed_visits] WHEN missed_visits entered -> Visits whose window passed without a visit. | inputs: missed_visits | if input missing: as each rule states | source: brief

### All patient paths

P1 Routine: PRE (baseline, randomization) -> OR Day 0 (surgery) -> D1 -> D2 -> DIS (entered) -> D30 Day 30 -> M6 6 months -> Y1 12 months -> Y2..Y7 yearly calls until the common end date -> FINAL at the common end date
P2 D1 not eligible: not randomized; every visit after the baseline cancelled
P3 E1 follow-up discontinued: later visits cancelled
P4 E2 death: later visits cancelled
P5 E3 common end date: later yearly calls cancelled; FINAL visit on the common end date

### Where each question is asked, what dates each visit, what each event changes

#### Inputs

- `surgery_date`: `surgery_date`: entered when the patient is added (enrolment), on one schedule (main), the same for every patient. Day 0 (OR Day (CABG surgery)).
- `eligible`: `eligible`: asked at visit PRE, on one schedule (main), the same for every patient; drives D1. All inclusion and exclusion criteria met and written informed consent obtained
- `arm`: `arm`: asked at visit PRE, on one schedule (main), the same for every patient. Surgical allocation given by the IVRS at randomization
- `do_tests`: `do_tests`: asked at visit PRE, on one schedule (main), the same for every patient; drives D2. Centre and participant decide before randomization whether EuroQoL and neurocognitive tests (MoCA, Trail Making, DSST) are done
- `discontinued_date`: `discontinued_date`: entered whenever it happens, not at a set visit, on one schedule (main), the same for every patient; drives E1. Date the participant prematurely discontinued follow-up
- `death_date`: `death_date`: entered whenever it happens, not at a set visit, on one schedule (main), the same for every patient; drives E2. Date of death
- `common_end_date`: `common_end_date`: entered whenever it happens, not at a set visit, on one schedule (main), the same for every patient; drives E3. The study's common end date (the same for every participant)
- `missed_visits`: `missed_visits`: kept as visits are attended or missed, whenever that happens, on one schedule (main), the same for every patient. Visits whose window passed without a visit.

#### Visits

- `PRE`: `PRE` (Pre-op baseline (eligibility, consent, randomization)): PRE has no stated day: staff enter its date (C3). Protocol timing: Baseline (preoperative) visit: eligibility confirmed, informed consent, baseline data, then randomization before surgery (p18, p19). On one schedule (main), the same for every patient.
- `OR`: `OR` (OR Day (CABG surgery)): OR target = surgery_date (Day 0). Protocol timing: Day of CABG surgery (off-pump or on-pump as randomized) (p15, p19). On one schedule (main), the same for every patient.
- `D1`: `D1` (Post-op Day 1): D1 target = surgery_date + 1 day (C8). Protocol timing: postoperative day 1 (CK-MB) (p18, p19). On one schedule (main), the same for every patient.
- `D2`: `D2` (Post-op Day 2): D2 target = surgery_date + 2 days (C8). Protocol timing: postoperative day 2 (CK-MB) (p18, p19). On one schedule (main), the same for every patient.
- `DIS`: `DIS` (Discharge): DIS has no stated day: staff enter the discharge date (C4). Protocol timing: at discharge from the index hospitalization (p18, p19). On one schedule (main), the same for every patient.
- `D30`: `D30` (30 Day follow-up (clinic)): D30 target = surgery_date + 30 days; no window stated (C2). Protocol timing: Day 30 after surgery, clinic visit (may be by telephone if the patient cannot attend) (p18, p19). On one schedule (main), the same for every patient.
- `M6`: `M6` (6 Month telephone follow-up): M6 target = surgery_date + 6 calendar months (C7); no window stated (C2). Protocol timing: 6 months after surgery, by telephone (p18, p19). On one schedule (main), the same for every patient.
- `Y1`: `Y1` (Year 1 follow-up (clinic)): Y1 target = surgery_date + 12 calendar months (C7); no window stated (C2). Protocol timing: 1 year after surgery, clinic visit (may be by telephone if the patient cannot attend) (p18, p19). On one schedule (main), the same for every patient.
- `Y2`: `Y2` (Year 2 telephone follow-up): Y2 target = surgery_date + 24 calendar months; only until the common end date (E3). Protocol timing: 2 years after surgery, by telephone (p18, p19). On one schedule (main), the same for every patient.
- `Y3`: `Y3` (Year 3 telephone follow-up): Y3 target = surgery_date + 36 calendar months; only until the common end date (E3). Protocol timing: 3 years after surgery, by telephone (p18, p19). On one schedule (main), the same for every patient.
- `Y4`: `Y4` (Year 4 telephone follow-up): Y4 target = surgery_date + 48 calendar months; only until the common end date (E3). Protocol timing: 4 years after surgery, by telephone (p19). On one schedule (main), the same for every patient.
- `Y5`: `Y5` (Year 5 telephone follow-up): Y5 target = surgery_date + 60 calendar months; only until the common end date (E3, C1, C9). Protocol timing: 5 years after surgery; yearly telephone follow-up until the common end date (5 year / final visit, C9) (p18, p19). On one schedule (main), the same for every patient.
- `Y6`: `Y6` (Year 6 telephone follow-up): Y6 target = surgery_date + 72 calendar months; only until the common end date (E3, C1). Protocol timing: 6 years after surgery, by telephone, only for patients still followed before the common end date (p19). On one schedule (main), the same for every patient.
- `Y7`: `Y7` (Year 7 telephone follow-up): Y7 target = surgery_date + 84 calendar months; only until the common end date (E3, C1). Protocol timing: 7 years after surgery, by telephone, only for the first patients recruited (p19). On one schedule (main), the same for every patient.
- `FINAL`: `FINAL` (Final follow-up visit (clinic)): FINAL is added on common_end_date when it is entered (E3). Protocol timing: at the study's common end date (clinic visit; telephone allowed if the patient cannot attend) (p18, p19). On one schedule (main), the same for every patient.

#### Events

- `E1`: `E1` (Premature discontinuation of follow-up, entered with discontinued_date): default: no further follow-up visits after the date (C6); data censored at the last follow-up. follow-up visits after discontinued_date are cancelled (C6). From the date entered; on one schedule (main), the same for every patient (p24).
- `E2`: `E2` (Death, entered with death_date): default: no further visits (C6). every visit after death_date is cancelled (C6). From the date entered; on one schedule (main), the same for every patient (p20).
- `E3`: `E3` (Study common end date reached, entered with common_end_date): default: yearly telephone follow-ups stop; the final follow-up visit is done at the common end date. yearly calls after common_end_date are cancelled; the final follow-up visit is on common_end_date. From the date entered; on one schedule (main), the same for every patient (p19).

### Inputs the user must supply

- `surgery_date` (date, entered at initial) — Day 0 (OR Day (CABG surgery)).
- `eligible` (bool, entered at PRE) — drives: D1 — All inclusion and exclusion criteria met and written informed consent obtained
- `arm` (choice, entered at PRE) — choices: off-pump CABG | on-pump CABG — Surgical allocation given by the IVRS at randomization
- `do_tests` (bool, entered at PRE) — drives: D2 — Centre and participant decide before randomization whether EuroQoL and neurocognitive tests (MoCA, Trail Making, DSST) are done
- `discontinued_date` (date, entered at any) — drives: E1 — Date the participant prematurely discontinued follow-up
- `death_date` (date, entered at any) — drives: E2 — Date of death
- `common_end_date` (date, entered at any) — drives: E3 — The study's common end date (the same for every participant)
- `actual_visit_dates` (map, entered at ongoing) — Actual visit dates.
- `missed_visits` (map, entered at ongoing) — Visits whose window passed without a visit.

---

## Part B — YAML

```yaml
protocol: {id: CORONARY, title: 'CABG Off or On Pump Revascularization Study (CORONARY), final working protocol, Amendment 1.0 (June 7, 2010)', version: 'Amendment 1.0, 7 June 2010', sponsor: Population Health Research Institute (McMaster University / Hamilton Health Sciences), design: 'Pre-op baseline and randomization, CABG on OR Day (Day 0), CK-MB on post-op Days 1 and 2, discharge, 30-day clinic visit, 6-month call, 1-year clinic visit, yearly calls until the study''s common end date, then a final clinic visit'}

time_convention: {anchor_visit: OR, day_zero_exists: true, week_to_day: day = 7 * week, target_date: surgery_date + day, targets_from: actual_anchor (study days count from the anchor's actual date once attended), src: 'p15, p19'}

schedules:
- {id: main, name: Schedule of assessments, who: all patients, tables: [p19_b3], src: p19}

periods:
- {id: HOSP, name: Baseline and hospitalization, from: PRE, to: DIS, src: p18}
- {id: FU, name: Follow-up, from: D30, to: FINAL, src: 'p18, p19'}

arms:
  A1:
    at: PRE
    ratio: 1:1 (permuted blocks of 2, 4 or 6, stratified by centre)
    arms: [off-pump CABG, on-pump CABG]
    changes_dates: false
    rule: randomized by IVRS before surgery; surgery by an expert in the allocated technique
    src: p14, p15

dosing:
  at: [OR]
  rules: [The intervention (off-pump or on-pump CABG) is the surgery on OR Day]
  src: p15

visits:
- {id: PRE, name: 'Pre-op baseline (eligibility, consent, randomization)', period: HOSP, anchor: OR, mode: onsite, note: 'Eligibility, consent, baseline data, randomization (before surgery)', src: 'p18, p19'}
- {id: OR, name: OR Day (CABG surgery), period: HOSP, day: 0, anchor: OR, mode: onsite, note: Surgery; details of surgical procedure recorded, src: 'p15, p19'}
- {id: D1, name: Post-op Day 1, period: HOSP, day: 1, anchor: OR, mode: onsite, note: CK-MB, src: 'p18, p19'}
- {id: D2, name: Post-op Day 2, period: HOSP, day: 2, anchor: OR, mode: onsite, note: CK-MB, src: 'p18, p19'}
- {id: DIS, name: Discharge, period: HOSP, anchor: OR, mode: onsite, note: 'Medical history, outcome events, creatinine (peak post-op), optional tests', src: 'p18, p19'}
- {id: D30, name: 30 Day follow-up (clinic), period: FU, day: 30, anchor: OR, mode: onsite, note: Clinic visit; telephone allowed if the patient lives out of town or cannot attend, src: 'p18, p19'}
- {id: M6, name: 6 Month telephone follow-up, period: FU, anchor: OR, mode: onsite, note: Telephone, src: 'p18, p19'}
- {id: Y1, name: Year 1 follow-up (clinic), period: FU, anchor: OR, mode: onsite, note: Clinic visit; creatinine, src: 'p18, p19'}
- {id: Y2, name: Year 2 telephone follow-up, period: FU, anchor: OR, mode: onsite, note: Telephone, src: 'p18, p19'}
- {id: Y3, name: Year 3 telephone follow-up, period: FU, anchor: OR, mode: onsite, note: Telephone, src: 'p18, p19'}
- {id: Y4, name: Year 4 telephone follow-up, period: FU, anchor: OR, mode: onsite, note: Telephone, src: p19}
- {id: Y5, name: Year 5 telephone follow-up, period: FU, anchor: OR, mode: onsite, note: Telephone (see C9), src: 'p18, p19'}
- {id: Y6, name: Year 6 telephone follow-up, period: FU, anchor: OR, mode: onsite, note: Telephone; only if before the common end date, src: p19}
- {id: Y7, name: Year 7 telephone follow-up, period: FU, anchor: OR, mode: onsite, note: Telephone; only if before the common end date, src: p19}
- {id: FINAL, name: Final follow-up visit (clinic), period: FU, anchor: OR, mode: onsite, note: 'Clinic visit: outcome events, creatinine, ECG, optional tests', src: 'p18, p19'}

activities:
  inclusion_exclusion_criteria: [PRE]
  informed_consent: [PRE]
  patient_demography: [PRE]
  baseline_blood_ecg: [PRE]
  medical_history: [PRE, DIS]
  details_of_surgical_procedure: [OR]
  patient_evaluation: [PRE]
  outcomes_events: [DIS, D30, M6, Y1, Y2, FINAL]
  ckmb: [PRE, D1, D2]
  creatinine: [PRE, DIS, Y1, FINAL]
  ecg: [PRE, D30, FINAL]
  moca_trail_making_test_dsst_and_euroqol: [PRE, DIS, D30, Y1, FINAL]

relations: ['OR -> D1: D1 target = surgery_date + 1 day (C8)', 'OR -> D2: D2 target = surgery_date + 2 days (C8)', 'OR -> D30: D30 target = surgery_date + 30 days; no window stated (C2)', 'OR -> M6: M6 target = surgery_date + 6 calendar months (C7); no window stated (C2)', 'OR -> Y1: Y1 target = surgery_date + 12 calendar months (C7); no window stated (C2)', 'OR -> Y2: Y2 target = surgery_date + 24 calendar months; only until the common end date (E3)', 'OR -> Y3: Y3 target = surgery_date + 36 calendar months; only until the common end date (E3)', 'OR -> Y4: Y4 target = surgery_date + 48 calendar months; only until the common end date (E3)', 'OR -> Y5: Y5 target = surgery_date + 60 calendar months; only until the common end date (E3, C1, C9)', 'OR -> Y6: Y6 target = surgery_date + 72 calendar months; only until the common end date (E3, C1)', 'OR -> Y7: Y7 target = surgery_date + 84 calendar months; only until the common end date (E3, C1)']

decisions:
- {id: D1, what: Eligibility and informed consent at the pre-op baseline visit, at: PRE, values: [eligible, not eligible], changes_dates: true, effect: 'eligible -> randomized, surgery and follow-up as planned; not eligible -> not randomized, no study visits after baseline. Input `eligible`.', src: p18}
- {id: D2, what: Whether EuroQoL and neurocognitive tests are done for this participant (decided before randomization), at: PRE, values: ['yes', 'no'], changes_dates: false, effect: 'yes -> the tests are done at baseline, discharge, Day 30, Year 1 and the final visit, and all of them must be done; no -> none. No visit date changes. Input `do_tests`.', src: p18}

events:
- id: E1
  name: Premature discontinuation of follow-up
  trigger: participant discontinues follow-up early (withdrawal or lost to follow-up)
  inputs: [discontinued_date]
  effect: no further follow-up visits after the date (C6); data censored at the last follow-up
  changes_dates: true
  src: p24
- id: E2
  name: Death
  trigger: participant dies
  inputs: [death_date]
  effect: no further visits (C6)
  changes_dates: true
  src: p20
- id: E3
  name: Study common end date reached
  trigger: the common end date of the study is set
  inputs: [common_end_date]
  effect: yearly telephone follow-ups stop; the final follow-up visit is done at the common end date
  changes_dates: true
  src: p19

inputs:
- {id: surgery_date, type: date, stage: initial, note: Day 0 (OR Day (CABG surgery)).}
- {id: eligible, type: bool, stage: PRE, triggers: [D1], note: All inclusion and exclusion criteria met and written informed consent obtained}
- {id: arm, type: choice, stage: PRE, values: [off-pump CABG, on-pump CABG], note: Surgical allocation given by the IVRS at randomization}
- {id: do_tests, type: bool, stage: PRE, triggers: [D2], note: 'Centre and participant decide before randomization whether EuroQoL and neurocognitive tests (MoCA, Trail Making, DSST) are done'}
- {id: discontinued_date, type: date, stage: any, triggers: [E1], note: Date the participant prematurely discontinued follow-up}
- {id: death_date, type: date, stage: any, triggers: [E2], note: Date of death}
- {id: common_end_date, type: date, stage: any, triggers: [E3], note: The study's common end date (the same for every participant)}
- {id: actual_visit_dates, type: map, stage: ongoing, note: Actual visit dates.}
- {id: missed_visits, type: map, stage: ongoing, note: Visits whose window passed without a visit.}

conflicts:
- id: C1
  issue: 'Two different follow-up lengths are stated: 4 to 6 years in Section 3.2, 3 to 7 years (until the common end date) in Section 5.3.'
  a: {p14: 'The follow-up will be a minimum of 4 years and a maximum of 6 years, for an average of 5 years.'}
  b: {p19: the first patients recruited into the study may be followed-up for a period of 7 years and the last patients recruited into the study may only be followed-up for a period of 3 years}
  assumption: Until the common end date, up to 7 years (Section 5.3)
  needs_human: true
  question: 'How long are participants followed: until the common end date (3 to 7 years) or 4 to 6 years?'
  options: ['Until the common end date, up to 7 years (Section 5.3)', '4 to 6 years (Section 3.2): no calls after Year 6']
  answer: Until the common end date, up to 7 years (Section 5.3)
  resolved_by: human
- id: C2
  issue: No visit windows are stated for any visit.
  a: {p18: 'Patients will be followed on Day 30, 6 months, and 1-5 years for outcome events which will be collected on the CRFs.'}
  assumption: 'No windows: each visit shows its target date only.'
  needs_human: false
  question: Do the follow-up visits have windows?
  options: [No windows (target date only), Add a window]
- id: C3
  issue: The pre-op baseline visit has no day relative to surgery.
  a: {p18: Informed consent must be obtained from the patients prior to randomization and study-specific procedure.}
  assumption: Staff enter the baseline visit date; it is before surgery.
  needs_human: false
  question: When is the pre-op baseline visit?
  options: [Date entered by staff (before surgery), A set number of days before surgery]
- id: C4
  issue: Discharge has no fixed day.
  a: {p18: 'at the baseline (preoperative) visit, at discharge, and at 30 day, 1 year and 5 year visits'}
  assumption: Staff enter the discharge date.
  needs_human: false
  question: How is the discharge visit dated?
  options: [Date entered by staff, A fixed post-op day]
- id: C5
  issue: The EuroQoL and neurocognitive tests are optional in Section 5.2 but 'administered to all patients' in Section 5.6.2.
  a: {p18: 'however, they are not mandatory'}
  b: {p22: The neurocognitive tests will be administered to all patients}
  assumption: Optional, decided before randomization
  needs_human: true
  question: Are the EuroQoL and neurocognitive tests optional or for every patient?
  options: ['Optional, decided before randomization', Done for every patient]
  answer: Optional, decided before randomization
  resolved_by: human
- id: C6
  issue: The protocol does not say what happens to the remaining visits after death or when follow-up is discontinued.
  a: {p24: Participants who prematurely discontinue follow-up before a major cardiovascular event will be censored as to their last follow-up data.}
  assumption: Cancel every later visit
  needs_human: true
  question: After death or discontinuation of follow-up, are the remaining visits cancelled?
  options: [Cancel every later visit, Keep the final visit (e.g. vital status from registries)]
  answer: Cancel every later visit
  resolved_by: human
- id: C7
  issue: 6 months and yearly follow-ups are given in months/years, not days.
  a: {p18: 'Patients will be followed on Day 30, 6 months, and 1-5 years'}
  assumption: Calendar months after the surgery date (6, 12, 24, ... months).
  needs_human: false
  question: How are 6 months and the yearly follow-ups counted?
  options: [Calendar months after surgery, 182 / 365 days after surgery]
- id: C8
  issue: The table lists OR Day, Day 1 and Day 2; the text says post-operative day 1 and 2.
  a: {p18: 'CK-MB will be measured preoperatively, on postoperative day 1 and 2.'}
  assumption: Surgery day is Day 0; Day 1 and Day 2 are the next two days.
  needs_human: false
  question: Is the surgery day Day 0 or Day 1?
  options: [Surgery day = Day 0, Surgery day = Day 1]
- id: C9
  issue: Section 5.2 names a 5 year clinic visit and '5 year/final' creatinine, but the table and Section 5.3 have yearly telephone calls after Year 1 and one final clinic visit at the common end date.
  a: {p18: 'The 30 day, 1 year and final follow-up visits will be clinic visits.'}
  b: {p19: The yearly follow-up visits occurring after year 1 will be conducted by telephone.}
  assumption: Telephone call; the final visit is the clinic visit
  needs_human: true
  question: Is Year 5 a clinic visit (with creatinine) or a telephone call when it is not the final visit?
  options: [Telephone call; the final visit is the clinic visit, Clinic visit with creatinine at Year 5]
  answer: Telephone call; the final visit is the clinic visit
  resolved_by: human
- id: C10
  issue: 'ECG visits (rule R9): the spec says ''ECG pre-op and at 30 days'', the protocol says ''the schedule table also marks ECG at the Final Visit'' (sweep p17-20).'
  a: {p19: ECG}
  assumption: Yes, as the table shows (Pre-op, 30 Day, Final Visit)
  needs_human: true
  question: Is an ECG done at the final follow-up visit?
  options: ['Yes, as the table shows (Pre-op, 30 Day, Final Visit)', 'No, only pre-op and 30 days as Section 5.2 says']
  answer: Yes, as the table shows (Pre-op, 30 Day, Final Visit)
  resolved_by: human
```
