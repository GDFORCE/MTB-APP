# ChatGPT reply: building-block index

The index ChatGPT returned, as pasted by the owner on 28 November 2026. It has not been reviewed. Its own count
statement is inconsistent (53, 48 and 50 blocks); the tables hold 50 ids.

---

## A. Proposed building-block index for the PVS engine

I count **53 candidate blocks across 21 areas**. This is a proposed design for the deterministic engine. The attachment supplies the Level 2 families and their Level 3 counts, but not the individual Level 3 requirements. Coverage of all 10,900 variations therefore remains unverified.

A **block** has one meaning across protocols. A **protocol template** combines blocks and supplies their parameters. For example, “the first dose in Period II” uses the same event, scope and occurrence-selection blocks as “the last procedure in Cycle 3.” The AI can create either template during protocol extraction. A genuinely new engine behaviour follows the formula and new-block review process.

**How to read the index**

- **Layer** identifies the block’s primary responsibility. A definition describes what should happen, a record captures what happened, and the engine derives a result. External decisions and reviewed formulas have separate layers.
- **Pending** identifies what the reviewer or site must resolve. An unstated required protocol parameter opens a *template review question*. A missing participant fact opens a *participant input request*. Answering the latter cannot repair the former.
- A **planned occurrence**, an **actual performance record**, and an **appointment** have separate identities. Moving an appointment must never rewrite the actual record or silently move a protocol window.
- All illustrative requirements below are **TYPICAL**. They contain no participant data.

### Areas 1–4 · Inputs and time

| Area | Stable ID and name | Layer | Meaning | Why it earns a block | Pending when |
|---|---|---|---|---|---|
| 1. Inputs | `BB-IN-01` Typed field | Definition | Defines a value’s type, permitted choices, unit, precision, cardinality and validation. Drives the staff input screen. | Every consumer needs the same interpretation of a value. | Type, choices, precision or required unit is unclear. |
| 1 | `BB-IN-02` Fact occurrence | Record | Records an event with typed fields, subject or scope, source, occurrence ID and distinct time roles such as occurrence, awareness and recording. | Repeated events and their different timestamps need identities. | An essential field, time role or originating source is missing. |
| 1 | `BB-IN-03` Decision record | Record | Captures the question, authorized decision-maker, answer, effective time and the occurrence or episode to which the answer applies. | Clinical judgment needs attribution and a defined lifetime. | Answer, authority or applicable episode is unresolved. |
| 2. Points in time | `BB-TM-01` Time reference | Engine | Resolves a named time from a literal, plan, actual record, decision or scoped anchor using an explicit time role. | Every downstream calculation needs a traceable origin. | The required reference is absent or ambiguous. |
| 2 | `BB-TM-02` Study-day mapping | Definition | Converts a signed study-day label to or from a calendar date using the specified origin and zero convention. | Crossing from Day −1 to Day 1 has special counting semantics. | Origin, Day 0 convention or counting basis is unclear. |
| 2 | `BB-TM-03` Local date and time binding | Engine | Combines a date, clock time and zone into a timestamp using the applicable clock policy. | A local clock reading can identify zero, one or two instants. | Time, zone or ambiguity policy is missing and affects the result. |
| 3. Lengths of time | `BB-DU-01` Typed duration | Definition | Represents a signed quantity of elapsed time, calendar units or business days. The quantity may come from a value expression. | Units select different arithmetic even when quantities look equivalent. | Unit, quantity or counting basis is missing. |
| 3 | `BB-DU-02` Temporal arithmetic | Engine | Applies a typed duration to a time, or calculates the difference between two times on a specified basis. | Centralizes counting, direction, precision and rounding. | An operand or applicable convention is unresolved. |
| 4. Calendars | `BB-CA-01` Calendar policy | Definition | Identifies the zone, working days, holiday calendar, month-end policy and daylight-saving policies, with versions. | These are shared inputs to arithmetic and replay. | A policy affecting the answer is unspecified. |
| 4 | `BB-CA-02` Calendar alignment | Engine | Finds a permitted calendar position using a stated selector and direction, such as the preceding working day or second Tuesday. | Searching for a calendar position differs from adding a duration. | Selector, direction, tie rule or relevant calendar is missing. |

