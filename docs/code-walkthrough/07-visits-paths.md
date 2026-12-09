# Part 7. Every check, and the complete paths — `app/protocol_v3/visits/paths.py`

This is the program's half of stage 2b. The AI wrote visits, branches and links; this file checks them and builds
every complete path. **The AI never writes paths.** Paths are worked out from what branch options add, remove and
end, never from names, so an unfamiliar label can never break them.

{{code app/protocol_v3/visits/paths.py::doc}}

The three levels of problem: **blocking** (the map cannot be called complete), **review** (kept and shown to a
person), **info** (for the record).

{{code app/protocol_v3/visits/paths.py::imports}}

## Constants

{{code app/protocol_v3/visits/paths.py::CHANGES}}

The five words of a link's `changes` the program reads. Another word is kept and becomes a review item.

{{code app/protocol_v3/visits/paths.py::VERIFIED}}

The states of a quote that count as found on its page.

{{code app/protocol_v3/visits/paths.py::PATH_LIMIT}}

At most 500 combinations of decisions are walked. Beyond that, it says so instead of running forever.

{{code app/protocol_v3/visits/paths.py::START}}

The special value of `decided.at` for a decision made before the first visit.

{{code app/protocol_v3/visits/paths.py::line35}}

The three problem levels as names.

{{code app/protocol_v3/visits/paths.py::_norm}}

{{code app/protocol_v3/visits/paths.py::_tokens}}

{{code app/protocol_v3/visits/paths.py::_seq}}

Small helpers: text in a normal form; the words of a text (longer than 2 letters, or numbers); a visit's time order.

## The Checker class

{{code app/protocol_v3/visits/paths.py::Checker:head}}

{{code app/protocol_v3/visits/paths.py::Checker.__init__}}

**What it does:** gets the store, the condition list, the program's table reading, the document check and which
section owns each page. It keeps only active items, and makes one dictionary of every branch option by its full id
(`B01.o1`, `B01.otherwise`), because options are referred to from many places.

{{code app/protocol_v3/visits/paths.py::Checker.add}}

**What it does:** records one problem. If no section is given, it finds the section of the item the problem is about
(`home_section`, Part 6), so the REVIEW of that section can answer it.

{{code app/protocol_v3/visits/paths.py::Checker.kind_of}}

**What it does:** says what an id refers to: a visit, an activity of a visit (`V04/CT scan`), an event, a branch
option, a branch or a link. `None` means it refers to nothing in the map. Every reference check uses this.

{{code app/protocol_v3/visits/paths.py::Checker.run}}

**What it does:** runs every check in order and returns problems, paths, the table check, the condition coverage and
the labels. At the end:
- every unplaced finding becomes a review item;
- every conflict (two sections stating different values) becomes a review item;
- every renamed id becomes an info item;
- problems are sorted (blocking first) and numbered P001, P002…

## The checks

{{code app/protocol_v3/visits/paths.py::Checker.check_document}}

A PDF that is part of a document (Part 3) is a blocking problem.

{{code app/protocol_v3/visits/paths.py::Checker.check_references}}

