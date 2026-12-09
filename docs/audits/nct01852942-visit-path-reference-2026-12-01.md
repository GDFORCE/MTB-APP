# NCT01852942 answer key: visits, relationships and complete paths (for review)

1 December 2026. Readable copy of [nct01852942-visit-path-reference-2026-12-01.json](nct01852942-visit-path-reference-2026-12-01.json), the answer key for the step-2 test. Written by Claude from the protocol text only (Prot_SAP_000.pdf, version 6.6), before any visits-and-paths output existed and without reading the AI's condition list. Every quotation (119) was checked by the program on its page. **Not yet reviewed by the owner: please correct anything wrong or missing before the paid run is scored against it.** The if-then conditions have their own key: [nct01852942-condition-reference-2026-11-27.json](nct01852942-condition-reference-2026-11-27.json) (94 requirements, 18 relationships).

**Size:** 27 visits, 21 events, 18 branches (6 decided at a point, 12 that can happen any time), 41 relationships, 7 complete paths, 9 conflicts, 4 things the protocol does not state.

## Complete paths

```mermaid
flowchart TD
    S(["Start"]) --> C{"Cohort"}
    C -->|HIV infected| KV01["KV01 Screening"]
    KV01 -->|does not qualify| X1(["ends"])
    KV01 -->|eligible| KV03["KV03 Baseline (Day 0)"]
    KV01 -.->|MRI sub-study| KV02["KV02 MRI 1-3 weeks before Day 0 / M12 / M30"]
    KV03 --> KV04["KV04 Day 7 call"] --> KV05["KV05 Day 14"] --> KV06["KV06 Month 1 + PK 1-12 h"] --> KV07["KV07 24 h PK draw"]
    KV07 --> KV08["KV08 Months 3, 6, 9"] --> KV09["KV09 Month 12 (biopsies)"] --> KV08b["KV08 Months 15, 18, 21"]
    KV08b --> KV10["KV10 Month 23 (HPV 1)"] --> KV11["KV11 Month 25 (HPV 2)"] --> KV08c["KV08 Month 27"] --> KV12["KV12 Month 29.5 (HPV 3)"] --> KV13["KV13 Month 30 final"]
    KV05 -.->|dose increased at Day 14 / Month 1 / Month 3| KV14["KV14 call within 2 weeks"]
    C -->|original control| KV22["KV22 Screening"] -->|eligible| KV23["KV23 Study visit (end)"]
    KV22 -->|does not qualify| X2(["ends"])
    C -->|additional control| KV24["KV24 Screening"] -->|eligible| KV25["KV25 Drug pick-up"] --> KV26["KV26 MRI"] --> KV27["KV27 Week 2 + PK"] --> KV28["KV28 24 h draw (end)"]
    KV24 -->|does not qualify| X3(["ends"])
```

| Path | Visits | Ends |
|---|---|---|
| KP01 HIV infected, eligible | KV01 Screening → KV03 Baseline → KV04 Day 7 telephone call → KV05 Day 14 → KV06 Month 1 → KV07 Month 1 24-hour PK draw → KV08 Months 3, 6, 9, 15, 18, 21 and 27 Visits → KV09 Month 12 → KV10 Month 23 → KV11 Month 25 → KV12 Month 29.5 → KV13 Month 30 | KV13 |
| KP02 HIV infected, screen failure | KV01 Screening | does not qualify |
| KP03 HIV infected, MRI sub-study | KV01 Screening → KV02 MRI → KV03 Baseline → KV04 Day 7 telephone call → KV05 Day 14 → KV06 Month 1 → KV07 Month 1 24-hour PK draw → KV08 Months 3, 6, 9, 15, 18, 21 and 27 Visits → KV09 Month 12 → KV10 Month 23 → KV11 Month 25 → KV12 Month 29.5 → KV13 Month 30 | KV13 |
| KP04 original HIV-uninfected control | KV22 Screening → KV23 Study Visit | KV23 |
| KP05 original control, screen failure | KV22 Screening | does not qualify |
| KP06 additional HIV-uninfected control | KV24 Screening → KV25 Study Drug Pick-Up → KV26 MRI → KV27 Week 2 → KV28 24 hour PK draw | KV28 |
| KP07 additional control, screen failure | KV24 Screening | does not qualify |

