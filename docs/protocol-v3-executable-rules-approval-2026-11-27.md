# Approval with decisions — executable rules (Issues 5–10)

> Saved unchanged as supplied on 27 November 2026. It approves the
> [design](protocol-v3-executable-rules-design-2026-11-27.md) for the
> [requirement](protocol-v3-executable-rules-requirement-2026-11-27.md), subject to the decisions below.
> Saving it does not authorize paid AI calls, deployment, database migrations or replacing production workflows.

Approved. Proceed with the proposed design for Issues 5–10, subject to the following decisions and safeguards.

## 1. Design approval

Approve the proposed architecture and the first two implementation phases, which do not require paid AI calls.

Continue to defer Issue 4, the mandatory event checklist. Introduce it only if subsequent testing demonstrates that important protocol conditions are being missed.

Our primary objective is to accurately represent all applicable requirements identified in the Protocol Condition Inventory as dynamic inputs, executable rules, visits, activities, tasks and scheduling dependencies.

## 2. Existing system — preservation and compatibility

Be particularly careful when dealing with the existing application, rule language, input system and scheduling engine.

The existing system contains working functionality that must not be disrupted by this development.

- Inspect and understand existing functionality before modifying anything.
- Reuse existing schemas, input types, operators, triggers, actions and scheduling capabilities wherever possible.
- Do not unnecessarily rewrite, replace or restructure working components.
- Do not introduce changes that break existing protocol templates or manually generated rules.
- Preserve backward compatibility with existing protocols, particularly S-103 Syneos.
- Preserve existing patient schedules, recorded events and input values.
- Do not modify existing database structures unless absolutely necessary and separately approved.
- Keep the new development isolated from the existing production workflow until adequately tested.
- Run existing regression tests before and after implementation.
- If any existing engine capability needs modification, explain the exact limitation and obtain approval before changing it.
- Do not introduce protocol-specific hardcoding.

The existing rule engine reportedly supports most of our requirements. Therefore, focus primarily on improving the AI-generated representation rather than modifying the engine.

## 3. Existing NCT01852942 visit schedule

Reuse the existing visit schedule generated on 25 November for initial development and offline testing.

However, be careful because that schedule was generated using the older protocol extraction process, which had known limitations.

Reconcile the existing schedule against the newly preserved protocol content and Condition Inventory.

Specifically check:

- Missing visits and activities.
- Missing visit windows.
- Incorrect timing units.
- Incorrect date anchors.
- Missing conditional visits.
- Missing footnote requirements.
- Missing recurrence information.
- Missing dependencies and exceptions.

Do not assume the existing schedule is complete simply because it was previously generated.

Preserve correct scheduling information and regenerate only missing or incorrect components when paid generation is approved.

Do not regenerate the entire visit schedule unless testing demonstrates that it is necessary.

## 4. Complete the Condition Inventory

Use the completed and consolidated Condition Inventory as the authoritative starting point for this stage, while retaining access to the original protocol.

Finish the outstanding NCT01852942 reviews and consolidation before initiating live executable rule generation.

The estimated $0.25 completion cost is acceptable in principle, but do not initiate the paid call until explicitly authorized.

Preserve visibility of the previously identified missing action and missing cross-section relationships.

Do not treat 94/94 reference requirement coverage as proof of absolute protocol completeness.

## 5. Sequential group processing

Approve sequential processing of related condition groups.

Approximately 15 conditions per group is acceptable as an initial guideline, but it must not become a rigid limit.

Group conditions according to their logical relationships, shared inputs, dependencies and associated actions.

Each subsequent group must have access to:

- Previously generated input definitions.
- Relevant existing rules.
- Existing visit and activity definitions.
- Previously established dependencies.
- Relevant cross-section relationships.

Reuse existing inputs rather than creating duplicate questions for the same information.

After processing all groups, perform a global programmatic integrity check to identify inconsistencies and missing dependencies between groups.

## 6. Dynamic Input Generation and executable rules

Approve generating dynamic inputs and executable rules together within the same AI request.

Every identified condition must be connected to a valid source of information that the application can receive, record or calculate.

Dynamic Input Generation must not stop at producing JSON definitions.

Ensure that generated inputs can actually be represented in the existing application, displayed to authorized staff, recorded, retrieved and evaluated by the rule engine.

Confirm that the existing frontend and backend support the generated input definitions.

If an input type or collection mechanism is unsupported, identify the limitation instead of generating an unusable input.

