# Next Development Stage — Dynamic Input Generation, Executable Rule Generation and Targeted Completeness Correction

> Saved unchanged as supplied on 27 November 2026. Design response:
> [protocol-v3-executable-rules-design-2026-11-27.md](protocol-v3-executable-rules-design-2026-11-27.md).
> Saving it does not authorize implementation before approval, paid AI calls, deployment or data migration.

## 1. Background

We have implemented:

- Issue 1: Complete protocol content preservation.
- Issue 2: Section-wise AI extraction with full-protocol context and prompt caching.
- Issue 3: Independent Protocol Condition Inventory.

The initial NCT01852942 evaluation reported:

- 94 of 94 reference requirements identified.
- 126 of 127 reference actions captured.
- 14 of 18 cross-section relationships connected.
- 623 of 623 quotations verified.

The existing run is not fully completed, and the reference set is awaiting review.

For now, defer Issue 4, the mandatory event checklist. We will introduce it only if subsequent testing demonstrates that important protocol-defined events are being missed.

Our next development focus is Issues 5–10.

## 2. Primary objective

Convert the existing Protocol Condition Inventory into complete, executable scheduling rules connected to dynamically generated inputs, assessments, events and clinical decisions.

The system must be capable of understanding:

- What information is required to evaluate each condition.
- Where that information comes from.
- When the condition becomes applicable.
- What actions must occur.
- Which visits, activities, treatment pathways and reporting tasks are affected.
- What happens under each applicable conditional branch.
- When the associated actions must occur.

Do not ask the AI to interpret the entire protocol again from scratch.

Reuse the existing Condition Inventory, including its triggers, actions, alternatives, exceptions, timing requirements, dependencies and verified source quotations.

The complete original protocol must remain accessible whenever additional context is needed.

## 3. Fundamental development principles

1. Do not hardcode individual clinical conditions for specific protocols.
2. Dynamically generate protocol-specific inputs and executable rules.
3. Reuse existing working rule engine capabilities wherever possible.
4. Use programming for deterministic operations.
5. Use AI where protocol interpretation or rule generation is necessary.
6. Preserve all successfully generated inputs and rules.
7. Automatically regenerate only missing, incomplete or incorrect components.
8. Do not repeat successful AI generation unnecessarily.
9. Maintain complete traceability to original protocol evidence.
10. Minimize recurring AI expenditure without sacrificing accuracy.
11. Do not introduce additional architectural complexity unless a demonstrated problem requires it.

## 4. Issue 5 — Rules generated without executable conditions

### Existing problem

In NCT01852942, 8 of the 21 previously generated rules depended on conditions that were permanently pending or were not connected to information that staff could record.

For example, a study-halt rule existed but could not execute even after the study halt was recorded.

### Required solution: Dynamic Input Generation

For every extracted protocol condition, determine what information is required to evaluate it.

The system should first determine whether the required information is already available from:

- Existing patient inputs.
- Screening information.
- Visit completion records.
- Actual visit dates.
- Laboratory results.
- Assessment results.
- Treatment administration records.
- Existing patient status.
- Previously recorded events.
- Clinical decisions.
- Cohort-level information.
- Study-level information.
- Deterministically calculated values.

If the required information is already available, reuse it.

If it is not available, dynamically generate an appropriate input definition.

### Supported input types

The architecture should support:

- Boolean values.
- Multiple-choice selections.
- Multiple-selection inputs.
- Numeric values.
- Numeric values with units.
- Dates.
- Dates and times.
- Clinical assessments.
- Laboratory results.
- Event records.
- Treatment status.
- Investigator decisions.
- Repeated assessments.
- Patient-level inputs.
- Visit-level inputs.
- Cohort-level inputs.
- Study-level inputs.
- Calculated or derived values.
-

These are reusable input capabilities, not a fixed list of protocol-specific questions.

### Input definition requirements

Each generated input should contain, where applicable:

- Unique input ID.
- Input name and description.
- Input data type.
- Permitted values.
- Applicable units.
- Applicable population.
- Input scope.
- Information source.
- Required or optional status.
- Conditional visibility.
- Collection timing.
- Assessment frequency.
- Associated event date.
- Associated condition IDs.
- Associated protocol evidence.
- Missing or pending information behavior.

