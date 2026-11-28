# ChatGPT reply: area 1 — Inputs

Reply to message 2 of [the building-blocks prompt](../../building-blocks-chatgpt-prompt-2026-11-27.md), as pasted by
the owner on 27 November 2026. It has not been reviewed yet. Its dated tests are ChatGPT's own and have not been
checked.

```json
[
  {
    "id": "BB-IN-01",
    "name": "Typed input",
    "area": "1 — Inputs",
    "layer": "definition",
    "meaning": "Defines the value a shared control or interface accepts. Processing preserves the input’s actual precision and source representation.",
    "parameters": [
      {
        "name": "valueSpec",
        "type": "type descriptor",
        "required": true,
        "allowed": "Boolean, integer, decimal, quantity, controlled code, text, date, time, timestamp, interval, reference, record, or list. Declare cardinality and field requiredness.",
        "ifUnstated": "Pending. What value shape and cardinality are required?"
      },
      {
        "name": "constraints",
        "type": "typed constraints",
        "required": true,
        "allowed": "Specify units, accepted codes, ranges and endpoint inclusion, and validation or conversion policy where applicable. Explicitly omit constraints that do not apply.",
        "ifUnstated": "Pending for any material missing constraint. What values or conversions are permitted?"
      },
      {
        "name": "precision",
        "type": "precision policy",
        "required": true,
        "allowed": "Enumerate accepted granularities for temporal or numeric data. Explicitly mark inapplicable for other types.",
        "ifUnstated": "Pending. What precision can be captured and what precision does each use require?"
      }
    ],
    "runtimeInputs": [
      {
        "input": "submitted value",
        "valueType": "as declared",
        "recordedBy": "delegated staff, participant, or authorized source system",
        "when": "at capture or import",
        "precision": "as declared and actually supplied",
        "canBeCorrected": true
      }
    ],
    "behaviour": [
      "Validate type and cardinality, then applicable units, allowed values, bounds, and precision. Preserve the original submission alongside any authorized conversion.",
      "Apply only explicit conversions and rounding. A missing value stays missing. An invalid value cannot serve as a validated operand.",
      "Return the validated typed value to the consumer. Scheduling arithmetic, endpoint rules, and booking belong to the consuming blocks."
    ],
    "edgeCases": {
      "inputMissing": "Expose the named missing field.",
      "inputArrivesLate": "Validate against the pinned schema and give the revision to dependent rules for replay.",
      "inputCorrected": "Revalidate the replacement and preserve the earlier revision.",
      "partialDateOrTime": "Accept only allowed granularity. A valid date-only field can still be insufficient for a timed rule.",
      "monthEndOrLeapDay": "Validate the civil date. Calendar shifts belong to BB-TIME-04.",
      "timeZoneOrDaylightSaving": "Keep the supplied offset or zone evidence. Resolve local-time ambiguity only under BB-CAL-01.",
      "holidayOrWeekend": "Capture the date as entered. The applicable scheduling rule checks working days.",
      "twoRulesTargetSameThing": "Publish one typed value. Resolve effect conflicts through BB-RUN-02.",
      "triggerHappensTwice": "The schema is reusable. Deduplicate source submissions by record identity."
    },
    "neverGuess": [
      "Units, code equivalence, rounding, or a missing clock time"
    ],
    "showsWhileWaiting": "Awaiting the named value, or a specific invalid-value or insufficient-precision message.",
    "examples": [
      {
        "source": "TYPICAL",
        "protocol": null,
        "text": "A collection date can be accepted at date precision even when a separate timed assessment requires a timestamp."
      }
    ],
    "testCases": [
      {
        "name": "Date input drives a target",
        "setup": "Accept a collection date. Target 3 calendar days after it using BB-TIME-04.",
        "inputs": "Collection date 2026-04-10.",
        "expected": "Target 2026-04-13 at date precision.",
        "working": "April 10 + 1 = April 11, + 2 = April 12, + 3 = April 13."
      },
      {
        "name": "Date-only input cannot drive an elapsed deadline",
        "setup": "Accept date-only awareness for capture. The report deadline uses 24 elapsed hours and needs an exact instant.",
        "inputs": "Awareness date 2026-04-10. The approved zone is Asia/Kolkata. No time supplied.",
        "expected": "Report obligation visible. Exact deadline pending.",
        "working": "If awareness were April 10 at 08:00, adding 24 hours gives April 11 at 08:00. If it were at 18:00, the result would be April 11 at 18:00. The input supports neither exact time."
      }
    ],
    "combinesWith": [
      "BB-IN-03",
      "BB-TIME-04",
      "BB-TASK-01"
    ],
    "composedExample": "Capture the collection date through BB-IN-01 and BB-IN-03, then derive the date-level follow-up target with BB-TIME-04.",
    "catalogueFamilies": [
      "G1.07",
      "G6.21",
      "G6.33"
    ],
    "openQuestions": [
      "Which device or participant-reported measurements need source units and instrument precision preserved?"
    ]
  },
  {
    "id": "BB-IN-02",
    "name": "Event schema",
    "area": "1 — Inputs",
    "layer": "definition",
    "meaning": "Defines a repeatable event, the fields attached to it, and what its timestamps mean. It also defines how records about that event are linked.",
    "parameters": [
      {
        "name": "eventTypeAndScope",
        "type": "identifier and scope reference",
        "required": true,
        "allowed": "Stable type plus an owning scope and any episode or component keys.",
        "ifUnstated": "Pending. What event is recorded and who owns it?"
      },
      {
        "name": "fieldsAndClocks",
        "type": "typed field and clock definitions",
        "required": true,
        "allowed": "Use typed fields with distinct clocks. Declare each applicable clock’s requiredness and precision.",
        "ifUnstated": "Pending. What fields apply and which clock controls each downstream rule?"
      },
      {
        "name": "identityAndLinks",
        "type": "correlation policy",
        "required": true,
        "allowed": "Stable source identity or approved match key, repeatability, and relationship cardinality.",
        "ifUnstated": "Pending. How are repeats distinguished and related records correlated?"
      }
    ],
    "runtimeInputs": [
      {
        "input": "event submission",
        "valueType": "structured event payload",
        "recordedBy": "delegated staff or authorized system",
        "when": "at occurrence, discovery, or receipt as specified",
        "precision": "per field and clock",
        "canBeCorrected": true
      }
    ],
    "behaviour": [
      "Validate each field using BB-IN-01 and resolve owning scope and occurrence identity.",
      "Bind each supplied timestamp to its declared role. Record-time metadata stays separate from protocol clocks.",
      "Send the identified event to recording. Rules subscribe to the explicitly referenced clock and event identity."
    ],
    "edgeCases": {
      "inputMissing": "Flag the missing field or clock role. A dependent rule can wait while the event is captured.",
      "inputArrivesLate": "Use the declared effective clock for timing and retain when the system learned of it.",
      "inputCorrected": "Revise the same occurrence if the source identifies it as a correction.",
      "partialDateOrTime": "A partial clock stays partial. A rule needing finer precision waits.",
      "monthEndOrLeapDay": "Preserve valid civil values and delegate date shifts.",
      "timeZoneOrDaylightSaving": "Require sufficient evidence to resolve a local instant under BB-CAL-01.",
      "holidayOrWeekend": "Accept event dates on any day unless a stated input constraint excludes them.",
      "twoRulesTargetSameThing": "Share the same event identity across rules. Resolve their effects separately.",
      "triggerHappensTwice": "Distinct correlation keys can identify two events with the same timestamp. Duplicate delivery of one event does not create another."
    },
    "neverGuess": [
      "Occurrence, awareness, and receipt being interchangeable",
      "Two same-day events being duplicates"
    ],
    "showsWhileWaiting": "Event captured with the missing field named, or event awaiting identity or verification.",
    "examples": [
      {
        "source": "TYPICAL",
        "protocol": null,
        "text": "A safety event can have different occurrence, awareness, and entry times."
      }
    ],
    "testCases": [
      {
        "name": "Awareness clock starts report timer",
        "setup": "The reporting rule uses awareness plus 24 elapsed hours. All times use UTC.",
        "inputs": "Occurrence 2026-05-04 08:00. Awareness 2026-05-04 11:15. Entry 2026-05-04 13:00.",
        "expected": "Report due 2026-05-05 11:15 UTC.",
        "working": "Select May 4 11:15 from the awareness field. Add 24 elapsed hours to reach May 5 11:15. The other clocks do not enter the calculation."
      },
      {
        "name": "Second event and duplicate delivery",
        "setup": "Each distinct event starts one task due 2 elapsed hours after occurrence. All times use UTC.",
        "inputs": "Event A at 2026-05-05 09:00 delivered twice under the same key. Event B at 2026-05-05 09:05 under a different key.",
        "expected": "Two tasks. A due 2026-05-05 11:00 UTC and B due 11:05 UTC.",
        "working": "A: 09:00 + 2 hours = 11:00. B: 09:05 + 2 hours = 11:05. The repeated A payload matches the same event and firing key, giving 1 + 1 = 2 tasks."
      }
    ],
    "combinesWith": [
      "BB-IN-01",
      "BB-IN-03",
      "BB-TRG-01",
      "BB-RUN-01",
      "BB-TASK-01"
    ],
    "composedExample": "Define awareness on the event schema, record it through BB-IN-03, then trigger one reporting obligation per event using the awareness clock.",
    "catalogueFamilies": [
      "G5.17",
      "G6.15",
      "G6.21"
    ],
    "openQuestions": [
      "Which clock starts each obligation and how are records reconciled when two systems describe the same event?"
    ]
  },
  {
    "id": "BB-IN-03",
    "name": "Recorded entry",
    "area": "1 — Inputs",
    "layer": "record",
    "meaning": "Captures a typed fact with identity, provenance, effective time, and the time it became available to the engine. It preserves a traceable history of accepted entries.",
    "parameters": [
      {
        "name": "recordBinding",
        "type": "schema and identity references",
        "required": true,
        "allowed": "Approved schema, owning scope, stable record identity, and matching key as applicable.",
        "ifUnstated": "Pending. What record does this entry describe and where does it belong?"
      },
      {
        "name": "provenancePolicy",
        "type": "source and acceptance policy",
        "required": true,
        "allowed": "Authorized actor or system, applicable verification state, timestamp roles, and rules for conflicting evidence.",
        "ifUnstated": "Pending. Which sources and statuses can activate downstream logic?"
      }
    ],
    "runtimeInputs": [
      {
        "input": "entry payload",
        "valueType": "typed value or event",
        "recordedBy": "authorized staff, participant, device, or source system",
        "when": "on entry or import",
        "precision": "as supplied and validated",
        "canBeCorrected": true
      },
      {
        "input": "transaction metadata",
        "valueType": "identity and timestamps",
        "recordedBy": "record service",
        "when": "when durably accepted",
        "precision": "timestamp plus stable transaction ordering",
        "canBeCorrected": false
      }
    ],
    "behaviour": [
      "Validate the payload and source, then store the accepted immutable revision with its effective time and recorded time.",
      "Treat the same source revision as idempotent when the payload matches. Flag a conflicting payload under the same source revision for reconciliation.",
      "Expose the effective revision as of the engine’s knowledge cutoff. Apply BB-REC-01 for a correction, preserving the superseded version."
    ],
    "edgeCases": {
      "inputMissing": "Show the missing record or field and its affected dependency.",
      "inputArrivesLate": "Re-evaluate using the declared effective time and retain when the entry arrived.",
      "inputCorrected": "Append an authorized revision. Preserve already executed work and prior evaluations.",
      "partialDateOrTime": "Preserve partial precision and let the dependency check whether it suffices.",
      "monthEndOrLeapDay": "Retain the recorded date and delegate shifts.",
      "timeZoneOrDaylightSaving": "Keep the source instant or local value with its available zone evidence.",
      "holidayOrWeekend": "Recording is independent of operational service hours.",
      "twoRulesTargetSameThing": "The entry remains common evidence. Resolve changes to the same target elsewhere.",
      "triggerHappensTwice": "Replay uses the same source identity and revision. Distinct events retain separate entries."
    },
    "neverGuess": [
      "An actual event from a booking",
      "A late entry’s effective time from its ingestion time",
      "Which source wins when evidence conflicts"
    ],
    "showsWhileWaiting": "Waiting for the named actual record, verification, or reconciliation. Any independently derived plan remains visible.",
    "examples": [
      {
        "source": "TYPICAL",
        "protocol": null,
        "text": "A device observation may be recorded days after the observation occurred."
      }
    ],
    "testCases": [
      {
        "name": "Late actual record",
        "setup": "Follow-up is due 2 calendar days after the actual event. Evaluate as of the entry date using date precision.",
        "inputs": "Actual event 2026-06-10. Entry accepted 2026-06-13. No fulfillment record.",
        "expected": "Target 2026-06-12. Show an elapsed target and flag review for missing fulfillment.",
        "working": "June 10 + 1 = June 11, + 2 = June 12. The engine learns of the event on June 13, which is one calendar day after the target. June 13 is not the anchor."
      },
      {
        "name": "Authorized correction changes a future target",
        "setup": "Target 7 calendar days after the recorded actual event.",
        "inputs": "Original effective date 2026-06-10. Authorized correction accepted 2026-06-12 changes the effective date to 2026-06-11.",
        "expected": "Previous target 2026-06-17 remains in history. Current target 2026-06-18.",
        "working": "June 10 + 7 = June 17 under the old revision. June 11 + 7 = June 18 under the corrected revision. The target moves by 1 day."
      }
    ],
    "combinesWith": [
      "BB-IN-02",
      "BB-REC-01",
      "BB-TIME-01",
      "BB-RUN-04"
    ],
    "composedExample": "Record actual completion using BB-IN-03. Use its effective timestamp as the next interval’s anchor with BB-TIME-01 and BB-TIME-04.",
    "catalogueFamilies": [
      "G6.03",
      "G6.06",
      "G6.33"
    ],
    "openQuestions": [
      "Which sources are authoritative for actual timestamps and which records need verification before use?"
    ]
  },
  {
    "id": "BB-IN-04",
    "name": "Authorized decision",
    "area": "1 — Inputs",
    "layer": "definition",
    "meaning": "Defines who can give a particular answer and how long it applies. The answer is a scoped record or externally issued outcome that dependent rules can reuse.",
    "parameters": [
      {
        "name": "authority",
        "type": "role and delegation policy",
        "required": true,
        "allowed": "Named authorized role or external authority and any signature or concurrence requirements.",
        "ifUnstated": "Pending. Who may decide and what evidence establishes authority?"
      },
      {
        "name": "decisionShape",
        "type": "answer and instance specification",
        "required": true,
        "allowed": "Allowed result codes, required evidence, scope, and decision instance key.",
        "ifUnstated": "Pending. What can be decided and which references share this answer?"
      },
      {
        "name": "validity",
        "type": "effective and expiry policy",
        "required": true,
        "allowed": "Explicit time or event boundaries, review triggers, and whether evidence changes invalidate the answer.",
        "ifUnstated": "Pending. When does the decision take effect and when must it be obtained again?"
      }
    ],
    "runtimeInputs": [
      {
        "input": "decision answer",
        "valueType": "controlled code or structured outcome",
        "recordedBy": "authorized decision-maker or verified external authority",
        "when": "at the applicable decision point",
        "precision": "effective date or timestamp as required",
        "canBeCorrected": true
      }
    ],
    "behaviour": [
      "Construct the decision key from the approved definition and scoped instance. Reuse the same open request wherever that key is referenced.",
      "Verify the answer, authority, applicability, and validity. Persist linked evidence and revisions with the decision.",
      "Release dependent actions only after applicable gates pass. Use the declared endpoint convention when testing validity."
    ],
    "edgeCases": {
      "inputMissing": "Request the decision once per instance and keep dependent actions pending.",
      "inputArrivesLate": "Apply the recorded effective scope under the replay policy and review affected work already performed.",
      "inputCorrected": "Recheck future gates against the authorized revision. Preserve prior decisions and actions.",
      "partialDateOrTime": "If exact expiry or ordering matters, insufficient precision leaves the gate pending.",
      "monthEndOrLeapDay": "Calendar-based validity uses BB-TIME-04 and the declared calendar policy.",
      "timeZoneOrDaylightSaving": "Compare instants using the bound zone and offset policy.",
      "holidayOrWeekend": "A holiday changes validity only if a stated convention applies.",
      "twoRulesTargetSameThing": "Both rules can consume the same valid answer. Resolve their writes through BB-RUN-02.",
      "triggerHappensTwice": "Reuse the valid answer for the same instance. A new episode or checkpoint requires a new answer only when the definition says so."
    },
    "neverGuess": [
      "Clinical judgment",
      "Authority from a job title alone",
      "A new decision instance from a new question display"
    ],
    "showsWhileWaiting": "Awaiting the authorized role’s answer, or a clear reason the existing answer cannot be used.",
    "examples": [
      {
        "source": "TYPICAL",
        "protocol": null,
        "text": "Two later checks can consume the same recorded review decision when the protocol defines a shared scope."
      }
    ],
    "testCases": [
      {
        "name": "Reuse one answer across two checks",
        "setup": "One answer per episode, valid for 14 elapsed days. Start inclusive and end exclusive. All times use UTC.",
        "inputs": "Approval 2026-07-02 09:00. Checks 2026-07-09 09:00 and 2026-07-15 09:00.",
        "expected": "Both checks use the existing approval. No repeat question.",
        "working": "July 2 09:00 + 14 × 24 hours = July 16 09:00. The checks are 7 and 13 days after approval, both below the 14-day boundary."
      },
      {
        "name": "Exclusive expiry boundary",
        "setup": "Same validity rule. A check requires a current authorized answer.",
        "inputs": "Approval 2026-07-02 09:00 UTC. Check 2026-07-16 09:00 UTC.",
        "expected": "Approval expired at the check. Affected action waits for a renewed decision.",
        "working": "July 2 09:00 + 336 hours = July 16 09:00. The check equals the exclusive end, so it is outside the valid interval."
      }
    ],
    "combinesWith": [
      "BB-IN-03",
      "BB-EXT-01",
      "BB-RUN-03",
      "BB-REC-01"
    ],
    "composedExample": "Have the designated role record a disposition via BB-IN-04. Bind it to the relevant episode and use BB-RUN-03 before applying the change.",
    "catalogueFamilies": [
      "G5.18",
      "G5.19",
      "G5.20"
    ],
    "openQuestions": [
      "Which decision references share an instance and which changes invalidate an existing approval?"
    ]
  },
  {
    "id": "BB-IN-05",
    "name": "Evidence state",
    "area": "1 — Inputs",
    "layer": "engine",
    "meaning": "Carries the state and provenance of a value alongside the value itself. This lets rules distinguish missing, unsettled, conflicting, invalid, and explicitly inapplicable evidence.",
    "parameters": [
      {
        "name": "stateMapping",
        "type": "source-status mapping",
        "required": true,
        "allowed": "Known, unknown, pending, indeterminate, conflicting, invalid, and inapplicable, with applicable source statuses and verification requirements.",
        "ifUnstated": "Pending. Which source statuses establish usable, unresolved, or invalid evidence?"
      },
      {
        "name": "usePolicy",
        "type": "consumer policy reference",
        "required": true,
        "allowed": "Explicit semantics for what the dependent rule may do when evidence is unresolved or inapplicable.",
        "ifUnstated": "Pending. Should this dependency wait, request review, or take a specified alternative path?"
      }
    ],
    "runtimeInputs": [
      {
        "input": "evidence and context",
        "valueType": "typed record, status, and applicability facts",
        "recordedBy": "authorized staff or source system",
        "when": "at capture, status change, or adjudication",
        "precision": "value and time precision as recorded",
        "canBeCorrected": true
      }
    ],
    "behaviour": [
      "Resolve applicable evidence as of BB-RUN-04. Preserve distinct source issues if more than one affects a dependency.",
      "Classify usable accepted evidence as known. Represent pending, unknown, indeterminate, conflicting, invalid, and inapplicable separately with reasons.",
      "Pass the state to the consumer. Convert to a decisive true or false only when the evidence and predicate warrant that result."
    ],
    "edgeCases": {
      "inputMissing": "Show unknown if no relevant value is recorded and pending if an expected input or verification is outstanding.",
      "inputArrivesLate": "Recompute from the new knowledge cutoff without changing previous outcomes.",
      "inputCorrected": "Reclassify the effective version and retain prior state with its reason.",
      "partialDateOrTime": "A partial field can be valid to capture and insufficient for a particular predicate.",
      "monthEndOrLeapDay": "No date conversion here. An invalid civil date remains invalid.",
      "timeZoneOrDaylightSaving": "An unresolved local instant stays insufficient for a consumer that needs an instant.",
      "holidayOrWeekend": "Closed service hours alone do not establish that an event did not occur.",
      "twoRulesTargetSameThing": "Consumers may handle the same evidence differently under explicit policies. Competing effects go to BB-RUN-02.",
      "triggerHappensTwice": "The same revision reproduces its state. A new observation or status can change the evidence."
    },
    "neverGuess": [
      "A negative finding from an absent feed",
      "Inapplicability from a blank field",
      "A winning result when equally authoritative sources conflict"
    ],
    "showsWhileWaiting": "Show the specific reason, such as awaiting final result, conflicting results, or time precision insufficient, and the affected rule or task.",
    "examples": [
      {
        "source": "TYPICAL",
        "protocol": null,
        "text": "A verified final negative result and a missing result may lead to different schedules."
      }
    ],
    "testCases": [
      {
        "name": "Final evidence qualifies before inclusive cutoff",
        "setup": "Standard visit can proceed if a final qualifying result is available from the 3 prior calendar days including the lower bound and excluding visit day.",
        "inputs": "Visit 2026-08-12. Verified qualifying result dated and received 2026-08-09.",
        "expected": "Evidence known and timing passes. Visit checkpoint clears.",
        "working": "August 12 − 3 days = August 9. Allowed dates are August 9, 10, and 11. August 9 equals the inclusive lower bound."
      },
      {
        "name": "Missing result becomes known after the visit cutoff",
        "setup": "Use the same date window. A result must also be available by the visit-day 09:00 UTC evaluation cutoff.",
        "inputs": "Visit cutoff 2026-08-12 09:00 UTC. Result collected 2026-08-10, final qualifying result received 2026-08-12 11:00 UTC.",
        "expected": "At 09:00 evidence pending and checkpoint unresolved. At 11:00 the result is known and prompts review of the affected visit.",
        "working": "August 12 − 3 = August 9. August 10 falls in August 9–11. Receipt at 11:00 is 2 hours after the 09:00 cutoff, so collection freshness alone cannot clear the earlier checkpoint."
      }
    ],
    "combinesWith": [
      "BB-IN-01",
      "BB-IN-03",
      "BB-VAL-02",
      "BB-CHK-01",
      "BB-RUN-04"
    ],
    "composedExample": "Use BB-IN-05 to separate a verified result from a pending result. Use BB-VAL-02 and BB-CHK-01 to clear the checkpoint only on qualifying evidence.",
    "catalogueFamilies": [
      "G5.01",
      "G5.03",
      "G5.30"
    ],
    "openQuestions": [
      "Which preliminary results are usable for which decisions, and who can resolve conflicting source evidence?"
    ]
  }
]
```

ChatGPT's closing note, as pasted (its first and last characters were cut off in the paste):

> hese five blocks remain separate. BB-IN-04 owns the decision definition and uses BB-IN-03 or BB-EXT-01 for the
> recorded answer. BB-IN-05 supplies evidence states to predicates and checkpoints. Examples and dated tests are
> synthetic, and their timings are test settings. The catalogue IDs are representative mappings. Protocol-specific
> acceptance of preliminary results, decision validity, and source reconciliation still require explicit
> definitions. Supersession, participant outcomes, and external intake get their own cards in areas 18–2
