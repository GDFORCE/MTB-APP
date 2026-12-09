# Part 11. Asking for the program, running it, checking it

## What the AI is told — `app/protocol_v3/schedule/requests.py`

{{code app/protocol_v3/schedule/requests.py::doc}}

{{code app/protocol_v3/schedule/requests.py::imports}}

{{code app/protocol_v3/schedule/requests.py::INSTRUCTIONS_VERSION}}

{{code app/protocol_v3/schedule/requests.py::VERSIONS}}

Version `sp-1`. Like the other stages, a changed text after a paid run needs a new version name.

{{code app/protocol_v3/schedule/requests.py::COMMON}}

**What it says, part by part:**
- **The job:** one Python function that takes one participant's record and returns every visit with its date, or why
  its date is not known yet.
- **THE VISIT MAP:** given with the task, already checked. Follow it; read the protocol for what it summarises; use
  its ids.
- **THE PROGRAM:**
  - `def compute(facts, this)`;
  - only `datetime`, `calendar` and `math` may be imported; no print, no files, no network, no eval, no names
    starting with "_" (the sandbox refuses these, Part 13);
  - **never guess**: a date that needs something not recorded is "waiting" and says what it needs; a value the
    protocol does not state stays unknown;
  - **counting rules** (the project's standard): calendar days; a month is a calendar month keeping the day, unless the
    protocol defines a month as days; a day that does not exist (31 April) uses the protocol's month-end rule, or
    waits; day numbering follows the protocol and the visit names; hours count from a recorded time; weekends and
    holidays are not skipped unless the protocol says so; a stated window gives earliest and latest;
  - **recorded facts win**: a visit recorded as done keeps its date, and later visits count from that date;
  - **decisions**: a decision at a point is in `facts["choices"]` once recorded; until then, visits that depend on it
    wait. Things that can happen at any time are in `choices` with their date once they happen. An option that ends
    participation cancels the visits after its date, except those it keeps or adds.
- **THE RECORD** and **THE RESULT:** the exact shapes (the same as in `program.py` below).
- **TASKS:** WRITE (the map and the cases are given; reply with the whole program in one python block) and FIX (the
  program and the cases it failed are given; reply with the whole corrected program).

{{code app/protocol_v3/schedule/requests.py::instructions}}

{{code app/protocol_v3/schedule/requests.py::prefix}}

The two cached messages: these instructions and the whole protocol.

### The visit map in the form the AI needs

{{code app/protocol_v3/schedule/requests.py::_v}}

A field's value when stated, or its state in brackets ("(not_specified)").

{{code app/protocol_v3/schedule/requests.py::_page}}

The page of an item's main quote.

{{code app/protocol_v3/schedule/requests.py::map_for_program}}

**What it does:** the visit map without its big evidence store and its bookkeeping (sections, provenance), keeping
what the program needs: visits (with timing, activities, unresolved points and page), events, branches with their
options, links, paths with their decisions and ends, overlays, unplaced findings, and the open items (blocking and
review messages, at most 80) so the AI knows what is still unclear. Empty fields are left out.

{{code app/protocol_v3/schedule/requests.py::_j}}

JSON on one line with no spaces.

{{code app/protocol_v3/schedule/requests.py::task_write}}

The WRITE task: the map, then the cases, one per line.

{{code app/protocol_v3/schedule/requests.py::task_fix}}

The FIX task: the map, the cases, the AI's last program, and the list of failures in plain sentences.

## The program and how it runs — `app/protocol_v3/schedule/program.py`

{{code app/protocol_v3/schedule/program.py::doc}}

The record and the result, in full. A visit's `status` is one of: `done` (recorded), `planned` (date worked out),
`waiting` (date not known yet; says what it needs), `cancelled` (no longer happens; says why), `not_applicable`.

{{code app/protocol_v3/schedule/program.py::imports}}

{{code app/protocol_v3/schedule/program.py::MAX_PROGRAM}}

A whole protocol's program may be up to 150,000 characters (a single code tool in the flow map was limited to 20,000).

{{code app/protocol_v3/schedule/program.py::STATUSES}}

{{code app/protocol_v3/schedule/program.py::LIVE}}

`LIVE`: the statuses that mean "on the participant's schedule" (done, planned, waiting).

{{code app/protocol_v3/schedule/program.py::extract}}

**What it does:** takes the program out of the AI's reply: the first ```python block, or the whole reply when it is
bare code with `def compute`. No code: `None`.

{{code app/protocol_v3/schedule/program.py::source_problems}}

Why the program may not run: no code, or what the sandbox's check refuses (Part 13).

{{code app/protocol_v3/schedule/program.py::run}}

Runs the program on one record in the sandbox. Never raises: an error comes back as `{"ok": False, "error": ...}`.

{{code app/protocol_v3/schedule/program.py::result_problems}}

**What it does:** checks the result has the agreed shape: a `visits` list; each entry with a visit id and a known
status; a waiting entry must say what it waits for; dates as YYYY-MM-DD. At most 20 problems.

{{code app/protocol_v3/schedule/program.py::live_entries}}

The entries of one visit that are on the schedule (status done, planned or waiting).

## Checking the program on every case — `app/protocol_v3/schedule/checks.py`

{{code app/protocol_v3/schedule/checks.py::doc}}

{{code app/protocol_v3/schedule/checks.py::imports}}

{{code app/protocol_v3/schedule/checks.py::check_case}}

**What it does:** runs the program on one case and lists every mismatch as one plain sentence.

**Line by line:**
- `ran = prog.run(code, case["record"])`: run it in the sandbox. A crash: "the program failed: <error>".
- `shape = prog.result_problems(value)`: a result in the wrong shape is a failure.
- For each visit that **must be present**: it must have a live entry. If dates are expected, every expected date
  must be among the program's dates. A failure says what was expected, why, what the program gave, and what it says
  it waits for. Example: "V03 (Month 1) must be on 2027-02-11 (counted from V02 (2027-01-11): 1 month); the program
  gives 2027-03-11."
- For each visit that **must be absent**: it must have no live entry. Example: "V04 (Month 6) must not be on this
  schedule (another route, or ended by what was recorded) but is listed as planned on 2027-07-11."

{{code app/protocol_v3/schedule/checks.py::check_all}}

**What it does:** first checks the program may run at all (`source_problems`). Then runs every case and returns how
many passed, every failure (these go back to the AI in FIX), and each case's result (saved in `cases.json`).
