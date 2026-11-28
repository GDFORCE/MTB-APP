# Flow map: the plan, and one ChatGPT prompt for the piece library

28 November 2026. This replaces messages 2–6 of
[building-blocks-chatgpt-prompt-2026-11-27.md](building-blocks-chatgpt-prompt-2026-11-27.md). Message 1 (the index)
and the area 1 (Inputs) reply stay, and the prompt below reuses them. This document does not authorize any
implementation, deployment, data migration or paid API call.

## The plan

**Goal:** a protocol PDF goes in; every participant gets the correct flow (what happens next, what happens if X) and
correct dates. The result must be deterministic and traceable to page quotes. Nothing is guessed, and clinical
judgment stays with staff.

**How it works:**
1. An AI reads the protocol once and draws its full flow map:
   - steps: visits, procedures, doses, tasks, checks;
   - arrows: next, if X then, instead of, stop, repeat;
   - parallel lanes;
   - a page quote on everything.
2. A person reviews the map as a flowchart and approves it.
3. A small deterministic program follows the approved map for each participant as staff record events.
4. Python (`datetime`, `calendar`, `zoneinfo`) does all date and time arithmetic.
5. Conditions on arrows are either computed from recorded values or asked: a question an authorized staff member
   answers.
6. The map is built from a library of pieces. When a piece is missing, the AI tries these in order:
   1. reuse a piece from the library;
   2. combine existing pieces;
   3. write a formula in a safe formula language;
   4. ask staff a question;
   5. write a sandboxed code function with independent tests, approved by a person.

| Phase | What | Cost and approval |
|---|---|---|
| 0. Library (now) | The owner runs the prompt below in ChatGPT and saves the replies under `docs/building-blocks/chatgpt/` | No project cost |
| 1. Review and design | See below | No paid calls; the owner approves the design |
| 2. Core build | See below | No paid calls |
| 3. Protocol → map | See below | Paid calls: approval and OpenAI credit |
| 4. Code-writing backup (option 5) | See below | Approval: it reverses the "no generated code runs" rule |
| 5. Connect to the app | See below | Approval: it changes production |
| 6. Runtime helper | An unexpected event gets an AI suggestion with quotes; staff decide; the map is updated through review | Approval |

**Phase 1, review and design.** Claude Code:
- checks every test case with Python;
- merges duplicate pieces;
- compares the library with:
  - v3;
  - the 10,942-entry catalogue;
  - the NCT01852942 requirement map;
- writes the design, which covers:
  - the map format;
  - the piece library;
  - the five-option creation order;
  - the formula language;
  - the code sandbox;
  - the map follower;
  - the review screen.

**Phase 2, core build:**
- the map schema;
- the Python timing module;
- the versioned piece library;
- the formula language in Python (starting from calc v1);
- the map follower;
- the tests:
  - every card's test cases become automated tests;
  - a catalogue test set with at least one concrete case per family (192);
- reused parts:
  - the step-1 PDF reader;
  - the v3 timing logic, where it fits;
  - the rulegen grouping, checks and correction loop.

**Phase 3, protocol → map:**
- Finish the NCT01852942 inventory (about $0.25).
- The AI turns the condition list into a map, using options 1–4.
- The program checks that:
  - every condition is used or explained;
  - every quote is on its page;
  - every new piece passes its tests;
  - no step is a dead end or unreachable;
  - every input can be recorded;
  - every question names the role who answers it.
- A flowchart review screen, then approval.
- Run on NCT01852942 first, then on S-103 to compare with today's result.

**Phase 4, code-writing backup (option 5):**
- a sandbox: no internet, files or database; only allowed modules; time and memory limits;
- tests written by a separate request that has not seen the code;
- the code is used in one protocol only until a developer has reviewed it.

**Phase 5, connect to the app:**
- generic input screens, one per input type and per question kind;
- participant records stored;
- schedules and tasks shown to staff and patients;
- reminders and notifications;
- new trials behind a switch; kit trials unchanged.

**Unchanged throughout:**
- the kit app and current trials;
- S-103;
- no paid calls, deployment or migration without approval.

> **The prompt below is superseded** by
> [flow-map-pieces-chatgpt-prompt-v2-2026-11-28.md](flow-map-pieces-chatgpt-prompt-v2-2026-11-28.md). ChatGPT's
> index reply designed engine internals rather than flow-map pieces. The plan above is still current; the prompt
> is kept for reference.

## How to use the prompt

1. Paste the whole prompt below into the same ChatGPT chat as the earlier index and area 1 reply.
2. Each time a reply ends with `CONTINUE NEEDED`, send `continue`.
3. Save every reply under `docs/building-blocks/chatgpt/` in order (`10-index.md`, `11-cards-A.md`, ...), or paste it
   to Claude Code to save.