### Areas 5–9 · Windows, repetitions, pathways and rules that fire

| Area | Stable ID and name | Layer | Meaning | Why it earns a block | Pending when |
|---|---|---|---|---|---|
| 5. Windows | `BB-WI-01` Time interval | Definition | Describes a range with independently anchored bounds, granularity and open or closed ends. Either side may be explicitly unbounded. | An omitted bound and an intentionally unbounded side have different meanings. | A required bound or endpoint convention is unclear. |
| 5 | `BB-WI-02` Allowed-time set | Engine | Intersects, joins or subtracts time ranges and recurring clock bands, retaining disjoint results. | Collapsing several ranges into one earliest/latest pair admits forbidden times. | An operand is unknown. A proven empty set is a conflict. |
| 6. Schedules | `BB-SC-01` Occurrence generator | Definition | Generates stable occurrence IDs from a singleton, offset list or recurrence, with grid or previous-actual basis, count and stopping condition. | Creates identifiable occurrences, including future ones. | Origin, interval, basis or required stopping rule is unclear. |
| 6 | `BB-SC-02` Occurrence exception | Definition | Binds an override or omission to a particular generated occurrence while preserving its identity. | A later recalculation must still recognize the same exception. | The intended occurrence or override is ambiguous. |
| 7. Structures | `BB-ST-01` Track instance | Engine | Represents one active or historical instance of a period, cycle, episode, arm, substudy or parallel stream, with parent and entry/exit history. | Re-entry and parallel streams require independent identities. | Parent, assignment or entry evidence is missing. |
| 7 | `BB-ST-02` Track transition | Engine | Enters, exits, switches, returns to or reopens specified tracks under an explicit transition rule. | A transition can change several memberships together. | Destination, return point or continuation policy is unresolved. |
| 8. Conditions | `BB-VA-01` Value reference | Engine | Reads a typed literal, field, baseline, reference limit or occurrence property in a specified context. | Rules need a common way to bind values to the correct record. | The record, field, unit or baseline selector is unresolved. |
| 8 | `BB-VA-02` Typed expression | Engine | Applies a fixed built-in arithmetic, comparison or conditional operator with unit checks and defined handling of unknown values. | Provides deterministic value and truth semantics. | Inputs are insufficient to determine the result. |
| 8 | `BB-VA-03` Threshold condition | Engine | Tests whether at least, exactly or at most *k* of a set of conditions hold, preserving uncertainty where it can change the outcome. | One operation covers AND, OR and voting thresholds safely. | Unknown answers can change whether the threshold is met. |
| 8 | `BB-VA-04` History reduction | Engine | Computes a count, sum, extremum, consecutive run or sustained duration over ordered, scoped observations. | Ordering, gaps, ties and incomplete observation affect longitudinal conclusions. | History coverage, ordering or gap handling is insufficient. |
| 9. Triggers | `BB-TR-01` Event subscription | Engine | Fires on a matching recorded event, status transition, track transition or change in condition truth. | A transition has identity and can fire once even while its resulting state persists. | Event identity, time basis or transition is unclear. |
| 9 | `BB-TR-02` Scheduled trigger | Engine | Fires when a defined instant is reached, including when no new participant entry is made. | Deadlines and window closures need an independent clock event. | Due time, precision or clock basis is unknown. |

### Areas 10–15 · Actions, targets, doses and tasks

