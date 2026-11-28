# Existing System Capability Audit — Patient Visit Scheduling Application

*Request from the project owner, 27 November 2026, saved unchanged. The audit is in
[audits/system-capability-audit-2026-11-27.md](audits/system-capability-audit-2026-11-27.md).*

## 1. Objective

Before proceeding further with Issues 5–10, I want to thoroughly understand the current capabilities and limitations of our existing patient visit scheduling application.

We have significantly improved the AI's ability to identify protocol conditions. The next question is whether our existing application can accurately represent and execute those conditions.

Conduct a comprehensive, evidence-based audit of the existing application.

This is an investigation only. Do not implement changes yet.

## 2. Inspect the complete existing system

Inspect the actual source code, schemas, frontend components, backend services, rule engine, scheduling engine, database structures, validation mechanisms and existing tests.

Do not rely solely on documentation or previous development reports.

For every capability, distinguish between:

- Defined in the schema.
- Accepted by the backend.
- Supported by the frontend.
- Recordable by authorized staff.
- Evaluable by the rule engine.
- Executable by the scheduling engine.
- Verified through existing tests or actual execution.

A capability should not be classified as fully supported merely because it exists in the schema.

## 3. Input system capabilities

Identify everything the existing input system currently supports.

Investigate:

- Static and dynamically generated inputs.
- Boolean, choice, multiple-choice, numeric, text, date and date-time inputs.
- Numeric values with units.
- Laboratory and assessment results.
- Clinical decisions.
- Calculated and derived values.
- Events containing multiple fields.
- Repeated assessments and historical records.
- Conditional input visibility.
- Mandatory and optional inputs.
- Input validation.
- Patient, visit, site, cohort, arm and study-level inputs.
- Reuse of inputs across multiple rules.
- Missing, pending and unknown information.
- Event dates and effective dates.
- Updating or correcting previously recorded information.
- Staff permissions and authorized clinical decisions.

Determine whether arbitrary protocol-specific input definitions can be dynamically generated and used without modifying application code.

For each supported input type, explain how it is displayed, recorded, stored and evaluated.

## 4. Rule language capabilities

Identify every condition type, operator, trigger type and action type currently supported.

Explain what each one does, its parameters and its limitations.

Investigate whether the rule language supports:

- AND, OR and NOT logic.
- Nested conditions.
- Numeric thresholds and ranges.
- Multiple conditional branches.
- Exceptions and overrides.
- Comparisons between different inputs.
- Comparisons involving historical assessments.
- Repeated events.
- Sequential decisions.
- Dependencies between rules.
- Multiple actions from one condition.
- Conditions that change over time.
- Patient-specific, cohort-specific and study-wide rules.
- True, false, pending and not-applicable states.

Provide the complete actual list of supported rule primitives from the source code.

Do not limit the investigation to the examples listed above.

## 5. Visit and activity representation

Determine whether the application can represent:

- Regular scheduled visits.
- Screening and rescreening visits.
- Conditional visits.
- Event-triggered visits.
- Unscheduled visits.
- Repeated visits.
- Conditional activities within visits.
- Activities independent of visits.
- Alternative visit pathways.
- Visit dependencies.
- Procedure dependencies.
- Procedure sequencing within a visit.
- Mandatory and optional activities.
- Reporting tasks.
- Notification tasks.
- Clinical decision tasks.
- Conditional follow-up activities.
- Treatment and non-treatment visits.

Explain which of these are genuinely supported and which are only partially represented.

## 6. Scheduling and temporal capabilities

Investigate all existing date calculation and temporal scheduling functionality.

Include:

- Fixed dates.
- Relative dates.
- Planned versus actual dates.
- Event-based anchors.
- Visit-based anchors.
- Treatment administration anchors.
- Calendar days, weeks, months and years.
- Hours and minutes.
- Visit windows.
- Asymmetric visit windows.
- Treatment cycles.
- Recurring visits.
- Minimum and maximum intervals.
- Conditional recurrence.
- Recurrence termination.
- Delayed and missed visits.
- Rescheduling.
- Recalculation following changes to actual dates.
- Dependencies between procedures and visits.
- Reporting deadlines.
- Multiple timing constraints on the same activity.