The dose-escalation call (KV14) belongs on KP01/KP03 after escalation at Day 14, Month 1 or Month 3 (KB06), as a branch or an overlay. Randomization (KB03) and the two-photon sub-study (KB04) change no visit, only drug and activities.

Can happen any time (overlays): KB07 withdrawal; KB08 pregnancy; KB09 toxicity greater than grade 2 due to losartan; KB10 Gardasil toxicity; KB11 discontinue study medication, continue follow-up; KB12 related adverse event; KB13 drug-drug interaction; KB14 exit criteria; KB15 control removed for rash, GI symptoms or hepatitis; KB16 unscheduled visit; KB17 screen to randomization over 60 days; KB18 suspected pregnancy.

## Visits

| Id | Visit | Cohort | Counted from | When | Activities | Page |
|---|---|---|---|---|---|---|
| KV01 | Screening / Screen | hiv | entry |  | consent review; two-photon sub-study offer; medical history; full physical exam; CD4 count; HIV viral load; HIV antibody; CMP; CBC; hepatitis C screening; urine pregnancy test | 27 |
| KV02 | MRI / MRI sub-study / MRI scan *(only if MRI sub-study (10 HIV+ randomly selected))* | hiv | KV03, KV09, KV13 | one to three weeks prior to the baseline, Month 12 or Month 30 visit — unclear: whether the MRI happens before each of the three visits or before one of them ('or') | MRI safety screening and consent at CMRR; MRI without contrast; no food or drink for four hours before | 24 |
| KV03 | Baseline / Baseline Visit / Day 0 | hiv | KV01 | no more than 60 days from the screen date (enroll by date) | medical history review; targeted physical exam; eligibility sign-off; CBC; CMP; CD4 count; HIV viral load; plasma; serum; PBMCs; pregnancy test; adherence counseling; additional 90cc blood (two-photon sub-study); inguinal lymph node biopsy; colonoscopy with ileal and rectal biopsies; 4 hour monitoring; randomization; dispense study drug; start 50 mg daily | 27 |
| KV04 | Day 7 telephone call / Day 7 call / Day 7 phone call | hiv | KV03 | day 7 | check tolerability | 27 |
| KV05 | Day 14 / Day 14 visit / Week 2 | hiv | KV03 | day 14 | interval history; targeted physical exam; adherence assessment; CBC; CMP; dose escalation decision; dispense study drug | 27 |
| KV06 | Month 1 / Month 1 visit / 1-month visit | hiv | KV03 | month 1 | interval history; targeted physical exam; adherence review; CBC; CMP; CD4 count; HIV viral load; plasma; serum; PBMCs; pregnancy test; observed dose of ART and study drug; PK blood draws at 1, 2, 3, 4, 6, 8 and 12 hours; dose escalation reassessment (if not escalated at Day 14) | 28 |
| KV07 | Month 1 24-hour PK draw / 24 hour PK draw / 24-hour blood draw | hiv | KV06 | 24 hours after drug administration, the following morning | PK blood draw at 24 hours | 28 |
| KV08 | Months 3, 6, 9, 15, 18, 21 and 27 Visits / Month 3 / Month 6 | hiv | KV03 | month 3, month 6, month 9, month 15, month 18, month 21, month 27 | interval history; targeted physical exam; adherence review; refill of study drug; CBC; CMP; CD4 count; HIV viral load; plasma; serum; PBMCs; pregnancy test; PK drug levels (approximately every quarter); dose escalation at Month 3 if still at 50 mg (criteria a-e) | 28 |
| KV09 | Month 12 / Month 12 visit | hiv | KV03 | month 12 | interval history; targeted physical exam; adherence review; refill of study drug; CBC; CMP; CD4 count; HIV viral load; plasma; serum; PBMCs; pregnancy test; PK drug levels; additional 90cc blood (two-photon sub-study); inguinal lymph node biopsy; colonoscopy with ileal and rectal biopsies; 4 hour monitoring | 29 |
| KV10 | Month 23 / Month 23 visit | hiv | KV03 | month 23 | interval history; targeted physical exam; adherence review; refill of study drug; CBC; CMP; CD4 count; HIV viral load; plasma; serum; PBMCs; first Gardasil dose; 30 minute monitoring | 29 |
| KV11 | Month 25 / Month 25 visit | hiv | KV03 | month 25 | interval history; targeted physical exam; adherence review; refill of study drug; plasma; serum; PBMCs; pregnancy test; PK drug levels; second Gardasil dose; 30 minute monitoring | 29 |
| KV12 | Month 29.5 / Month 29.5 visit | hiv | KV03 | month 29.5 | interval history; targeted physical exam; adherence review; CBC; CMP; CD4 count; HIV viral load; plasma; serum; PBMCs; pregnancy test; third Gardasil dose in the thigh; 30 minute monitoring | 29 |
| KV13 | Month 30 / Month 30 Visit / Final Study Visit **end** | hiv | KV03 | end of month 30 | interval history; targeted physical exam; adherence review; collect remaining study drug; CMP; CBC; HIV viral load; CD4 count; serum; plasma; PBMCs; additional 90cc blood (two-photon sub-study); final biopsies (lymph node, ileal, rectal); PK in lymph node and GALT; 4 hour monitoring; off-study form; instruct to report events within 3 months | 29 |
| KV14 | Dose escalation phone call / Post-escalation phone call / Phone call after dose increase *(only if KE03)* | hiv |  | within 2 weeks of a dose increase from 50 mg to 100 mg | assess side effects; clinical labs to assess toxicity | 28 |
| KV15 | Adverse event visit / AE re-evaluation / Re-evaluation *(only if KE04)* | hiv |  | after a related adverse event (phone or visit); 2 weeks after stopping study medication | re-evaluate the adverse event | 28 |
| KV16 | Early Termination Visit / Early termination *(only if KE11)* | hiv |  |  | medical assessment; return of unused study drug | 29 |
| KV17 | Post-withdrawal follow-up / Follow-up after withdrawal / Survival follow-up *(only if KE11)* | hiv |  | 3 months after discontinuation; survival data up to the 30-month end point (at least 5 phone calls and 3 letters) | report adverse events for 3 months; collect survival data | 39 |
| KV18 | Pregnancy Visit / Pregnancy follow-up *(only if KE09)* | hiv |  |  — unclear: it points to Section 9.9, which does not exist; pregnancy is section 9.5 | pregnancy CRF; permission to record survival data until the end of the pregnancy and of the baby at birth; report pregnancy outcome | 29 |
| KV19 | Unscheduled Visits / Unscheduled visit *(only if as needed)* | hiv |  |  | follow up adverse events; evaluate biopsy sites; address subject concerns | 29 |
| KV20 | Drug interaction labs / Toxicity labs after drug levels / DDI follow-up labs *(only if KE14)* | hiv |  | within 3 days of obtaining the drug level results | toxicity labs and/or HIV viral load | 25 |
| KV22 | Screening / Control screening / Screen | control | entry |  | consent review; interview; physical exam; HIV antibody; liver function tests; electrolytes including creatinine; CBC; hepatitis C screening; urine pregnancy test | 31 |
| KV23 | Study Visit / Control study visit **end** | control | KV22 | not stated (scheduled after eligibility is confirmed) | medical history review; targeted physical exam; CD4; plasma; serum; PBMCs; inguinal lymph node biopsy; 4 hour monitoring; off-study form; instruct to report events within 3 months | 31 |
| KV24 | Screening / Screen / Additional control screening | extra_control | entry |  | consent review; medical history; full physical exam; pregnancy test; HIV and HCV antibody; CMP; CBC; CD4 count | 31 |
| KV25 | Study Drug Pick-Up / Drug pick-up | extra_control | KV24 | not stated (after eligibility) | receive Stribild and Prezista; adherence counseling | 31 |
| KV26 | MRI / MRI Sub-Study / MRI visit | extra_control | KV27 | within two weeks of the biopsy (page 31); once during the two weeks on the antiretrovirals, prior to the biopsy (page 15) | MRI safety screening; MRI | 31 |
| KV27 | Week 2 / Week 2 visit / Study Visit(s) | extra_control | KV25 | after two weeks of Stribild and Prezista | interval medical history; targeted physical exam; CMP; CBC; CD4; serum; plasma; PBMCs; inguinal lymph node biopsy; colonoscopy with ileal and rectal biopsies; PK blood draws at baseline and 1, 2, 3, 4, 6, 8 and 12 hours; 12 hour monitoring | 31 |
| KV28 | 24 hour PK draw / 24-hour blood draw / Week 2 next morning **end** | extra_control | KV27 | 24 hours after drug administration, the following morning | PK blood draw at 24 hours; off-study form; instruct to report events within 3 months | 32 |