| Area | Stable ID and name | Layer | Meaning | Why it earns a block | Pending when |
|---|---|---|---|---|---|
| 10. Actions | `BB-AC-01` Plan amendment | Engine | Adds, activates, cancels, moves or substitutes a planned item, or changes its recurrence parameters, effective from a defined point. | Changes the plan while preserving identity, provenance and actual history. | Target, effective boundary or replacement is unclear. |
| 10 | `BB-AC-02` Suspension and resumption | Engine | Suspends a target and resumes it by the specified policy, including skip, shift, restart or continue remaining occurrences. | The engine must retain state across two separate events. | Scope, release condition or resume policy is missing. |
| 10 | `BB-AC-03` Anchor assignment | Engine | Sets, replaces or restores a named anchor and recalculates its dependent plans. | Replacing a shared anchor changes a dependency graph. | New anchor, propagation boundary or affected track is ambiguous. |
| 11. Targeting | `BB-TA-01` Entity selector | Definition | Selects activities, tracks, treatment components or other entities by identity, relation, scope and predicate. | Prevents actions on one component from affecting another. | Entity identity, relation or membership is unresolved. |
| 11 | `BB-TA-02` Occurrence selector | Engine | Selects current, triggering, first, last, next *n*, every *n*th, indexed, time-bounded or matching occurrences in a defined order. | Selection needs an ordering and reference occurrence independent of the action. | Ordering, tie handling or reference occurrence affects the result. |
| 12. Dose levels | `BB-DO-01` Level ladder | Definition | Defines ordered levels and allowed moves per component, including floors, ceilings, below-lowest policy and history-dependent re-escalation limits. | An ordered plan with permitted transitions cannot safely be inferred from numeric dose alone. | Level order, permissible move or boundary policy is missing. |
| 13. Obligations | `BB-OB-01` Task obligation | Engine | Creates a durable duty with an owner, recipient where applicable, trigger, deadline and evidence required for completion. Includes requests for missing inputs. | A due date alone cannot represent accountability or completion. | Owner, due basis or completion evidence is unclear. |
| 13 | `BB-OB-02` Delivery attempt | Record | Records one notification or contact attempt, recipient, time, channel and outcome against an obligation. | Attempted, delivered, acknowledged and completed have different consequences. | Delivery or contact outcome is unknown. |
| 14. Restrictions | `BB-CK-01` Constraint check | Engine | Evaluates a condition before or during a target and returns pass, fail or unresolved, with the specified warning or blocking consequence. | A failed check can restrict execution without moving the target. | Evidence, check time or consequence is missing. |
| 15. Within-visit dependencies | `BB-DE-01` Precedence dependency | Definition | Requires one activity milestone before another, optionally with a minimum or maximum gap. | Ordering must work before clock times exist and must detect cycles. | Required milestone, direction or gap is unclear. |
| 15 | `BB-DE-02` Evidence fulfillment | Engine | Links an existing result to a requirement when identity, quality, context and validity-window criteria hold. | Reuse must preserve which actual result satisfied which obligation. | Compatibility, validity anchor or result provenance is unknown. |
| 15 | `BB-DE-03` Appointment grouping | Engine | Places compatible occurrences in one appointment while retaining each occurrence’s window, procedures and completion status. | Sharing an appointment must preserve independent obligations. | Common feasible time or permission to combine is unresolved. |

### Areas 16–21 · Shared state, governance and replay

