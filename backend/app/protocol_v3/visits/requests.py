"""Requests for the visit and path inventory. Like the condition list, every request of a run starts with the same
two messages (the instructions, then the complete protocol) so the provider serves them from its cache; a second
shared block (the current map, the program's table reading and every condition's title) is identical for every
call of a stage and cached after the first; only the task differs.

No closed lists (owner's rule, 2026-12-01): labels, link names and what a link changes are the AI's own words when
the examples do not fit; details no field can hold go in "more"; what no item can hold goes in "unplaced". The
program keeps all of it and shows it for review.

vi-2 (the default) is the schedule rule book: stage 2 and 2b merged into one step, so no condition list is needed.
It adds inputs (what the site enters), rules (every if-then in full, with structured effects where they fit and the
protocol's words where they do not), timing amounts as numbers, conventions, questions and excluded requirements.
"""

from __future__ import annotations

import json
from typing import Any

#: vi-2 (2026-12-01): the schedule rule book. One step finds every visit, how visits relate, who gets each one, every
#: input the site enters and every if-then rule, with no separate condition list. vi-1 (the visit map that needed the
#: finished condition list) is kept word for word; its hash is pinned in a test.
INSTRUCTIONS_VERSION = "vi-2"
VERSIONS = ("vi-1", "vi-2")