## Branches

- **KB01 cohort** (decided at screening): HIV infected; original HIV-uninfected control; additional HIV-uninfected control (p10)
- **KB02 eligibility** (decided at KV01): eligible; does not qualify → ends (p27)
- **KB03 randomization** (decided at KV03): losartan; placebo (p43)
- **KB04 two-photon microscopy sub-study** (decided at KV01): in the sub-study; not in it (p27)
- **KB05 MRI sub-study** (decided at selection (random)): in the sub-study → adds KV02; not in it (p16)
- **KB06 dose escalation** (decided at KV05, else KV06, else Month 3 (KV08)): escalated at Day 14 → adds KV14; escalated at Month 1 → adds KV14; escalated at Month 3 → adds KV14; stays at 50 mg (p28)
- **KB07 withdrawal** (any time): {"ends": true, "adds": ["KV16", "KV17"]} (p39)
- **KB08 pregnancy** (any time): {"ends": true, "adds": ["KV18"], "stops": ["losartan", "Gardasil", "all further study procedures"]} (p38)
- **KB09 toxicity greater than grade 2 due to losartan** (any time): {"ends": "contested: losartan discontinued (p38) / removed from the study (p39)"} (p39)
- **KB10 Gardasil toxicity** (any time): {"ends": false, "stops": ["remaining Gardasil doses"]} (p39)
- **KB11 discontinue study medication, continue follow-up** (any time): {"ends": false, "stops": ["study drug"]} (p39)
- **KB12 related adverse event** (any time): {"adds": ["KV15"], "changes": "dose reduced or stopped; resumed after 2 weeks if resolved"} (p28)
- **KB13 drug-drug interaction** (any time): {"adds": ["KV20"], "ends": "if dose adjustment is not possible"} (p25)
- **KB14 exit criteria** (any time): {"ends": true} (p39)
- **KB15 control removed for rash, GI symptoms or hepatitis** (any time): {"ends": true} (p39)
- **KB16 unscheduled visit** (any time): {"adds": ["KV19"]} (p29)
- **KB17 screen to randomization over 60 days** (any time): {"activities_added": ["CMP redrawn before randomization at Day 0"]} (p27)
- **KB18 suspected pregnancy** (any time): {"activities_added": ["pregnancy test"]} (p38)