Do not modify the existing frontend or backend unnecessarily. Obtain approval for any significant compatibility changes.

All AI generation should occur at protocol template creation time. Patient enrollment, event recording and subsequent schedule updates should operate deterministically without additional AI calls.

## 7. Automatic targeted correction

Approve one unified automatic correction mechanism covering:

- Missing inputs.
- Missing input bindings.
- Missing event triggers.
- Missing actions.
- Missing conditional branches.
- Missing exceptions.
- Missing mappings.
- Missing temporal parameters.
- Invalid references.
- Other structurally invalid generated components.

The system must not simply flag a recoverable missing component and stop.

Automatically send only the missing or incorrect component back to the AI for correction.

Preserve successfully generated components. Modify an existing component only when necessary to resolve a demonstrated dependency or inconsistency, with the reason recorded.

Validate the corrections programmatically before merging them into the existing output.

After merging, rerun the applicable checks.

### Correction limits

- Maximum of two automatic correction rounds after initial generation.
- Do not impose a fixed $1 correction budget or any separate monetary limit on the correction mechanism.
- The number of correction rounds, rather than a dollar threshold, should control automatic retries.
- Combine related corrections into a single request wherever practical.
- Do not make correction calls when there are no detected problems.
- Do not repeatedly ask the AI to generate an operation that the existing engine cannot support.
- Record actual correction costs separately.

The absence of a fixed correction budget does not authorize unrestricted paid execution during development.

After two correction rounds, report any remaining unresolved requirements with their exact reasons.

Critical unresolved requirements must prevent template approval.

## 8. Traceability

Approve maintaining traceability in a separate file without unnecessarily modifying the existing rule format or engine.

Maintain complete mapping between:

Original protocol evidence → Condition → Input → Branch → Action → Executable rule → Affected visit, activity or task.

Every extracted requirement must have an explicit implementation status.

A mapping must reference an actual implementation, not merely an AI-generated claim that the requirement has been covered.

Programmatically identify missing mappings and automatically generate missing executable components where appropriate.

## 9. Original protocol context

Use the existing Condition Inventory as the primary source for rule generation to avoid repeating the protocol interpretation work.

However, do not restrict the AI exclusively to the Condition Inventory.

When additional context is required to resolve an ambiguity, exception, dependency, timing requirement or missing relationship, provide the relevant original protocol content.

Use prompt caching wherever beneficial.

Do not introduce additional retrieval infrastructure or unnecessary architectural complexity at this stage.

## 10. Cost management

Continue minimizing unnecessary recurring AI expenditure.

- Reuse existing extracted information.
- Combine input and rule generation.
- Perform deterministic checks programmatically.
- Use compact structured outputs.
- Reuse saved successful AI responses.
- Correct only missing or incorrect components.
- Avoid unnecessary full-protocol reprocessing.
- Support resuming interrupted runs.
- Record cached, uncached, output and reasoning tokens.
- Record initial generation and correction costs separately.

Clarify whether the estimated $2.50 for this stage includes reasoning tokens and correction calls.

Provide the estimated total recurring cost of processing a protocol through Issues 1–10.

Planning mode should provide a detailed estimate before paid execution. Actual costs must be recorded separately.

## 11. Testing and implementation scope

Proceed with the first two unpaid implementation phases using synthetic fixtures and saved AI responses.

Test dynamic input generation, input reuse, executable rule generation, event triggers, action completeness, conditional branches, traceability, temporal representation and targeted automatic correction.

Specifically demonstrate that:

- Previously working functionality remains unaffected.
- Existing protocol templates remain compatible.
- Missing actions are automatically generated.
- Correct components are preserved during correction.
- Complete outputs require no additional correction calls.
- Automatic correction stops after two rounds.
- Unsupported requirements remain visible.
- Generated inputs can be consumed by the existing application.
- The generated executable definition can be loaded by the existing engine.

Structural completeness must not be mistaken for clinical or functional correctness.

Defer the comprehensive functional validation framework, independent expected-outcome generation, automated patient scenario testing and broader engine improvements to subsequent development stages.

## 12. Final instructions

Update the design document to reflect these decisions.

Proceed with the approved unpaid implementation phases.

Do not initiate paid AI calls, deploy changes, perform database migrations or replace existing production workflows without approval.

Keep the implementation simple, generic, backward-compatible and cost-efficient.

Our objective is to accurately convert every applicable identified protocol condition into a functional patient visit scheduling representation, while preserving the existing working application.

Prioritize accuracy and completeness over unnecessary architectural complexity.