Identify exact limitations, including edge cases.

For example, distinguish whether the system can store a calendar-month interval from whether it can correctly calculate that interval.

## 7. Schedule modification and execution capabilities

Determine every operation the rule engine can perform on an existing patient schedule.

Investigate whether it can:

- Add visits.
- Add activities.
- Remove visits.
- Cancel visits.
- Suspend visits.
- Reactivate visits.
- Reschedule visits.
- Modify visit windows.
- Add or remove procedures.
- Change visit applicability.
- Modify treatment pathways.
- Initiate follow-up.
- Generate reporting tasks.
- Generate notifications.
- Update patient status.
- Apply cohort-level changes.
- Apply study-level changes.
- Preserve previously completed activities.
- Handle repeated triggering events.
- Prevent duplicate actions.
- Reevaluate rules when recorded information changes.
- Resolve conflicting rules.
- Apply exceptions and rule priorities.

Explain precisely how each supported action affects the patient's schedule.

Distinguish between an actual executable operation and merely displaying an instruction to staff.

## 8. Clinical workflow representation

Investigate whether the existing system can represent the scheduling and workflow consequences of complex protocol-defined situations, including:

- Screening eligibility and screen failure.
- Randomization and cohort assignment.
- Treatment initiation.
- Treatment interruption and resumption.
- Dose escalation and reduction.
- Treatment discontinuation.
- Adverse events and serious adverse events.
- Toxicity assessments.
- Pregnancy suspicion, confirmation and follow-up.
- Disease progression.
- Patient withdrawal.
- Patient death.
- Lost to follow-up.
- Safety and survival follow-up.
- Study suspension and termination.
- Protocol-defined reporting requirements.

These are examples for evaluating system capabilities, not a proposed hardcoded event checklist.

Determine whether these workflows can be composed from existing generic input, condition, trigger and action primitives.

Do not recommend hardcoding individual clinical scenarios.

Clinical decisions requiring investigator judgment must remain decisions made by authorized staff.

## 9. Compare capabilities against the actual Condition Inventory

Use the existing NCT01852942 Condition Inventory as a practical test of the system's representation capabilities.

Examine every available extracted condition, action, branch, exception and timing requirement.

For each requirement, determine:

1. Can the existing system represent it?
2. Which existing input types are required?
3. Which existing conditions and operators are required?
4. Which triggers are required?
5. Which actions are required?
6. Can the existing engine execute it?
7. Can the existing frontend collect the required information?
8. Does it require an unsupported capability?
9. Can it be represented by combining existing generic primitives?
10. Is there evidence demonstrating that the representation works?

Do not limit the audit to the 94 reference requirements if the actual Condition Inventory contains additional requirements.

Preserve visibility of incomplete or unresolved inventory entries.

Produce a requirement-by-requirement capability mapping.

Where possible, use the existing Syneos S-103 rules and saved ARENA data as additional examples of system capabilities, without initiating new paid AI extraction.

## 10. Capability classification

Classify every capability into one of the following categories:

- **Fully supported:** Can be represented, recorded and executed correctly using existing functionality, with supporting evidence.
- **Supported through composition:** Can be achieved by combining existing generic capabilities.
- **Partially supported:** Some components exist, but the complete workflow cannot be represented or executed.
- **Schema only:** Can be expressed in the data structure but is not fully supported by the frontend, backend or engine.
- **Not supported:** The necessary generic capability does not currently exist.
- **Unverified:** Available evidence is insufficient to establish whether it works.

Do not classify an unverified capability as fully supported.

## 11. Distinguish the root cause of each limitation

For every unsupported or partially supported requirement, determine whether the limitation originates from:

- Incomplete protocol extraction.
- Incomplete condition identification.
- Incorrect AI-generated input definitions.
- Incorrect AI-generated rules.
- Missing input collection functionality.
- Insufficient rule language capabilities.
- Insufficient scheduling schema capabilities.
- Missing engine operations.
- Frontend limitations.
- Backend limitations.
- Missing validation.
- Missing or insufficient testing.

This distinction is critical.

If the system already supports a requirement, we should improve AI generation rather than modify the engine.

If the system genuinely cannot represent or execute the requirement, identify the exact missing generic capability.

## 12. Evidence and verification

For every significant finding, provide:

- Relevant source file.
- Function, class or schema name.
- Relevant code location.
- Existing test coverage.
- Actual behavior.
- Known limitations.

Where necessary, create temporary offline experiments or use existing test fixtures to verify behavior without changing application functionality.

Run relevant existing tests.

Do not assume that a passing schema validation test proves that a rule executes correctly.

Do not assume that an action executes correctly simply because an action handler exists.

## 13. Required report

Produce a comprehensive System Capability Audit report containing the following sections.

### A. Executive summary

Explain what the existing application can and cannot currently do.

### B. Complete capability matrix

Use a table containing:

| Capability | Schema support | Frontend support | Backend support | Engine support | Tested | Overall status | Limitations |

### C. Supported rule language reference

List every existing:

- Input type.
- Trigger type.
- Condition type.
- Operator.
- Action type.
- Timing expression.
- Scope.
- Supported workflow operation.

Explain each in simple language with examples.

### D. Condition Inventory coverage matrix

Use a table containing:

| Condition ID | Protocol requirement | Required system capability | Existing representation | Execution support | Status | Missing capability |

Include individual actions, branches, exceptions and temporal requirements where applicable.

### E. Capability coverage summary

Report the number and percentage of extracted requirements that are:

- Fully supported.
- Supported through composition.
- Partially supported.
- Schema only.
- Not supported.
- Unverified.

Report condition, action, branch and timing coverage separately.

Do not artificially inflate coverage by treating unsupported or unverified requirements as implemented.

### F. Missing generic system capabilities

List each missing capability once, even when multiple protocol requirements depend on it.

For each missing capability, explain:

- What is currently missing.
- Why it is required.
- Which protocol requirements depend on it.
- Whether an existing capability can be reused.
- The minimum generic enhancement necessary.
- Which existing system components would be affected.
- Potential backward compatibility risks.
- Estimated implementation complexity.
- Clinical scheduling impact.

### G. Recommended development priorities

Categorize recommendations into:

1. Problems that can be solved entirely through improved AI generation.
2. Problems that can be solved through existing functionality combined differently.
3. Problems requiring minor generic system enhancements.
4. Problems requiring significant architectural enhancements.
5. Problems requiring further investigation or functional testing.

Recommend a development sequence based on actual findings.

## 14. Strict restrictions

This is a system investigation and capability audit, not an implementation task.

- Do not modify the existing rule engine.
- Do not modify the scheduling engine.
- Do not modify the frontend or backend functionality.
- Do not perform database migrations.
- Do not alter existing protocol templates.
- Do not alter existing patient schedules or recorded data.
- Do not initiate paid AI API calls.
- Do not regenerate the protocol Condition Inventory.
- Do not introduce new architectural components.
- Do not implement the proposed enhancements yet.

Preserve all existing working functionality.

Save the audit as a separate development document and present the findings for my review.

## 15. Fundamental objective

The protocol requirements should determine what our system needs to support.

We must not simplify, omit or incorrectly represent a protocol requirement merely because our current system cannot support it.

At the same time, we must not unnecessarily modify working functionality when existing generic capabilities are sufficient.

I want to understand the complete current capabilities and limitations of our application before deciding what needs to be developed next.

Present the findings in clear, simple language, supported by technical evidence and actual examples.
