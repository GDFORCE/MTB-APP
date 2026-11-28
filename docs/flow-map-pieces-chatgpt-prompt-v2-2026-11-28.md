# Flow map pieces: clearer ChatGPT prompt (v2)

28 November 2026. This replaces the prompt section of
[flow-map-pieces-chatgpt-prompt-2026-11-28.md](flow-map-pieces-chatgpt-prompt-2026-11-28.md). The plan in that file is
still current. This document does not authorize any implementation, deployment, data migration or paid API call.

## Why a second version

ChatGPT's index ([01-index.md](building-blocks/chatgpt/01-index.md)) had four problems:

1. **It designed an engine instead of a vocabulary.** About half of its 50 blocks are engine internals (evaluation
   snapshot, rule application key, conflict resolution, versioned definition). An AI reading a protocol never draws
   those.
2. **There were no flow-map pieces.** It had nothing named as a box, lane or arrow, and no "ask staff" condition.
3. **Distinct behaviours were merged.** "Plan amendment" covers add, cancel, move, substitute and change interval;
   those behave differently and need separate tests.
4. **It had no protocol wording.** It did not say which sentences in a protocol signal a block (the "keywords"). It
   also has no protocol text in that chat, only the family list and our v3 summary.

Version 2 therefore:
- fixes the kinds of piece;
- gives a one-line test for what counts as a piece;
- moves engine internals to a separate list;
- shows one worked protocol example and one complete card, so ChatGPT copies that level of detail.

**Optional:** attach a few protocol PDFs that you are allowed to share (for example the public NCT01852942 and
NCT02130024) to the same message, so the examples can be quoted with pages. Delete the bracketed sentence under
SOURCES if you attach none.

## The prompt (send as one message)