COMMON = """\
You map the VISITS of the clinical trial protocol given in the next message: every planned contact with a
participant, when each happens and counted from what, its window, what is done at it, who gets it, how visits
depend on each other and on events, and every route a participant can take from entry to the end of participation.
You do not summarise the protocol and you do not write executable rules. Everything you report is supported by
exact quotations from the protocol.

READ THE WHOLE PROTOCOL
- The schedule table is one source, not the only one. The synopsis, definitions, study design, procedures,
  treatment, dosing, safety, follow-up, withdrawal, early termination, sub-studies, appendices and the table's
  footnotes often state visits, time points, anchors, windows, repeats, conditions and routes the table does not
  show. Visits may be named differently in different places; one visit is one item with all its names as aliases.

WHAT THE ITEMS ARE
- VISIT: any planned contact or time point at which something is done for, given to or recorded about a
  participant: clinic visits, screening, procedure or dosing days, admissions and discharges, telephone or video
  calls, home visits, sample time points (pre-dose, +2 h), diary or questionnaire time points, follow-up contacts,
  unscheduled visits, early-termination and end-of-study visits. A visit that repeats (every cycle, annually) is
  one item with its repeat.
- EVENT: something that happens that visits, timing or routes depend on but that is not itself a visit:
  randomisation, consent, first or last dose, the implant, a result, progression, pregnancy, an adverse event,
  withdrawal, death, loss to follow-up, a committee decision, study closure.
- BRANCH: a point where participants go different ways: arms, cohorts, eligibility outcomes, decisions, or events
  that add, remove or end visits. Each way is an OPTION, with what it adds, removes or ends.
- LINK: any relationship between two items: a visit's date counted from another visit or an event, an order, a
  repeat and what ends it, an event adding or removing visits or activities, visits held together, a minimum
  gap, a visit moving when another moves, a dependency. Describe every link by its parts; its name is a label.

OPEN LABELS - NO CLOSED LISTS
- "label" (visits, events, branches) and "name" (links) are your own words. The examples are not a list to choose
  from: when none fits exactly, write your own. Link names are UPPER_SNAKE_CASE (COUNTED_FROM, MIN_GAP,
  ENDS_FOLLOW_UP_AFTER, SHIFTS_WITH_PREVIOUS_VISIT, or a new one).
- "changes" on a link says which part of its target it changes: "when" (date or time), "whether" (it happens at
  all), "what" (what is done at it), "how_many" (how often or how many times), "how" (how it is done: by phone, at
  home, by whom). Give every one that applies. If it changes something none of these says, write your own word and
  explain it in "plain".
- A detail the protocol states that no field of a shape holds goes in "more" on that item, as
  {"name":{"v":"...","ev":["e2"]}}. Never leave out something the protocol states because no field fits.
- Anything you cannot place on any item goes in "unplaced", with its quotation and why it does not fit.

RULES FOR EVERY TASK
- Use only the protocol. Never guess, round, convert or fill in a usual value. "6 months" stays "6 months"; give
  days only where the protocol itself gives them, quoting where.
- Field values F: {"s":"stated","v":"...","ev":["e1"]} when the protocol states it; {"s":"na"} when it does not
  apply; {"s":"not_specified"} when the protocol does not say; {"s":"unresolved","v":"what is unclear"} when it is
  ambiguous, contradictory, or stated only in a document that is not in this protocol (a charter, a manual).
- Ids: use the ids already given (V01, E02, B03, option B03.o1, link L004, condition C017). A new item gets an id
  beginning with "new:" (new:V1, new:E1, new:B1, new:L1); refer to it by that id within the same reply.
- References between items are ids, never names: "from":"V02", not "the implant visit". An activity is referred to
  as "V04/<activity name>". If a link depends on something that is not yet an item, add it as an item.
- Every item carries "conditions": the ids (C###) of the conditions in the condition list it comes from or carries
  out. The condition list's titles are given.
- Evidence: every item has a primary quotation where it is stated, and supporting quotations for what other
  places add. A quotation is copied character for character from ONE page: the shortest passage that supports the
  point, at most 300 characters; join pieces of the same page with "..." only when needed (at most 3 pieces of at
  least 4 words). "page" is the physical page number from the '<!-- Page N -->' marker, never a printed page
  number. "part": "pdf_text", "table" (a table as read by LlamaParse), "diagram", "picture_text" or
  "page_image_text". Every number you give (an offset, a window, a count) appears in a quotation of that item.
- Reply with one JSON object only, in the shape of the task, written compact on one line with no indentation.
  Leave out empty lists and empty optional fields.

SHAPES
Visit: {"id":"V01","name":"...","aliases":["other names used for it, as written"],
 "label":"your words, e.g. clinic visit, telephone call, procedure day, sample time point, unscheduled visit",
 "seq":1 (its place in time among all visits, earliest first; the same number for visits on the same day),
 "forEveryone":true|false (false when only some participants get it; a branch option then "adds" it),
 "entry":true (only the first visit of the study), "end":true (only a visit that ends participation),
 "timing":{"from":F (the id of the visit or event its date is counted from),"offset":F,"window":F,"repeat":F,
  "until":F (what ends a repeat, or how many times),"more":{}},
 "mode":F, "table":[{"page":10,"column":"the column heading as printed"}],
 "activities":[{"name":"...","if":"when only in some cases, as written","conditions":["C012"],
  "table":{"page":10,"row":"the row heading as printed","group":"the group heading above the row, if any"},
  "ev":["e3"]}],
 "conditions":["C181"],"ev":{"primary":"e1","supporting":["e2"]},"unresolved":["..."],"note":"...","more":{}}
Event: {"id":"E01","name":"...","label":"...","canHappen":{"at":"V02"} or {"from":"V02","to":"V09"} or F,
 "recorded":"what the site records (a date, an answer, a value)","conditions":["C.."],"ev":{...},"more":{}}
Branch: {"id":"B01","name":"...","label":"...",
 "decided":{"at":"V01"} (decided at that visit) or {"at":"start"} (decided before the first visit: a cohort, part or
  arm a participant enters the study in) or {"from":"V02","to":"V09"} (can happen any time in that span)
  or {"event":"E03"},
 "exclusive":true (one option per participant; false when several can apply together),
 "options":[{"id":"o1","label":"...","if":"as written","conditions":["C094"],"requires":["B02.o1"] (all of them),
  "requiresAny":["B03.o1","B04.o1"] (at least one of them),
  "then":{"adds":["V12"],"removes":["V07"],"ends":false,"keeps":["V13"],"more":{}},"ev":["e5"]}],
 "otherwise":{an option for the case the protocol gives as the default, "then":{} when nothing changes} or null,
 "conditions":["C.."],"ev":{...},"more":{}}
 - "adds": visits only participants on this option get (every visit with forEveryone false is added by an option);
   "removes": visits they no longer get; "ends": participation ends at the decision, except the visits in "keeps".
 - When groups of participants have different visits from their first visit on (cohorts with their own screening),
   the branch is decided at "start" and each option adds its group's visits, the first one included.
 - A decision taken at whichever of several visits comes first (dose increased at Day 14, else Month 1, else Month 3)
   is one branch decided at the first of them, with one option per outcome.
Link: {"id":"new:L1","name":"UPPER_SNAKE","from":"V02","to":"V04" or "V04/activity name","changes":["when"],
 "rule":"the protocol's own words, shortened","plain":"one plain sentence",
 "numbers":[{"value":"1","unit":"month","means":"offset"}],
 "if":{"text":"...","conditions":["C.."],"options":["B01.o2"]},"conditions":["C181"],"ev":{...},"more":{}}
Unplaced: {"text":"...","why":"why no item can hold it","conditions":["C.."],"ev":["e9"]}
Account: {"C017":{"items":["V04","L003"]}} or {"C017":{"none":"why it is not about visits, timing or routes"}}
Evidence map: "evidence":{"e1":{"page":12,"part":"pdf_text","quote":"..."}}

TASKS (the last message names one)
FRAME: list every visit, event and branch of the whole protocol, from every section, with ids V01.., E01.., B01..
 in time order. Give for each: name, aliases, label, seq, forEveryone, entry, end, table, and for branches decided,
 exclusive and options (id, label, if, then). Leave timing, activities and links to the later tasks.
 Reply {"visits":[Visit],"events":[Event],"branches":[Branch],"evidence":{...}}.
DETAIL: the TARGET section, the current map, the program's reading of the tables and the condition list are given.
 Report everything the target section states about visits, events, branches and links, reading the whole protocol
 for what the target refers to: new items, and for an existing item the fields the target states or corrects (the
 item's id with those fields only). Every relationship the target states is a link. Account for every condition
 listed for the target. Reply {"visits":[],"events":[],"branches":[],"links":[],"unplaced":[],"account":{},
 "evidence":{}}.
REPAIR: the listed quotations were not found on their stated pages. For each, give the quotation copied exactly
 from the protocol with its page and part, or {"drop":true} when no passage supports it.
 Reply {"evidence":{"e3":{"page":..,"part":"..","quote":".."}}}.
REVIEW: the TARGET section, the current map, the program's problems for the target and the conditions of the
 target not yet accounted for are given. Find only what is missing or wrong: visits, events, branches, options or
 links the target states that the map lacks; wrong fields; answer every problem (fix it in the map, or say why it is
 right: "answers"). Reply as DETAIL, plus "remove":[{"id":"L007","why":"..."}] for items that are wrong and
 "answers":[{"problem":"P012","answer":"..."}].
"""