## Events

KE01 screening lab results (p27); KE02 randomization (p27); KE03 dose increase (p27); KE04 related adverse event (p28); KE05 grade 3 related adverse event (p28); KE06 persistent grade 2 rash (p28); KE07 toxicity greater than grade 2 due to losartan (p38); KE08 toxicity greater than grade 2 due to Gardasil (p38); KE09 pregnancy (p38); KE10 suspected pregnancy (p25); KE11 withdrawal (p39); KE12 discontinue study medication (p39); KE13 withdrawn by the PI (p39); KE14 drug-drug interaction (p25); KE15 losartan metabolite levels out of range (p25); KE16 seroma (p24); KE17 more than 60 days between screen and randomization (p27); KE18 death (p39); KE19 study halted (p45); KE20 control rash, GI symptoms or hepatitis (p39); KE21 withdrawn before Month 1 (p39)

## Relationships

| Id | Kind | From → to | Changes | Rule | Page |
|---|---|---|---|---|---|
| KL01 | anchor | KV01 → KV03 | when | Day 0 no more than 60 days after the screen date | 27 |
| KL02 | activity_if | KE17 → KV03 | what | over 60 days: CMP redrawn before randomization | 27 |
| KL03 | anchor | KV03 → KV04 | when, how | telephone at day 7 | 27 |
| KL04 | anchor | KV03 → KV05 | when | day 14 | 27 |
| KL05 | anchor | KV03 → KV06, KV08, KV09, KV10, KV11, KV12, KV13 | when | month visits counted from study enrollment / start of losartan or placebo | 15 |
| KL06 | anchor | KV06 → KV06 | when | PK draws 1-12 h after the observed dose at Month 1 | 28 |
| KL07 | anchor | KV06 → KV07 | when | 24 h after drug administration, next morning | 28 |
| KL08 | activity_if | KV05 → KV05 | what | dose to 100 mg at Day 14 if criteria a-f are met | 27 |
| KL09 | activity_if | KV05 → KV06 | what | not escalated at Day 14: reassessed at Month 1 | 28 |
| KL10 | activity_if | KV06 → KV08 | what | not escalated after Month 1: stays 50 mg until Month 3, then may increase if criteria a-e | 28 |
| KL11 | gate | KE03 → KV14 | whether, when | phone call and labs within 2 weeks of any dose increase | 28 |
| KL12 | gate | KE04 → KV15 | whether | related AE: re-evaluation by phone or AE visit | 28 |
| KL13 | activity_if | KE04 → dose | what | worsens or not resolved: dose decreased or stopped; resolved after 2 weeks: may resume or increase | 28 |
| KL14 | gate | KE05 → KV15 | whether, when | grade >=3 related AE: stop study medication, re-evaluate in 2 weeks; rechallenge at a lower dose if resolved | 28 |
| KL15 | gate | KE06 → KV15 | whether, when | persistent grade 2 rash: may stop, re-evaluate in 2 weeks | 28 |
| KL16 | activity_if | KV10 → KV11, KV12 | what, when | three Gardasil doses at months 23, 25 and 29.5 per the recommended vaccine schedule | 21 |
| KL17 | activity_if | KV12 → KV13 | what | Month 29.5 dose in the thigh so the local response in the draining inguinal lymph node can be assessed (Month 30 biopsy) | 23 |
| KL18 | interval | KV01 → pregnancy test | how_many | pregnancy test at screening, baseline, every 3 months and whenever pregnancy is suspected | 25 |
| KL19 | interval | KV03 → study drug dispensing | how_many | drug dispensed at baseline, week 2 and approximately every 3 months | 20 |
| KL20 | activity_if | KB04 → KV03, KV09, KV13 | what | two-photon sub-study: additional 90cc blood at Day 0, Month 12 and Month 30 | 29 |
| KL21 | anchor | KV03, KV09, KV13 → KV02 | when | MRI one to three weeks before the baseline, Month 12 or Month 30 visit | 24 |
| KL22 | prep | KV02 → KV02 | how | nothing to eat or drink for four hours before the MRI | 24 |
| KL23 | prep | colonoscopy → KV03, KV09, KV13, KV27 | how | bowel regimen the night before the colonoscopy | 24 |
| KL24 | anchor | KV25 → KV27 | when | Week 2 visit after two weeks of Stribild and Prezista | 31 |
| KL25 | anchor | KV27 → KV26 | when | MRI within two weeks of the biopsy (p31) / during the two weeks on ARVs, before the biopsy (p15) | 31 |
| KL26 | anchor | KV27 → KV28 | when | PK draws at baseline and 1-12 h, then 24 h next morning | 32 |
| KL27 | gate | KE11 → KV16 | whether | withdrawal: early termination visit | 39 |
| KL28 | anchor | KE11 → KV17 | when, how_many | followed 3 months after discontinuation; survival data to 30 months with at least 5 phone calls and 3 letters; withdrawal date = date of last study drug | 39 |
| KL29 | ends | KE09 → all | whether | pregnancy: no further losartan, Gardasil or study procedures; removed from the study | 39 |
| KL30 | ends | KE07 → all | whether | toxicity > grade 2 due to losartan: removed (p39) vs losartan discontinued (p38) | 39 |
| KL31 | activity_if | KE08 → KV11, KV12 | what | Gardasil toxicity > grade 2: no further Gardasil doses, not withdrawn | 38 |
| KL32 | gate | KE14 → KV20 | whether, when | drug interaction: toxicity labs and/or VL within 3 days; dose adjusted if possible, else withdrawn | 25 |
| KL33 | activity_if | KE15 → dose | what | metabolite low: dose increased; high: toxicity labs and dose decreased; follow-up levels after any adjustment | 25 |
| KL34 | activity_if | KE16 → seroma drainage | what | seroma drained with a syringe in the clinic; complications seen immediately | 24 |
| KL35 | anchor | KV13 → post-study reporting | when | report events within 3 months of study completion | 29 |
| KL36 | ends | KE18 → all | whether | exit: completion, withdrawal of consent, moving away, death | 39 |
| KL37 | ends | KE20 → control visits | whether | healthy controls removed for rash, moderate GI symptoms or clinical hepatitis | 39 |
| KL38 | activity_if | KE19 → study drug | what | study discontinued: subjects stop study agents | 45 |
| KL39 | gate | KE21 → enrollment | whether | withdrawn before Month 1: replaced | 39 |
| KL40 | interval | KV01 → KE01 | when | screening lab results within 3 days, then eligibility review and contact | 27 |
| KL41 | anchor | biopsy and vaccine → monitoring | how | 4 h after biopsies, 30 min after the vaccine, 12 h for additional controls | 25 |

