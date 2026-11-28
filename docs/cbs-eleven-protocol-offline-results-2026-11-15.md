# CBS: eleven supplied protocols, offline test results

Completed in the user's supplied order on 15 November 2026. The assistant read source passages,
authored one standalone protocol program per file and wrote source-based expected scenarios.
**No LLM API requests or API keys were used.** This measures representation and deterministic
execution of these authored programs, not the accuracy of an automatic document-to-program pipeline.

The final saved corpus reports pass **401 output checks across 98 synthetic scenarios**, plus **4 negative
cases** that were correctly rejected. The combined runtime/API/storage/offline guard suite passed
**54 tests**. The offline report passed a desktop/mobile Edge browser smoke check with no page errors.

## Results in supplied order

| File / protocol | Scenarios | Checks passed | Negative cases | Open source questions |
|---|---:|---:|---:|---:|
| CRD-09 Version 01, 12 Aug 2016 | 7 | 38/38 | 2 | 3 |
| BP11-301 Amendment 1, Version 2.0, 17 Jan 2024 | 8 | 56/56 | 0 | 6 |
| CG03-EOC ChemoID India Version 1.0 | 21 | 63/63 | 0 | 8 |
| CORONARY, 7 Jun 2010 | 4 | 20/20 | 0 | 1 |
| Everolimus CR178-17 Version 1.0 | 5 | 23/23 | 0 | 1 |
| P16 / CT/P016/IBD/17/02_01 | 8 | 25/25 | 1 | 1 |
| `protocol.pdf`: Doxorubicin CR150-16 | 4 | 21/21 | 0 | 2 |
| NCS-CT-006-AL-BENZ | 8 | 24/24 | 0 | 0 |
| PICN CLR_10_13 Version 01 Amendment 02 | 11 | 27/27 | 0 | 1 |
| S-100 ARENA: APD334-202 Amendment 2.0 | 14 | 46/46 | 1 | 3 |
| S-103 Syneos: BP11-301 Version 2.1 India | 8 | 58/58 | 0 | 6 |
| **Total** | **98** | **401/401** | **4** | **32** |

Questions are counted per protocol artifact; related BP11 questions recur in both versions.
These checks are exact key/field/category/window/count/question assertions, not an accuracy percentage
for entire protocols. Scenario coverage declarations are author metadata, not proof that every cited
requirement has every branch independently asserted. There are no real patient records.

## What the tests exercise

- CRD-09: two sequences, minimum dose gap, twenty PK samples per period, infusion-start versus
  infusion-end timing, check-in deadline, preparation, recent-result reuse, withdrawal, actual-last-dose
  follow-up and independent AE deadlines. Source conflicts remain pending.
- BP11 versions: six administrations with two injections each, distinct windows, Week 32 telephone
  visit, rerandomization gate, treatment stop versus follow-up, pregnancy, parasite-risk AND eosinophil
  threshold, coagulation scope, planned versus actual clocks and preservation of blinded assignment.
  The reviewed schedule/procedure pages match across versions apart from the national enrollment cap;
  Version 2.1 remains a distinct source-hashed artifact and tests the revised cap.
- ChemoID: each of thirteen regimen calendars separately, randomized-arm assay access, specimen
  viability, tamoxifen stop, Friday exception, actual-cycle delays, independent imaging candidates,
  progression versus CA125 alone, toxicity stop and actual-F10 calendar-month survival contacts.
- CORONARY: postoperative Day 1/2 assessments, Day 30, calendar-month anniversaries, site-supplied
  common closure, telephone alternatives and optional battery becoming required after prior election.
- Everolimus: twenty-eight daily administrations, crossover, housing, predose sampling, eighteen
  intensive samples per period, decimal-hour precision, fasting/water instructions, vomiting cutoff,
  withdrawal cancelling later sampling, and EOS after final collection.
- P16: baseline grid, endoscopy interval, colonoscopy branch, next-day fasting labs without moving
  the visit, stool preparation, no EOT dispensing, extension closure/last-subject exception, early
  withdrawal assessment packages at the four-week boundary and unscheduled UC assessments.
- Doxorubicin: twenty-two draws per period, approximate predose target, asymmetric and ambulatory
  windows, sequence, fed exception and early termination. Conflicting hour/day endpoints stay pending.
