# Simplify the Protocol Condition Inventory design

> Saved unchanged as supplied on 27 November 2026. It supersedes the
> [revision request](protocol-v3-condition-inventory-revision-request-2026-11-27.md) for the architecture; the response is
> [design revision 3](protocol-v3-condition-inventory-design-2026-11-27.md). Saving it does not authorize
> implementation beyond what is approved, paid AI calls, deployment or data migration.

I think we are over-engineering the solution. Please revise the design to a simpler architecture focused on solving the original problem.

Our primary objective is to reduce the AI's workload per extraction request. Instead of asking AI to identify all conditions from the entire protocol at once, ask it to focus on one logical section at a time.

Implement the following approach:

1. Preserve the complete protocol using the existing V3 parser.
2. Dynamically identify logical sections, using AI assistance only where necessary.
3. Process each section independently, asking the AI to identify every "if/when X happens, Y changes" requirement.
4. Maintain access to the complete protocol so that related instructions, exceptions, definitions and dependencies from other sections are available.
5. For smaller protocols, consider supplying the entire protocol with section-specific extraction instructions. For larger protocols, use targeted cross-section retrieval.
6. Consolidate all extracted conditions without incorrectly merging distinct requirements.
7. Perform a final completeness review to identify missing conditions, actions and cross-section relationships.
8. Programmatically verify every quotation against its stated page.

Avoid exhaustive semantic block assignment, complex dependency graphs, embeddings and multiple semantic mapping passes for now.

First test this simplified approach against the existing NCT01852942 audited requirements. Measure actual condition identification accuracy, action completeness and cross-section relationship accuracy.

Only introduce additional architectural complexity if testing demonstrates a specific deficiency that requires it.

Revise the implementation plan and estimated API usage accordingly. Do not make paid AI calls yet.

Keep the scope limited to independent condition identification, not executable rule generation.