| Area | Stable ID and name | Layer | Meaning | Why it earns a block | Pending when |
|---|---|---|---|---|---|
| 16. Shared scope | `BB-SP-01` Scope membership | Record | Records effective-dated relationships among participants, sites, cohorts, arms, studies and other explicitly linked entities. | Shared rules need to know who belonged to which group at a particular time. | Identity, membership interval or applicable population is unknown. |
| 16 | `BB-SP-02` Group evaluation | Engine | Evaluates a rule over a defined membership snapshot and delivers a scoped outcome to the applicable members. | Cross-participant rules need consistent denominators and coordinated application. | Membership cutoff, required observations or population closure is unresolved. |
| 17. Rule interaction | `BB-RU-01` Rule application | Engine | Binds trigger, condition, scope, target and effects with a stable application key, repetition policy and maximum count. | Duplicate delivery, genuine recurrence and replay must be distinguishable. | Episode boundary, repetition policy or triggering identity is ambiguous. |
| 17 | `BB-RU-02` Conflict resolution | Engine | Detects incompatible effects and selects, merges or blocks them under explicit precedence. | Executing both effects in sequence can produce an unauthorized result. | No approved resolution covers the conflict. |
| 17 | `BB-RU-03` Authorization gate | Engine | Holds a proposed action until an authorized decision covers that action and its current inputs. | Approval must bind to the exact proposal being released. | Approval is absent, stale or outside the decision-maker’s authority. |
| 18. Versions | `BB-VE-01` Versioned definition | Definition | Freezes a protocol, consent text, calendar or rule set under an immutable version and effective policy. | Reproducing earlier output requires the actual definitions used then. | Applicable source version or effective policy is unknown. |
| 18 | `BB-VE-02` Version assignment | Record | Records which version applies to a scope, from when, with any required consent or migration evidence. | Publication and participant-level applicability can occur at different times. | Assignment, consent evidence or transition date is missing. |
| 19. Participant record | `BB-RE-01` Superseding entry | Record | Corrects or retracts a prior entry by reference, retaining both versions, author, reason and timestamps. | Audit history and time-of-knowledge replay require the original entry. | Correction target or competing correction is unresolved. |
| 19 | `BB-RE-02` Performance status | Record | Records what happened to an occurrence or procedure, including performed, missed, not done and not applicable, with reason and actual time where relevant. | A closed window or missing timestamp alone cannot establish what happened. | Actual disposition or reason is unknown. |
| 19 | `BB-RE-03` Discrepancy record | Record | Links an observed departure or suspected deviation to the applicable requirement, evidence and reviewed disposition. | A computed discrepancy and its reviewed disposition have separate lifecycles. | Evidence, classification or disposition is outstanding. |
| 20. External decisions | `BB-EX-01` External outcome | External | Accepts an attributable, versioned decision or result from an external service, device, committee or allocation system. | The scheduler needs the issued outcome and its provenance even when it cannot reproduce the algorithm. | Outcome, authority, version or scope cannot be verified. |
| 21. Execution and review | `BB-EV-01` Source binding | Definition | Links a parameter or rule to its document version, page, table, footnote or other precise source location. | A reviewer must be able to verify individual parameters, including exceptions. | Supporting text is absent, unreadable or contradictory. |
| 21 | `BB-EV-02` Open requirement | Definition | Carries an unresolved parameter or unsupported requirement with a reviewer question, affected outputs and resolution status. | Unknown requirements must survive extraction and block affected approval. | Remains open until a traceable resolution is approved. |
| 21 | `BB-EV-03` Reviewed expression | Formula | Runs a versioned, typed, bounded expression with approved tests against declared inputs. | This is the controlled extension point beyond built-in operators. | Meaning, tests, executable support or approval is missing. |
| 21 | `BB-EV-04` Evaluation snapshot | Engine | Pins definition versions, record revisions, group membership and evaluation time for one reproducible calculation. | “Same inputs” must include clock events, corrections and shared state. | A required version or snapshot boundary cannot be established. |
| 21 | `BB-EV-05` New capability request | Definition | Describes an unsupported behaviour, source evidence, failure of composition and formula, and acceptance tests for a reusable implementation. | Prevents unsupported engine semantics from being buried in participant-specific answers. | Required capability remains open until implemented, tested and approved. |

**Index count correction:** The tables contain **48 blocks**, distributed by area as **3, 3, 2, 2, 2, 2, 2, 4, 2, 3, 2, 1, 2, 1, 3, 2, 3, 2, 3, 1, 5**. These area counts sum to **50**. The authoritative total is **50 stable IDs**.

## B. Requirements that are combinations

All examples in this table are **TYPICAL**.