### Reuse of inputs

Do not generate multiple questions for the same information.

For example, if several conditions depend on the same treatment discontinuation date, they should reference the same recorded event and date where appropriate.

However, repeated clinical assessments at different times must remain distinct records.

The system should distinguish between:

- An existing input that can be reused.
- A newly required input.
- A value that can be calculated.
- A recorded event.
- A clinical decision that must be made by authorized staff.
- Information that is unavailable or unresolved.

### Input-to-rule binding

Every generated rule must reference a valid, evaluable source of information.

A rule must not depend on an undefined input or a permanently pending placeholder.

The program must verify whether:

- Referenced input IDs exist.
- Input data types match the rule's comparison operators.
- Required values can actually be recorded or derived.
- Required event dates have valid sources.
- Inputs are available within the applicable patient, cohort or study scope.

### Automatic correction

If the program identifies an unlinked condition or missing input definition, it should automatically determine the specific missing component and send it back to the AI for targeted generation.

Do not regenerate all inputs or all rules.

Generate only the missing input, binding or affected rule.

Validate the corrected component before merging it into the existing output.

If the condition genuinely requires information that cannot be obtained or an operation unsupported by the current engine, classify it as unresolved rather than inventing information.

## 5. Issue 6 — Event-based visits without triggering rules

### Existing problem

Three of the 17 event-only visits and tasks in the earlier NCT01852942 extraction had no rule capable of adding them.

These included:

- Suspected pregnancy testing.
- Unscheduled visits.
- Post-study reporting.

### Required solution

Every event-based visit, assessment, activity or reporting task must have a valid initiation mechanism.

Generate the appropriate relationships between:

- Triggering conditions.
- Recorded events.
- Required inputs.
- Executable rules.
- Affected visits.
- Affected activities.
- Reporting tasks.
- Follow-up requirements.

The trigger must originate from the actual protocol requirements.

Do not generate a standard trigger merely because a particular visit or activity exists.

### Programmatic completeness check

After rule generation, the program should examine every event-only visit, activity and task.

Determine whether it has a valid and reachable triggering mechanism.

### Automatic correction

If an event-only item has no triggering rule:

1. Identify the affected visit, activity or task.
2. Locate its associated protocol condition and source evidence.
3. Retrieve the relevant input definitions and existing rules.
4. Send only the missing trigger requirement to the AI.
5. Generate the missing trigger rule or input binding.
6. Validate the generated component.
7. Merge it into the existing rule set.
8. Recheck whether the event-only item now has a valid initiation mechanism.

Do not regenerate the entire schedule.

If the necessary trigger cannot be determined from the protocol, or if the required operation is unsupported, preserve the item as unresolved and explain the reason.

## 6. Issue 7 — Rules perform only partial actions

### Existing problem

The AI may correctly understand an event but generate only some of its required actions.

For example:

- Screen failure ends the schedule but does not initiate the required notification.
- Pregnancy cancels applicable visits but does not initiate the required reporting.

The existing Condition Inventory substantially improves this problem because individual actions have already been extracted.

### Required solution: Complete action-to-rule conversion

Assign a stable unique identifier to every individual action in the Condition Inventory.

For example:

- C003.A01 — Discontinue applicable treatment.
- C003.A02 — Cancel applicable future visits.
- C003.A03 — Initiate reporting.
- C003.A04 — Notify responsible personnel.
- C003.A05 — Initiate applicable follow-up.

These are illustrative actions. Actual actions must be derived from the protocol.

Each generated executable rule must explicitly identify the source action IDs it implements.

One condition may generate multiple rules.

One rule may implement multiple actions.

However, every individual action must remain traceable and independently verifiable.

Preserve each action's:

- Trigger.
- Applicability.
- Mandatory, recommended or permitted status.
- Affected visits and activities.
- Timing and deadlines.
- Exceptions.
- Dependencies.
- Protocol evidence.

### Programmatic action completeness check