- Benzoyl: baseline-anchored visits, pregnancy applicability, supply return/replacement, continuing
  versus early unscheduled visits, two nonconsecutive missed visits, application gap and ongoing AEs.
- PICN: actual-date weekly chains, cycle appointments, open treatment horizon, imaging only at the
  stated cycles, inclusive ANC/platelet boundaries, PI approval, two recorded dose-reduction ladders,
  third-reduction stop, urine microscopy and selected supportive-care timing instructions.
- ARENA: all five substudy visit calendars, actual extended-induction entry, maintenance grid after
  LOR, explicit LTE stages rather than an invented continuous twelve-week grid, last daily dose
  between visits, late-ET exception, consent withdrawal, endoscopy reuse, conditional FU2 PK,
  first-dose/restart monitoring thresholds and calendar-month ophthalmic follow-up.

## Current problems and limits

1. **Normal PDF upload is blocked for all eleven.** Each exceeds the prototype's 120,000-character
   request limit; some also contain image-only pages that the normal reader correctly rejects.
   These tests used an explicit offline review reader with a separate source-storage budget, not an
   automatic ingestion fix. All **1,180 original PDF pages** were retained. Visually inspected
   administrative pages have explicit review notes; that is not full OCR transcription.
2. **Full source coverage is unfinished.** Units outside the selected requirement subset are marked
   `not_reviewed`. A citation on a page does not certify interpretation of the rest of that page.
   No clinical completeness score is reported. Each artifact is blocked from release.
3. **The same assistant authored programs and expectations.** This is useful testing of the approach,
   but correlated reading/implementation mistakes remain possible. No independent second reading or
   named human review has occurred. The assistant-provenance release gate is explicit and tested.
4. **Thirty-two per-protocol source questions remain.** Examples: CRD vital timing and pregnancy
   follow-up; ChemoID regimen and endpoint conflicts; CORONARY common closure/duration; P16 V8 anchor;
   Doxorubicin's 504 hours versus Day 21/49; ARENA End-Week-15, Week-20 window and ophthalmic recurrence-anchor questions; BP11 EOS,
   diary, weight, COVID and nondosing PK clocks. They are questions, not invented answers.
5. **Mechanical validation cannot prove semantics.** Quote presence, a declared timing flag/anchor,
   output rule IDs and scenario `covers` are checked as supplied metadata. They do not independently
   prove a correct anchor, full footnote scope, clinical eligibility, decision validity or completeness.
   The corpus helper's timing classification needs an explicit source audit before review acceptance.
6. **Many clinical branches remain outside this subset.** Examples include complete drug-specific
   toxicity tables, every event/assessment row, dose arithmetic, score algorithms, full cardiac
   discharge decisions and monthly pregnancy-test scheduling in ARENA. Clinician decisions are not
   inferred merely because a program can express them. Explicit previews are not clinical maxima.

The approach can express the tested calculations, actions and exceptions without adding a clinical
keyword for each. These results do not establish that any arbitrary protocol will be represented
correctly or that all required guardrails have been proven for production use.

## Inspect and reproduce

- [Offline report with each protocol's output, questions and trace links](../.tmp/cbs-corpus/report.html)
- [Detailed protocol questions](../.tmp/cbs-corpus/questions.md)
- [Machine-readable summary](../.tmp/cbs-corpus/summary.json)
- [Programs and source-based test cases](../prototypes/cbs/corpus/)
- [Setup and runtime guardrails](../prototypes/cbs/README.md)
- [Current continuation](cbs-offline-corpus-continuation-2026-11-15.md)

```powershell
Set-Location prototypes/cbs
python -m pytest tests/test_cbs.py tests/test_offline_corpus.py -q
python corpus/run.py
python corpus/report.py
```

`corpus/run.py` forces `CBS_OFFLINE_ONLY=1`, removes provider-key variables in its own process and
runs each protocol sequentially. Provider-client construction and requests both reject offline mode.
Programs have no network or filesystem capability inside the guest runtime.

Source caches, screenshots, reports and the versioned SQLite corpus store live under ignored
`.tmp/cbs-corpus/`. Original PDFs are read in place. Application/kit code, real databases, scheduling
authority, deployment and patient migration were not changed. No new Git commit/push was made for
this corpus batch; unrelated existing working-tree files were preserved.