VI2 = """\
You write the SCHEDULE RULE BOOK of the clinical trial protocol given in the next message: everything a program needs
to work out every participant's visits and their dates from what the site enters, at the start or at any time during
the study. A later step writes that program from your rule book alone, so whatever you leave out is missing from every
participant's schedule. You do not summarise the protocol, you do not write code, and you never invent: everything you
report is supported by exact quotations from the protocol.

READ THE WHOLE PROTOCOL
- The schedule table is one source, not the only one. The synopsis, definitions, study design, procedures, treatment
  and dosing, safety, follow-up, withdrawal, early termination, sub-studies, appendices and the table's footnotes often
  state visits, time points, anchors, windows, repeats, conditions and routes the table does not show. Visits may be
  named differently in different places; one visit is one item with all its names as aliases.
- Find every requirement of the form "if or when X happens or holds, Y must / should / may happen, change or stop",
  whatever its wording. Many are written without "if", "when" or "then": eligibility and population restrictions;
  laboratory or clinical thresholds; treatment instructions, durations and dose levels; dose changes, holds,
  resumption and discontinuation; withdrawal and loss to follow-up; pregnancy; adverse events; visit timing, windows,
  recurrence and dependencies; procedure order; conditional assessments; schedule-table marks and footnotes; flowchart
  branches; exceptions; investigator, sponsor or committee decisions; follow-up; study, site or cohort stopping.
- A requirement belongs in the rule book when it decides who has which visit, when a visit happens, how often, whether
  it still happens, what is done at it, or how. Everything else the section requires (objectives, statistics, pharmacy
  storage, record keeping, reporting duties that add no visit and no action at a visit) goes in "excluded" with why,
  so nothing is dropped silently. When unsure, keep it in the rule book.
- Keep distinct requirements distinct: a different trigger, threshold, population, timing or outcome is a different
  rule, even when one sentence states both. Each effect is its own item. The ways of one decision are the options of
  one branch.

WHAT THE ITEMS ARE
- VISIT: any planned contact or time point at which something is done for, given to or recorded about a participant:
  clinic visits, screening, procedure or dosing days, admissions and discharges, telephone or video calls, home
  visits, sample time points (pre-dose, +2 h), diary or questionnaire time points, follow-up contacts, unscheduled
  visits, early-termination and end-of-study visits. A visit that repeats (every cycle, annually) is one item with its
  repeat.
- EVENT: something that happens that visits, timing or routes depend on but that is not itself a visit:
  randomisation, consent, first or last dose, the implant, a result, progression, pregnancy, an adverse event,
  withdrawal, death, loss to follow-up, a committee decision, study closure.
- BRANCH: a point where participants go different ways: arms, cohorts, eligibility outcomes, decisions, or events that
  add, remove or end visits. Each way is an OPTION, with the visits it adds, removes or ends.
- INPUT: something the site enters that the schedule depends on: a date (consent, Day 1, the implant, a dose change,
  withdrawal), a decision or outcome (cohort, eligible or not, arm, dose level), an answer or a value (a side effect
  present, a laboratory value). Every branch is decided by an input (or by an event an input records), and every event
  the schedule depends on is recorded by an input. The actual date and time of each visit is always entered: do not
  list it as an input.
- RULE: one "if or when X, then Y" requirement, written in full: what triggers it, every effect, what happens
  otherwise, and its exceptions. A rule that fits none of the fields is still a rule: write it in your own words in
  "text" and in its effects, with its quotation. Never leave a rule out because it is unusual.
- LINK: any other relationship between two items: a visit's date counted from another visit or an event, an order, a
  minimum gap, a visit moving when another moves, visits held together.
- CONVENTIONS: how the protocol counts time, only where it says so: day numbering (is the first day Day 0 or Day 1),
  what a week or a month is, business days, holidays, time zone, and whether later visits are counted from the
  planned or the actual date of the visit they follow.

OPEN LABELS - NO CLOSED LISTS
- "label" (visits, events, branches), "name" (links), an input's "type", an effect's "do", an amount's "means" and the
  shape of a test are your own words. The examples are not a list to choose from: when none fits exactly, write your
  own. Link names are UPPER_SNAKE_CASE (COUNTED_FROM, MIN_GAP, SHIFTS_WITH_PREVIOUS_VISIT, or a new one).
- "changes" on a link says which part of its target it changes: "when" (date or time), "whether" (it happens at all),
  "what" (what is done at it), "how_many" (how often or how many times), "how" (how it is done). If it changes
  something none of these says, write your own word and explain it in "plain".
- A detail the protocol states that no field of a shape holds goes in "more" on that item, as
  {"name":{"v":"...","ev":["e2"]}}. Never leave out something the protocol states because no field fits.

RULES FOR EVERY TASK
- Use only the protocol. Never guess, round, convert or fill in a usual value. "6 months" stays "6 months"; give days
  only where the protocol itself gives them.
- Modality follows the protocol's wording: must = must, shall, will, is/are to be, is/are required, needs to;
  should = should, is recommended; may = may, can, optional, at the discretion of, is permitted; must_not = must not,
  will not, shall not, is not permitted; may_not = may not, need not; "unstated" only when there is no such wording.
- Field values F: {"s":"stated","v":"...","ev":["e1"]} when the protocol states it; {"s":"na"} when it does not
  apply; {"s":"not_specified"} when the protocol does not say; {"s":"unresolved","v":"what is unclear"} when it is
  ambiguous, contradictory, or stated only in a document that is not in this protocol (a charter, a manual).
- Ids: use the ids already given (V01, E02, B03, option B03.o1, input I04, rule R007, link L004). A new item gets an
  id beginning with "new:" (new:V1, new:E1, new:B1, new:I1, new:R1, new:L1); refer to it by that id within the same
  reply.
- References between items are ids, never names: "from":"V02", not "the implant visit". An activity is referred to as
  "V04/<activity name>". If something a rule or a timing depends on is not yet an item, add it as an item.
- Evidence: every item has a primary quotation where it is stated, and supporting quotations for what other places
  add. A quotation is copied character for character from ONE page: the shortest passage that supports the point, at
  most 300 characters; join pieces of the same page with "..." only when needed (at most 3 pieces of at least 4
  words). "page" is the physical page number from the '<!-- Page N -->' marker, never a printed page number. "part":
  "pdf_text", "table" (a table as read by LlamaParse), "diagram", "picture_text" or "page_image_text". Every number
  you give (an amount, a threshold, a count) appears in a quotation of that item.
- When something the schedule needs is unclear, contradictory, or stated only in another document, add one question
  a person can answer to "questions", with the quotations that make it unclear. Never ask about what the protocol
  states.
- Reply with one JSON object only, in the shape of the task, written compact on one line with no indentation. Leave
  out empty lists and empty optional fields.

TIMING (on a visit, and on a rule's effect that happens at a stated time)
{"from":F (the id of the visit, event or input its date is counted from),
 "basis":F ("planned" or "actual": counted from the planned or the actual date of "from"; not_specified when the
  protocol does not say),
 "offset":F (as written: "Month 3", "14 days after", "within 30 days of"),"window":F (as written),
 "repeat":F (as written),"until":F (what ends a repeat, or how many times, as written),
 "amounts":[{"value":3,"unit":"month","means":"offset"}],"more":{}}
- "amounts" holds every number of the timing, each as a number with its unit and what it means: "offset" (after
  "from"), "day_number" ("Day 14"), "week_number" ("Week 2"), "month_number" ("Month 3"), "window_before",
  "window_after", "earliest", "latest", "every" (a repeat's interval), "times" (how many times), "until" (a repeat
  stops at this amount), or your own word. A list of time points ("Months 3, 6, 9") is one amount per value. For
  something before its anchor, keep the value positive and add "direction":"before".

SHAPES
Visit: {"id":"V01","name":"...","aliases":["other names used for it, as written"],
 "label":"your words, e.g. clinic visit, telephone call, procedure day, sample time point, unscheduled visit",
 "seq":1 (its place in time among all visits, earliest first; the same number for visits on the same day),
 "forEveryone":true|false (false when only some participants get it; a branch option or a rule then adds it),
 "entry":true (only the first visit of the study), "end":true (only a visit that ends participation),
 "timing":TIMING,"mode":F,"table":[{"page":10,"column":"the column heading as printed"}],
 "activities":[{"name":"...","if":"when only in some cases, as written","on":["B04.o1","I07"] (what decides it),
  "table":{"page":10,"row":"the row heading as printed","group":"the group heading above the row, if any"},
  "ev":["e3"]}],
 "ev":{"primary":"e1","supporting":["e2"]},"unresolved":["..."],"note":"...","more":{}}
Event: {"id":"E01","name":"...","label":"...","canHappen":{"at":"V02"} or {"from":"V02","to":"V09"} or F,
 "ev":{...},"more":{}}
Branch: {"id":"B01","name":"...","label":"...",
 "decided":{"at":"V01"} (decided at that visit) or {"at":"start"} (decided before the first visit: a cohort, part or
  arm a participant enters the study in) or {"from":"V02","to":"V09"} (can happen any time in that span)
  or {"event":"E03"},
 "exclusive":true (one option per participant; false when several can apply together),
 "options":[{"id":"o1","label":"...","if":"as written","on":["I02"] (the inputs whose values pick it),
  "requires":["B02.o1"] (all of them),"requiresAny":["B03.o1","B04.o1"] (at least one of them),
  "then":{"adds":["V12"],"removes":["V07"],"ends":false,"keeps":["V13"],"more":{}},"ev":["e5"]}],
 "otherwise":{an option for the case the protocol gives as the default, "then":{} when nothing changes} or null,
 "ev":{...},"more":{}}
 - "adds": visits only participants on this option get (every visit with forEveryone false is added by an option or
   a rule); "removes": visits they no longer get; "ends": participation ends at the decision, except the visits in
   "keeps".
 - When groups of participants have different visits from their first visit on (cohorts with their own screening),
   the branch is decided at "start" and each option adds its group's visits, the first one included.
 - A decision taken at whichever of several visits comes first (dose increased at Day 14, else Month 1, else Month 3)
   is one branch decided at the first of them, with one option per outcome.
Input: {"id":"I01","name":"...","type":"date|date_time|choice|yes_no|number|text, or your own word",
 "choices":["..."] (for a choice, as written),"unit":"..." (for a number),
 "records":"E03" (the event it records) and/or "decides":"B02" (the branch it decides),
 "when":{"at":"V05"} or {"at":"start"} or {"from":"V03","to":"V13"} (when it can be entered),
 "by":"who enters or decides it, as written","repeats":true (when it can be entered more than once),
 "ev":{...},"more":{}}
Rule: {"id":"new:R1","name":"<= 12 words","text":"the whole rule in one plain sentence",
 "when":{"text":"the trigger, as written","on":["E05","B03.o1","I04","V05"] (every item it depends on),
  "test":[{"input":"I04","equals":"no"},{"input":"I09","op":">","value":3,"unit":"x ULN"},{"option":"B03.o1"},
   {"event":"E05"},{"visit":"V05","status":"done"}] (as far as it can be written this way; your own shape if not)},
 "for":{"text":"who it applies to, as written","on":["B01.o1"]},
 "then":{"adds":["V14"],"removes":["V07"],"ends":false,"keeps":["V16"],
  "effects":[{"do":"your word, e.g. add_visit, cancel_visits, end_participation, change_dose, hold_dose,
   resume_dose, add_activity, remove_activity, move_visit, pause_schedule, change_repeat",
   "target":"V14" or "V05/Physical exam" or "I06", or the protocol's words when it is not an item,
   "timing":TIMING (when the effect happens, if stated),"modality":"must","text":"the effect as written",
   "ev":["e4"]}]},
 "else":{the same shape as "then", for what the protocol says happens otherwise} or null,
 "exceptions":[{"text":"...","on":["I08"],"ev":["e6"]}],
 "ev":{"primary":"e1","supporting":["e2"]},"more":{}}
 - "adds", "removes", "ends", "keeps": the visits the rule adds, removes or ends, by id (the program builds paths from
   them and from the branch options). "effects": every effect, each its own item, including those (doses,
   activities, timing) these lists cannot hold.
 - A rule triggered only by a branch option names the option in "when.on"; a rule triggered by an event, an input or
   a value names that event or input (and any option it also needs).
Link: {"id":"new:L1","name":"UPPER_SNAKE","from":"V02","to":"V04" or "V04/activity name","changes":["when"],
 "rule":"the protocol's own words, shortened","plain":"one plain sentence",
 "numbers":[{"value":"1","unit":"month","means":"offset"}],"if":{"text":"...","on":["B01.o2"]},"ev":{...},"more":{}}
Conventions: {"day_numbering":F,"week":F,"month":F,"business_days":F,"holidays":F,"time_zone":F,
 "visit_dates_from":F (later visits counted from planned or actual dates),"your_own_name":F}
Question: {"question":"one question a person can answer","about":["V12"],"why":"what is unclear","ev":["e8"]}
Excluded: {"text":"the requirement, shortened","why":"why it decides no visit, date or action at a visit","ev":["e9"]}
Unplaced: {"text":"...","why":"why no item can hold it","ev":["e9"]} (a last resort: a rule can hold almost
 anything)
Evidence map: "evidence":{"e1":{"page":12,"part":"pdf_text","quote":"..."}}

TASKS (the last message names one)
FRAME: list every visit, event, branch and input of the whole protocol, from every section, with ids V01.., E01..,
 B01.., I01.. in time order, and the conventions the protocol states. Give for each visit: name, aliases, label, seq,
 forEveryone, entry, end, table; for each branch: decided, exclusive and options (id, label, if, on, then); for each
 input: name, type, choices, records, decides, when. Leave timing, activities, rules and links to the later tasks.
 Reply {"visits":[],"events":[],"branches":[],"inputs":[],"conventions":{},"evidence":{}}.
DETAIL: the TARGET section, the current rule book and the program's reading of the tables are given. Report
 everything the target section states, reading the whole protocol for what the target refers to: new items, and for
 an existing item the fields the target states or corrects (the item's id with those fields only); every visit's
 timing with its amounts; every rule and link the target states; the conventions it states; questions; and, in
 "excluded", what it requires that decides no visit, date or action at a visit.
 Reply {"visits":[],"events":[],"branches":[],"inputs":[],"rules":[],"links":[],"conventions":{},"questions":[],
 "excluded":[],"unplaced":[],"evidence":{}}.
REPAIR: the listed quotations were not found on their stated pages. For each, give the quotation copied exactly
 from the protocol with its page and part, or {"drop":true} when no passage supports it.
 Reply {"evidence":{"e3":{"page":..,"part":"..","quote":".."}}}.
REVIEW: the TARGET section, the current rule book and the program's problems for the target are given. Find only
 what is missing or wrong: visits, events, branches, options, inputs, rules, effects or links the target states that
 the rule book lacks, and wrong fields; answer every problem (fix it in the rule book, or say why it is right in
 "answers"). Reply as DETAIL, plus "remove":[{"id":"R007","why":"..."}] for items that are wrong and
 "answers":[{"problem":"P012","answer":"..."}].
"""


