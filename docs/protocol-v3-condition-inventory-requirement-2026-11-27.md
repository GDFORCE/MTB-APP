# Development Requirement — Dynamic Section-wise Extraction and Independent Identification of Protocol Conditions

> Saved unchanged as supplied on 27 November 2026. Design response:
> [protocol-v3-condition-inventory-design-2026-11-27.md](protocol-v3-condition-inventory-design-2026-11-27.md).
> Saving it does not authorize paid live AI testing, deployment, clinical policy changes or data migration.

## 1. Existing problem

Currently, a single AI request processes the entire clinical trial protocol and generates all scheduling rules.

The conditions affecting patient visit schedules are distributed across multiple sections, including treatment, safety, eligibility, withdrawal, pregnancy, dose modification, follow-up and reporting.

For example, in NCT01852942, one AI request processed approximately 53 pages and generated 21 rules, whereas the subsequent audit identified approximately 57 situations requiring verification.

This approach results in missing conditions, incomplete actions, incorrectly merged requirements and missing conditional branches.

There is currently no independent step that identifies and lists all protocol-defined conditions before executable rules are generated.

## 2. Objective

Introduce a separate AI extraction step that dynamically divides the protocol into logical sections, identifies all protocol-defined conditions and produces a consolidated Protocol Condition Inventory.

For every condition, the system must identify:

- What triggers the condition.
- To whom the condition applies.
- What happens when the condition is satisfied.
- What changes in the visit schedule, activities, treatment, follow-up, reporting or patient status.
- Applicable timing requirements.
- Exceptions and dependencies.
- The exact supporting protocol quotation.
- The original protocol page number and section.

At this stage, the system must only identify and document protocol requirements. It must not convert these requirements into executable rules.

## 3. Scope of implementation

The current implementation is limited to:

1. Dynamic identification of protocol sections.
2. Intelligent division of the protocol into logical processing units.
3. Preservation of cross-section relationships.
4. Context-aware section-wise AI extraction.
5. Independent identification of protocol-defined conditions.
6. Consolidation of extracted conditions.
7. Verification of quotations and page references.
8. Identification of unresolved conditions and references.

All other improvements will be addressed separately.

## 4. Dynamic section-wise protocol processing

Instead of asking AI to generate all conditions from the entire protocol in a single request, divide the protocol into logical sections and process them individually.

The division must be dynamic because different protocols follow different structures.

The system must not assume that every protocol contains the same sections, headings or organizational structure.

Use the actual document structure, headings, subsections and semantic content to identify logical processing units.

Every page and section must be accounted for, including sections that do not appear directly related to patient visit scheduling.

## 5. Preserve the interconnected nature of the protocol

A clinical trial protocol is an interconnected document. Information required to interpret a single condition may be distributed across several sections.

Dividing the protocol into smaller sections must not result in loss of context or relationships.

For example:

- Section 5 defines the treatment population.
- Section 7 defines a laboratory abnormality.
- Section 8 defines the threshold for treatment interruption.
- Section 9 defines the criteria for restarting treatment.
- Section 11 defines reporting requirements.
- A Schedule of Activities footnote defines an additional assessment.
- An appendix defines an exception for a specific cohort.

Although these instructions appear in different sections, they may form part of the same clinical pathway.

The system must preserve and identify these relationships during section-wise extraction.

## 6. Global Protocol Context

Before detailed section-wise extraction, establish a shared understanding of the protocol.

The Global Protocol Context should contain relevant information such as:

- Protocol identification and version.
- Study design.
- Study arms and cohorts.
- Treatment groups.
- Study periods.
- Sub-studies.
- Visit names and identifiers.
- Important definitions and abbreviations.
- Commonly referenced assessments.
- Treatment and follow-up pathways.
- General scheduling conventions.
- Document structure and section references.

This context should be available to individual section-wise AI requests.

The global context should support interpretation but must not replace the original protocol content.

