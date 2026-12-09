# Part 12. Running step 3, and the command line

## The run — `app/protocol_v3/schedule/run.py`

{{code app/protocol_v3/schedule/run.py::doc}}

The loop: make the cases → WRITE → run every case → FIX with the failures, at most 3 times → save.

{{code app/protocol_v3/schedule/run.py::imports}}

{{code app/protocol_v3/schedule/run.py::ScheduleSettings:head}}

**The settings:** instructions `sp-1`; `max_rounds = 3` (at most 3 FIX calls after the first program); a guessed
program size of 12,000 tokens (for the estimate only); at most 60 failures sent back in one FIX (a very broken program
could otherwise make a huge request).

{{code app/protocol_v3/schedule/run.py::ScheduleRun:head}}

{{code app/protocol_v3/schedule/run.py::ScheduleRun.__init__}}

**What it does:** loads the protocol and the visit map, and makes the cases.

**Line by line:**
- `if not self.visits_path.is_file(): raise StopRun(...)`: no visit map, no schedule program.
- `if not ... callsComplete`: a visit map whose calls failed is unfinished; the stage stops.
- The prefix and the fields the shared `Run.call` needs (as in Part 8).
- `self.program_map = srq.map_for_program(self.vmap)`: the map in the form the AI gets (Part 11).
- `self.cases = case_mod.build_cases(self.vmap)`: **the cases, made once by the program.**
- `self.names`: each visit's name, for readable failure messages.

{{code app/protocol_v3/schedule/run.py::ScheduleRun.plan}}

**What it does:** the cost estimate with no call: one WRITE and two FIX calls (each FIX also carries the program and
the failures). The prefix is written to the cache once and read by the later calls.

{{code app/protocol_v3/schedule/run.py::ScheduleRun.execute}}

**What it does:** the loop.

**Line by line:**
- `for attempt in range(self.s.max_rounds + 1)`: attempt 0 is WRITE, attempts 1 to 3 are FIX.
- `task = srq.task_write(...) if attempt == 0 else srq.task_fix(..., code, check["failures"][:60])`.
- `_, reply = self.call(stage, "all", attempt, task)`: one call, saved as `write.all.0.json`, `fix.all.1.json` and so
  on (so `--no-calls` gives the same result for free). A call error (no credit) stops the loop.
- `code = prog.extract(reply.get("text")) or code`: the new program (if the reply had none, the last one is kept).
- `check = checks.check_all(...)`: run every case.
- `if not check["failures"]: break`: **every case passes, so it is done.**

{{code app/protocol_v3/schedule/run.py::ScheduleRun._write}}

**What it does:** saves the results:
- `schedule.py`: the program itself;
- `cases.json`: every case with the program's result;
- `report.json` and `report.md`: complete or not, cases passed, each round, the failures left, which conditions the
  cases exercise, the visit map's open items, and the estimated and actual cost.
**Complete** means every call worked and every case passed.

{{code app/protocol_v3/schedule/run.py::report_markdown}}

**What it does:** the readable report: a table of rounds (cases passing after each), the failures left, the
conditions exercised, and, as an example, the program's full schedule for the first path case (each visit, status,
date, window, what it waits for, and why).

{{code app/protocol_v3/schedule/run.py::dates_for}}

**What it does:** **one participant's dates.** It reads the saved `schedule.py`, runs it on the participant's record in
the sandbox, and checks the result's shape. This is how the app would get a patient's schedule: recomputed from the
record every time.

## The command line — `app/protocol_v3/schedule/__main__.py`

{{code app/protocol_v3/schedule/__main__.py::doc}}

{{code app/protocol_v3/schedule/__main__.py::imports}}

{{code app/protocol_v3/schedule/__main__.py::BACKEND}}

{{code app/protocol_v3/schedule/__main__.py::main}}

**What it does:** reads the options and does one of three things:
- **`--record record.json`:** no AI at all; runs the saved program on that record and prints the dates (`dates_for`).
- **`--plan`:** makes the cases and the estimate, writes `plan.json` and `cases.json`, and prints them. No call.
- **otherwise:** a real run (or `--no-calls` to rebuild from saved replies). It prints how many cases pass, whether it
  is complete, and up to 10 failures left.

`except StopRun`: no visit map, or an unfinished one, prints the reason and exits with 2.

{{code app/protocol_v3/schedule/__main__.py::main-guard}}