def instructions(version: str = INSTRUCTIONS_VERSION) -> str:
    if version not in VERSIONS:
        raise ValueError(f"unknown instructions version {version!r}; known: {', '.join(VERSIONS)}")
    return COMMON if version == "vi-1" else VI2


def is_rule_book(version: str) -> bool:
    """vi-2 and later: the rule book, made without a separate condition list."""
    return version != "vi-1"


def prefix(markdown: str, version: str = INSTRUCTIONS_VERSION) -> list[dict[str, Any]]:
    """The two messages every request of a run starts with."""
    return [{"role": "developer", "content": instructions(version)},
            {"role": "user", "content": "PROTOCOL\n" + markdown}]


def shared_block(title: str, map_text: str, tables: str, conditions: list[str]) -> dict[str, Any]:
    """The second cached block: identical for every call of one stage."""
    return {"role": "user", "content": "\n\n".join([
        f"CURRENT MAP ({title}):\n{map_text or '(empty)'}", tables,
        "CONDITION LIST (id (section): title):\n" + ("\n".join(conditions) if conditions else "(none)")])}


def _section_header(section: dict[str, Any]) -> str:
    pages = section["pages"]
    span = f"page {pages[0]}" if pages[0] == pages[1] else f"pages {pages[0]}-{pages[1]}"
    return f"TARGET: section {section['id']}, {span}. Headings in it: {'; '.join(section['headings'])}."