```text
Thank you. Your index is a good ENGINE design, but it is not what I need yet. Let me be clearer.

WHAT I NEED: A VOCABULARY FOR DRAWING PROTOCOLS AS FLOW MAPS
An AI will read each protocol and draw it as a flow map using ONLY the pieces in this vocabulary. A person checks
the map as a flowchart, then a program follows it for each participant. Python does all date arithmetic.
So each piece must be:
- something you can point at in a protocol sentence. If you cannot list 3 different protocol wordings for it, it is
  not a piece;
- something you can draw on a flowchart: a box, a lane, an arrow, or a label on a box or arrow;
- ONE behaviour. Different behaviour = different piece, even if they look alike (cancel, pause and substitute are
  three different arrows). Same behaviour with different numbers = one piece with a parameter (every 21 days and
  every 28 days are one piece).

WHAT TO LEAVE OUT
Engine internals are our job, not pieces: versioning, evaluation snapshots, application keys, replay, audit storage,
conflict detection, delivery tracking, source binding. Your index made good points about them, for example:
- planned, actual and appointment are different things;
- "no event recorded" does not mean "no event happened" unless observation is complete;
- a template review question is different from a participant input request.
Keep such points in a separate short list called ENGINE NEEDS.

THE KINDS OF PIECE (use exactly these kinds)
1. STEP: a box, something that happens for a participant. Visit, procedure or assessment, sample, dose,
   dispensing, call or contact, task with a deadline (e.g. a report), notification, check or restriction (e.g. no
   prohibited medication before dosing), staff question or decision, end of treatment, end of participation.
2. LANE: a container that runs over time. Arm, cohort, period, phase, cycle, course, episode, follow-up lane,
   substudy, crossover sequence. Lanes can run in parallel.
3. ARROW: how one box or lane leads to another. Next/after, branch (if … else), fork (start lanes in parallel),
   join, repeat or loop (count, until, open-ended), stop or cancel, pause and resume, substitute (instead of),
   switch lane or arm, restart or go back, re-entry or re-screening, order inside a visit (A before B),
   study-wide change (one event changes many participants).
4. CONDITION: a label on an arrow that the program works out from recorded values. Compare, in a list, between,
   all/any/not, k of n, n in a row, sustained for a period, count or total over history, change from baseline,
   multiple of the normal limit, happened or not happened within a period, first/earliest/latest of several, step
   status (done, missed, not done, not applicable), value unknown or pending.
5. ASK: a label on an arrow that an authorized person answers. The question text, answer type, who may answer,
   when it is asked, how long the answer is valid, and what the map does while it is unanswered. Clinical judgment
   is always an ASK.
6. TIMING: a label on a box saying when it happens.
   - Offsets: calendar days, weeks, months, years; elapsed hours and minutes; business days.
   - The reference it counts from: planned or actual, earliest/latest of several, the previous visit's actual date.
   - Study-day numbering: Day 0 or Day 1.
   - Windows: ± days, one-sided, bounds from another event, several ranges, excluded periods, clock hours,
     minimum gap.
   - Repeat basis (fixed grid vs previous actual) and frequency changing in stages.
   - Alignment (next Monday, first weekday of the month), holidays, time zones, daylight saving.
   Each TIMING piece states the exact Python computation.
7. INPUT: what staff, participants, devices or outside systems record: value types, events with fields such as
   grade, decisions, and external results such as randomization.
8. RECORD: statuses and history. Done, missed, not done, not applicable, correction of an earlier entry, deviation,
   which protocol version a participant follows.

A WORKED EXAMPLE OF WHAT I MEAN (TYPICAL text, my own piece names; use your own names)
Protocol text: "Drug A is given on Day 1 of each 21-day cycle for up to 6 cycles (±2 days). If grade 3 or higher
toxicity occurs, hold Drug A until recovery to grade 1 or lower, then resume one dose level lower. If recovery takes
more than 21 days, stop treatment. Report any SAE within 24 hours of becoming aware of it. After the last dose, a
safety visit takes place 30 days (±7) later, then survival calls every 12 weeks."

Map:
LANE treatment = cycle lane, repeats every 21 days, at most 6
  STEP dose visit, TIMING: cycle Day 1, window −2/+2 days
  ARROW branch, CONDITION: adverse event grade ≥ 3
    → ARROW pause (future doses of Drug A)
      → ARROW resume, CONDITION: grade ≤ 1, then dose one level lower.
        What happens to doses missed during the hold is not stated, so it is PENDING with the reviewer question
        "Are missed doses skipped or is the cycle shifted?"
      → ARROW stop treatment lane, CONDITION: paused for more than 21 days (elapsed)
STEP SAE report (task), triggered by INPUT serious adverse event, TIMING: awareness time + 24 elapsed hours
ARROW fork when the treatment lane ends (6 cycles done or stopped) →
  LANE safety follow-up: STEP visit, TIMING: last actual dose + 30 days, window ±7
  LANE survival: STEP call, TIMING: every 12 weeks from the safety visit. No end is stated, so the end is PENDING
  with the reviewer question "When do survival calls stop?"
Every box and arrow carries its page quote.

A COMPLETE CARD (the level of detail I need for every piece)
{
  "id": "TIME-ADD-MONTHS",
  "kind": "TIMING",
  "name": "Add calendar months",
  "meaning": "Counts whole calendar months from a reference date, keeping the day of the month. If that day does not exist in the target month, the protocol's month-end rule decides.",
  "protocolSignals": ["Month 3", "3 months after randomization", "every 3 months", "quarterly"],
  "drawAs": "label on a box",
  "parameters": [
    {"name": "from", "type": "time reference", "required": true, "ifUnstated": "pending: which date is Month 0?"},
    {"name": "months", "type": "integer", "required": true, "ifUnstated": "pending: how many months?"},
    {"name": "monthEnd", "type": "last_day_of_month | first_day_of_next_month", "required": true, "ifUnstated": "pending: if the start is the 31st, which day is Month 1 in a 30-day month?"}
  ],
  "inputs": [{"input": "the reference date", "valueType": "date", "recordedBy": "site staff", "when": "when it happens", "precision": "date"}],
  "behaviour": ["Take the reference date.", "Move forward the stated number of calendar months.", "Keep the day of the month if it exists; otherwise apply monthEnd."],
  "python": [
    "y, m = divmod(start.month - 1 + months, 12)",
    "y += start.year; m += 1",
    "last = calendar.monthrange(y, m)[1]",
    "if start.day <= last: return date(y, m, start.day)",
    "if monthEnd == 'last_day_of_month': return date(y, m, last)",
    "return date(y, m, last) + timedelta(days=1)"
  ],
  "edgeCases": {"inputMissing": "No date is shown; the box waits for the reference date.", "monthEndOrLeapDay": "Handled by monthEnd; never by converting months to days."},
  "neverGuess": ["months converted to 30 days", "the month-end rule"],
  "showsWhileWaiting": "Waiting for the reference date (e.g. randomization) to be recorded.",
  "examples": [{"source": "TYPICAL", "protocol": null, "text": "Follow-up visits at Months 3, 6 and 12 after randomization."}],
  "testCases": [
    {"name": "ordinary", "inputs": "from 2026-01-15, 3 months", "expected": "2026-04-15", "working": "January + 3 = April; April has 30 days; 15 ≤ 30, so 15 April 2026."},
    {"name": "month end in a leap year", "inputs": "from 2028-01-31, 1 month, last_day_of_month", "expected": "2028-02-29", "working": "January + 1 = February 2028; 2028 is a leap year, so February has 29 days; 31 > 29, so the last day: 29 February 2028."}
  ],
  "catalogueFamilies": ["G1.03"],
  "openQuestions": []
}

CARD FORMAT FOR EVERY PIECE
- id, kind, name.
- meaning: plain words a study coordinator understands.
- protocolSignals: at least 3 wordings.
- drawAs.
- parameters: each with ifUnstated = the reviewer's question.
- inputs: what must be recorded, by whom, when, and at what precision.
- behaviour: exact steps.
- python: TIMING only, as a list of code lines; otherwise null.
- edgeCases: only those that apply, from this list: input missing, input arrives late, input corrected, date
  without time, month end or leap day, time zone or daylight saving, holiday or weekend, two arrows hit the same
  box, trigger happens twice.
- neverGuess, showsWhileWaiting.
- examples: source QUOTED (with protocol and page), PARAPHRASED or TYPICAL.
- testCases: at least 2, with concrete dates and the working shown; one must be an edge case.
- catalogueFamilies, openQuestions.

SOURCES
You said you have the family list but not the protocols themselves. That is fine: mark examples TYPICAL and do not
invent quotes or protocol names. [I have attached protocol PDFs to this message: use them for QUOTED examples with
page numbers wherever you can.]

YOUR REPLIES, IN THIS ORDER (I will reply "continue")
1. THE PIECE LIST.
   - One table per kind (STEP, LANE, ARROW, CONDITION, ASK, TIMING, INPUT, RECORD), with id, name, a one-line plain
     meaning and 3 protocol wordings.
   - A table showing where each of your 50 BB ids went: became piece X, moved to ENGINE NEEDS, or dropped, with the
     reason.
   - The ENGINE NEEDS list.
2. DRAWING TEST. Draw these 12 hard requirements as maps like my example, using only your piece ids:
   - a dose hold with a resume condition;
   - the earliest of two events as the anchor;
   - 2 missed visits in a row;
   - crossover with washout;
   - treat-and-extend intervals;
   - an SAE report deadline;
   - enrolment closure for the whole study;
   - a prohibited medication check;
   - procedure order inside a visit;
   - re-screening with a new ID;
   - an amendment that applies only after re-consent;
   - sentinel dosing before a cohort opens.
   If a requirement cannot be drawn, say which piece is missing and add it.
3. CARDS, kind by kind, in the format above.
4. MAKING NEW PIECES. Give the formats for:
   a. a piece combined from existing pieces;
   b. the safe formula language: inputs, operations, outputs, limits, tests;
   c. an ASK created on the fly;
   d. a code piece: function shape, allowed Python modules, forbidden operations, limits, and tests written by
      someone who has not seen the code.
5. COVERAGE. For each catalogue family G1.01–G7.39, the pieces that draw it, marking families that need a new piece.
   For each of the 66 G7.39 directions, the kind of piece that is its extension point.
6. ALL COMPLETE. The number of pieces per kind, and the open questions that need a clinical or product decision.

LENGTH
Each reply's JSON must be complete and valid. Never cut a card in half. When you are near your length limit,
finish the card, close the array and write: CONTINUE NEEDED — next: <step> <id>. When I reply "continue", resume
exactly there with no recap.
```