After rule generation, compare the complete list of extracted action IDs with the action IDs implemented by generated rules and supported workflow components.

For example:

| Action ID | Required action          | Implementation status |
| --------- | ------------------------ | --------------------- |
| A001      | Discontinue treatment    | Implemented           |
| A002      | Cancel applicable visits | Implemented           |
| A003      | Initiate reporting       | Missing               |
| A004      | Notify personnel         | Implemented           |
| A005      | Initiate follow-up       | Implemented           |

The program must not simply report that A003 is missing and stop.

### Mandatory targeted automatic correction

Whenever an extracted action is missing, automatically send that specific action back to the AI for generation.

The correction request should contain only the necessary information:

- Source condition.
- Missing action ID.
- Exact action requirement.
- Supporting protocol quotation.
- Applicable timing.
- Exceptions and dependencies.
- Existing input definitions.
- Existing rules and actions relevant to that condition.
- Supported rule engine capabilities.
- Specific reason why the action is missing.

The AI should generate only the missing executable action, rule or necessary modification.

Successfully generated actions must remain unchanged unless the correction requires an explicitly justified dependency modification.

### Automatic correction workflow

1. Generate executable rules.
2. Compare generated rules against all source action IDs.
3. Identify missing actions.
4. Group related missing actions into a small correction request where appropriate.
5. Ask the AI to generate only the missing components.
6. Validate the newly generated components programmatically.
7. Merge them into the existing successful rule set.
8. Repeat the action coverage check.
9. Perform further targeted correction within configurable limits.
10. Report only requirements that remain unresolved after correction attempts.

Do not regenerate an entire condition or rule group when only one action is missing.

Do not perform unnecessary additional AI calls when every extracted action is already implemented.

### Important limitation

A rule merely claiming that it implements an action ID does not prove that the action is correctly implemented.

The program must also check that the generated action references valid objects, uses supported operations and contains the necessary parameters.

Full semantic and functional validation will be addressed in later development stages.

If an action requires an unsupported engine capability, do not keep asking the AI to generate an impossible operation.

Identify the missing capability and preserve the original requirement for subsequent engine development.

## 7. Issue 8 — Incomplete conditional branches

### Existing problem

The AI may generate rules for one outcome while overlooking alternative outcomes, exceptions or subsequent decisions.

### Required solution

Use the alternatives, exceptions and conditional branches already identified in the Condition Inventory.

Assign identifiable references to each applicable branch.

Generate executable logic supporting:

- Positive outcomes.
- Negative outcomes.
- Multiple alternative outcomes.
- Nested conditions.
- AND, OR and NOT relationships.
- Numeric thresholds.
- Population-specific exceptions.
- Sequential decisions.
- Parallel actions.
- Treatment interruption and resumption pathways.
- Conditional recurrence.
- Termination conditions.

Distinguish between:

- Condition satisfied.
- Condition not satisfied.
- Information unavailable.
- Assessment pending.
- Clinical decision pending.
- Condition not applicable.

Do not automatically interpret pending information as a negative clinical result.

Do not invent a clinical action for a branch that the protocol does not specify.

### Programmatic branch coverage

Compare the branches and exceptions in the Condition Inventory against the generated executable logic.

Identify branches that have no implementation.

### Automatic correction

If a protocol-defined branch or exception is missing, send only that missing branch to the AI.

Include the associated condition, relevant existing rules, required inputs, protocol evidence and expected action.

Generate the missing branch, validate it and merge it into the existing rule logic.

Preserve already correct branches.

Repeat the coverage check after correction.

The system must not manufacture branches merely to achieve an artificial completeness score.

## 8. Issue 9 — No traceability between extracted conditions and generated rules

### Required solution

Maintain complete programmatic traceability from the original protocol evidence to the generated executable components.

The relationship should be:

Original protocol quotation → Condition ID → Input ID → Branch ID → Action ID → Executable rule ID → Affected visit, activity or task.

Use stable identifiers rather than relying on AI-generated descriptive names.

The system should produce an inspectable mapping report.

