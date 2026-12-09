# Part 8. Running stage 2b from start to end — `app/protocol_v3/visits/run.py`

This file puts Parts 4 to 7 together: it reads the inputs, asks the AI (FRAME, DETAIL, REVIEW), merges the replies,
runs the checks and paths, and writes the reports.

{{code app/protocol_v3/visits/run.py::doc}}

The order: document check and table reading (program) → prewarm → FRAME → DETAIL per section → checks and paths →
REVIEW per section → checks and paths again → reports.

{{code app/protocol_v3/visits/run.py::imports}}

`Run`, `Settings`, `StopRun` and `token_counter` come from the condition list (Part 2). `VisitRun` is a `Run`.

{{code app/protocol_v3/visits/run.py::VisitSettings:head}}

The visits stage's settings: the condition list's settings, with its own instructions version (`vi-1`) and its own
guessed reply sizes (only for the estimate; the first real run will measure them).

## Setting up

{{code app/protocol_v3/visits/run.py::VisitRun:head}}

{{code app/protocol_v3/visits/run.py::VisitRun.__init__}}

**What it does:** loads the inputs and sets the fields the shared `Run` methods need.

**Line by line:**
- `pages.json`, `protocol.md`, `source.pdf`, `llamaparse.json`: what step 1 made.
- `self.index = verify.PageIndex(self.pages_doc)`: every page's text ready for quote checks.
- The condition list (`conditions/inventory.json`):
  - `problem = ...`: no list, or an unfinished list (`run.complete` is false).
  - `if problem and not plan_only: raise StopRun(problem)`: **a real run needs a finished condition list**, because
    every condition must be accounted for.
  - `plan_only` (an estimate, for example in the dry run) may go on without it; `self.plan_note` remembers why.
- `self.prefix = vrq.prefix(...)`: the two cached messages (Part 5).
- `self.sections = [...]`: **the condition list's own sections**, rebuilt from the spans saved in its inventory, so
  both stages cut the protocol the same way.
- `if not self.sections and plan_only: self.build_sections(allow_ai_outline=False)`: for an estimate before the
  condition list exists, the program cuts the sections itself (no AI).
- `self.store = mdl.new_store()`: the empty visit map (Part 6).
- `self.global_section`: the section that gets problems belonging to no item (for example "no entry visit").

## Small helpers

{{code app/protocol_v3/visits/run.py::VisitRun.condition_lines}}

One line per condition: "C017 (S03): title". These go in the shared block, so the AI can cite any condition.

{{code app/protocol_v3/visits/run.py::VisitRun.own_conditions}}