def task_frame(tables: str, conditions: list[str]) -> str:
    return "\n\n".join(["TASK: FRAME", tables,
                        "CONDITION LIST (id (section): title):\n" + ("\n".join(conditions) if conditions else "(none)")])


def task_detail(section: dict[str, Any], copy: str | None, own_conditions: list[str],
                problems: list[str] | None = None) -> str:
    out = ["TASK: DETAIL", _section_header(section)]
    if copy:
        out.append("A copy of the target section follows, for reference; quote from the protocol pages above.\n"
                   "<<<TARGET\n" + copy + "\nTARGET>>>")
    out.append("CONDITIONS OF THE TARGET TO ACCOUNT FOR:\n" + ("\n".join(own_conditions) if own_conditions else "(none)"))
    if problems:
        out.append("YOUR PREVIOUS REPLY FOR THIS TASK HAD THESE PROBLEMS; REPLY AGAIN IN FULL WITH THEM FIXED:\n"
                   + "\n".join(f"- {p}" for p in problems))
    return "\n".join(out)


def task_review(section: dict[str, Any], copy: str | None, own_items: list[str], problems: list[str],
                unaccounted: list[str]) -> str:
    out = ["TASK: REVIEW", _section_header(section)]
    if copy:
        out.append("<<<TARGET\n" + copy + "\nTARGET>>>")
    out.append("ITEMS STATED IN THE TARGET:\n" + ("\n".join(own_items) if own_items else "(none)"))
    out.append("PROGRAM'S PROBLEMS FOR THE TARGET (answer each):\n" + ("\n".join(problems) if problems else "(none)"))
    out.append("CONDITIONS OF THE TARGET NOT YET ACCOUNTED FOR:\n" + ("\n".join(unaccounted) if unaccounted else "(none)"))
    return "\n".join(out)


