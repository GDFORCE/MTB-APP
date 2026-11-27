# Revise the Protocol Condition Inventory Architecture — Hybrid LLM-Based Semantic Division

> Saved unchanged as supplied on 27 November 2026. It revises the
> [requirement](protocol-v3-condition-inventory-requirement-2026-11-27.md); the response is
> [design revision 2](protocol-v3-condition-inventory-design-2026-11-27.md)
> ([revision 1](protocol-v3-condition-inventory-design-2026-11-27-rev1.md) is kept for history).
> Saving it does not authorize implementation, paid AI calls, deployment or data migration.

Before proceeding with implementation, revise the existing design:

`docs/protocol-v3-condition-inventory-design-2026-11-27.md`

The current design primarily divides the protocol using PDF headings, LlamaParse headings, bookmarks and the table of contents.

Although these mechanisms are useful for understanding the physical structure of the document, they do not necessarily reflect its logical and clinical structure.

This is a foundational step. Any mistakes introduced during protocol division or context selection will affect condition identification, subsequent rule generation and ultimately patient visit scheduling.

Our priority is accuracy and completeness, even if achieving this requires a more complex architecture.

## 1. Hybrid protocol division

Revise the design to combine three layers.

### Layer 1 — Programmatic physical structure

Use the existing proposed mechanisms to identify:

- Pages and paragraphs.
- Sections and subsections.
- Headings.
- Tables and footnotes.
- Diagrams and flowcharts.
- Appendices.
- Explicit cross-references.

Preserve every source content block with a stable identifier and its original page reference.

This layer must guarantee that no original content is omitted, modified or lost.

### Layer 2 — LLM-based semantic understanding

The LLM must dynamically understand the complete protocol and identify its logical and clinical structure.

It should identify:

- Clinical topics.
- Logical treatment pathways.
- Related instructions.
- Shared definitions.
- Dependencies.
- Exceptions.
- Relationships between different protocol sections.
- Sections containing multiple distinct clinical topics.
- Clinical topics distributed across multiple sections.

The semantic division must be based on the meaning of the uploaded protocol rather than predefined section names, fixed page counts or token limits.

The LLM should propose semantic groupings using references to original content blocks rather than rewriting or replacing the original content.

Evaluate whether the existing Global Protocol Context AI request can also perform this semantic mapping.

For large protocols, consider hierarchical semantic analysis where necessary.

### Layer 3 — Contextual processing units

Create processing units using both programmatic structural information and LLM-based semantic understanding.

A processing unit must not necessarily correspond to a continuous range of PDF pages.

It may include:

- A primary section or clinical topic.
- Supporting content from multiple distant sections.
- Relevant definitions.
- Associated tables and footnotes.
- Related clinical instructions.
- Exceptions and dependencies.
- Relevant diagrams and decision branches.

For example, treatment interruption criteria may appear on page 25, laboratory thresholds on page 48, treatment resumption criteria on page 62, reporting requirements on page 80 and an exception on page 110.

The system must be capable of connecting all relevant instructions without requiring them to exist within the same physical section.

## 2. Preserve the complete protocol

The original protocol must remain intact and accessible throughout the extraction process.

Division should determine what the AI focuses on, not what information the AI is allowed to access.

The system must not permanently isolate sections from one another.

Every source content block must:

- Have a primary extraction assignment.
- Remain accessible as supporting context for other processing units.
- Retain its original page and section references.
- Be accounted for during final coverage verification.

The LLM must not have the authority to exclude source content simply because it considers it irrelevant.

The program must independently verify complete source coverage.

## 3. Dynamic cross-section retrieval

The initial LLM semantic mapping may not identify every relationship.

Therefore, the system must support additional context retrieval during condition identification.

When the AI identifies a condition but lacks sufficient information to interpret its applicability, consequences, timing or exceptions, it must be able to retrieve relevant information from anywhere in the protocol.

The retrieval mechanism should support:

- Explicit section, table and appendix references.
- Exact-text searching.
- Protocol-specific terminology and abbreviation mapping.
- Entity-based retrieval.
- Related clinical concepts.
- Implicit semantic relationships.
- AI-generated retrieval queries.

Do not rely exclusively on keywords or explicit cross-references.

Evaluate whether semantic retrieval or embeddings would materially improve identification of implicit relationships. Do not exclude these technologies merely to simplify implementation.

Retrieval limits must be configurable. Unresolved dependencies must remain visible when those limits are reached.

## 4. Dynamic refinement of semantic division