4. If, at step 6, ChatGPT no longer has the catalogue family list, paste Appendix B of
   [the earlier prompt](building-blocks-chatgpt-prompt-2026-11-27.md#appendix-b-the-catalogues-level-2-families).

## The prompt (send as one message)

```text
NEW DIRECTION. This replaces the area-by-area plan we started. Keep the index and the area 1 (Inputs) cards you
already gave me; reuse them where they fit and say what changes.

WHAT WE ARE BUILDING
A clinical-trial scheduling system that works for any protocol:
1. An AI reads a protocol once and draws its full FLOW MAP: every step (visits, procedures, doses, tasks, checks),
   every arrow (what comes next, what happens if X), every path, loop and parallel lane, with a page quote on each
   step and arrow.
2. A person reviews the map as a flowchart and approves it.
3. A small deterministic program follows the approved map for each participant as staff record what happens.
   All date and time arithmetic is done by Python (datetime, calendar, zoneinfo). The map never does arithmetic
   itself; it only states the timing.
4. Conditions on arrows are either COMPUTED from recorded values, or ASKED: a question that an authorized staff
   member answers. Clinical judgment is always asked, never computed.
5. The map is built from a LIBRARY OF PIECES. When the AI needs a piece the library lacks, it tries in this order:
   reuse an existing piece; combine existing pieces into a new named piece; write a formula in a small safe formula
   language; turn it into a staff question; and only as a last resort write a small sandboxed code function with
   independent tests, approved by a person.

YOUR JOB
Give me the complete starting library: every generic piece needed to draw the flow map and the timing of any
protocol you have seen, plus the formats for creating new pieces. Use all the protocols I have uploaded and the
schedule catalogue (G1.01–G7.39).

THE PIECES YOU MUST COVER (add any you find missing)
A. MAP STEPS: visit; procedure or assessment; sample; dose or administration; dispensing; contact (call, message);
   task or obligation with a deadline (e.g. report within 24 hours of awareness); notification (who is told);
   check or restriction (e.g. prohibited medication, fasting, eligibility re-check before dosing); decision point;
   end of treatment / end of participation (with what continues).
B. MAP LANES AND CONTAINERS: parallel lanes that run at the same time (treatment, safety follow-up, survival
   follow-up); arms, cohorts and groups; periods, phases, cycles, courses, episodes; crossover sequences; substudies.
C. MAP ARROWS: next/after; if–then and else (branch); join (paths merge); fork (start parallel lanes); instead of
   (substitute); cancel or stop; pause and resume (and what happens to skipped steps on resume); repeat or loop
   (count, until, open-ended); restart or go back; switch lane or arm; re-screening and re-entry; order inside a
   visit (A before B).
D. COMPUTED CONDITIONS: compare a value; in a list; between; all / any / not / k of n; consecutive or sustained
   ("2 in a row", "for 4 weeks"); counts and totals over history; change from baseline; multiples of a normal limit;
   happened / did not happen within a period; earliest / latest / first of several events; status of a step (done,
   missed, not done, not applicable); unknown, pending, indeterminate or conflicting values.
E. ASKED CONDITIONS: a staff question with its answer type, who may answer, when it is asked, how long the answer
   stays valid, and what the map does while it is unanswered.
F. TARGETING: which occurrences an arrow affects (this one, next n, all future, every nth, until a time, matching a
   condition) and which treatment components.
G. RULE INTERACTION: which arrow wins when two apply; applies once / once per episode / every time; needs
   authorization before it takes effect.
H. STUDY, SITE AND COHORT LEVEL: events that change many participants at once (enrolment closure, study halt,
   committee decision, cohort escalation that depends on other participants, sentinel dosing).
I. INPUTS: what staff, participants, devices or outside systems record (reuse your area 1 cards).
J. TIMING (computed by Python): offsets in calendar days, weeks, months and years (with month-end and leap-day
   handling); elapsed hours and minutes; business days and holidays; time zones and daylight saving; study-day
   numbering (Day 0 / Day 1 / no Day 0); which reference date to count from (planned vs actual, earliest/latest of
   several, the previous visit's actual date); windows (target ± days, one-sided, bounds measured from another event,
   inclusive vs exclusive ends, several allowed ranges, excluded intervals, allowed clock hours, minimum gaps);
   repeats counted from a fixed grid vs from the previous actual visit; frequency changing in stages; alignment
   (next Monday, first weekday of the month); conflicting or empty windows.
K. RECORD: corrections that supersede earlier entries; missed vs not done vs not applicable; deviations; which
   protocol version (amendment) a participant follows.
L. CREATING NEW PIECES. Define the format of each:
   L1 a combined piece (a named piece defined from existing pieces);
   L2 the safe formula language (what it may read, its operations, its output types, its limits, how its tests are
      written);
   L3 a staff-question piece;
   L4 a code piece (the fixed function shape, allowed Python modules, forbidden operations, time and memory limits,
      and how independent tests are written by someone who has not seen the code);
   L5 a library entry (name, meaning, version, the page quote that required it, approved by, protocols that use it,
      tests).

RULES FOR EVERY PIECE
- Generic names only; no drug, disease, sponsor or protocol names.
- Minimal: if two pieces differ only by a parameter, merge them. Keep a piece only if it cannot be expressed by
  combining others, or if the combination would be unsafe or unreadable.
- Never guess. A value the protocol does not state is "pending", with the question a reviewer must answer.
- Timing pieces give the exact Python computation (datetime / calendar / zoneinfo steps). Other pieces give
  "python": null.
- Be honest about sources. Do not invent quotes or protocol identifiers. Mark each example QUOTED (with protocol and
  section if known), PARAPHRASED (from a protocol you saw) or TYPICAL (not from an uploaded protocol). Use real
  protocols wherever you can; in area 1 every example was TYPICAL.
- Write "meaning" in plain language a study coordinator understands.
- Test cases: concrete dates and times, the working shown step by step, the weekday stated whenever weekdays,
  business days or holidays matter, and month ends, leap days and daylight-saving changes counted explicitly.
  At least 2 per piece, one of them an edge case.
- No participant data.

CARD FORMAT (one JSON array per reply)
{
  "id": "STEP-.. | LANE-.. | ARROW-.. | COND-.. | ASK-.. | TARGET-.. | RULE-.. | STUDY-.. | IN-.. | TIME-.. | REC-.. | NEW-..",
  "name": "...",
  "group": "A–L",
  "meaning": "1–3 plain sentences",
  "protocolSignals": ["typical protocol wordings that show this piece is needed, e.g. 'whichever occurs first',
                      'within 24 hours of becoming aware'"],
  "parameters": [{"name": "...", "type": "...", "required": true, "allowed": "...",
                  "ifUnstated": "pending + the reviewer's question"}],
  "inputs": [{"input": "...", "valueType": "...", "recordedBy": "...", "when": "...", "precision": "..."}],
  "behaviour": ["step by step, exact"],
  "python": "the exact computation for timing pieces, else null",
  "edgeCases": {"inputMissing": "", "inputArrivesLate": "", "inputCorrected": "", "partialDateOrTime": "",
                "monthEndOrLeapDay": "", "timeZoneOrDaylightSaving": "", "holidayOrWeekend": "",
                "twoArrowsTargetSameStep": "", "triggerHappensTwice": ""},
  "neverGuess": ["..."],
  "showsWhileWaiting": "what staff see while an input or answer is missing",
  "examples": [{"source": "QUOTED | PARAPHRASED | TYPICAL", "protocol": "... or null", "text": "..."}],
  "testCases": [{"name": "", "setup": "", "inputs": "", "expected": "", "working": ""}],
  "combinesWith": ["ids"],
  "catalogueFamilies": ["G?.??"],
  "replacesEarlierIds": ["ids from your earlier index, if any"],
  "openQuestions": ["..."]
}

ORDER OF YOUR REPLIES (I will reply "continue" each time)
1. INDEX: every piece by group A–L (id, name, one-line meaning, why it is not a combination); a table mapping your
   earlier index ids (BB-...) to the new ids; things that look like pieces but are combinations, with the
   combination; the protocols you actually drew from; and where your experience is thin.
2. CARDS, group by group, A to L.
3. COMPOSITION TEST: 20 of the hardest real requirements you have seen, for example a dose hold with a resume
   condition, an earliest-of-two-events anchor, consecutive missed visits, crossover with washout, treat-and-extend
   intervals, an SAE reporting deadline, enrolment closure, a prohibited medication, procedure order in a visit,
   re-screening with a new ID, an amendment mid-study. Draw each as a map fragment using only piece ids and
   parameters, list the inputs staff record, and say where a new piece (L1–L4) was needed and show it.
4. ONE SMALL COMPLETE MAP: a realistic protocol of your choice drawn end to end (lanes, steps, arrows, conditions,
   questions, timing), then followed through 2 made-up participants with dated events and the resulting dates
   worked out.
5. COMPARISON with our current design (at the end of this message): your piece → our part → SAME / MEANING DIFFERS /
   WE ARE MISSING IT; our parts you do not need; places where our design would force a guess.
6. COVERAGE: for each catalogue family G1.01–G7.39, the pieces that draw it; for each of the 66 G7.39 "new pattern"
   directions, the piece or L-format that is its extension point; requirements from real protocols that the
   catalogue lacks; and what your library still cannot draw. If you no longer have the family list, say so and I
   will paste it.
7. ALL COMPLETE: a summary table (group, number of pieces, ids) and the open questions that need a clinical or
   product decision.

LENGTH
Each reply's JSON must be a complete, valid array. Never cut a card in half. Near your length limit, finish the card,
close the array and write: CONTINUE NEEDED — next: <step> <id>. When I reply "continue", resume exactly there with
no recap.

OUR CURRENT DESIGN ("v3"). Use it only at step 5; do not let it shape your own list before then.

Document collections: protocol, revision, documents, evidence (verbatim quotes with page), coverage (checklist of
topics: captured / verified absent / unreviewed / unreadable / conflict), calendars, conventions, facts (inputs),
anchors, tracks (structures), activities, doses, rules, precedence, calculations, openItems (anything unstated,
ambiguous or contradictory; a blocking one prevents approval).
INPUTS (facts): valueType boolean | choice | number | quantity (with unit) | date | instant | event (with named
fields, e.g. grade, causality) | text | decision (with roles allowed to decide). capture staff | participant | device
| external | derived. scope (participant, site, cohort, study), subject (e.g. partner), single or multiple
occurrences, precision, captureRoles, approvalRoles. Participant record: append-only; a correction supersedes an
earlier entry with a reason; statuses, bookings, deviations.
ANCHORS: named reference times with allowed ranges and their own day numbering (Day 0 / Day 1).
POINTS IN TIME: anchor, fact_time, occurrence_time (planned or actual), track_time (start or end of a cycle or
period), trigger_time, shift (time + length), choose (earliest / latest / first available of candidates, each with
its own condition and a missing-candidate policy), estimate, study_day, local_clock, calendar_date, align_weekday,
weekday_in_month, align_business_day, counted_days (count only qualifying days), date, instant, as_of.
LENGTHS: elapsed (second to week), calendar (day to year; months must state month-end handling), business days,
percent_of_offset, computed (from recorded values).
TIMING of one occurrence: target, window (early and late), bounds from other times (inclusive or exclusive), several
allowed ranges, excluded intervals, allowed days with holiday adjustment, allowed clock hours, window status,
onConflict, preferBound.
SCHEDULE kinds: once, series (list of offsets), repeat, triggered (exists only when a rule activates it), booked.
REPEAT: basis fixed grid | previous target | previous actual | previous end; step; stages; count; until; stopAt;
maxSpan; openEnded + showAhead; pattern (A-B-A-C); overrides per occurrence; align.
STRUCTURES (tracks): study, arm, cohort, group, period, phase, cycle, course, episode, stream, pathway, substudy,
regimen, component, sequence, follow_up; with parent, order, concurrency, entry, start, exit, end, duration,
repeat, maxOccurrences, numbering, next (branch, switch, return), crossover sequences, availability.
ACTIVITIES: visit, procedure, assessment, administration, sample, contact, observation, diary, dispensing,
obligation, decision, staff_task; with occursIn, order within a visit, modality, alternatives, prep (e.g. fasting),
dose, validity (a result stays valid for a time), combine, attempts, requirement, completionFact.
CONDITIONS: all, any, not, at_least (k of n), compare, in, between, time_compare, occurrence_status,
candidate_status, event_presence (happened / did not happen within a period), fact_state (known, pending, invalid),
holds_for (over a length or n consecutive assessments), track_state.
VALUES: literal, fact_value (with a field such as ULN, or the value at baseline), candidate_value, metric (count,
consecutive, sum, min, max, average), duration, math (incl. percent change), case, dose_level.
TRIGGERS: fact_recorded (by occurred / confirmed / effective / recorded / awareness date), activity_status (incl.
window closed), time_reached, condition_became_true, track_event, first_of.
ACTIONS: activate, cancel, change_timing, change_interval, pause (on resume: shift, skip, unchanged, restart the
cycle, continue remaining days, next cycle), resume, track_transition (enter, exit, switch, open, close, reopen),
set_anchor (set, replace, restore), substitute, request_input, set_fact, dose_plan, combine_appointments,
end_participation (with what continues).
TARGETING: an activity, track or dose; occurrences all | first | last | current | triggering | next | all_future |
a list | a range | every nth | next n | up to a time | matching a condition; which drug components.
RULES: trigger, condition, scope, appliesWhen, appliesTo, actions, once (every_time | per_episode | per_participant
| per_scope), maxApplications, authorization, effective, source.
DOSES: ladders per drug, below-lowest policy, intra-participant escalation rules.
PRECEDENCE: which of two rules wins, or pending when the protocol contradicts itself.
CALCULATIONS: calc_v1 (a reviewed formula with tests) or external (an outside system; the schedule reads the
recorded outcome).
Every value can be "pending", pointing to an open item; nothing is guessed.
KNOWN LIMITS: formulas and derived inputs are not computed yet; "nothing happened within N days" is decided only when
something else is recorded later; precedence only orders rules (both still act); combine_appointments has no
visible effect; procedure order is not checked; no reporting-task, notification or restriction-check behaviour in
the app; study-wide events cannot be applied to every participant.
```