| Condition | Input | Branch | Action | Rule | Status      |
| --------- | ----- | ------ | ------ | ---- | ----------- |
| C001      | I001  | B001   | A001   | R001 | Implemented |
| C002      | I002  | B002   | A002   | R002 | Implemented |
| C002      | I002  | B002   | A003   | —    | Missing     |
| C003      | I003  | B003   | A004   | R003 | Implemented |

Every source requirement must have an explicit disposition:

- Implemented as an executable rule.
- Implemented as a visit applicability condition.
- Implemented as an activity applicability condition.
- Implemented as a temporal scheduling requirement.
- Implemented as a supported workflow dependency.
- Implemented as a reporting task.
- Implemented as a protocol-defined manual clinical decision.
- Not applicable to scheduling, with justification.
- Unsupported by the current engine.
- Unresolved.

### Automatic mapping recovery

If an applicable condition or action has no implementation mapping:

1. Determine whether a corresponding implementation already exists.
2. If it exists, establish or correct the mapping.
3. If it does not exist, send only the missing requirement to the AI for generation.
4. Validate the new implementation.
5. Update the traceability records.
6. Recheck completeness.

Do not use the AI merely to create a mapping that falsely claims an unimplemented requirement is complete.

The mapping must reference actual generated executable objects.

## 9. Issue 10 — Minor inaccuracies in regular visit scheduling

### Existing problem

The main visit schedule is generally correct, but some visit windows, timing units and scheduling dependencies are missing or incorrectly represented.

### Required solution

Review the existing scheduling schema and deterministic engine before introducing any new temporal architecture.

Determine which timing capabilities already exist and can be reused.

The generated scheduling definitions should preserve:

- Reference event or anchor.
- Planned versus actual reference dates.
- Offset value.
- Offset unit.
- Calendar days.
- Weeks.
- Calendar months.
- Hours and minutes.
- Early and late visit windows.
- Treatment cycles.
- Recurrence intervals.
- Recurrence limits.
- Minimum intervals.
- Maximum intervals.
- Termination conditions.
- Recalculation requirements.
- Applicable exceptions.

The system must distinguish between four weeks and one calendar month, and between planned and actual event dates.

### Programmatic temporal completeness check

Compare the temporal requirements captured in the source inventory and existing visit extraction against the generated scheduling definitions.

Identify missing or unsupported timing parameters.

Where the source explicitly defines a visit window, anchor, recurrence or timing unit, it must be preserved in the generated output.

### Automatic correction

If an explicitly extracted temporal requirement is missing from the generated scheduling definition, send only the affected visit or rule back to the AI.

Provide its existing scheduling definition, missing parameter and supporting protocol quotation.

Generate the missing or corrected scheduling information and validate it before merging.

Do not invent visit windows or timing requirements that the protocol does not specify.

If the existing engine cannot calculate a required temporal expression, document the specific unsupported capability for subsequent engine improvements.

Do not rewrite the entire scheduling engine during this stage.

## 10. Unified targeted correction mechanism

The correction mechanisms described above must not become separate AI pipelines for each issue.

Implement one shared targeted correction mechanism that can handle:

- Missing input definitions.
- Missing input bindings.
- Missing event triggers.
- Missing actions.
- Missing branches.
- Missing exceptions.
- Missing implementation mappings.
- Missing temporal parameters.
- Invalid references.
- Unsupported generated operations.

Each detected problem should contain:

- Error category.
- Affected object.
- Source condition and action IDs.
- Original protocol evidence.
- Existing implementation.
- Specific missing or incorrect component.
- Relevant engine capabilities.
- Required correction.

Where possible, combine related correction requests to reduce AI calls.

Do not send successful or unrelated components for regeneration.

After every correction, rerun the applicable deterministic checks.

### Correction safeguards

- Preserve successful components.
- Maintain correction history.
- Validate all newly generated references.
- Detect new conflicts introduced by corrections.
- Prevent duplicate inputs, rules and actions.
- Recheck affected dependencies.
- Use configurable retry and cost limits.
- Stop repeated corrections when the underlying requirement is unsupported.
- Preserve unresolved requirements and their reasons.
- Do not silently accept critical unresolved errors.