The initial semantic division must not be treated as final or permanently correct.

During detailed extraction, the AI may discover:

- Previously unidentified clinical topics.
- Additional relationships between sections.
- Missing definitions.
- New exceptions.
- Additional supporting instructions.
- Incorrect initial semantic groupings.

The system must be capable of refining processing units and revisiting previously extracted conditions when new information becomes available.

Maintain a record of these changes and their supporting source references.

## 5. Prevent new problems introduced by LLM-based division

Explicitly design safeguards against:

- AI incorrectly classifying content as irrelevant.
- Missing clinical topics during initial semantic mapping.
- Incorrect grouping of unrelated instructions.
- Separation of conditions from their consequences.
- Missing implicit relationships.
- Missing exceptions located in distant sections.
- Incomplete retrieval of supporting context.
- Excessive context expansion.
- Duplicate extraction.
- Incorrect merging of distinct requirements.
- Inconsistent interpretations between processing units.
- Loss of information during summarization.
- Failure to revisit earlier processing units.
- Silent input or output truncation.

Complete source coverage alone is not sufficient to demonstrate that semantic relationships have been correctly preserved.

Both content coverage and contextual relationship accuracy must be evaluated.

## 6. Independent condition identification

After creating the contextual processing units, the AI must independently identify every applicable protocol-defined condition.

Each extracted entry should capture:

- What triggers the condition.
- To whom it applies.
- What changes when the condition occurs.
- Associated actions and outcomes.
- Timing requirements.
- Exceptions and dependencies.
- Exact supporting quotations.
- Original protocol page references.

The system should identify requirements equivalent to:

"If or when X happens, Y must happen, may happen, change or stop."

However, it must not depend on the presence of specific conditional keywords.

The program must independently verify every quotation against its stated source page.

The final output remains a consolidated, source-linked Protocol Condition Inventory.

## 7. Compare alternative architectures

Before finalizing the revised design, objectively compare the following approaches:

A. Programmatic structural division with cross-reference retrieval.

B. Complete protocol supplied to the LLM in every request, with instructions to focus on one section at a time.

C. Hybrid programmatic structural division, LLM-based semantic mapping, contextual processing units and dynamic retrieval.

Compare them based on:

- Condition identification accuracy.
- Risk of missing requirements.
- Cross-section relationship preservation.
- Ability to identify implicit dependencies.
- Handling of complex tables and diagrams.
- Generalization to previously unseen protocols.
- Input and output limitations.
- AI usage and processing costs.
- Scalability.
- Implementation complexity.
- Failure modes and recovery mechanisms.

Do not assume that the most complex architecture is automatically the most accurate.

Propose a controlled benchmark comparison using NCT01852942 and its existing 57 audited situations, with the same model, source content and verified reference requirements.

Accuracy and completeness should take priority over implementation simplicity and API cost, although costs must remain measurable and controlled.

## 8. Required revised design

Update the existing design document to explain:

1. How the LLM dynamically understands the protocol's logical and clinical structure.
2. How semantic processing units are created.
3. How related non-contiguous content is grouped.
4. How every original content block remains accounted for.
5. How explicit and implicit relationships are discovered.
6. How missed relationships are subsequently recovered.
7. How semantic groupings are dynamically refined.
8. How the complete protocol remains accessible.
9. How semantic division and retrieval accuracy will be evaluated.
10. How section-wise results are globally reconciled.
11. How the proposed architecture prevents new omissions.
12. Which existing v3 components can be reused.
13. Estimated AI requests, token usage and implementation complexity.
14. The recommended architecture and its limitations.

## 9. Strict scope limitation

Keep this development stage limited to:

- Dynamic protocol division.
- LLM-based semantic understanding.
- Cross-section context preservation.
- Dynamic context retrieval.
- Independent condition identification.
- Condition consolidation.
- Programmatic quotation and page verification.

Do not implement executable rule generation, mandatory event checklists, dynamic patient inputs, functional rule testing, automated patient scenarios or engine modifications.

These issues will be addressed separately.

## 10. Instructions before implementation

Review and revise the existing design first.

Do not start implementing the revised architecture yet.

Do not initiate paid AI calls.

Do not introduce protocol-specific hardcoding.

Present the revised architecture, comparison of alternatives, potential failure modes, safeguards and proposed evaluation methodology for approval.

Our objective is not simply to divide the protocol into smaller pieces. It is to improve the AI's ability to identify every protocol-defined condition without fragmenting or losing the clinical meaning of the complete protocol.