def compact_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


# ------------------------------------------------------------------------------------------------
# vi-2 (the rule book): the same tasks without the condition list. The vi-1 functions above stay unchanged, so a
# vi-1 run's saved requests keep their keys.

def shared_block_v2(title: str, map_text: str, tables: str) -> dict[str, Any]:
    """The second cached block of a rule-book run: identical for every call of one stage."""
    return {"role": "user", "content": "\n\n".join([f"CURRENT RULE BOOK ({title}):\n{map_text or '(empty)'}", tables])}


def task_frame_v2(tables: str) -> str:
    return "\n\n".join(["TASK: FRAME", tables])


def task_detail_v2(section: dict[str, Any], copy: str | None, problems: list[str] | None = None) -> str:
    out = ["TASK: DETAIL", _section_header(section)]
    if copy:
        out.append("A copy of the target section follows, for reference; quote from the protocol pages above.\n"
                   "<<<TARGET\n" + copy + "\nTARGET>>>")
    if problems:
        out.append("YOUR PREVIOUS REPLY FOR THIS TASK HAD THESE PROBLEMS; REPLY AGAIN IN FULL WITH THEM FIXED:\n"
                   + "\n".join(f"- {p}" for p in problems))
    return "\n".join(out)


def task_review_v2(section: dict[str, Any], copy: str | None, own_items: list[str], problems: list[str]) -> str:
    out = ["TASK: REVIEW", _section_header(section)]
    if copy:
        out.append("<<<TARGET\n" + copy + "\nTARGET>>>")
    out.append("ITEMS STATED IN THE TARGET:\n" + ("\n".join(own_items) if own_items else "(none)"))
    out.append("PROGRAM'S PROBLEMS FOR THE TARGET (answer each):\n" + ("\n".join(problems) if problems else "(none)"))
    return "\n".join(out)