Automatic targeted correction should be the normal behavior for recoverable omissions.

Flagging should be the final fallback when the system cannot resolve a problem safely, not the first and only response.

## 11. Proposed generation architecture

Use the existing Condition Inventory as the primary input.

The recommended processing sequence is:

1. Load the existing Condition Inventory and visit definitions.
2. Load the current input schema and supported rule engine capabilities.
3. Divide the conditions into manageable groups of related requirements.
4. Generate required inputs and executable rules.
5. Connect conditions, inputs, actions, branches and affected schedule items.
6. Run deterministic completeness and integrity checks.
7. Automatically generate only missing or incorrect components.
8. Merge validated corrections into the existing output.
9. Repeat the relevant completeness checks.
10. Produce the final input definitions, executable rule set and traceability report.

Evaluate whether input definitions and executable rules can be generated together within the same AI request.

This may improve consistency and reduce API usage.

Do not automatically create separate AI requests for Dynamic Input Generation and Rule Generation unless testing demonstrates that separation provides a meaningful advantage.

## 12. Cost optimization requirements

The current Condition Inventory already contains most of the protocol interpretation work.

Reuse it rather than paying the AI to rediscover the same information.

Follow these principles:

- Use small groups of related conditions instead of one request for every rule.
- Do not create one AI request per individual action.
- Combine related input and rule generation tasks where practical.
- Reuse existing input definitions.
- Cache common instructions, engine schema and protocol context where supported.
- Send additional protocol content only when needed for interpretation.
- Use compact structured JSON output.
- Perform deterministic validation programmatically.
- Batch related correction requests.
- Correct only missing or incorrect components.
- Reuse saved successful responses.
- Support resuming interrupted runs without repeating successful requests.
- Record actual cached, uncached, output and reasoning tokens.
- Maintain configurable per-protocol spending limits.
- Provide planning-mode estimates before paid execution.

Our objective is the lowest necessary recurring cost per protocol while maintaining accurate and complete executable rules.

All AI generation should occur during protocol template creation.

Patient enrollment, input collection, event recording, date calculation and rule execution should operate deterministically without requiring recurring AI calls for each patient.

## 13. Testing requirements

Initially use the existing saved NCT01852942 Condition Inventory and synthetic fixtures.

Test at least the following:

1. A condition requiring a new dynamic input.
2. A condition that can reuse an existing input.
3. Multiple rules sharing one input.
4. Repeated assessments requiring separate records.
5. A study-level event affecting applicable patients.
6. A condition with an unlinked input.
7. An event-based visit without a triggering rule.
8. A condition with multiple actions.
9. A generated rule missing one required action.
10. Automatic generation of the missing action without regenerating successful actions.
11. A condition with multiple alternative branches.
12. A missing protocol-defined branch.
13. A cohort-specific exception.
14. An unresolved condition-to-rule mapping.
15. A missing visit window.
16. Calendar months versus fixed-day intervals.
17. Missing information versus a negative result.
18. A correction introducing an invalid reference.
19. A correction introducing a duplicate rule.
20. A requirement unsupported by the existing engine.
21. Multiple missing components repaired in one correction request.
22. A complete rule set that requires no additional correction calls.
23. A correction that fails repeatedly and reaches the configured retry limit.
24. An interrupted generation run resumed from saved successful responses.
25. Preservation of successful rules during targeted correction.

Use deterministic tests and saved AI replies wherever possible.

Do not initiate paid live generation without approval.

The full clinical scenario testing and independent expected-outcome verification pipeline will be developed in subsequent stages.

## 14. Required outputs

The current development stage should produce:

1. Dynamic input definitions.
2. Input registry.
3. Input-to-condition mapping.
4. Executable rule definitions.
5. Event-to-visit and task trigger mappings.
6. Condition-to-action-to-rule traceability report.
7. Branch and exception coverage report.
8. Temporal scheduling definitions.
9. Missing component detection report.
10. Targeted correction requests and responses.
11. Correction history.
12. Final completeness report.
13. Unsupported and unresolved requirements report.
14. Estimated and actual AI usage report.
15. Automated test results.

