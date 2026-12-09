# Part 13. Where the AI-written program runs — `app/flowmap/sandbox.py`

The schedule program is code an AI wrote from a PDF someone uploaded, and it runs on the server, next to patient data.
So it runs in a **sandbox**: its source is checked first, and it runs in a separate, locked-down Python process with a
time limit. This file already existed for the flow map's "code tools". The only change for step 3 is an optional
`max_source` (a whole schedule program is longer than a code tool).

{{code app/flowmap/sandbox.py::doc}}

The checks, and the honest limits: a Python-level sandbox is a strong safeguard, not a proof; on Windows memory is not
capped; in production the same runner should also run inside an OS-level sandbox (a container with no network).

{{code app/flowmap/sandbox.py::imports}}

## What is allowed

{{code app/flowmap/sandbox.py::ALLOWED_MODULES}}

The only modules the code may import: `datetime`, `calendar`, `math`. Enough to count dates; nothing that reaches
files, the network or the system.

{{code app/flowmap/sandbox.py::FORBIDDEN_NAMES}}

Names the code may not use: running other code (`eval`, `exec`, `compile`, `__import__`), reading the inside of
Python (`globals`, `getattr`, `type`, `object`…), input and output (`open`, `input`, `print`), and others.

{{code app/flowmap/sandbox.py::FORBIDDEN_ATTRS}}

`format` and `format_map` are forbidden too: a format string can reach an object's hidden attributes.

{{code app/flowmap/sandbox.py::MAX_SOURCE}}

{{code app/flowmap/sandbox.py::TIMEOUT_S}}

{{code app/flowmap/sandbox.py::MAX_OUTPUT}}

The limits: 20,000 characters of code by default (the schedule program passes 150,000), 5 seconds per run, 1,000,000
characters of output.

## The small program that runs the code

{{code app/flowmap/sandbox.py::_RUNNER}}

**What it does:** this text is a tiny Python program started in a **new process** for every run. It:
- `_imp`: replaces Python's import, so only `datetime`, `calendar` and `math` can be imported;
- `_SAFE`: builds the only built-in functions the code may use (len, min, max, sorted, dict, list, str and similar
  safe ones), with no `open`, no `eval`, nothing else;
- `payload = json.loads(sys.stdin.read())`: gets the code and the record as JSON on its input;
- `exec(compile(payload["code"], ...), ns)`: runs the code with only those safe built-ins;
- `out = ns["compute"](payload["facts"], payload["this"])`: calls `compute` with the record;
- `_plain(out)`: turns dates into text, so the result is plain JSON;
- writes `{"ok": True, "value": ...}` or `{"ok": False, "error": ...}` on its output.

{{code app/flowmap/sandbox.py::_CACHE}}

Results already worked out, by a fingerprint of (code, record). The same code on the same record gives the same
answer, so it is not run twice.

## Checking the code before it runs

{{code app/flowmap/sandbox.py::validate}}

**What it does:** reads the code with Python's own parser (`ast`) **without running it**, and lists every reason it
may not run:
- empty, or longer than `max_source`;
- a syntax error;
- not exactly one `compute(facts, this)` function with two arguments;
- anything at the top level other than imports, constants and functions;
- an import of anything except datetime, calendar, math;
- an attribute or name starting with "_" (the way into Python's insides), or a forbidden name or attribute;
- `global` or `nonlocal`;
- async code or generators.

An empty list means it may run.

## Running the code on one record

{{code app/flowmap/sandbox.py::run}}

**What it does:**
1. `validate(code, max_source)`: refused code never runs.
2. The cache: the same code and record give the saved answer.
3. `subprocess.run([sys.executable, "-I", "-S", "-c", _RUNNER], input=payload, timeout=TIMEOUT_S, ...)`: a new Python
   process. `-I` isolates it (no environment variables, no user site folder, no current folder on its path); `-S`
   skips the site packages. The code and the record go in as JSON; nothing else is shared.
4. Too slow: "the code took longer than 5 s". Too much output, or no readable output: an error with the last lines of
   its error output.
It never raises: every problem comes back as `{"ok": False, "error": ...}`.

{{code app/flowmap/sandbox.py::run_tests}}

Used by the flow map's code tools, not by step 3: runs a code tool's own tests (at least 2, written independently).
Step 3 does not need it: its cases are made by the program from the visit map (Part 10).
