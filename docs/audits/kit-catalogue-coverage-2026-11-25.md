# MTB schedule catalogue coverage audit

The [coverage matrix](kit-catalogue-coverage-2026-11-25.csv) accounts for **10,942 distinct Level 3 IDs** across **192 Level 2 subcategories**. Runtime probes checked **80 IDs** against concrete expected outcomes. **79 passed** and one reproduced a last-actual-dose gap. The remaining entries carry a mechanism candidate, a review or gap finding, an external workflow, or a discovery classification. The catalogue provides illustrative examples, so an entry needs a sufficiently specified scenario before it can receive runtime verification. [Shared schedule catalogue](https://chatgpt.com/share/6b065f5f-5568-83e8-8e6d-7baec8395c95)

## Current engine coverage

| Group | Level 2 | Level 3 | Runtime pass | Reproduced gap | Mechanism candidate | Review | Gap indicated | External | Discovery |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| G1 Sequential | 16 | 416 | 36 | 0 | 363 | 14 | 3 | 0 | 0 |
| G2 Repeating and cycle-based | 20 | 746 | 16 | 0 | 711 | 18 | 1 | 0 | 0 |
| G3 Multi-period | 24 | 1,106 | 3 | 0 | 1,006 | 87 | 10 | 0 | 0 |
| G4 Multi-arm and multi-pathway | 25 | 1,364 | 2 | 0 | 1,262 | 98 | 0 | 2 | 0 |
| G5 Conditional | 35 | 2,272 | 4 | 0 | 1,972 | 283 | 13 | 0 | 0 |
| G6 Event-triggered | 33 | 2,066 | 13 | 1 | 1,434 | 606 | 12 | 0 | 0 |
| G7 Complex and adaptive | 39 | 2,972 | 5 | 0 | 2,196 | 626 | 5 | 74 | 66 |
| **Total** | **192** | **10,942** | **79** | **1** | **8,944** | **1,732** | **44** | **76** | **66** |

The proposed schema has **9,098 mechanism candidates**, **1,561 entries for semantic review**, **141 entries with a schema extension indicated**, **76 external-workflow entries**, and **66 discovery entries**. These are design assessments. The proposed schema introduces typed triggers for missed-visit streaks, occurrence-scoped effects, sub-day spans, and constraints measured from a separate date. It is a proposal in the repo. [Proposed extraction schema](../kit-final-extraction-schema-2026-11-25.md)

## Findings that change the flowchart or schema

| Catalogue case | Finding | Representation in MTB |
|---|---|---|
| **G6.04.01** — last actual dose | The probe supplied a planned January 1 dose and no actual. The engine dated follow-up January 31. Recording administration on January 3 moved it to February 2. The proposed `DateRef` still allows the planned date as a fallback for `actual`. | Add an explicit actual-required date basis. The chart shows **Awaiting actual administration** until the required fact arrives. If a protocol permits planning off an estimate, show the estimate as provisional. |
| **G6.25.01**, **G6.26.01** — earlier or later of two events | A hand-authored calc v1 rule handled both examples. The earlier-of fixture used the available qualifying event and recalculated when an earlier event was entered. The later-of fixture waited for both dates. The proposed `DateRef` has no native composite selector. | Display the candidate facts, qualification rules, and missing-fact policy on the reference node. Keep the selected event and date inspectable. |
| **G5.12.03** — consecutive missed visits | The current rule trigger type accepts an anchor or event. The proposed schema can express a missed-visit streak. The catalogue gives successive missed visits as an example and leaves the threshold, qualifying series, and consequence to the protocol. | Show the named visit stream, the point when a missed status becomes final, how the streak resets, and the effect. |
| **G6.22.43**, **G6.22.45**, **G7.32** — exclusive, targetless, and interacting windows | A target and two allowances handle ordinary windows. An exclusive endpoint, a range with no nominal target, and an intersection of several constraints have different semantics. | Show each constraint against its own anchor. Give endpoints explicit inclusivity and allow a valid window with no target. Flag an empty intersection or a protocol conflict. |
| **G6.21.47**, **G6.21.53** — midnight and daylight-saving transitions | Calendar-day addition and elapsed clock time need distinct inputs and calculations. The proposed `Span` adds sub-day units. The source also has cases that require timestamp precision, timezone context, and second-level timing. | Label absolute clock time, elapsed time, clock basis, and the exact required fact. Show **Awaiting time** when the recorded date has insufficient precision. |
| **G7.25.01**, **G7.08.01**, **G7.38** — parallel streams and interacting rules | The probes verified independent cycles and assessment dates, and different cycle frequencies by arm. A combination where two rules change the same visit needs an explicit policy from the protocol. | Use parallel paths for independent tracks. For shared targets show the rule order, the affected occurrences, and any unresolved conflict. |
| **G7.18.01**, **G7.39** — allocation and new patterns | Adaptive allocation is an upstream decision for the scheduling model. The 66 discovery IDs describe patterns whose final calculation or behavior requires source evidence. | Display a recorded allocation or decision as an input. For an unsupported pattern, show the source and an open review node. |

[Kit types](../../frontend/src/features/kit/index.ts) · [Current date calculation](../../frontend/src/features/kit/schedule.ts) · [Generated calculations and limits](../kit-generated-calculations-2026-11-20.md) · [Study-wide events](../kit-adaptive-intervals-study-events-2026-11-20.md)

The overview can show phases, branches, loops, independent streams, and pending states for the full catalogue. The drill-down should expose the **trigger, facts, condition, affected occurrences, action, conflict policy, and source** for each rule that drives a visit. An unsupported or underspecified operation still has a visible place in the workflow, with a review state and its supporting source. Some entries belong on a decision table, calendar, or history panel linked from the diagram. [Existing Workflow Review](../../frontend/src/features/kit/WorkflowReview.tsx)

## Audit evidence and reproduction

- The source snapshot contains 19 catalogue batches. The importer verified contiguous IDs within each subcategory, validated all 17 repeated summary references, and included one definition per ID. The normalized definition fingerprint is `1c842d333800a66f91418fc91a4c105467f17cef3e50128cf5ed3cfc68664995`.
- The matrix includes the source batch and line, a mapped mechanism for every family, and entry-specific signals matched against the title, description, and example. Candidate and indicated-gap labels are engineering triage. Their counts depend on the crosswalk and matching rules. Clinical validity and complete executable coverage require reviewed source protocols and independent expected outcomes.
- The runtime probes cover fixture inputs and stated behavior, including unambiguous catalogue examples parsed into independently calculated dates. Some abstract entries share a probe for the same mechanism. The probes use constructed or generated models, so extraction accuracy for those catalogue IDs remains a separate question. Positive probes and the last-dose gap are linked by catalogue ID in the CSV.
- Existing regression evidence from this run includes **185 frontend kit tests**, **13 backend pattern tests**, and **24 backend generated-calculation tests** passed. This extends the earlier reported seven-protocol replay with catalogue-level traceability. [Prior replay scope](../kit-final-extraction-schema-2026-11-25.md)

Save the shared conversation as HTML and pass that local file to the [audit script](../../backend/scripts/kit_catalogue_audit.py). The exporter reruns the [engine probes](../../frontend/tests/kit-catalogue-probes.mjs) before producing the matrix.

```powershell
python -X utf8 backend/scripts/kit_catalogue_audit.py path/to/shared-conversation.html docs/audits/kit-catalogue-coverage-2026-11-25.csv
```
