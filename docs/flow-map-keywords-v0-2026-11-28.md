# Flow map keywords, version 0, and how new ones are created

> **Built (28 November 2026):** every keyword below runs in `backend/app/flowmap/`, as do the creation steps in
> section 12. The "Today" column describes kit and v3, not the flow map. Format and behaviour:
> [flow-map-design-2026-11-28.md](flow-map-design-2026-11-28.md).
>
> **Changed later the same day (owner's decision):**
> - step 4 ("Ask") is no longer a way to fill in a schedule value; questions are only for real doubts;
> - a failed formula or code tool is not used and does not fall back to a staff question; it blocks the map, or at
>   runtime the date waits and a clarification is listed;
> - a formula or code tool only has to be exactly right for its own protocol.
>
> The design document's section 7 is current; section 12 below is kept as first written.

28 November 2026. Draft for the owner's review, written by Claude Code from:
- the v3 schema;
- the kit model;
- the 10,942-entry schedule catalogue;
- the 27 November capability audit;
- ChatGPT's index ([building-blocks/chatgpt/01-index.md](building-blocks/chatgpt/01-index.md));
- the text of NCT01852942.

Each keyword is a piece the AI uses to draw a protocol's flow map. The ChatGPT replies to the
[v2 prompt](flow-map-pieces-chatgpt-prompt-v2-2026-11-28.md) will be checked against this list, and this list
against them, in phase 1 of the [plan](flow-map-pieces-chatgpt-prompt-2026-11-28.md). This document does not
authorize any implementation, deployment, data migration or paid API call.

**How to read the tables:**
- **Real example:** wording from NCT01852942 version 6.6, with its PDF page, found by searching the page text of
  the step-1 output. "None found" means our search of the text did not find it.
- **Today:** whether the kit engine (the live app) or the v3 engine already has it. This is a coarse summary from
  the audit and the schemas and is to be checked in phase 1.

## 1. Anchors: what a date is counted from

| Keyword | Meaning | Protocol wording that signals it | Real example (NCT01852942) | Today |
|---|---|---|---|---|
| `ANCHOR` | A named reference date that other dates count from | "Day 1 is the day of first dose", "after randomization", "from enrolment" | "at baseline and 12 and 30 months after initiation of losartan or placebo" (p. 15) | Kit, v3 |
| `ANCHOR-ACTUAL` / `ANCHOR-PLANNED` | Whether to count from the date it really happened or the date it was planned | "after the last dose", "from the actual visit date" | None found | v3. Kit falls back to the planned date (catalogue G6.04.01) |
| `ANCHOR-FIRST-OF` / `ANCHOR-LAST-OF` | The earliest or latest of several dates | "whichever occurs first", "the later of" | None found (the one "whichever" on p. 44 is not about dates) | v3. Kit only through a formula |
| `ANCHOR-PREVIOUS` | The previous visit's actual date | "4 weeks after the previous visit", "from the last assessment" | None found | Kit, v3 |
| `ANCHOR-EVENT` | The date of an event; an event can have several dates (onset, awareness, confirmed) | "within 24 hours of becoming aware", "after discharge", "from onset" | "They will remain in the MCRU for 4 hours after procedures" (p. 27) | v3 (several dates per event). Kit (one date per event) |
| `ANCHOR-STUDY` | A study-level date that is not about one participant | "after the first subject is enrolled", "after enrolment closes" | "follow up of all subjects 44 months after the first subject is enrolled" (p. 10) | v3 |
| `STUDY-DAY` | How days are numbered: Day 0 or Day 1, and whether there is a Day 0 | "Day −7 to Day −1", "Day 0 (baseline)" | "telephone at day 7", "Day 14 Visit" (p. 27) | Kit, v3 |
| `CLOCK-TIME` | A time of day, or a time relative to a dose | "pre-dose", "2 hours post-dose", "check in 12 h before" | "one additional blood draw at 24 hours after drug administration" (p. 28) | v3. Kit partly (check-in and dose times) |

## 2. Offsets: how far from the anchor

| Keyword | Meaning | Protocol wording that signals it | Real example | Today |
|---|---|---|---|---|
| `OFFSET-DAYS` | Calendar days or weeks | "Day 14", "Week 4", "7 days after" | "contact the subject by telephone at day 7" (p. 27) | Kit, v3 |
| `OFFSET-MONTHS` | Months or years as the protocol defines them: calendar months, or a stated number of days per month. The month-end rule comes from the protocol | "Month 12", "every 3 months", "annually" | "12 and 30 months after study enrollment" (p. 10) | Kit (month handler), v3 |
| `OFFSET-ELAPSED` | Exact hours or minutes | "4 hours after", "30 minutes post-dose" | "monitored after biopsy procedures for at least 4 hours" (p. 25) | v3. Kit partly |
| `OFFSET-BUSINESS` | Working days, as the protocol or the site defines them. Holidays are skipped only if the protocol says so | "within 3 business days", "next working day" | None found | Kit (handler), v3 |
| `OFFSET-COMPUTED` | A length worked out from recorded values | "10% of the interval", "interval by clearance category" | None found | v3 |
| `COUNTED-DAYS` | Count only days that qualify, e.g. days on treatment | "after 28 days of dosing", "treatment days" | None found | v3 |

## 3. Windows: the allowed range

| Keyword | Meaning | Protocol wording that signals it | Real example | Today |
|---|---|---|---|---|
| `WINDOW` | Target ± days, or −a/+b days | "±3 days", "(−2/+5)", "window" | **None found.** The text has no ± sign and never uses the word "window", so every visit window is PENDING with the reviewer question "What window applies to each visit?" | Kit, v3 |
| `WINDOW-ONE-SIDED` | Only a latest or only an earliest limit | "no later than", "at least N days before", "up to" | "an “enroll by date” will be designated that is no more than 60 days from the screen date" (p. 27) | Kit, v3 |
| `LOOKBACK` | A result or event counts only if it is recent enough | "within 60 days prior to", "labs no older than" | "AST and/or ALT > 3 times the upper limit of normal within 60 days of study enrollment" (p. 19); "labs are no more than 60 days old at the time of randomization" (p. 27) | Kit (reuse within N days), v3 (validity) |
| `WINDOW-BETWEEN` | Bounds measured from two different events | "after surgery and before Cycle 2" | None found | v3 |
| `MIN-GAP` | At least N between two steps (washout, observation) | "at least 72 hours apart", "washout of 14 days" | "for at least 4 hours by study staff" (p. 25) | Kit, v3 |
| `ALLOWED-TIMES` | Several allowed ranges, excluded periods or clock hours | "Days 1–3 or 8–10", "not on weekends", "before 10 AM" | None found | v3 |
| `DEADLINE` | A task must be done by a time | "report within 24 hours", "submit within 3 days" | "Table: Expedited Reporting to IRB, DSMB and DAIDS … Timeframe" (p. 37) | v3 engine only; nothing in the app |

## 4. Repeats: series and recurrence

| Keyword | Meaning | Protocol wording that signals it | Real example | Today |
|---|---|---|---|---|
| `SERIES` | A fixed list of offsets | "Months 3, 6, 9 and 12", "Days 1, 8, 15" | "Months 3, 6, 9, 15, 18, 21 and 27 Visits" (p. 28) | Kit, v3 |
| `REPEAT-EVERY` | Every N, with a count, an "until" or no end | "every 12 weeks", "quarterly", "once daily" | "Blood will be collected at least quarterly throughout the study" (p. 10) | Kit, v3 |
| `REPEAT-BASIS` | Count each repeat from the fixed grid or from the previous actual date | "every 4 weeks from the previous visit" vs "Weeks 4, 8, 12" | None found | Kit, v3 |
| `REPEAT-STAGES` | The frequency changes over time | "weekly for 4 weeks, then monthly" | None found | Kit, v3 |
| `REPEAT-UNTIL` | Repeat until an event or condition | "until progression", "until resolution" | "they will be followed until resolution of the issue or until their condition is stable" (p. 29) | Kit, v3 |
| `OCCURRENCE-OVERRIDE` | One occurrence differs: the first, the last, every nth | "Cycle 1 only", "every 4th cycle", "except at Week 12" | None found | Kit, v3 |
| `ALIGN` | Snap to a weekday, a first weekday of the month, or avoid holidays | "on a Monday", "first Tuesday of each month" | None found | Kit (weekday handler), v3 |

## 5. Steps: the boxes on the map

| Keyword | Meaning | Protocol wording that signals it | Real example | Today |
|---|---|---|---|---|
| `VISIT` | An in-person visit | "Visit", "the subject will be seen" | "Day 14 Visit … Subjects will be seen at day 14 for clinical assessment" (p. 27) | Kit, v3 |
| `CONTACT` | A call, message or remote contact, with an optional attempt limit | "telephone contact", "call", "up to 3 attempts" | "A member of the study team will contact the subject by telephone at day 7" (p. 27) | Kit, v3 |
| `PROCEDURE` | An assessment or procedure inside a visit | "biopsy", "MRI", "ECG", "physical exam" | "repeat inguinal LN biopsy and colonoscopy" (p. 29) | Kit, v3 |
| `SAMPLE` | A sample collection, often timed | "PK sample", "blood draw" | "an intensive blood pharmacokinetic (PK) study" (p. 10) | v3. Kit as a procedure |
| `DOSE` | A dose, administration or vaccination | "administer", "vaccination", "infusion" | "Losartan 100 mg daily (starting at 50 mg …)" (p. 10) | Kit, v3 |
| `DISPENSE` | Drug dispensed, returned or collected | "dispense", "return unused drug" | "designated study staff will collect the drug from the subject" (p. 21) | v3 |
| `TASK` | Staff work with a deadline (reporting, documentation) | "report to", "submit", "document within" | "Expedited Adverse Event (EAE) Reporting to DAIDS" (contents, p. 6; section on p. 36) | v3 engine only; nothing in the app |
| `NOTIFY` | Someone must be told | "notify the sponsor", "inform the IRB" | "Expedited Reporting to IRB, DSMB and DAIDS" (p. 37) | Neither |
| `CHECK` | Something must be true before a step can happen: a restriction or a re-check | "prohibited", "not permitted", "must be confirmed before" | "The following drugs are not permitted…" (p. 22); "will not be randomized until lab results have been reviewed" (p. 27) | Neither (shown as text only) |
| `DECISION` | A box where staff decide; it is drawn with an `ASK` | "at the discretion of the investigator", "the investigator will determine" | "may also be stopped at the discretion of the site investigator" (p. 28) | Kit, v3 |
| `END` | End of treatment or end of participation, saying what continues | "discontinue", "withdraw", "off-study", "remain in follow-up" | "If a subject withdraws after an adverse event (AE), they will be followed until resolution" (p. 29) | Kit, v3 |

## 6. Lanes: containers that run over time

| Keyword | Meaning | Protocol wording that signals it | Real example | Today |
|---|---|---|---|---|
| `ARM` | A treatment group | "randomized 1:1 to", "Arm A" | "randomized 1:1 to daily losartan or placebo for 30 months" (p. 10) | Kit, v3 |
| `PERIOD` | A phase: screening, treatment, follow-up, extension | "Screening Period", "Treatment Phase" | "Screening", "Baseline Visit" (contents, p. 5) | Kit, v3 |
| `CYCLE` | A repeating block with its own day numbering | "21-day cycle", "Cycle 2 Day 8" | None found | Kit, v3 |
| `EPISODE` | A repeat of a lane: re-screening, re-treatment | "may be re-screened once", "second course" | None found | v3 |
| `PARALLEL` | Lanes that run at the same time | "in addition", "concurrently", "safety follow-up continues" | "Blood will be collected at least quarterly throughout the study" (p. 10), alongside the visit series | v3. Kit partly |
| `COHORT` / `SUBSTUDY` | A subgroup with its own schedule | "MRI substudy", "Cohort 2", "controls" | "For the five additional controls: Stribild … and Prezista" (p. 10) | v3. Kit partly |
| `SEQUENCE` | A crossover order | "AB/BA", "Period 1 then Period 2" | None found | Kit, v3 |

## 7. Arrows: what leads to what

| Keyword | Meaning | Protocol wording that signals it | Real example | Today |
|---|---|---|---|---|
| `NEXT` | One step after another | "followed by", "then", "after" | "Following procedures, subjects will be randomized" (p. 27) | Kit, v3 |
| `BRANCH` | If … else | "if", "in the event", "should" | "will increase to 100mg daily at this Day 14 visit … if all of the following criteria are met" (p. 27) | Kit, v3 |
| `FORK` / `JOIN` | Start lanes in parallel; paths merge again | "in addition", "both groups then" | None found | v3 |
| `ADD` | An event adds steps | "additional visits", "unscheduled visit", "repeat test" | "Additional visits will be scheduled as needed to follow up AEs" (p. 29) | Kit, v3 |
| `STOP` | Cancel steps or a whole lane | "stop", "discontinue", "no further" | "study medication should be stopped" (p. 28) | Kit, v3 |
| `PAUSE` / `RESUME` | Hold, then resume with a stated policy for what was missed | "hold", "interrupt", "resume", "restart" | "If signs and symptoms resolve after 2 weeks, then the participant may resume or increase dose" (p. 28) | v3. Kit (resumes only at a date) |
| `SUBSTITUTE` | Do something else instead | "instead of", "replaced by", "by telephone if unable" | None found | v3 |
| `MOVE` | Shift a planned step | "reschedule", "delay by" | None found | v3 |
| `CHANGE-INTERVAL` | The frequency changes after a result | "extend the interval by 2 weeks", "treat and extend" | None found | Kit (adaptive), v3 |
| `SWITCH` | Move to another lane or arm | "cross over to", "switch to rescue" | None found | v3. Kit partly |
| `RE-ENTER` | Start a lane again | "re-screen", "re-enrol", "re-treat" | None found. The nearest case is a lab redraw, which is `LOOKBACK` + `ADD`: "If more than 60 days passes between “Screen” and randomization, a comprehensive chemistry panel will be redrawn" (p. 27) | v3 |
| `DOSE-STEP` | Move up or down a dose level | "reduce to", "escalate to", "one level lower" | "decreased (i.e., from 100mg to 50mg) or stopped (if taking 50mg daily)" (p. 28) | Kit, v3 |
| `ORDER` | A must happen before B inside a visit | "prior to", "after the biopsy", "before dosing" | "avoid eating or drinking anything for four hours prior to the procedure" (p. 24) | Neither checks it |
| `SET-ANCHOR` | An event sets or replaces a reference date | "Day 1 restarts at", "becomes the new baseline" | None found | Kit, v3 |
| `STUDY-WIDE` | One event changes many participants | "halting rules", "enrolment will be closed", "the study will be stopped" | "9.7 Halting and Stopping Rules … Halting Rules for the Protocol" (p. 39) | Neither, fully. Kit partly (study events) |

## 8. Conditions the program works out

| Keyword | Meaning | Protocol wording that signals it | Real example | Today |
|---|---|---|---|---|
| `COMPARE` | A value against a threshold, with its unit | "≥ 90 mmHg", "> 5.0", "grade 3 or higher" | "a) Systolic blood pressure (BP) ≥90 mmHg b) Potassium ≤5.0 mmol/L" (p. 27) | Kit, v3 |
| `ALL` / `ANY` / `NOT` / `K-OF-N` | Combine conditions | "all of the following", "any of", "at least two of" | "if all of the following criteria are met: a) … b) … c) …" (p. 27) | Kit (all, any, not), v3 (also k of n) |
| `TIMES-NORMAL` | A multiple of the normal limit | "> 3 × ULN", "2 times the upper limit" | "AST and/or ALT > 3 times the upper limit of normal" (p. 19) | v3. Kit partly |
| `COUNT-IN-PERIOD` | How many times something happened over a period | "at least two measures over 6 months", "no more than one" | "(VL) < 50 copies/mL for at least two measures over the 6 months prior to study enrollment" (p. 19) | v3 |
| `IN-A-ROW` / `SUSTAINED` | Several times in a row, or true for a whole period | "2 consecutive", "persistent", "for 4 weeks" | "If a grade 2 rash is persistent…" (p. 28). "Persistent" is undefined, so it is PENDING | v3 |
| `CHANGE-FROM-BASELINE` | Change compared with the baseline value | "50% increase from baseline" | None found | Kit, v3 |
| `WITHIN-PERIOD` | Something happened, or did not, within a period | "resolves within 2 weeks", "no event within 30 days" | "If signs and symptoms resolve after 2 weeks…" (p. 28) | v3 (absence decided late) |
| `STEP-STATUS` | Done, missed, not done or not applicable | "missed visit", "if not completed" | None found | Kit, v3 |
| `VALUE-STATE` | A value is still pending, unknown or conflicting | "once results are available", "pending results" | "(i.e., once lab results return)" (p. 27) | v3 |

## 9. Asks: answered by an authorized person

| Keyword | Meaning | Protocol wording that signals it | Real example | Today |
|---|---|---|---|---|
| `ASK-JUDGMENT` | Clinical judgment | "at the investigator's discretion", "if clinically indicated" | "At the principle investigator's discretion if not a suitable surgical candidate" (p. 19) | Kit, v3 |
| `ASK-CLASSIFY` | Staff classify something: related, serious, grade | "determined to be related", "deemed serious" | "determined NOT to be related to study medication" (p. 28) | Kit (number answers can't be entered on events), v3 |
| `ASK-PARTICIPANT` | The participant's choice or consent | "if the subject is willing", "with consent" | "they will be made if the subject is willing" (p. 25) | Kit, v3 |
| `ASK-COMMITTEE` | A sponsor, DSMB or committee decision | "DSMB will decide", "sponsor approval" | "Decisions to hold ad hoc meetings will be made by the DSMB Chair" (p. 41) | v3. Kit (study-event confirmation) |
| `ASK-CONFIRM` | Staff confirm something was checked | "after review", "confirmed by" | "until lab results have been reviewed and found to be within limits" (p. 27) | Kit, v3 |

## 10. Inputs and records

| Keyword | Meaning | Real example | Today |
|---|---|---|---|
| `INPUT-VALUE` | A number with a unit, a choice, yes/no, text or a date | Blood pressure, potassium, eGFR (p. 27) | Kit, v3 |
| `INPUT-EVENT` | An event with fields and several dates: onset, awareness, resolved, grade, related, serious | Adverse event, pregnancy (pp. 29, 36) | v3. Kit (no numeric event answers) |
| `INPUT-EXTERNAL` | A result from outside, such as the randomized arm or a central lab | "randomized 1:1" (p. 10) | Kit, v3 |
| `RECORD-STATUS` | Done, missed, not done or not applicable, with the actual date and a reason | Missed visit | Kit, v3 |
| `RECORD-CORRECTION` | A correction that keeps the original entry | — | v3 (kit overwrites) |
| `RECORD-VERSION` | Which protocol version and consent version a participant follows | "Protocol Version 6.6" (p. 1) | Kit, v3 |
| `RECORD-BOOKING` | The booked appointment, kept apart from the planned date and the actual date | — | v3 |

## 11. Rule behaviour

| Keyword | Meaning | Protocol wording that signals it | Real example | Today |
|---|---|---|---|---|
| `APPLIES-TO` | Who a rule is for | "women of childbearing potential", "HIV-infected subjects only" | "In women of childbearing age…" (p. 19) | Kit, v3 |
| `REPEATS` | A rule applies once, once per episode or every time | "each time", "the first occurrence", "only once" | None found | Kit, v3 |
| `PRECEDENCE` | Which rule wins when two apply | "takes precedence", "unless" | None found | v3 (orders the rules only; both still act) |
| `NEEDS-APPROVAL` | An action waits for someone's approval | "with sponsor approval", "after medical monitor review" | None found | v3 |
| `PENDING` | Any value the protocol does not state. It becomes a reviewer question and is never guessed | (absence of wording) | Visit windows (see `WINDOW`), "persistent" (see `IN-A-ROW`) | Kit, v3 |

**Count:** 87 keywords across 11 groups. Some are paired, such as `PAUSE` / `RESUME`.

## 12. Creating new keywords at runtime

**At runtime** means while the system is reading a protocol, or when an event happens that no keyword covers. It
creates a new keyword without a developer and without redeploying the app. The 5 steps, in order:

| # | Step | What the AI produces | What the program checks | Who checks it |
|---|---|---|---|---|
| 1 | **Reuse** | Matches the wording to an existing keyword by its signals and meaning | That the parameters fit the keyword | The reviewer with the map, or staff at the event |
| 2 | **Combine** | A new named keyword built from existing ones, e.g. `WASHOUT` = `MIN-GAP` between the last dose of Period 1 and the first dose of Period 2, plus a `CHECK` | Its tests run on the existing keywords | The reviewer with the map, or staff at the event |
| 3 | **Formula** | A formula in the safe formula language, e.g. `COUNTED-DAYS` of days with a dose recorded, until 28 | The formula is valid, reads only declared inputs, and passes its tests; Python does the arithmetic | The reviewer with the map, or staff at the event |
| 4 | **Ask** | An `ASK` keyword: question text, answer type, who answers, when, how long the answer is valid | It names a role, an answer type and what happens while unanswered | The reviewer with the map, or staff at the event |
| 5 | **Code tool** | A small Python tool with a fixed shape, plus tests from a separate request that has not seen the code | Sandbox (below); all tests pass | As above; a developer before it goes into the shared library |

**The step 5 code tool:**
- **Fixed shape:** `def compute(inputs: dict, as_of: date) -> result`. The result is a date or time, a yes/no, a
  set of occurrences or a length.
- **Allowed modules:** `datetime`, `calendar`, `zoneinfo`, `math` and our date helpers only.
- **The sandbox:**
  - nothing else may be imported;
  - no files, network, database, clock reading or randomness;
  - it runs in a separate process with time and memory limits;
  - code that breaks these rules is refused before it runs.
- **Tests:** a separate AI request writes them from the protocol quote without seeing the code. The tool must pass
  both its own tests and these.
- **Failures:** the AI gets the failures and tries again, up to a limit. After that the part stays blocked, with
  the quote and the reason.
- **Approval:**
  - it is used at once for this protocol, checked as described in "No waiting" below;
  - it is marked "AI-written code";
  - a developer reviews it before it joins the shared library for all protocols.
- **This reverses kit's rule that generated code never runs,** so it needs your explicit approval when it is built.

**No waiting** (owner's decision, 28 November 2026: a new keyword is made to be used in that case, at once).
- **While a protocol is being read:** new keywords are approved with the map, in the review the protocol needs
  anyway before its first patient. No patient sees an unchecked keyword, and nobody waits any longer than for
  that review.
- **During the study, for an unexpected event:**
  - the new keyword is used at once for that case;
  - staff see the result immediately, marked "new rule" with its page quote;
  - they confirm it with one tap while recording the event. That tap is the check; there is no queue in front of
    the patient;
  - whether it joins the shared library for other protocols is decided later, in the background.
- **If a code tool fails its tests,** it is not used, because its answer would be wrong. The step becomes an `ASK`
  at once, so staff still get a question to answer instead of "waiting for review".
- **The principle:** every step always has either a date or a question for someone, right now.

**Rules for every new keyword:**
- **Recorded in full.** Every new keyword has:
  - a name, kind and plain meaning;
  - protocol signals;
  - the page quote that needed it;
  - parameters, each with the reviewer question to ask if the value is unstated;
  - how it is computed (combination, formula, ask or code);
  - tests;
  - a version, who approved it, and which protocols use it.
- **Versioned.** Changing a keyword creates a new version. Protocols already running keep the version they were
  approved with, and every saved protocol is re-checked against the new version.
- **Promoted when it proves useful.** Keywords created in several protocols are shown to a developer, who may turn
  them into built-in keywords.

## 13. Example: the owner's kit snippet rewritten as a flow map

The owner's example in today's kit format:
- a follow-up call every 84 days after the safety visit, counted from the previous call, with no end;
- the calls stop if the participant withdraws permission for contact.

The same thing as a flow map:

```json
{
  "lanes": [
    {"id": "ltfu", "kind": "PERIOD", "name": "Long-term follow-up",
     "start": {"kind": "ANCHOR-ACTUAL", "step": "safety_visit"},
     "source": {"quote": "…", "page": 0}}
  ],
  "steps": [
    {"id": "fu_call", "kind": "CONTACT", "lane": "ltfu", "name": "Follow-up call", "modality": "phone",
     "timing": {
       "anchor": {"kind": "ANCHOR-LANE-START", "lane": "ltfu"},
       "offset": {"kind": "OFFSET-DAYS", "days": 84},
       "window": {"kind": "WINDOW", "pending": "Q1"},
       "repeat": {"kind": "REPEAT-EVERY", "basis": "previous_actual", "until": {"pending": "Q2"}, "showAhead": 6}
     },
     "source": {"quote": "Make the first call…", "page": 0}}
  ],
  "inputs": [
    {"id": "contact_withdrawn", "kind": "INPUT-EVENT",
     "name": "Participant withdraws permission for follow-up contact",
     "dates": ["effective"], "recordedBy": ["crc", "pi"], "repeatable": false,
     "source": {"quote": "…", "page": 0}}
  ],
  "arrows": [
    {"id": "a_stop_calls", "kind": "STOP", "from": {"input": "contact_withdrawn"}, "to": {"step": "fu_call"},
     "sameDay": "cancel",
     "effect": "No further follow-up calls",
     "source": {"quote": "…", "page": 0}}
  ],
  "questions": [
    {"id": "Q1", "for": "reviewer", "affects": "fu_call window only; the call still gets its target date",
     "text": "The protocol states no window for the follow-up call. What window applies?"},
    {"id": "Q2", "for": "reviewer", "affects": "the end of the call series; 6 calls are shown ahead meanwhile",
     "text": "When do follow-up calls stop if contact is never withdrawn: end of study, death, or a fixed number?"}
  ]
}
```

`"page": 0` and `"quote": "…"` stand in for the real values, which every lane, step, input and arrow must carry.
The checker refuses a missing quote or page.

The runnable version, which also defines the safety visit, is
`backend/app/flowmap/examples/followup_calls.map.json`. It is followed in `backend/tests/test_flowmap.py`, and the
format is in [flow-map-design-2026-11-28.md](flow-map-design-2026-11-28.md).

How the review screen would draw it:

```
[Safety visit] ──done──► ┌── Long-term follow-up ─────────────────────────────────┐
                         │  (Follow-up call, phone)                               │
                         │   +84 days from the previous call's actual date        │
                         │   window: ? not stated (Q1)   end: ? not stated (Q2)   │
                         │        └── repeat ──┘                                  │
                         └───────────────────────────▲────────────────────────────┘
<Contact withdrawn> ── STOP all future calls ────────┘
```

**What makes it more robust than the kit version:**

| Kit snippet | Flow map | Why it matters |
|---|---|---|
| `"window_before": null` | `{"kind": "WINDOW", "pending": "Q1"}` or `{"kind": "WINDOW", "none": true}` | `null` cannot tell "no window" from "not stated". Here "not stated" becomes a reviewer question, and the date still shows |
| `"follows": "safety"` | The lane starts at the `ANCHOR-ACTUAL` of `safety_visit`; each call counts from the previous call's actual date (`basis: previous_actual`) | Says whether to count from the planned or the actual date, which is the kit gap in catalogue G6.04.01 |
| `"open_ended": true, "count": null` | `until: pending Q2`, `showAhead: 6` | An unstated end is asked, not assumed. Staff still see the next 6 calls |
| A rule pointing at an event | An arrow with `from`, `to` and `targets` | Arrows are what the flowchart draws, and the checker can find dead ends, unreachable steps and loops with no end |
| `"page": null` allowed | A quote and page required everywhere | Every box and arrow can be checked against the protocol |
| An event with no recorder | An input with `recordedBy` and `dates` | The app can build the input screen from it, and knows which date of the event counts |

## What to decide

1. Are the 11 groups and 87 keywords the right starting set? Should any be added, merged or removed?
2. Is the 5-step creation order right? Are step 5's safeguards enough?
3. Should the ChatGPT replies still be collected to cross-check this list (recommended), or is this list enough to
   start the design?
