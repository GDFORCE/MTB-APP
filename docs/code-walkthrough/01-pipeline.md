# Part 1. The whole pipeline in one command — `app/flowmap/pipeline.py`

This file does no reading of the protocol itself. It calls each stage in order, decides for each one whether it may
spend money, and writes a short report of what happened.

## The file's description

{{code app/flowmap/pipeline.py::doc}}

**What it says:** the list of stages and the most important rule: **paid calls happen only with `--live`**. Without
`--live`, a stage that already has saved replies is rebuilt from them for free, and a stage without saved replies is
only estimated.

## Imports

{{code app/flowmap/pipeline.py::imports}}

- `contextlib` and `io` are used to catch everything a stage prints, so it can be saved to a log file.
- `check_map`, `required_inputs` and `graph` belong to the older flow map (stage "review" at the end).

## `_call`: run one stage and keep what it printed

{{code app/flowmap/pipeline.py::_call}}

**What it does:** every stage has its own command line (`main(argv)`). `_call` runs that `main` as if it was typed in
a terminal, but inside the same Python process.

**Line by line:**
- `with contextlib.redirect_stdout(buffer)`: everything the stage prints goes into `buffer` instead of the screen.
- `except SystemExit`: when a command line gets wrong arguments, Python's `argparse` stops with `SystemExit`. This
  turns that into an exit code instead of stopping the whole pipeline.
- `log_path.write_text(text)`: the printed text is saved, for example to `logs/2b-visits.log`.
- It returns the exit code (0 means it went well) and the printed text.

## Three small helpers

{{code app/flowmap/pipeline.py::_has_saved_calls}}

`_has_saved_calls`: does this stage's `calls/` folder already hold at least one saved reply (other than the prewarm
call, which only fills the cache)? If yes, the stage can be rebuilt for free.

{{code app/flowmap/pipeline.py::_load}}

`_load`: read a JSON file, or `None` if the file is not there.

{{code app/flowmap/pipeline.py::_tail}}

`_tail`: the last 6 lines of a printed text. Used to show why a stage failed.

## `_visits_stage`: stage 2b

{{code app/flowmap/pipeline.py::_visits_stage}}

**What it does:** decides how to run the visits-and-paths stage, runs it, and records the result.

**Line by line:**
- `from ..protocol_v3.visits.__main__ import main as visits_main`: the import is inside the function, so the visits
  code is only loaded when this stage runs.
- `begin("visits")`: tells the upload screen "this stage is running now".
- `finished = bool(inventory) and ... is not False`: is there a condition list, and is it complete? The visits stage
  must account for every condition, so a real run needs a finished list.
- `if live and not finished: ... "waiting"`: with `--live`, it will not spend money without a finished list.
- `mode = [] if live else (["--no-calls"] if ... else ["--plan"])`: the three ways to run:
  - `[]` (nothing added): a real run, paid;
  - `--no-calls`: rebuild from saved replies, free;
  - `--plan`: only estimate the cost, free. An estimate does not need the condition list.
- `except Exception`: if the stage crashes, the error is recorded and the pipeline goes on. The flow map does not
  depend on this stage, so it should still run.
- After the run it reads `visits.json` and writes one line for the screen, for example "27 visits, 41 links,
  9 paths, 10 overlays; 0 blocking and 3 review items open". If the PDF is only part of a document, it adds
  "THE PDF IS ONLY PART OF THE PROTOCOL".
- `calls_ok`: if some AI calls failed (for example no credit), the stage is "incomplete", not "done".

## `_schedule_stage`: stage 3, the schedule program

{{code app/flowmap/pipeline.py::_schedule_stage}}

**What it does:** the same pattern as `_visits_stage`, for the schedule program.

**Line by line:**
- `found = _load(step1 / "visits" / "visits.json")`: the schedule program is written from the visit map, so it
  needs `visits.json`. If it is missing, or some of its calls failed, the stage waits.
- `mode = ...`: the same three ways (paid, rebuild, estimate).
- The result line says how many test cases the program passes, for example "4 of 4 cases pass".

## `run_pipeline`: all stages in order

{{code app/flowmap/pipeline.py::run_pipeline}}

**What it does:** runs pages, conditions, visits, schedule, flow map and review, one after the other, and returns a
summary. The upload screen in the app calls this function.

**Line by line:**
- The arguments: `live` (may it pay?), `no_llamaparse` / `llamaparse_json` (how to read the pages), `clients` (a test
  can pass a fake AI here), `on_stage` (the upload screen passes a function to show progress), `visits` and
  `schedule` (switch those stages off).
- `def stage(...)`: records one finished stage: its name, status and a short detail. It also tells the screen.
- `def begin(...)`: tells the screen a stage has started.
- **Pages:** if `protocol.md` and `pages.json` already exist, they are reused. Otherwise:
  - `if not (live or no_llamaparse or llamaparse_json or cached)`: LlamaParse costs money, so without `--live` (or
    another way to read the pages) the pipeline stops and says "needs_approval".
  - `argv = [str(source), "--out", str(step1), "--pages-only"]`: the command for step 1.
- **Conditions:**
  - `if inventory and ... is not False`: a finished list is reused, never rebuilt.
  - `version = instructions or ...`: an unfinished list is continued with the **same instructions version** it
    was started with. A saved reply is reused only for the exact same request, so a new version would quietly
    start again and, with `--live`, pay again.
- **Visits and schedule:** `if visits:` and `if visits and schedule:` call the two functions above.
- **Flow map** (the older step 3, still running beside the new one): waits for a finished condition list, then
  draws, rebuilds or estimates, in the same three ways.
- **Review:** if a flow map was drawn, the checker's problems, the inputs the app must collect, the flowchart and
  the open questions are written to the `review/` folder.
- `return _report(...)`: every exit goes through `_report`.

## `_report`: the summary files

{{code app/flowmap/pipeline.py::_report}}

**What it does:** writes `pipeline.json` (for programs) and `pipeline-report.md` (for people). It collects each
stage's cost estimate from its `plan.json`. "Ready for the reviewer" is yes only when the review stage is "ready".

## `main`: the command line

{{code app/flowmap/pipeline.py::main}}

**What it does:** reads the command-line options and calls `run_pipeline`. The exit code is 0 only when the result
is ready for review.

{{code app/flowmap/pipeline.py::main-guard}}

The usual Python line: run `main` when the file is started as a command.
