# NCT01852942 protocol schedule flowchart

This is the **rechecked v3 extraction** for protocol v6.6, dated 1 March 2017. The saved draft contains **15 tracks, 70 activity definitions, 21 rules, and 46 open items**, of which **25 block approval**. It passed JSON Schema validation. The run reported 133 source quotes found in its prepared Markdown, which was the input recorded by the run. I also checked the original 53-page PDF and ran MTB's PDF reader, which detected the two ruled schedule tables on pages 30 and 32. [Rechecked extraction](D:/mtb_tmp/protocol-v3-runs/NCT01852942-2026-11-25/rechecked/protocol.v3.json) · [Extraction report](D:/mtb_tmp/protocol-v3-runs/NCT01852942-2026-11-25/rechecked/report.json) · [Protocol PDF](https://cdn.clinicaltrials.gov/large-docs/42/NCT01852942/Prot_SAP_000.pdf)

For each branch, what the engine produced, and which paths are still incomplete, see the [case-by-case path coverage](nct01852942-v3-path-coverage-2026-11-25.md).

## Participant pathways

```mermaid
flowchart TD
    A["Screen and confirm eligibility"] --> B{"Which protocol cohort?"}
    B -->|HIV-positive main study| C["Baseline Day 0 assessments and biopsy → blinded allocation and first study dose"]
    C --> D["Day 7 phone call → Day 14 assessment"]
    D --> E["Month 1 visit and post-dose sampling"]
    E --> F["Routine visits at Months 3, 6, 9, 15, 18, 21 and 27"]
    E --> G["Biopsy visits at Months 12 and 30"]
    E --> H["Vaccination visits at Months 23 and 25 → Month 29.5 target pending"]
    F --> I["Month 30 final study visit"]
    G --> I
    H --> I
    B -->|Original HIV-negative control cohort| J["One study visit after screening → off-study form"]
    B -->|Additional HIV-negative controls| K["Study drug pick-up → two-week visit with biopsy and sampling"]
    K --> L["Follow-up sample at 24 elapsed hours after administration"]
    K -.-> M["MRI before biopsy → cohort-specific window needs review"]
    C -.-> N["Substudy overlays when applicable"]
```

The main-study allocation is blinded. Its assigned arm is a recorded fact. Both arms share the main schedule in the draft. The tree groups related activities for readability. The Month 12 and Month 30 biopsy activities attach to their existing scheduled visits. The two-photon overlay adds collection at baseline, Month 12, and Month 30. The main-study narrative gives a one-to-three-week pre-biopsy MRI window. The draft has a before-biopsy bound and leaves the full cohort-specific window open. [Schedules and MRI timing, pages 24 and 26–32](https://cdn.clinicaltrials.gov/large-docs/42/NCT01852942/Prot_SAP_000.pdf#page=24)

## Conditional rules alongside the visit grid

| Trigger | Impact on the participant schedule | Source |
|---|---|---|
| The screening-to-randomization interval exceeds 60 days | The draft includes a chemistry redraw. Its baseline anchor also imposes a hard 60-day limit, which conflicts with the protocol's redraw-and-review branch. The extraction marks that conflict as blocking. | [Page 27](https://cdn.clinicaltrials.gov/large-docs/42/NCT01852942/Prot_SAP_000.pdf#page=27) |
| The dose has yet to increase at Day 14 | The draft captures Day 14 and a later-escalation rule. The Month 1 and Month 3 guards have an open item because the decision input does not enforce their distinct timing and criteria. | [Pages 27–28](https://cdn.clinicaltrials.gov/large-docs/42/NCT01852942/Prot_SAP_000.pdf#page=27) |
| Dose increase is confirmed | The draft adds a phone check within two weeks. It flags the missing separate toxicity lab appointment. | [Page 28](https://cdn.clinicaltrials.gov/large-docs/42/NCT01852942/Prot_SAP_000.pdf#page=28) |
| Study drug is administered at the Month 1 visit | The saved series waits for actual administration and schedules +1, +2, +3, +4, +6, +8, +12, and +24 elapsed hours. The protocol's pre-dose blood draw is a separate open item in this run. | [Page 28 and Table 1 footnote](https://cdn.clinicaltrials.gov/large-docs/42/NCT01852942/Prot_SAP_000.pdf#page=28) |
| Pregnancy is suspected or confirmed | Suspicion adds a test when applicable. Confirmed pregnancy ends further study dosing, vaccination, and study procedures, and opens the reporting and permission-based follow-up workflow specified by the protocol. | [Pages 30 and 38](https://cdn.clinicaltrials.gov/large-docs/42/NCT01852942/Prot_SAP_000.pdf#page=38) |
| Treatment stops or a participant withdraws | The protocol distinguishes stopping medication with continued follow-up from withdrawal. Withdrawal can prompt an attempted early termination visit and defined follow-up. Keep the last treatment date and the withdrawal decision date separate. | [Pages 29 and 39](https://cdn.clinicaltrials.gov/large-docs/42/NCT01852942/Prot_SAP_000.pdf#page=39) |
| An authorized study body suspends activity | Capture the confirmed decision, its effective time, and its scope. The protocol refers to external charter criteria for the study-wide decision. | [Page 39](https://cdn.clinicaltrials.gov/large-docs/42/NCT01852942/Prot_SAP_000.pdf#page=39) |

## Review before calculating exact dates

- **Month 29.5 is a protocol label.** The visit and its procedures can be saved now. A reviewer should confirm how the site calculates its target date from the protocol's month convention. [Pages 29–30](https://cdn.clinicaltrials.gov/large-docs/42/NCT01852942/Prot_SAP_000.pdf#page=29)
- **The additional-control MRI window needs its direction confirmed.** The control section specifies a two-week relationship to biopsy. The main-study MRI section explicitly says before the corresponding visit. The diagram preserves the wording difference for review. [Main MRI and additional-control schedule](https://cdn.clinicaltrials.gov/large-docs/42/NCT01852942/Prot_SAP_000.pdf#page=31)
- **The extracted quarterly PK selection leaves out Month 27.** The shared column in Table 1 includes Month 27 and marks PK. The run flagged the omission and preserved the separate question about the Month 25 table mark. [Page 30](https://cdn.clinicaltrials.gov/large-docs/42/NCT01852942/Prot_SAP_000.pdf#page=30)
- **Toxicity, withdrawal, and permitted follow-up need separate rules.** The protocol describes medication stop and reassessment, agent-specific withdrawal consequences, and follow-up tied to permission or resolution. Confirm how the site applies overlapping instructions. [Pages 28 and 38–39](https://cdn.clinicaltrials.gov/large-docs/42/NCT01852942/Prot_SAP_000.pdf#page=38)

The [catalogue-derived v3 schema](../kit-catalogue-schema-v3-2026-11-25.md) represents the tree with tracks and activities. The Day 7 call is a narrative-derived activity. Actual administration drives the +24-hour sampling series. The MRI carries a booking bound and an open issue. Month 29.5 remains in the model with a pending target. The run's source manifest should link the prepared Markdown to the original PDF hash before use as an approved PDF-backed definition.