| Requirement that can look like its own block | Composition |
|---|---|
| Day 1, then every 28 days from randomization | Time reference + study-day mapping + typed duration + grid-based occurrence generator. |
| Every four weeks from the last actual visit | Actual time reference + occurrence selector + duration + previous-actual generator. A missing actual leaves the next target pending. |
| Earliest of two events | Entity selector + matching event times + history minimum. Define whether the first observed event suffices or both events must be known. |
| Symmetrical, asymmetric or one-sided window | Time reference + temporal arithmetic + interval. Use independently specified lower and upper offsets. |
| Visit allowed on two separate ranges, excluding holidays | Two intervals + allowed-time union + calendar-based exclusions. Retain both ranges where applicable. |
| Two-period crossover with washout | Recorded sequence assignment + track instances + transitions + actual last-dose anchor + minimum-gap check. |
| Alternating schedules or changing frequency by stage | Occurrence generator + index or track selector + stage-specific interval. Specify whether each new stage resets the grid. |
| Increase interval when a recorded assessment meets criteria | Fact or decision record + condition + rule application + targeted plan amendment. Bind the decision to its assessment so it does not prompt again at every later visit. |
| Hold one treatment component while another continues | Component selector + suspension + authorized release decision + resume policy. |
| Reduce one level, then prohibit re-escalation | Level ladder + decision or condition + prior level history + authorization gate where required + plan amendment. |
| Report within 24 hours of awareness | Awareness-time reference + 24 elapsed hours + task obligation + scheduled trigger. Delivery attempts and completion evidence remain separately traceable. |
| Contact up to three times, then stop on success | Task obligation + occurrence generator + delivery attempts + scoped count + success or count-based stop. |
| Fasting, prohibited medication or washout before dosing | Relevant facts + time interval + comparison + constraint check. Missing evidence produces an unresolved check. |
| Use a recent assessment for two visits | Evidence fulfillment against each requirement. Add appointment grouping only if the visits themselves may share an appointment. |
| Withdraw from treatment but retain safety follow-up | Decision record + treatment-track exit + targeted cancellation + independently active follow-up track and obligations. |
| Re-screen under a new screening identifier | New track instance + typed identifier + scope link to the same participant + new screening anchor. Preserve the earlier episode and its outcome. |
| Open a cohort after a sentinel group completes observation | Membership snapshot + history reduction + scheduled trigger + group evaluation + any required committee decision + track transition. |
| Close enrolment study-wide | Study-scoped fact + effective time + shared rule application + entry constraint. Existing participants continue under their applicable rules. |
| Apply an amendment only after re-consent | Versioned definition + consent fact + version assignment + authorization gate + effective-dated plan changes. |
| No event recorded within a specified period | Interval + scheduled trigger + scoped event count + evidence that observation is complete. Without that last condition, the result means only **no event recorded**. |

## C. Sources and limits of coverage

I used the **attached G1–G7 family catalogue**, its **66 G7.39 extension directions**, and the **attached v3 summary**, including the reported differences between schema support and runtime behaviour. The earlier PVS work provides design context for crossover periods, ophthalmology interval changes, repeated decision prompts, biopsy-linked imaging and subgroup-specific visits. I have not attributed any wording to those protocols or treated an earlier AI-generated schedule as protocol evidence.

The least-tested areas are **cross-study dependencies, concurrent cohort changes, adaptive allocation, external algorithm corrections, and migration of active participants between amendments**. These need source-level examples before claiming validated coverage. G7.39 is intentionally open-ended. Its acceptance criterion should be that the system either expresses the requirement faithfully or blocks approval with a precise explanation.

## D. What the original 20 areas miss

**Area 21 makes source evidence, unresolved requirements, formula review, reproducible evaluation and new-capability requests explicit.** These determine whether the AI’s extracted template can safely become executable.

Three implementation distinctions matter for MTB:

1. **Protocol extraction must track coverage as well as citations.** A citation explains a captured rule. A coverage checklist records whether the team reviewed each table, footnote, appendix and relevant narrative section, including unreadable or conflicting material.
2. **Schema support and engine support need separate acceptance results.** According to the supplied v3 summary, appointment grouping currently has no visible effect, procedure order is unchecked, and study-wide events do not propagate. A template using one of those behaviours should remain blocked until its runtime test passes.
3. **A corrected input can change the plan after real work has happened.** Recalculate affected future occurrences, preserve completed records, and surface discrepancies for review. This also prevents a correction or replay from sending the same notification twice.