The conditions of one section, with their trigger and actions, for the DETAIL and REVIEW tasks ("account for each of
these"). A half section made after a cut-short reply ("S07a") also gets the conditions of "S07".

{{code app/protocol_v3/visits/run.py::VisitRun.whole}}

A pretend section "all" covering the whole protocol, for the FRAME call (the shared methods expect a section).

{{code app/protocol_v3/visits/run.py::VisitRun.page_sections}}

Which section owns each page. Used to give a table's problems to the section holding the table.

{{code app/protocol_v3/visits/run.py::VisitRun.read_inputs}}

The two program-only readings: the document check (Part 3) and the table reading (Part 4).

## The cost estimate

{{code app/protocol_v3/visits/run.py::VisitRun.plan}}

**What it does:** lists every planned call with its tokens, and works out the cost with no call: one FRAME, one
DETAIL and one REVIEW per section, about one REPAIR for every fourth call. It counts the prefix once as a cache write
and then as cached reads, the shared block as written twice (once for DETAIL, once for REVIEW), and tasks as normal
input. The output sizes are guesses until a real run measures them, and the plan says so. `beforeConditionList`
says when the estimate was made without the condition list (its titles were not counted).

## One reply, checked

{{code app/protocol_v3/visits/run.py::VisitRun._ask}}

**What it does:** makes one call and checks the reply, for any stage.

**Line by line:**
- `for attempt in (0, 1)`: at most two tries.
- `if reply.get("status") == "cut_short": return {"cutShort": True}`: the caller splits the section.
- `shape = mdl.shape_problems(parsed)`: an unusable reply (Part 6) is asked again with its problems; a second
  unusable reply is a failure.
- `evidence = {...}`: the reply's quotes.
- `holder`: every item's quote ids, in the shape `verify_and_repair` expects.
- `quotes = self.verify_and_repair(sec, holder, evidence, f"{stage}_repair")`: every quote is checked on its page;
  failed ones go to one REPAIR call (Part 2).
- It returns the reply, its checked evidence and the quote report. Nothing is merged here.

{{code app/protocol_v3/visits/run.py::VisitRun._detail}}

**What it does:** the DETAIL call for one section. A reply cut short splits the section into two halves and asks for
each. A call error (for example no credit) is recorded as a failed section.

{{code app/protocol_v3/visits/run.py::VisitRun._review}}

**What it does:** the REVIEW call for one section. It finds:
- `mine`: the items of this section (stated by it, or frame-only items whose quote is on its pages);
- `own_problems`: the program's blocking and review problems for this section, plus problems with no section if
  this is the first section;
- `unaccounted`: this section's conditions no item carries yet.
Then it asks, with `task_review` (Part 5).

{{code app/protocol_v3/visits/run.py::VisitRun.check}}

Runs the Checker (Part 7) on the current store, and remembers which conditions are not accounted for (for the next
REVIEW tasks).

{{code app/protocol_v3/visits/run.py::VisitRun._parallel}}

**What it does:** runs one function on many sections at the same time (`self.s.parallel` threads). With
`first_alone=True`, the first section runs alone first: its call writes the shared block into the provider's cache, so
the other calls read it from the cache instead of all writing it.

{{code app/protocol_v3/visits/run.py::VisitRun._prewarm}}

**What it does:** one cheap call that only puts the prefix (instructions and protocol) into the provider's cache
before the parallel calls start. Skipped when nothing new will be called (`--no-calls`) or when every DETAIL reply is
already saved.

## The whole run

{{code app/protocol_v3/visits/run.py::VisitRun.execute}}

**What it does:** stage 2b from start to end.

**Line by line:**
1. `check_size`, `read_inputs`, `plan` (saved as `plan.json`), `_prewarm`.
2. **FRAME:** one call for the whole protocol. Its reply is merged with `frame=True`, so its ids (V01, V02…) are kept.
   If it fails, the failure is recorded and the run goes on (the DETAIL calls can still add items as new).
3. **DETAIL:** `shared = vrq.shared_block("after the frame", ...)`: the map after the frame, the table reading and the
   condition titles, the same for every DETAIL call. `_parallel` runs all sections. Then **the replies are merged in
   section order**, not in the order they came back. So the ids are the same on every rebuild, and `--no-calls` gives
   exactly the same map.
4. `first = self.check()`: the checks and paths after the details.
5. **REVIEW:** a new shared block with the map after all details. Each section gets its problems. Replies are merged
   in section order again.
6. `final = self.check()`: the checks and paths again.
7. `_write(...)` with the run information (start and end time, failed calls).

## The reports

{{code app/protocol_v3/visits/run.py::VisitRun._write}}

**What it does:** writes the results.
- `usage`: the estimate, what every saved call actually cost (across all runs), and what this run cost.
- `complete = run_info["callsComplete"] and not blocking`: **complete only when every call worked and no blocking
  problem is left.**
- `visits.json`: everything: the document check, the run, the sections, visits, events, branches, links, unplaced
  findings, accounts, paths, overlays, the table check, condition coverage, labels, conflicts, removed items, answers,
  renamed ids, problems, evidence, and counts (including "blocking before the review", to see what the review fixed).
- `reports/`: problems, open items (blocking and review), the program's table reading, coverage, labels, quote states,
  usage.
- `visits.md`: the readable report (Part 9).