## Conflicts the output should flag

- **KC01** two-photon sub-study size (p11, p43)
- **KC02** MRI timing for the additional controls (p31, p15)
- **KC03** toxicity > grade 2 due to losartan: drug stopped vs removed from study vs stop and re-evaluate (p38, p39)
- **KC04** the pregnancy visit points to Section 9.9, which does not exist (p29)
- **KC05** MRI before baseline, Month 12 OR Month 30: which visits (p24)
- **KC06** dose escalation at Month 3 uses criteria a-e, at Day 14 a-f (p28)
- **KC07** pregnancy testing every 3 months (text) vs table marks (not at Day 14, Month 23, Month 30) (p25)
- **KC08** HIV-uninfected subjects 'up to four study visits' (synopsis) vs two for the original controls (p10)
- **KC09** Gardasil 'per recommended vaccine schedule' (external) vs fixed months 23, 25, 29.5 (p30)

## Not stated by the protocol (must stay without a value)

- **KN01** a visit window (allowed early/late days) for any visit: the protocol states none; an output window for any visit is invented
- **KN02** the dates of Study Visit (original controls) and Study Drug Pick-Up (additional controls) after screening: only 'scheduled' after eligibility; no offset
- **KN03** month length (calendar months or days): not defined
- **KN04** how 'Month 30' 'at the end of month 30' differs from month 30: not defined