**What it does:** checks every reference points at something real.
- Condition ids on items must exist in the condition list (a review item if not).
- An event's `canHappen` must name visits or events.
- A branch's `decided` must name a visit or event, **or be "start"** (`if key == "at" and decided.get(key) ==
  START: continue`).
- An option's `adds`, `removes` and `keeps` must name visits; its `requires` and `requiresAny` must name options.
- A link's `from` and `to` must be ids of the map ("links join items of the map by id (add the item if it is
  missing)").
All of these are blocking: the program cannot follow a reference to nothing.

{{code app/protocol_v3/visits/paths.py::Checker.check_timing}}

**What it does:** checks each visit's timing.
- `if stated(source)`: "counted from" must be the id of a visit or event (`anchor_not_an_item`, blocking).
- `elif dated and not v.get("entry")`: a visit with an offset, window or repeat but **no stated anchor** is
  `anchor_not_stated`, blocking. The protocol must say what it is counted from, or it stays an open item. The first
  visit (entry) does not need one.
- `if stated(timing.get("repeat")) and not stated(timing.get("until"))`: a repeat with no stated end is
  `repeat_end_not_stated`, blocking.
- The last loop follows "counted from" from each visit. If it comes back to where it started (V03 from V04, V04 from
  V03), that is `anchor_cycle`, blocking.

{{code app/protocol_v3/visits/paths.py::Checker._quotes}}

{{code app/protocol_v3/visits/paths.py::Checker._item_ev}}

`_item_ev`: all the quote ids of an item. `_quotes`: their text joined in normal form.

{{code app/protocol_v3/visits/paths.py::Checker.check_evidence}}

**What it does:** checks the quotes and numbers.
- Every item needs a primary quote (`no_evidence`), and it must have been found on its page (`quote_not_verified`).
  Both blocking.
- **Every number in a visit's timing must appear in a quote of that visit** (`number_not_in_quote`, blocking). For
  example "±7 days" needs a 7 in a quote. `if part in ("more", "from") or ... self.kind_of(...)`: "from" holds an id
  like "V02", whose digits are not a number the protocol states (this was a bug found by a test).
- The same for the numbers a link gives.
This is what stops the AI from inventing a number.

{{code app/protocol_v3/visits/paths.py::Checker.check_branches_and_links}}

**What it does:** structure checks on visits, branches and links.
- No visit marked as the entry: `no_entry`, blocking.
- A visit only for some participants (`forEveryone` false) that no option adds can never be on a path:
  `restricted_visit_not_placed`, blocking.
- A branch with fewer than 2 ways: review ("what happens otherwise is not drawn"). An "otherwise" with no change is
  enough when nothing changes.
- A branch whose decision is not at a visit, at "start", in a span or at an event: review (it is shown as an overlay).
- A link with no `changes`, or with a word the program does not read: review. **Nothing is dropped.**
- A link that decides **whether** a visit happens must be on a branch: an option must add, remove or keep its target,
  or the link must say which option it belongs to (`if.options`). Otherwise no path shows it:
  `whether_link_not_on_a_branch`, blocking.
- An event nothing uses (no timing, branch or link refers to it): review.

### Comparing with the program's table reading

{{code app/protocol_v3/visits/paths.py::Checker.check_tables}}

**What it does:** compares the AI's visits with the program's reading of each table (Part 4).
- For each column, `visits_for_column` finds the visits that are that column. None: `table_column_without_visit`,
  blocking.
- For each ✓ (row × column): one of that column's visits must have an activity matching the row. If not:
  `table_mark_not_carried`, blocking, with the row and column in the message ("Table T1 marks 'CT scan' at
  'Month 6' (page 2); V04 has no such activity").
- A row under a group heading (for example "IF A NEUROLOGICAL CHANGE OCCURS") must carry the group or a condition on
  its activity: `table_group_not_carried`, review.
- The other direction: an activity the AI took from the table at a visit whose column the program does not mark:
  `activity_not_marked_in_table`, review. A person decides which reading is right.
- It counts marks and marks carried per table.

{{code app/protocol_v3/visits/paths.py::Checker.visits_for_column}}

**What it does:** which visits are a table column. First, a visit that names the column itself in its `table` field
(page and column heading). Otherwise, a visit whose name or alias is the column's label.

{{code app/protocol_v3/visits/paths.py::Checker.activity_matches}}

**What it does:** does an activity match a table row? Yes if the activity names that row, or if at least 60% of the
shorter one's words are shared ("Physical exam" and "Physical Examination (Left arm assessment…)").

### Every condition must be accounted for

{{code app/protocol_v3/visits/paths.py::Checker.check_conditions}}

**What it does:** checks every condition of the condition list (not merged into another) is either:
- on the map: an item, activity, option or unplaced finding names it, or the AI's account names items that exist; or
- said not to be about visits, timing or routes, with a reason.
Anything else is `condition_not_accounted`, blocking, in the condition's own section. It returns the numbers and
the reasons given for "not about visits".

## Building the complete paths

{{code app/protocol_v3/visits/paths.py::Checker.added_by}}

For each visit, the options that add it.

{{code app/protocol_v3/visits/paths.py::Checker.decision_visit}}

**What it does:** where a branch is decided. "start" means before the first visit. A visit id means at that visit. A
span (`from`/`to`) or an unknown visit means it is not decided at one point, so it will be an overlay.

{{code app/protocol_v3/visits/paths.py::Checker.requirements_met}}

**What it does:** may this option be chosen now? Every option in `requires` must already be chosen, and at least one
in `requiresAny`. An option of an overlay counts as met (it can happen at any time).

{{code app/protocol_v3/visits/paths.py::Checker.span}}

The span of a branch that can happen any time (`from`, `to` or `event`), or `None`.

{{code app/protocol_v3/visits/paths.py::Checker.build_paths}}

**What it does:** works out every complete route a participant can take.

**Line by line:**
1. `base = {...}`: **everyone's visits**: visits no option adds, except those marked only for some participants.
2. `point = [...]`: branches decided at one point (at a visit or at "start") where one option is chosen. All other
   branches (spans, events, several options at once) are **overlays**.
3. `point.sort(key=... when(bid) ...)`: decisions are walked in time order; "start" decisions first (`-inf`).
4. `apply(current, oid, at)`: what one option does to the set of visits: add its `adds`, take away its `removes`;
   if it `ends`, keep only the visits up to the decision visit, plus its `keeps` and `adds`.
5. `walk(i, chosen, current)`: goes through the decisions one by one. At each decision it tries every way (each
   option and "otherwise") whose requirements are met, and goes on with the visits that way leaves.
   - `if (at != START and at not in current) or any(ending(c) for c in chosen)`: a decision does not apply when its
     visit is not on this route (a cohort's decision on another cohort's route), **or when participation has
     already ended** (a screen failure takes no later decision; before this fix the MRI visit was added after a
     screen failure).
   - When all decisions are done, the route is saved.
6. `merged`: routes with **the same visits and the same end are one path**, listing all the ways to it (`ways`).
   Example: in NCT01852942, losartan or placebo, and in or out of the two-photon sub-study, change no visit. Without
   merging that was 4 identical paths; now it is one path with 4 ways.
7. `overlays`: one entry per option of every overlay branch, with its span.
8. For each path: its id (P01…), the first way's choices, the visits in time order, how it ends, and the overlays
   that can reach it (an overlay reaches a path if its span's visits are on it, or it has no span).
9. Problems:
   - an end visit with visits after it in time order: `visits_after_the_end`, review;
   - a path with no end: `path_without_end`, blocking;
   - more than 500 combinations: `too_many_paths`, review (coverage cannot be checked);
   - a visit on no path and added by no overlay: `visit_on_no_path`, blocking;
   - an option of a point branch that no path ever chooses (its decision visit is never reached, or its requirements
     are never met): `option_on_no_path`, blocking.

The **theory test** (`test_the_answer_keys_structure_forms_exactly_its_complete_paths`) feeds NCT01852942's answer
key through this function and expects exactly its 9 distinct paths. Before the "start" and "ended" fixes, it formed
no path at all.

{{code app/protocol_v3/visits/paths.py::Checker.path_end}}

**What it does:** how a path ends:
- an option chosen on it ends participation: `ended_by_option`;
- its last visit is marked `end`: `end_visit`;
- an end visit is on it but other visits come after it: `end_visit` with `after` (a review item, not "no end");
- its last visit repeats with a stated end: `repeats_until`;
- otherwise: `no_end`.

{{code app/protocol_v3/visits/paths.py::Checker.describe}}

A path in words for messages: the labels of its choices, or "everyone".

## The labels report

{{code app/protocol_v3/visits/paths.py::Checker.labels}}

**What it does:** counts every label and name the AI used: visit, event and branch labels, link names, `changes`
words, fields the AI invented on an item (`ownFields`), keys in `more`, and timing parts the program does not read.
Nothing is rejected; this report shows what is new, so labels that keep coming back across protocols can be looked
at.