Reuse existing output structures where suitable rather than creating unnecessary new databases or modules.

## 15. Acceptance criteria

The implementation should demonstrate that:

- Every executable condition references valid recordable or derived information.
- No rule remains permanently pending because its input is undefined.
- Every event-only visit and task has a supported triggering mechanism or an explicit unresolved status.
- Every extracted action is accounted for.
- Missing actions are automatically sent back for targeted generation.
- Missing protocol-defined branches are automatically sent back for targeted generation.
- Distinct actions and branches are not incorrectly merged.
- All generated components remain traceable to source conditions.
- Extracted temporal requirements are preserved.
- Successfully generated components are not unnecessarily regenerated.
- Corrections undergo deterministic validation.
- Unsupported operations remain visible rather than being fabricated.
- Existing working functionality and regression tests are preserved.
- No protocol-specific hardcoding is introduced.
- No unnecessary additional AI pipelines are created.
- Actual and estimated processing costs are measurable.

Complete structural coverage does not prove that every rule is clinically correct. Functional correctness will be evaluated in the subsequent development stages.

Unresolved critical requirements must prevent the template from being approved for clinical use.

## 16. Strict scope limitation

The current development stage addresses:

- Issue 5: Dynamic inputs and executable conditions.
- Issue 6: Event-based visit and task triggers.
- Issue 7: Complete action generation.
- Issue 8: Complete conditional branches.
- Issue 9: Condition-to-rule traceability.
- Issue 10: Temporal scheduling representation.

Basic deterministic integrity checks and targeted automatic correction of missing generated components are included in the current scope.

Defer:

- Issue 4 mandatory event checklist, unless evidence demonstrates a need.
- Complete functional validation framework.
- Automated synthetic patient scenario generation.
- Independent AI generation of expected patient outcomes.
- Full execution-based rule correction pipeline.
- Broader engine changes.
- Visit state management improvements.
- Intra-visit procedure sequencing engine changes.
- Full clinical regression testing.

These will be addressed individually in subsequent stages.

The targeted correction mechanism in this stage is limited to missing or structurally invalid generated components. It is not the complete functional self-correction system planned for later.

## 17. Instructions before implementation

Before modifying the code, inspect:

- Existing v3 extraction pipeline.
- Current Condition Inventory and its schema.
- Existing input definitions and input collection mechanisms.
- Existing rule language and rule schema.
- Supported conditions, operators and actions.
- Existing visit and activity definitions.
- Date calculation and recurrence capabilities.
- Existing validation and repair loops.
- Saved NCT01852942 results.
- Existing S-103 manually generated rules and engine behavior.

Identify:

1. Which capabilities already exist.
2. Which components can be reused.
3. What currently causes rules to remain permanently pending.
4. How Dynamic Input Generation should work.
5. How generated inputs and rules will be connected.
6. Whether combined input-and-rule generation is appropriate.
7. How complete action and branch coverage will be checked.
8. How missing components will be automatically generated.
9. How corrections will be merged without altering successful components.
10. Which temporal capabilities are already supported.
11. Which requirements need later engine improvements.
12. The simplest architecture that solves Issues 5–10.
13. Estimated additional AI usage per protocol.
14. Estimated total recurring protocol processing cost.
15. Proposed offline and live testing methodology.

Present the design for approval before implementation.

Do not over-engineer the solution.

Do not initiate paid AI calls without approval.

Preserve the completed work for Issues 1–3 and commit it separately.

The current Condition Inventory's outstanding missing action, missing relationships and incomplete review must remain visible. Do not assume that 94/94 reference requirement coverage establishes absolute protocol completeness.

## 18. Expected final outcome

The application should transform the existing Protocol Condition Inventory into dynamically generated inputs and complete executable scheduling rules.

The system should not stop after identifying missing generated components.

It should automatically generate the missing components, validate them, merge successful corrections and repeat completeness checks within controlled limits.

Only genuinely unresolved, ambiguous or unsupported requirements should remain open.

Our objective is accurate and complete executable rule generation with minimal unnecessary AI usage and no protocol-specific hardcoding.
