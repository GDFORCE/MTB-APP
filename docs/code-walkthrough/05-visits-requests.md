# Part 5. What the AI is told in stage 2b — `app/protocol_v3/visits/requests.py`

This file holds the words sent to the AI: the instructions (version `vi-1`) and the four kinds of task. The program
around it (Parts 6 to 8) decides when to send each task and checks every reply.

{{code app/protocol_v3/visits/requests.py::doc}}

The important idea: every request starts with the **same two messages** (instructions, then the whole protocol), so
the provider can serve them from its cache. A second shared block (the map so far, the table reading, all condition
titles) is the same for every call of one stage and is cached after the first call. Only the task is new each time.

{{code app/protocol_v3/visits/requests.py::imports}}

{{code app/protocol_v3/visits/requests.py::INSTRUCTIONS_VERSION}}

{{code app/protocol_v3/visits/requests.py::VERSIONS}}

The version name is part of every saved reply's key. If the instructions change after a paid run, a new version
name must be added and the old text kept word for word, or the old saved replies can no longer be reused. No paid
reply exists for `vi-1` yet, so it could still be edited in place.

## The instructions

{{code app/protocol_v3/visits/requests.py::COMMON}}

**What it says, part by part:**

- **The first paragraph:** the job: every planned contact, when it happens and counted from what, its window, what is
  done at it, who gets it, how visits depend on each other and on events, and every route from entry to the end.
  Everything with exact quotes.
- **READ THE WHOLE PROTOCOL:** the table is one source, not the only one. Synopsis, procedures, follow-up, withdrawal,
  footnotes and appendices often state visits and timing the table does not show. One visit with several names is one
  item with aliases.
- **WHAT THE ITEMS ARE:** the four kinds of item:
  - **VISIT:** any planned contact or time point (clinic visits, calls, sample times, unscheduled and end visits). A
    repeating visit is one item with its repeat.
  - **EVENT:** something that happens that visits depend on but is not a visit (randomisation, the implant,
    pregnancy, withdrawal).
  - **BRANCH:** a point where participants go different ways; each way is an OPTION with what it adds, removes or
    ends.
  - **LINK:** any relationship between two items, described by its parts; its name is only a label.
- **OPEN LABELS - NO CLOSED LISTS:** the owner's rule.
  - Labels and link names are the AI's own words; the examples are not a list to choose from.
  - `changes` says which part of the target a link changes: when, whether, what, how_many, how. If it changes
    something none of these says, the AI writes its own word and explains it.
  - A detail no field holds goes in `more`. Anything no item can hold goes in `unplaced`.
- **RULES FOR EVERY TASK:**
  - Never guess, round or convert: "6 months" stays "6 months".
  - F values with `s` (stated, na, not_specified, unresolved).
  - Ids: use the given ids; a new item gets `new:V1`, `new:E1` and so on; references are always ids, never names.
  - Every item lists the condition ids it comes from.
  - Quotation rules (one page, at most 300 characters, the physical page number) and **every number given must appear
    in a quote of that item**.
  - Reply with one compact JSON object.
- **SHAPES:** the exact form of each item. The parts the program reads:
  - Visit: `seq` (time order), `forEveryone`, `entry`, `end`, `timing` (from, offset, window, repeat, until),
    `activities`, `table`.
  - Branch: `decided` is either `{"at": V}` (decided at that visit), `{"at": "start"}` (decided **before the first
    visit**: a cohort or arm a participant enters in), `{"from": V, "to": V}` (can happen any time in that span) or
    `{"event": E}`. Options have `then` (adds, removes, ends, keeps), `requires` (all of these options must have been
    chosen) and `requiresAny` (at least one).
  - Two hints added after the theory test: cohorts with their own screening are decided at "start", each option adding
    its group's visits; a decision taken "at Day 14, else Month 1, else Month 3" is one branch with one option per
    outcome.
  - Link: `from`, `to`, `changes`, `rule`, `plain`, `numbers`, `if`.
  - Account: for each condition, either the items that carry it, or `none` with why it is not about visits.
- **TASKS:** FRAME (list every visit, event and branch of the whole protocol, numbered), DETAIL (everything one
  section states), REPAIR (fix quotes not found), REVIEW (find what is missing or wrong, answer every problem).

{{code app/protocol_v3/visits/requests.py::instructions}}

Returns the instructions text for a version, or stops on an unknown version.

## Building the messages

{{code app/protocol_v3/visits/requests.py::prefix}}

The two messages every request starts with: the instructions (as a "developer" message) and the whole protocol.

{{code app/protocol_v3/visits/requests.py::shared_block}}

The second cached block: the current map (in short form), the program's table reading (Part 4) and the titles of all
conditions. Each stage (DETAIL, REVIEW) builds it once, so it is the same in all its calls.

{{code app/protocol_v3/visits/requests.py::_section_header}}

One line naming the target section and its pages and headings, for example "TARGET: section S07, pages 26-29.
Headings in it: 8. STUDY SCHEDULE; 8.1 ...".

## The four tasks

{{code app/protocol_v3/visits/requests.py::task_frame}}

FRAME gets the table reading and all condition titles in the task itself (there is only one FRAME call, so there is
nothing to share).

{{code app/protocol_v3/visits/requests.py::task_detail}}

DETAIL gets the section header, a copy of the section's text, the conditions of that section to account for, and,
on a second try, the problems of the first reply ("YOUR PREVIOUS REPLY ... HAD THESE PROBLEMS").

{{code app/protocol_v3/visits/requests.py::task_review}}

REVIEW gets the section header and copy, the items this section stated, the program's problems for this section
("answer each"), and the conditions of this section that no item carries yet.

{{code app/protocol_v3/visits/requests.py::compact_json}}

JSON on one line with no spaces, to keep requests small.