The exact original content must remain accessible throughout the extraction process.

## 7. Intelligent section and chunk boundaries

Where a logical section is too large for a single AI request, divide it into smaller processing units.

However, the system must avoid separating related information.

For example, do not separate:

- A condition from its associated action.
- A numerical threshold from its unit.
- A table from its headings or footnotes.
- A decision from its possible outcomes.
- A visit from its applicable timing instructions.
- A general requirement from its immediately associated exception.
- A flowchart decision from its branches.
- A continued paragraph or table across page boundaries.

Use contextual overlap and parent-section references wherever necessary.

Overlapping content must be identifiable so that the same condition is not extracted repeatedly as different requirements.

Every processing unit must retain its original page and section references.

## 8. Cross-section reference identification

The system must identify both explicit and implicit relationships between protocol sections.

### 8.1 Explicit references

Identify references such as:

- Refer to Section 6.4.
- As described in Table 3.
- See Appendix 2.
- As specified in the Schedule of Activities.
- According to the treatment discontinuation criteria.

Resolve these references and retrieve the actual supporting content.

Do not provide the AI with only the referenced section number. Provide the relevant original text, table, footnote or diagram.

### 8.2 Implicit references

Related information may exist in different sections without an explicit cross-reference.

For example, the pregnancy section may describe treatment discontinuation, while the safety reporting section describes the reporting obligation associated with pregnancy.

The system must identify potentially related information using:

- Shared clinical terminology.
- Protocol-specific definitions.
- Common events.
- Treatment names.
- Visit names.
- Assessment names.
- Study arms and cohorts.
- Semantic relationships.
- Exact-text and reference-based retrieval.

The system must not rely exclusively on keyword matching or semantic similarity.

### 8.3 Multi-level references

A referenced section may refer to another section, table or appendix.

The system must support following these relationships where necessary to understand the condition.

If a relevant reference cannot be resolved, it must be recorded as unresolved rather than silently ignored.

Safeguards must prevent circular reference processing and uncontrolled context expansion.

## 9. Context-enriched AI requests

Each section-wise AI request should receive:

1. The original content of the target section.
2. Relevant surrounding content.
3. Applicable Global Protocol Context.
4. Relevant definitions and abbreviations.
5. Applicable study population, arm or cohort information.
6. Explicitly referenced sections.
7. Implicitly related sections.
8. Relevant tables, diagrams and footnotes.
9. Associated exceptions and dependencies.
10. Original page and section references.

The AI should be able to distinguish between the target section and supporting context.

The target section is the primary extraction source, while supporting content is used to ensure complete and accurate interpretation.

Do not send the entire protocol with every AI request unless genuinely necessary.

The objective is to provide sufficient context without recreating the original problem of processing excessive information in a single request.

## 10. Dynamic retrieval of additional context

The initial supporting context may not always contain sufficient information.

If the AI identifies a condition but cannot determine its complete meaning, applicability or consequences, it should request additional information from the protocol.

For example:

The AI identifies that treatment must be interrupted following a particular clinical event, but the criteria for treatment resumption are not available in the supplied context.

The system should retrieve relevant treatment resumption instructions from elsewhere in the protocol.

The system must distinguish between:

- Information available in another section.
- Information not yet retrieved.
- Information genuinely not specified in the protocol.
- Information that is ambiguous.
- Conflicting information.

The system must not invent missing information.

If the required supporting context cannot be located after configured retrieval attempts, the condition must be marked as unresolved.

## 11. Independent identification of protocol conditions

Introduce a dedicated AI step that reads the protocol in logical sections and identifies every statement describing a condition, event, dependency, exception or decision that affects the patient's study pathway.

The AI should identify statements equivalent to:

**If or when X happens, Y must happen, may happen, must change or must stop.**

However, extraction must not be restricted to statements containing words such as "if", "when", "then" or "otherwise".

Conditions may also be expressed through:

- Eligibility requirements.
- Population restrictions.
- Treatment instructions.
- Laboratory thresholds.
- Clinical assessments.
- Tables.
- Flowcharts.
- Schedule of Activities footnotes.
- Exceptions.
- Visit dependencies.
- Temporal requirements.
- Treatment duration.
- Termination criteria.
- Investigator decisions.
- Event-based instructions.

The AI must identify both explicit and implicit conditional requirements.

At this stage, do not ask the AI to generate executable rules, programming logic or engine-specific conditions.

The AI must independently identify what the protocol requires without being restricted by the capabilities of the current execution engine.

## 12. Types of changes to identify

Identify conditions that affect any of the following:

- Screening and eligibility.
- Randomization.
- Study arm or cohort assignment.
- Visit applicability.
- Addition of visits.
- Cancellation of visits.
- Modification of visits.
- Visit timing and windows.
- Visit recurrence.
- Addition or removal of activities.
- Conditional assessments.
- Procedure sequence.
- Treatment initiation.
- Dose changes.
- Treatment interruption.
- Treatment resumption.
- Treatment discontinuation.
- Patient withdrawal.
- Additional monitoring.
- Follow-up.
- Reporting obligations.
- Patient status.
- Cohort-level requirements.
- Study-level requirements.
- Study completion or termination.

These categories are illustrative and must not restrict the identification of other protocol-specific conditions.

## 13. Condition granularity

The AI must not combine multiple distinct requirements into a single incomplete condition.

For example, if confirmed pregnancy results in treatment discontinuation, reporting and outcome follow-up, each distinct requirement must be identifiable in the extracted inventory.

The system may represent these as separate linked entries or as separately identifiable actions under a common condition.

However, none of the individual requirements should disappear during consolidation.

Similarly, conditions with different thresholds, populations, timing requirements, exceptions or outcomes must remain distinguishable.

A single clinical event may have multiple associated conditions and consequences.

Do not assume that one event corresponds to one condition entry.

## 14. Protocol Condition Inventory

Generate a consolidated inventory containing every independently identified protocol condition.

Each entry should contain the following information:

| Field                      | Description                                                  |
| -------------------------- | ------------------------------------------------------------ |
| Condition ID               | Unique identifier                                            |
| Condition title            | Short description                                            |
| Trigger                    | What causes the condition to become applicable               |
| Applicable population      | Relevant arm, cohort or patient group                        |
| Applicable study period    | When the condition applies                                   |
| Decision criteria          | Criteria or thresholds defined by the protocol               |
| Required change            | What the protocol requires to happen                         |
| Additional actions         | Other associated requirements                                |
| Alternative outcomes       | Other branches, if specified                                 |
| Affected visits            | Visits affected by the condition                             |
| Affected activities        | Activities affected by the condition                         |
| Timing                     | Applicable interval, deadline or window                      |
| Exceptions                 | Circumstances modifying the requirement                      |
| Dependencies               | Other conditions or instructions required for interpretation |
| Exact quotation            | Original supporting protocol text                            |
| Page number                | Original PDF page reference                                  |
| Section                    | Original section or subsection                               |
| Supporting quotations      | Relevant content from other sections                         |
| Supporting page references | Page numbers of supporting content                           |
| Extraction status          | Identified, ambiguous or unresolved                          |
| Unresolved information     | Details requiring further interpretation                     |

Not every field will apply to every condition.

Clearly distinguish between information that is not applicable, not specified and unresolved.

Do not populate unavailable fields using assumptions.

## 15. Example of expected extraction

Consider the following hypothetical protocol instructions:

Page 20: "Patients experiencing Grade 3 treatment-related toxicity must interrupt study treatment."

Page 35: "Treatment may resume when toxicity resolves to Grade 1 or below."

Page 48: "An additional laboratory assessment must be performed within 48 hours of treatment interruption."

The expected extraction should identify:

| Condition ID | Trigger                                                                           | Required change                                          | Source  |
| ------------ | --------------------------------------------------------------------------------- | -------------------------------------------------------- | ------- |
| C001         | Grade 3 treatment-related toxicity                                                | Interrupt study treatment                                | Page 20 |
| C002         | Toxicity resolves to Grade 1 or below following applicable treatment interruption | Treatment may resume                                     | Page 35 |
| C003         | Treatment interruption                                                            | Perform additional laboratory assessment within 48 hours | Page 48 |

All three conditions must remain independently identifiable while retaining their relationships.

The extraction for each condition must also contain the exact supporting quotation and relevant contextual references.

The system must preserve the distinction between mandatory and permitted actions.

This is an illustrative example only. Actual extracted conditions must come directly from the uploaded protocol.

## 16. Consolidation of section-wise results

After processing all logical sections, consolidate the identified conditions into a unified Protocol Condition Inventory.

During consolidation:

- Identify genuinely duplicate conditions.
- Preserve all relevant source references.
- Link complementary requirements.
- Preserve distinct conditional branches.
- Preserve different applicability criteria.
- Preserve exceptions and overrides.
- Identify contradictory instructions.
- Identify unresolved dependencies.

Do not merge conditions merely because they refer to the same clinical event.

Do not remove a condition unless there is a documented reason, such as a verified duplicate.

The original section-wise extraction results should remain available for inspection.

## 17. Re-evaluation of previously extracted conditions

Information discovered in a later section may change the interpretation of an earlier condition.

For example, an appendix may introduce an exception to a general treatment instruction extracted earlier.

The system must be able to revisit and update affected conditions when new information is discovered.

A section must not be considered permanently finalized before the entire protocol has been processed and the extracted requirements have been consolidated.

Maintain a record of:

- The original extracted requirement.
- Newly discovered supporting information.
- The resulting modification.
- The source of the modification.

## 18. Programmatic quotation and page verification

Every identified condition must contain at least one verifiable supporting source.

The program must independently verify that every extracted quotation exists on its stated protocol page.

This verification must be performed programmatically rather than relying on the AI's confirmation.

Requirements include:

1. Verify that the stated page exists.
2. Verify that the quotation exists on that page.
3. Verify supporting quotations and their page references.
4. Preserve distinctions between original PDF page numbers and printed page numbers.
5. Allow controlled normalization of whitespace, line breaks and PDF extraction artifacts.
6. Do not accept materially altered quotations as exact source text.
7. Identify quotations that incorrectly combine content from multiple pages.
8. Return failed quotation references for targeted correction.
9. Preserve the source type for quotations derived from native PDF text, tables, OCR or diagrams.
10. Flag interpreted diagram relationships separately from verbatim quotations.

Where a requirement is distributed across multiple pages, store separate supporting quotations with their respective page references.

For diagrams, tables and scanned content, verify the evidence against the appropriate extracted source and retain a reference to the original page region where possible.

A successful quotation check confirms source traceability. It does not independently prove that the AI's interpretation is correct or that every condition has been extracted.

## 19. Prevention of new problems

The implementation must specifically prevent the following problems that can arise from section-wise processing:

- Missing information at section boundaries.
- Missing information at chunk boundaries.
- Loss of cross-section context.
- Missing implicit relationships.
- Missing distant exceptions.
- Incorrect interpretation of shared definitions.
- Duplicate conditions.
- Incorrect merging of distinct requirements.
- Inconsistent interpretation across sections.
- Loss of additional actions.
- Loss of supporting quotations.
- Failure to reconsider earlier conditions.
- Silent exclusion of unprocessed sections.
- Silent truncation of AI inputs or outputs.

The complete protocol must remain available throughout the extraction process.

## 20. Testing requirements

Create tests specifically for the current implementation scope.

Test the following situations:

1. A condition and its action appear in the same section.
2. A condition and its action appear in different sections.
3. A condition depends on information located many pages away.
4. A condition has multiple actions described in different sections.
5. An explicit reference points to another section.
6. Multiple levels of cross-references exist.
7. Related instructions have no explicit cross-reference.
8. A footnote modifies a general condition.
9. An appendix introduces an exception.
10. A diagram contains multiple conditional branches.
11. The same condition appears in multiple sections.
12. Similar conditions have different applicable populations.
13. A condition spans two pages or processing units.
14. Information discovered later modifies an earlier condition.
15. Two sections contain contradictory requirements.
16. Required context cannot be found.
17. A condition uses no obvious conditional keywords.
18. A condition is located in an unexpected section.
19. A quotation is assigned to the wrong page.
20. An AI-generated quotation does not exist in the protocol.
21. A requirement is supported by multiple pages.
22. An AI extraction response is incomplete or truncated.

Use synthetic documents and saved responses for deterministic testing wherever possible.

Subsequently, evaluate extraction against NCT01852942, Syneos and ARENA using verified protocol requirements.

For NCT01852942, use the existing 57 audited situations to identify relevant reference requirements. Do not assume that each audited situation corresponds to exactly one protocol condition.

Measure condition identification accuracy, missing requirements, incorrectly merged requirements, source accuracy and preservation of cross-section relationships.

Do not measure success solely by the number of extracted conditions.

## 21. Expected outputs

The current implementation should produce:

1. Dynamic Protocol Section Map.
2. Global Protocol Context.
3. Cross-Section Reference Map.
4. Individual Section-wise Extraction Results.
5. Consolidated Protocol Condition Inventory.
6. Quotation and Page Verification Report.
7. Duplicate and Conflicting Condition Report.
8. Unresolved Condition and Reference Report.
9. Extraction Coverage Report.

All outputs must be inspectable and traceable to the original protocol.

## 22. Acceptance criteria

The current issue can be considered successfully addressed when:

- The protocol is dynamically divided into logical processing units.
- Every page and section is accounted for.
- Relevant cross-section context is available during extraction.
- Explicit and implicit dependencies are identified or flagged where unresolved.
- Conditions located across multiple sections remain interconnected.
- Distinct conditions and associated actions remain identifiable.
- Exceptions and alternative branches are preserved.
- Every extracted condition has source evidence.
- Every exact quotation passes programmatic page-level verification.
- Failed quotation checks and unresolved references are explicitly reported.
- Extraction results demonstrate improved condition identification against verified reference cases.
- No protocol-specific hardcoding is introduced.
- Existing v3 parser functionality and regression tests are preserved.

Processing every page and validating every quotation must not be treated as proof that every protocol condition has been identified. Known extraction coverage and unresolved items must be reported separately.

##

## 24. Implementation instructions

Before implementation:

1. Review the existing v3 architecture.
2. Identify which existing parsing, retrieval and extraction components can be reused.
3. Propose the dynamic section-wise extraction architecture.
4. Explain how cross-section context will be preserved.
5. Propose the Protocol Condition Inventory schema.
6. Explain the quotation and page verification mechanism.
7. Identify potential risks introduced by section-wise processing.
8. Define the testing methodology.
9. Estimate the required AI calls and API usage.

Do not initiate paid live AI testing without prior approval.

Do not hardcode conditions, section relationships or extraction logic for any particular protocol.

## 25. Final expected outcome

The system must independently identify and list protocol-defined conditions before attempting to generate executable rules.

The output should answer:

- What happens?
- When does it happen?
- To whom does it apply?
- What does the protocol require to change?
- What other instructions influence the condition?
- Where exactly is the requirement stated?

The final output of this stage must be a consolidated, source-linked and programmatically quotation-verified Protocol Condition Inventory that preserves the interconnected nature of the clinical trial protocol.

Stop at this stage. Executable rule generation and subsequent validation and execution improvements will be addressed separately.
