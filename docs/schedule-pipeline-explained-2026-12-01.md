# The protocol-to-schedule pipeline, explained piece by piece

Made on 1 December 2026 by `backend/scripts/code_walkthrough.py`. The code in this file is copied from the real files
each time it is made, with the real line numbers, so it is always the code that runs. The explanations are written by
hand in `docs/code-walkthrough/*.md`. If the code changes, rerun the script.

## How to read this file

- Each section shows one piece of code (a function, a class part, or a group of constants), then explains it.
- **"What it does"** says the job of the piece in plain words.
- **"Line by line"** goes through the lines that matter. A line is named by a short quote of its code, for example
  `if at != START`. Lines that only build a message or copy a value are grouped together.
- The files come in the order the pipeline runs them. If you want the newest part first, start at Part 5.

## The big picture

A protocol PDF goes in. A schedule for each participant comes out. In between, there are five stages. Two kinds of
worker do the stages:

- **The AI** reads the protocol and writes things down (always with a quote from the page).
- **The program** checks what the AI wrote, builds what can be built without the AI (paths, test cases, dates), and
  sends mistakes back to the AI.

```
protocol PDF
 │
 ├─ 1  pages ............... PROGRAM (+ LlamaParse service): every page kept exactly
 │                           code: app/protocol_v3/__main__.py, parse.py (not explained here, see the appendix)
 │
 ├─ 2  conditions .......... AI per section, PROGRAM checks quotes: every "if X happens, Y must happen"
 │                           code: app/protocol_v3/conditions/ (the shared parts are explained in Part 2)
 │
 ├─ 2b visits and paths .... AI per section, PROGRAM checks and builds every complete path
 │                           code: app/protocol_v3/visits/  (Parts 4 to 9)
 │
 ├─ 3  schedule program .... PROGRAM makes test cases, AI writes ONE program for the protocol,
 │                           PROGRAM runs it on every case and sends failures back
 │                           code: app/protocol_v3/schedule/  (Parts 10 to 12)
 │
 └─ patient dates .......... the saved program runs on one participant's record (in the sandbox, Part 13)
```

The command that runs all of them is `python -m app.flowmap.pipeline` (Part 1).

## A running example

The explanations use small real examples. Two of them come back often:

1. **From the CLEAR protocol (the one you uploaded):** *"After providing informed consent, each participant will
   complete a Screening Visit and a 28-day Washout Period (if necessary) between Day (D)-49 and D-8."* In stage 2 this
   is a condition. In stage 2b it becomes a visit (Screening, between D-49 and D-8, counted from D1) and a branch
   (washout needed: yes or no).
2. **From NCT01852942:** Day 0 is recorded on 4 January 2027. The Day 14 visit is counted from Day 0, so it is on
   18 January. Month 1 is one calendar month later, 4 February.

## Words used everywhere

| Word | Meaning |
|---|---|
| **section** | A part of the protocol cut at its own headings (for example "8.2 Schedule of events"). Each AI call works on one section but sees the whole protocol. |
| **prefix** | The first two messages of every AI request: the instructions and the complete protocol. They are the same in every request of a stage, so the AI provider keeps them in its cache and charges less. |
| **task** | The last message of a request: what to do now (for example "DETAIL section S07"). |
| **saved reply** | Every AI reply is saved in a `calls/` folder with a key. If the same request is made again, the saved reply is used and nothing is paid. |
| **evidence / quote** | A piece of text copied from one page. The program checks that it is really on that page. |
| **F value** | How the AI writes a fact: `{"s": "stated", "v": "6 months", "ev": ["e1"]}`. `s` says if the protocol states it (`stated`), does not say (`not_specified`), it does not apply (`na`), or it is unclear (`unresolved`). |
| **visit map** | The output of stage 2b: visits, events, branches, links, paths, with quotes (`visits.json`). |
| **path** | One complete route a participant can take, from the first visit to an end. Built by the program. |
| **overlay** | Something that can happen at any time (withdrawal, pregnancy). It is shown on the paths it can reach, not multiplied into more paths. |
| **case** | A test for the schedule program: a pretend participant record and what must come out. |
| **sandbox** | A separate, locked-down Python process where AI-written code runs. |

# Part 1. The whole pipeline in one command — `app/flowmap/pipeline.py`

This file does no reading of the protocol itself. It calls each stage in order, decides for each one whether it may
spend money, and writes a short report of what happened.

## The file's description

`app/flowmap/pipeline.py` lines 1–25

```python
 1  """The whole pipeline in one command: protocol PDF → checked flow map → schedules for test participants.
 2  
 3      python -m app.flowmap.pipeline <protocol.pdf> --out <dir> [--live] [--no-llamaparse | --llamaparse-json <file>]
 4                                     [--participants <dir>]
 5  
 6  The stages, each in its own folder and each resumable (a stage reuses every saved reply, so a rerun repeats nothing):
 7  1. **pages** (`<out>/step1`): every PDF page kept exactly; LlamaParse adds table layout and picture text
 8     (`app.protocol_v3`, `--pages-only`).
 9  2. **conditions** (`<out>/step1/conditions`): every "if X happens, Y changes" requirement, with page quotes
10     (`app.protocol_v3.conditions`).
11  2b. **visits** (`<out>/step1/visits`): every visit, event, branch and link with page quotes, and every complete path,
12     computed by the program (`app.protocol_v3.visits`; `--no-visits` skips it). The flow map does not read it yet.
13  2c. **schedule** (`<out>/step1/schedule`): the protocol's schedule program, written by the AI from the visit map and
14     accepted when it passes every case made from that map (`app.protocol_v3.schedule`; `--no-schedule` skips it).
15  3. **flow map** (`<out>/step1/flowmap`): the map drawn from the conditions, checked, corrected, with traceability and
16     the proof report (`app.flowmap.draw`).
17  4. **review** (`<out>/review`): the checker's problems, the inputs the app must collect, the flowchart, and the
18     questions to answer.
19  5. **report** (`<out>/pipeline-report.md`, `pipeline.json`).
20  
21  **Paid calls happen only with `--live`.** Without it:
22  - a stage with saved replies is rebuilt from them (`--no-calls`);
23  - a stage without them is only estimated (`--plan`);
24  - LlamaParse runs only with `--live`, unless `--no-llamaparse`, `--llamaparse-json` or a saved reply is used.
25  """
```

**What it says:** the list of stages and the most important rule: **paid calls happen only with `--live`**. Without
`--live`, a stage that already has saved replies is rebuilt from them for free, and a stage without saved replies is
only estimated.

## Imports

`app/flowmap/pipeline.py` lines 27–39

```python
27  from __future__ import annotations
28  
29  import argparse
30  import contextlib
31  import io
32  import json
33  from pathlib import Path
34  import sys
35  import time
36  from typing import Any, Callable
37  
38  from .check import check_map, required_inputs
39  from .graph import graph
```

- `contextlib` and `io` are used to catch everything a stage prints, so it can be saved to a log file.
- `check_map`, `required_inputs` and `graph` belong to the older flow map (stage "review" at the end).

## `_call`: run one stage and keep what it printed

`app/flowmap/pipeline.py` lines 42–52

```python
42  def _call(main: Callable[..., int], argv: list[str], log_path: Path, **kwargs) -> tuple[int, str]:
43      buffer = io.StringIO()
44      with contextlib.redirect_stdout(buffer):
45          try:
46              code = main(argv, **kwargs)
47          except SystemExit as exc:  # argparse errors
48              code = int(exc.code or 2)
49      text = buffer.getvalue()
50      log_path.parent.mkdir(parents=True, exist_ok=True)
51      log_path.write_text(text, encoding="utf-8")
52      return int(code or 0), text
```

**What it does:** every stage has its own command line (`main(argv)`). `_call` runs that `main` as if it was typed in
a terminal, but inside the same Python process.

**Line by line:**
- `with contextlib.redirect_stdout(buffer)`: everything the stage prints goes into `buffer` instead of the screen.
- `except SystemExit`: when a command line gets wrong arguments, Python's `argparse` stops with `SystemExit`. This
  turns that into an exit code instead of stopping the whole pipeline.
- `log_path.write_text(text)`: the printed text is saved, for example to `logs/2b-visits.log`.
- It returns the exit code (0 means it went well) and the printed text.

## Three small helpers

`app/flowmap/pipeline.py` lines 55–57

```python
55  def _has_saved_calls(folder: Path) -> bool:
56      calls = folder / "calls"
57      return calls.is_dir() and any(p.stem != "prewarm" for p in calls.glob("*.json"))
```

`_has_saved_calls`: does this stage's `calls/` folder already hold at least one saved reply (other than the prewarm
call, which only fills the cache)? If yes, the stage can be rebuilt for free.

`app/flowmap/pipeline.py` lines 60–61

```python
60  def _load(path: Path) -> Any:
61      return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
```

`_load`: read a JSON file, or `None` if the file is not there.

`app/flowmap/pipeline.py` lines 64–65

```python
64  def _tail(text: str, n: int = 6) -> str:
65      return "\n".join(line for line in text.strip().splitlines()[-n:])
```

`_tail`: the last 6 lines of a printed text. Used to show why a stage failed.

## `_visits_stage`: stage 2b

`app/flowmap/pipeline.py` lines 68–103

```python
 68  def _visits_stage(step1: Path, logs: Path, live: bool, clients: dict[str, Any], inventory: Any,
 69                    stage: Callable[..., dict[str, Any]], begin: Callable[[str], None]) -> None:
 70      from ..protocol_v3.visits.__main__ import main as visits_main
 71  
 72      begin("visits")
 73      visit_dir = step1 / "visits"
 74      finished = bool(inventory) and (inventory.get("run") or {}).get("complete") is not False
 75      if live and not finished:
 76          stage("visits", "waiting", "needs a finished condition list first")
 77          return
 78      # Without --live: rebuilt from saved replies, or only estimated (an estimate needs no condition list).
 79      mode = [] if live else (["--no-calls"] if finished and _has_saved_calls(visit_dir) else ["--plan"])
 80      try:
 81          code, text = _call(visits_main, [str(step1), *mode], logs / "2b-visits.log", client=clients.get("visits"))
 82      except Exception as error:  # noqa: BLE001 - recorded on the stage; the later stages still run
 83          stage("visits", "failed", f"{type(error).__name__}: {error}")
 84          return
 85      found = _load(visit_dir / "visits.json")
 86      if mode == ["--plan"]:
 87          plan = _load(visit_dir / "plan.json") or {}
 88          tables = _load(visit_dir / "reports" / "tables.json") or {}
 89          stage("visits", "planned", f"no calls made; estimate {(plan.get('cost') or {}).get('total')} USD; "
 90                                     f"{tables.get('note') or 'tables not read'}"
 91                                     + (" (estimated before the condition list)" if plan.get("beforeConditionList") else "")
 92                                     + ". Rerun with --live to build it.", exitCode=code)
 93      elif code == 0 and found:
 94          counts = found.get("counts") or {}
 95          partial = (found.get("document") or {}).get("partial")
 96          detail = (f"{counts.get('visits')} visits, {counts.get('links')} links, {counts.get('paths')} paths, "
 97                    f"{counts.get('overlays')} overlays; {counts.get('blocking')} blocking and {counts.get('review')} "
 98                    "review items open" + ("; THE PDF IS ONLY PART OF THE PROTOCOL" if partial else ""))
 99          calls_ok = (found.get("run") or {}).get("callsComplete", True)
100          stage("visits", ("done" if live else "rebuilt") if calls_ok else "incomplete", detail, exitCode=code,
101                blocking=counts.get("blocking"), complete=(found.get("run") or {}).get("complete"))
102      else:
103          stage("visits", "failed", _tail(text), exitCode=code)
```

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

`app/flowmap/pipeline.py` lines 106–133

```python
106  def _schedule_stage(step1: Path, logs: Path, live: bool, clients: dict[str, Any],
107                      stage: Callable[..., dict[str, Any]], begin: Callable[[str], None]) -> None:
108      from ..protocol_v3.schedule.__main__ import main as schedule_main
109  
110      begin("schedule")
111      folder = step1 / "schedule"
112      found = _load(step1 / "visits" / "visits.json")
113      if not found or not (found.get("run") or {}).get("callsComplete", True):
114          stage("schedule", "waiting", "needs a finished visit map first")
115          return
116      mode = [] if live else (["--no-calls"] if _has_saved_calls(folder) else ["--plan"])
117      try:
118          code, text = _call(schedule_main, [str(step1), *mode], logs / "2c-schedule.log", client=clients.get("schedule"))
119      except Exception as error:  # noqa: BLE001 - recorded on the stage; the later stages still run
120          stage("schedule", "failed", f"{type(error).__name__}: {error}")
121          return
122      report = _load(folder / "report.json")
123      if mode == ["--plan"]:
124          plan = _load(folder / "plan.json") or {}
125          stage("schedule", "planned", f"no calls made; {plan.get('cases')} cases from the visit map; estimate "
126                                       f"{(plan.get('cost') or {}).get('total')} USD. Rerun with --live to write it.",
127                exitCode=code)
128      elif code == 0 and report:
129          detail = f"{report['cases']['passed']} of {report['cases']['of']} cases pass"
130          status = ("done" if live else "rebuilt") if report.get("callsComplete") else "incomplete"
131          stage("schedule", status, detail, exitCode=code, complete=report.get("complete"))
132      else:
133          stage("schedule", "failed", _tail(text), exitCode=code)
```

**What it does:** the same pattern as `_visits_stage`, for the schedule program.

**Line by line:**
- `found = _load(step1 / "visits" / "visits.json")`: the schedule program is written from the visit map, so it
  needs `visits.json`. If it is missing, or some of its calls failed, the stage waits.
- `mode = ...`: the same three ways (paid, rebuild, estimate).
- The result line says how many test cases the program passes, for example "4 of 4 cases pass".

## `run_pipeline`: all stages in order

`app/flowmap/pipeline.py` lines 136–256

```python
136  def run_pipeline(source: Path, out: Path, *, live: bool = False, no_llamaparse: bool = False,
137                   llamaparse_json: Path | None = None, participants: Path | None = None,
138                   instructions: str | None = None, clients: dict[str, Any] | None = None,
139                   log: Callable[[str], None] = print,
140                   on_stage: Callable[[str, str, str], None] | None = None, visits: bool = True,
141                   schedule: bool = True) -> dict[str, Any]:
142      from ..protocol_v3.__main__ import main as pages_main
143      from ..protocol_v3.conditions.__main__ import main as conditions_main
144      from .draw.__main__ import main as draw_main
145  
146      clients = clients or {}
147      out = Path(out)
148      step1 = out / "step1"
149      logs = out / "logs"
150      stages: list[dict[str, Any]] = []
151      started = time.strftime("%Y-%m-%dT%H:%M:%S")
152  
153      def stage(name: str, status: str, detail: str, **extra) -> dict[str, Any]:
154          item = {"stage": name, "status": status, "detail": detail, **extra}
155          stages.append(item)
156          log(f"[{name}] {status}: {detail}")
157          if on_stage:
158              on_stage(name, status, detail)
159          return item
160  
161      def begin(name: str) -> None:  # lets a caller (the upload screen) show the stage that is running
162          if on_stage:
163              on_stage(name, "running", "")
164  
165      # 1. pages
166      begin("pages")
167      if (step1 / "protocol.md").is_file() and (step1 / "pages.json").is_file():
168          stage("pages", "reused", f"{step1 / 'pages.json'} already built")
169      else:
170          cached = (step1 / "llamaparse.json").is_file()
171          if not (live or no_llamaparse or llamaparse_json or cached):
172              stage("pages", "needs_approval", "LlamaParse is a paid service: rerun with --live, or use --no-llamaparse "
173                                               "(PDF text only) or --llamaparse-json <saved reply>")
174              return _report(out, started, stages, live)
175          argv = [str(source), "--out", str(step1), "--pages-only"]
176          if no_llamaparse:
177              argv.append("--no-llamaparse")
178          if llamaparse_json:
179              argv += ["--llamaparse-json", str(llamaparse_json)]
180          code, text = _call(pages_main, argv, logs / "1-pages.log")
181          if code != 0:
182              stage("pages", "failed", _tail(text), exitCode=code)
183              return _report(out, started, stages, live)
184          stage("pages", "done", f"{step1 / 'pages.json'} and {step1 / 'protocol.md'}")
185  
186      # 2. conditions
187      begin("conditions")
188      cond_dir = step1 / "conditions"
189      inventory = _load(cond_dir / "inventory.json")
190      if inventory and (inventory.get("run") or {}).get("complete") is not False:
191          stage("conditions", "reused", f"{len(inventory.get('conditions') or {})} conditions in "
192                                        f"{cond_dir / 'inventory.json'}")
193      else:
194          mode = [] if live else (["--no-calls"] if _has_saved_calls(cond_dir) else ["--plan"])
195          # Resume with the instructions the saved replies were made with: a reply is reused only for the same request,
196          # so a different version would quietly start the list again (and, with --live, pay for it again).
197          version = instructions or ((inventory or {}).get("run") or {}).get("instructions")
198          argv = [str(step1), *mode, *(["--instructions", version] if version else [])]
199          code, text = _call(conditions_main, argv, logs / "2-conditions.log", client=clients.get("conditions"))
200          inventory = _load(cond_dir / "inventory.json")
201          if mode == ["--plan"]:
202              plan = _load(cond_dir / "plan.json") or {}
203              stage("conditions", "planned", "no calls made; estimate "
204                    f"{(plan.get('cost') or {}).get('total')} USD. Rerun with --live to build it.", exitCode=code)
205          elif inventory and (inventory.get("run") or {}).get("complete") is not False:
206              stage("conditions", "done" if live else "rebuilt", f"{len(inventory.get('conditions') or {})} conditions",
207                    exitCode=code)
208          else:
209              stage("conditions", "incomplete", _tail(text), exitCode=code)
210  
211      # 2b. visits and paths (step 2, after the condition list). The flow map does not read it yet, so a failure here
212      # is reported and the later stages still run.
213      if visits:
214          _visits_stage(step1, logs, live, clients, inventory, stage, begin)
215      # 2c. the schedule program from the visit map (the new step 3; the flow map below still runs beside it).
216      if visits and schedule:
217          _schedule_stage(step1, logs, live, clients, stage, begin)
218  
219      # 3. flow map
220      begin("flowmap")
221      map_dir = step1 / "flowmap"
222      if not inventory or (inventory.get("run") or {}).get("complete") is False:
223          stage("flowmap", "waiting", "needs a finished condition list first")
224      else:
225          mode = [] if live else (["--no-calls"] if _has_saved_calls(map_dir) else ["--plan"])
226          argv = [str(step1), "--out", str(map_dir), *mode]
227          if participants:
228              argv += ["--participants", str(participants)]
229          code, text = _call(draw_main, argv, logs / "3-flowmap.log", client=clients.get("draw"))
230          if mode == ["--plan"]:
231              plan = _load(map_dir / "plan.json") or {}
232              stage("flowmap", "planned", f"no calls made; estimate {(plan.get('cost') or {}).get('total')} USD for "
233                    f"{(plan.get('totals') or {}).get('calls')} calls. Rerun with --live to draw it.", exitCode=code)
234          elif (map_dir / "map.json").is_file():
235              stage("flowmap", "done" if live else "rebuilt", _tail(text, 3), exitCode=code)
236          else:
237              stage("flowmap", "failed", _tail(text), exitCode=code)
238  
239      # 4. review
240      fmap = _load(map_dir / "map.json")
241      if fmap:
242          begin("review")
243          review = out / "review"
244          review.mkdir(parents=True, exist_ok=True)
245          problems = [p.as_dict() for p in check_map(fmap)]
246          (review / "problems.json").write_text(json.dumps(problems, ensure_ascii=False, indent=1), encoding="utf-8")
247          (review / "inputs.json").write_text(json.dumps(required_inputs(fmap), ensure_ascii=False, indent=1),
248                                              encoding="utf-8")
249          (review / "graph.json").write_text(json.dumps(graph(fmap), ensure_ascii=False, indent=1), encoding="utf-8")
250          questions = [q for q in fmap.get("questions", []) if not (q.get("answer") or {}).get("text")]
251          (review / "questions.json").write_text(json.dumps(questions, ensure_ascii=False, indent=1), encoding="utf-8")
252          blocking = sum(p["blocking"] for p in problems)
253          stage("review", "ready" if not blocking else "blocked",
254                f"{blocking} blocking problems; {len(questions)} reviewer questions to answer", blocking=blocking,
255                questions=len(questions))
256      return _report(out, started, stages, live)
```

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

`app/flowmap/pipeline.py` lines 259–282

```python
259  def _report(out: Path, started: str, stages: list[dict[str, Any]], live: bool) -> dict[str, Any]:
260      step1 = out / "step1"
261      estimates = {name: ((_load(step1 / folder / "plan.json") or {}).get("cost") or {}).get("total")
262                   for name, folder in (("conditions", "conditions"), ("visits", "visits"), ("schedule", "schedule"),
263                                        ("flowmap", "flowmap"))}
264      proof = _load(step1 / "flowmap" / "reports" / "proof.json")
265      review = next((s for s in stages if s["stage"] == "review"), None)
266      ready = bool(review and review["status"] == "ready")
267      result = {"started": started, "live": live, "stages": stages, "estimatesUsd": estimates, "proof": proof,
268                "readyForReview": ready, "out": str(out)}
269      out.mkdir(parents=True, exist_ok=True)
270      (out / "pipeline.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
271      lines = ["# Protocol pipeline report", "", f"Started {started}; paid calls {'allowed (--live)' if live else 'not made'}.",
272               "", "| Stage | Status | Detail |", "|---|---|---|"]
273      for s in stages:
274          lines.append(f"| {s['stage']} | {s['status']} | {str(s['detail']).replace(chr(10), ' ').replace('|', '/')} |")
275      lines += ["", f"Estimates (USD): condition list {estimates['conditions']}, visits and paths {estimates['visits']}, "
276                    f"schedule program {estimates['schedule']}, flow map {estimates['flowmap']}."]
277      if proof:
278          lines.append(f"Proof: {json.dumps(proof)}")
279      lines.append("")
280      lines.append("Ready for the reviewer: **yes**" if ready else "Ready for the reviewer: **not yet** (see the stages above)")
281      (out / "pipeline-report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
282      return result
```

**What it does:** writes `pipeline.json` (for programs) and `pipeline-report.md` (for people). It collects each
stage's cost estimate from its `plan.json`. "Ready for the reviewer" is yes only when the review stage is "ready".

## `main`: the command line

`app/flowmap/pipeline.py` lines 285–303

```python
285  def main(argv: list[str] | None = None) -> int:
286      parser = argparse.ArgumentParser(prog="python -m app.flowmap.pipeline", description=__doc__,
287                                       formatter_class=argparse.RawDescriptionHelpFormatter)
288      parser.add_argument("source", type=Path, help="the protocol PDF")
289      parser.add_argument("--out", type=Path, required=True)
290      parser.add_argument("--live", action="store_true", help="allow paid calls (LlamaParse, the model)")
291      parser.add_argument("--no-llamaparse", action="store_true", help="use the PDF's own text only")
292      parser.add_argument("--llamaparse-json", type=Path, help="a saved LlamaParse reply")
293      parser.add_argument("--participants", type=Path, help="test participants with hand-checked expected dates")
294      parser.add_argument("--instructions", help="condition-list instructions version (default: the version an "
295                                                 "unfinished list in --out was made with, else the stage's default)")
296      parser.add_argument("--no-visits", action="store_true", help="skip the visits-and-paths stage (step 2b)")
297      parser.add_argument("--no-schedule", action="store_true", help="skip the schedule-program stage (step 2c)")
298      args = parser.parse_args(argv)
299      result = run_pipeline(args.source, args.out, live=args.live, no_llamaparse=args.no_llamaparse,
300                            llamaparse_json=args.llamaparse_json, participants=args.participants,
301                            instructions=args.instructions, visits=not args.no_visits, schedule=not args.no_schedule)
302      print(f"Wrote {Path(result['out']) / 'pipeline-report.md'}")
303      return 0 if result["readyForReview"] else 1
```

**What it does:** reads the command-line options and calls `run_pipeline`. The exit code is 0 only when the result
is ready for review.

`app/flowmap/pipeline.py` lines 306–307

```python
306  if __name__ == "__main__":
307      sys.exit(main())
```

The usual Python line: run `main` when the file is started as a command.

# Part 2. The machinery every AI stage shares — `app/protocol_v3/conditions/run.py` and `requests.py`

The condition list (stage 2) was built first. Its `Run` class already knew how to call the AI cheaply, save every
reply, check quotations and split a section that is too long. The visits stage (`VisitRun`) and the schedule stage
(`ScheduleRun`) are **subclasses** of `Run`: they reuse these methods and add their own steps. So you only need to
understand these methods once.

This part shows only the pieces the new stages reuse, and the pieces changed on 1 December for "no closed lists".
The rest of the condition list (its own extraction, review and consolidation) is summarised in the appendix.

## The settings of a run

`app/protocol_v3/conditions/run.py` lines 49–73

```python
49  @dataclass
50  class Settings:
51      model: str = "gpt-6-sol"
52      reasoning_effort: str | None = "medium"
53      cache_ttl: str = "12h"
54      parallel: int = 4
55      per_minute: int = 10
56      full_text_max_tokens: int = 255_000
57      allow_long_context: bool = False
58      model_max_input: int = 922_000
59      target_copy: bool = True
60      max_section_tokens: int = 8_000
61      min_section_tokens: int = 800
62      hit_rate_floor: float = 0.8
63      #: Instructions version (requests.VERSIONS) and switches (requests.OPTIONS) for the run.
64      instructions: str = rq.INSTRUCTIONS_VERSION
65      options: tuple[str, ...] = ()
66      #: "explicit": a cache breakpoint after each shared block, so the varying task is billed as ordinary input;
67      #: "implicit": the provider chooses (it then writes each whole request, task included, to the cache).
68      cache_mode: str = "explicit"
69      #: Output per call and conditions per section, measured on the first NCT01852942 run (2026-11-27):
70      #: extraction 8.5k tokens per section on average (up to 24k), review 2.3k, repair 0.4k, 22 conditions per section.
71      est_output: dict[str, int] = field(default_factory=lambda: {
72          "extract": 8500, "review": 2500, "repair": 1500, "consolidate": 8000, "outline": 1500})
73      est_conditions_per_section: int = 22
```

**What it is:** all the knobs of a run, with their defaults. The visits and schedule stages make their own copy
(`VisitSettings`, `ScheduleSettings`) that changes only a few of them.

- `model`, `reasoning_effort`: which AI model and how hard it thinks.
- `cache_ttl = "12h"`: how long the provider keeps the shared prefix in its cache.
- `parallel = 4`, `per_minute = 10`: at most 4 calls at the same time, at most 10 started per minute.
- `full_text_max_tokens`: the protocol must fit in one request; a protocol longer than this stops the run instead of
  being cut.
- `max_section_tokens`, `min_section_tokens`: how big a section may be.
- `cache_mode = "explicit"`: tell the provider exactly where the cached part ends (after the protocol), so the task
  after it is billed as normal input, not as a cache write.
- `est_output`: guessed reply sizes, only used for the cost estimate.

## Counting tokens

`app/protocol_v3/conditions/run.py` lines 76–83

```python
76  def token_counter() -> tuple[Callable[[str], int], str]:
77      try:
78          import tiktoken
79  
80          enc = tiktoken.get_encoding("o200k_base")
81          return (lambda text: len(enc.encode(text, disallowed_special=()))), "o200k_base (local estimate)"
82      except ImportError:  # pragma: no cover - tiktoken is in requirements
83          return (lambda text: math.ceil(len(text) / 4)), "characters / 4 (rough)"
```

Returns a function that counts tokens (the units the AI provider charges for). It uses `tiktoken` when it is
installed; otherwise it guesses "characters divided by 4". Only used for estimates and size limits.

`app/protocol_v3/conditions/run.py` lines 86–87

```python
86  def _sha(text: str) -> str:
87      return hashlib.sha256(text.encode("utf-8")).hexdigest()
```

A fingerprint (SHA-256) of a text. Two texts with the same fingerprint are exactly the same. Used to recognise "the
same request again".

`app/protocol_v3/conditions/run.py` lines 45–46

```python
45  class StopRun(RuntimeError):
46      pass
```

The error a run raises when it must stop on purpose, with a message for a person (for example "No condition list").

## The Run class

`app/protocol_v3/conditions/run.py` lines 90–90

```python
90  class Run:
```

`app/protocol_v3/conditions/run.py` lines 91–114

```python
 91      def __init__(self, step1: Path, out: Path, client: Any, settings: Settings, log: Callable[[str], None] = print):
 92          self.step1, self.out, self.client, self.s, self.log = Path(step1), Path(out), client, settings, log
 93          self.pages_doc = json.loads((self.step1 / "pages.json").read_text(encoding="utf-8"))
 94          self.markdown = (self.step1 / "protocol.md").read_text(encoding="utf-8")
 95          reply_path = self.step1 / "llamaparse.json"
 96          self.reply = json.loads(reply_path.read_text(encoding="utf-8")).get("reply") if reply_path.is_file() else None
 97          self.pdf_bytes = (self.step1 / "source.pdf").read_bytes()
 98          self.records = {r["page"]: r for r in self.pages_doc["pages"]}
 99          self.index = verify.PageIndex(self.pages_doc)
100          self.prefix = rq.prefix(self.markdown, settings.instructions, tuple(settings.options))
101          self.prefix_sha = rq.prefix_sha(self.prefix)
102          self.instructions_id = rq.instructions_id(settings.instructions, tuple(settings.options))
103          self.count, self.counter_name = token_counter()
104          self.usage_records: list[dict[str, Any]] = []
105          self._lock = threading.Lock()
106          self._next_start = 0.0
107          self.sections: list[sec_mod.Section] = []
108          self.section_report: dict[str, Any] = {}
109          self.results: dict[str, dict[str, Any]] = {}
110          self.halted: CallError | None = None
111          self.failures: list[dict[str, Any]] = []
112          self.no_calls = False  # build everything from saved replies only (reports after a code change; free)
113          (self.out / "calls").mkdir(parents=True, exist_ok=True)
114          (self.out / "reports").mkdir(parents=True, exist_ok=True)
```

**What it does:** loads what step 1 made (`pages.json`, `protocol.md`, the LlamaParse reply and the PDF), builds the
prefix and its fingerprint, and makes the `calls/` and `reports/` folders. The visits and schedule stages write their
own `__init__` (they load other files), but they set the same fields, because the methods below use them:
`self.prefix`, `self.prefix_sha`, `self.instructions_id`, `self.count`, `self.usage_records`, `self._lock`,
`self._next_start`, `self.halted`, `self.failures`, `self.no_calls`.

### Not starting too many calls per minute

`app/protocol_v3/conditions/run.py` lines 119–126

```python
119      def _throttle(self) -> None:
120          interval = 60.0 / max(self.s.per_minute, 1)
121          with self._lock:
122              now = time.monotonic()
123              start = max(now, self._next_start)
124              self._next_start = start + interval
125          if start > now:
126              time.sleep(start - now)
```

**What it does:** spaces out the calls. With `per_minute = 10`, each call starts at least 6 seconds after the one
before. `self._lock` makes this safe when several threads call at once: each thread books the next free start time,
then waits until it comes.

### What makes two requests "the same"

`app/protocol_v3/conditions/run.py` lines 128–135

```python
128      def _meta(self, task: str, shared: dict[str, Any] | None = None) -> dict[str, Any]:
129          """What a saved reply must match to be reused (the cache mode is left out: it changes billing, not
130          the answer). ci-1 calls keep exactly the keys they were saved with."""
131          meta = {"prefixSha": self.prefix_sha, "instructions": self.instructions_id, "model": self.s.model,
132                  "effort": self.s.reasoning_effort, "taskSha": _sha(task)}
133          if shared is not None:
134              meta["sharedSha"] = _sha(shared["content"])
135          return meta
```

**What it does:** the "key" of a request. A saved reply is reused only if all of these are equal: the prefix
fingerprint (same protocol, same instructions), the instructions version, the model, the reasoning effort, the task
fingerprint, and the shared-block fingerprint if there is one. Change any of them and the call is made again.

### Recording the cost of each call

`app/protocol_v3/conditions/run.py` lines 137–144

```python
137      def _record(self, key: str, stage: str, section: str, attempt: int, reply: dict[str, Any], reused: bool) -> None:
138          counts = us.normalize(reply.get("usage"))
139          record = {"key": key, "stage": stage, "section": section, "attempt": attempt, "model": self.s.model,
140                    "effort": self.s.reasoning_effort, "ttl": self.s.cache_ttl, "prefixSha": self.prefix_sha,
141                    "usage": counts, "cost": us.cost(self.s.model, counts, self.s.cache_ttl, tier=us.tier_of(reply)),
142                    "latency": reply.get("latency"), "status": reply.get("status"), "reused": reused}
143          with self._lock:
144              self.usage_records.append(record)
```

**What it does:** for every call (new or reused), stores the token counts the provider reported and the cost worked
out from the price table. `reused=True` means it was a saved reply and was not paid again.

### Making one AI call

`app/protocol_v3/conditions/run.py` lines 146–179

```python
146      def call(self, stage: str, section: str, attempt: int, task: str,
147               shared: dict[str, Any] | None = None) -> tuple[Any, dict[str, Any]]:
148          """One request: the run's prefix, an optional second shared block (identical for every call of a
149          stage, cached after the first), then the task. Breakpoints follow the protocol and the shared block."""
150          key = f"{stage}.{section}.{attempt}"
151          path = self.out / "calls" / f"{key}.json"
152          meta = self._meta(task, shared)
153          if path.is_file():
154              saved = json.loads(path.read_text(encoding="utf-8"))
155              if saved.get("meta") == meta and (saved.get("reply") or {}).get("status") == "complete":
156                  self._record(key, stage, section, attempt, saved["reply"], reused=True)
157                  return self._parse(saved["reply"]), saved["reply"]
158          if self.halted is not None:
159              raise CallError(self.halted.code, f"not called after an earlier failure: {self.halted}")
160          if self.no_calls:
161              self.failures.append({"key": key, "code": "no_calls", "error": "no saved reply; --no-calls was given"})
162              raise CallError("no_calls", "no saved reply for this call and --no-calls was given")
163          messages = rq.with_task(self.prefix + ([shared] if shared else []), task)
164          if rq.prefix_sha(messages) != self.prefix_sha:  # pragma: no cover - guards future edits
165              raise StopRun("A request's shared prefix differs from the run's prefix; it would miss the cache.")
166          breakpoints = (1, 2) if shared else (1,)
167          self._throttle()
168          self.log(f"  calling the model: {key}")
169          try:
170              reply = dict(self.client.call(messages, breakpoints))
171          except CallError as error:
172              if error.code in ("no_credits", "auth", "no_api_key", "unavailable"):
173                  self.halted = error
174              self.failures.append({"key": key, "code": error.code, "error": str(error)[:500]})
175              raise
176          path.write_text(json.dumps({"meta": meta, "task": task, "reply": reply}, ensure_ascii=False, indent=1),
177                          encoding="utf-8")
178          self._record(key, stage, section, attempt, reply, reused=False)
179          return self._parse(reply), reply
```

**What it does:** the single place where every AI request is made.

**Line by line:**
- `key = f"{stage}.{section}.{attempt}"`: the file name of the saved reply, for example `detail.S07.0.json`.
- `if path.is_file(): ... if saved.get("meta") == meta and ... "complete"`: a saved reply with the same key is
  reused and nothing is paid.
- `if self.halted is not None`: after a fatal error (no credit, no key), no more calls are made.
- `if self.no_calls`: in `--no-calls` mode a missing reply is recorded as a failure, not called.
- `messages = rq.with_task(self.prefix + ([shared] if shared else []), task)`: the request is: instructions,
  protocol, (optionally) one shared block, then the task.
- `if rq.prefix_sha(messages) != self.prefix_sha`: a safety check that the request really starts with the same
  prefix, so it will be served from the cache.
- `breakpoints = (1, 2) if shared else (1,)`: where the cached part ends: after message 1 (the protocol), and after
  message 2 (the shared block) when there is one.
- `self.client.call(messages, breakpoints)`: the real call to the provider (in `client.py`, see the appendix).
- `except CallError as error: if error.code in ("no_credits", "auth", ...)`: these errors stop all further calls.
- `path.write_text(...)`: the new reply is saved with its key and task, so a later run can reuse it.

### Reading a reply as JSON

`app/protocol_v3/conditions/run.py` lines 181–188

```python
181      @staticmethod
182      def _parse(reply: dict[str, Any]) -> Any:
183          if reply.get("status") != "complete" or not (reply.get("text") or "").strip():
184              return None
185          try:
186              return parse_json_tolerant(reply["text"])
187          except Exception:  # noqa: BLE001 - any unreadable reply is handled as "no usable reply"
188              return None
```

Turns the reply text into data. `parse_json_tolerant` also accepts small mistakes in the JSON. An unreadable reply
becomes `None`, which the caller treats as "no usable reply". (The schedule stage does not use this: its reply is
Python code, read by `program.extract`.)

### Cutting the protocol into sections

`app/protocol_v3/conditions/run.py` lines 193–206

```python
193      def build_sections(self, allow_ai_outline: bool = True) -> None:
194          from ...kit.pdf_input import open_pdf
195  
196          def outline(candidates: list[dict[str, Any]]) -> list[int]:
197              parsed, _ = self.call("outline", "all", 0, rq.task_outline(candidates))
198              return [int(x) for x in (parsed or {}).get("headings") or [] if isinstance(x, (int, str)) and str(x).isdigit()]
199  
200          with open_pdf(self.pdf_bytes) as doc:
201              self.sections, self.section_report = sec_mod.build(
202                  self.pages_doc, doc, self.reply, count=self.count, max_tokens=self.s.max_section_tokens,
203                  min_tokens=self.s.min_section_tokens, outline=outline if allow_ai_outline else None)
204          problems = sec_mod.check_ownership(self.sections, self.pages_doc)
205          if problems:
206              raise StopRun("Not every page is owned by exactly one section: " + "; ".join(problems[:5]))
```

**What it does:** uses `sections.py` to cut the protocol at its own headings. The AI outline (`outline`) is only used
when the program cannot find usable headings. `check_ownership` makes sure every page belongs to exactly one section,
so nothing is left out. The visits stage uses this only for an estimate made before the condition list exists;
normally it reuses the condition list's sections.

### The protocol must fit

`app/protocol_v3/conditions/run.py` lines 208–217

```python
208      def check_size(self) -> int:
209          text_tokens = self.count(self.markdown)
210          limit = self.s.full_text_max_tokens
211          if text_tokens > limit and not self.s.allow_long_context:
212              raise StopRun(f"The protocol text is {text_tokens:,} tokens, above full_text_max_tokens ({limit:,}). "
213                            "Raise the limit, or allow long-context pricing with --allow-long-context.")
214          if text_tokens > self.s.model_max_input - 30_000:
215              raise StopRun(f"The protocol text is {text_tokens:,} tokens; with instructions and the task it would "
216                            f"exceed the model's input limit ({self.s.model_max_input:,}).")
217          return text_tokens
```

Counts the tokens of the whole protocol. If it is bigger than the limit, the run stops with a clear message. It
never cuts the protocol.

### Copy of a section for the task

`app/protocol_v3/conditions/run.py` lines 295–296

```python
295      def _section_dict(self, sec: sec_mod.Section) -> dict[str, Any]:
296          return sec.as_dict()
```

`app/protocol_v3/conditions/run.py` lines 298–299

```python
298      def _copy(self, sec: sec_mod.Section) -> str | None:
299          return sec_mod.target_text(sec, self.records) if self.s.target_copy else None
```

`_section_dict` gives the section's id, pages and headings. `_copy` gives the text of the section itself, which is
put in the task as a reminder (the AI still quotes from the full protocol in the prefix).

### Checking every quotation, and one repair call

`app/protocol_v3/conditions/run.py` lines 321–346

```python
321      def verify_and_repair(self, sec: sec_mod.Section, conditions: dict[str, Any], evidence: dict[str, Any],
322                            stage: str) -> dict[str, Any]:
323          failed = self._verify(conditions, evidence)
324          repaired = 0
325          if failed:
326              parsed, _ = self.call(stage, sec.id, 0, rq.task_repair(self._section_dict(sec), failed))
327              fixes = (parsed or {}).get("evidence") if isinstance(parsed, dict) else None
328              for key, fix in (fixes or {}).items():
329                  if key not in evidence or not isinstance(fix, dict):
330                      continue
331                  if fix.get("drop"):
332                      evidence[key]["check"] = {"state": "dropped_by_model", "page": evidence[key].get("page")}
333                      continue
334                  evidence[key].update({k: fix[k] for k in ("page", "part", "quote") if k in fix})
335                  evidence[key]["repaired"] = True
336                  repaired += 1
337              still = self._verify(conditions, {k: evidence[k] for k in failed if k in evidence})
338              failed = still
339          states: dict[str, int] = {}
340          for ev in evidence.values():
341              state = (ev.get("check") or {}).get("state", "unchecked")
342              states[state] = states.get(state, 0) + 1
343          for condition in conditions.values():
344              primary = evidence.get((condition.get("ev") or {}).get("primary") or "")
345              condition["sourceVerified"] = bool(primary and (primary.get("check") or {}).get("state") in VERIFIED)
346          return {"states": states, "repaired": repaired, "unverified": sorted(failed)}
```

**What it does:** checks each quotation in a reply. Those not found on their page are sent back once to the AI
("REPAIR"). The AI either gives the right quote or says `drop` (no passage supports it).

**Line by line:**
- `failed = self._verify(conditions, evidence)`: first check (below).
- `parsed, _ = self.call(stage, sec.id, 0, rq.task_repair(...))`: one repair request for all failed quotes.
- `if fix.get("drop")`: the AI says no passage supports it; the quote is marked `dropped_by_model` (and the item
  using it will be flagged later).
- `still = self._verify(...)`: check the repaired quotes again. Those still wrong stay "unverified".
- `condition["sourceVerified"] = ...`: for items with a primary quote, record whether it was found.

`app/protocol_v3/conditions/run.py` lines 348–371

```python
348      def _verify(self, conditions: dict[str, Any], evidence: dict[str, Any]) -> dict[str, dict[str, Any]]:
349          failed: dict[str, dict[str, Any]] = {}
350          for key in list(evidence):
351              ev = evidence[key]
352              if (ev.get("check") or {}).get("state") == "dropped_by_model":
353                  continue
354              result = verify.check(ev, self.index)
355              if result["state"] == "split":
356                  first, second = result["split"]
357                  ev.update(first)
358                  ev["check"] = {"state": "split", "page": first["page"], "note": result.get("note")}
359                  new_key = f"{key}_p{second['page']}"
360                  evidence[new_key] = {**second, "check": {"state": "split", "page": second["page"], "splitFrom": key}}
361                  _add_split_reference(conditions, key, new_key)
362                  continue
363              if result["state"] in ("part_corrected", "page_corrected"):
364                  ev["check"] = {"state": result["state"], "from": {"page": ev.get("page"), "part": ev.get("part")},
365                                 "note": result.get("note")}
366                  ev["page"], ev["part"] = result["page"], result["part"]
367                  continue
368              ev["check"] = {"state": result["state"], **({"note": result["note"]} if result.get("note") else {})}
369              if result["state"] != "exact":
370                  failed[key] = {**ev, "problem": result.get("note") or result["state"]}
371          return failed
```

**What it does:** the program's own check of each quote, with `verify.check`. It fixes simple mistakes itself:
- the quote is on the page but in another part (the table instead of the text): **part corrected**;
- the quote is on one other page: **page corrected**;
- the quote runs over two pages: **split** into two quotes, one per page;
- otherwise it fails and goes to the repair call.

### When a reply is cut short

`app/protocol_v3/conditions/run.py` lines 373–412

```python
373      def _split_section(self, sec: sec_mod.Section) -> list[sec_mod.Section]:
374          """Two halves of a section whose reply was cut short (by spans; a single span is split at a line)."""
375          spans = list(sec.spans)
376          if len(spans) == 1:
377              s = spans[0]
378              text = sec_mod.page_text(self.records[s["page"]])[s["start"]:s["end"]]
379              middle = text.find("\n", len(text) // 2)
380              if middle <= 0:
381                  raise StopRun(f"Section {sec.id} is a single line too large for one reply.")
382              spans = [{"page": s["page"], "start": s["start"], "end": s["start"] + middle + 1},
383                       {"page": s["page"], "start": s["start"] + middle + 1, "end": s["end"]}]
384              halves = [[spans[0]], [spans[1]]]
385          else:
386              sizes = [self.count(sec_mod.page_text(self.records[s["page"]])[s["start"]:s["end"]]) for s in spans]
387              running, cut = 0, 1
388              for i, size in enumerate(sizes):
389                  running += size
390                  if running >= sum(sizes) / 2:
391                      cut = max(1, min(i + 1, len(spans) - 1))
392                      break
393              halves = [spans[:cut], spans[cut:]]
394          pages0 = {s["page"] for s in halves[0]}
395          pages1 = {s["page"] for s in halves[1]}
396          extras_by_half: list[list[dict[str, Any]]] = [[], []]
397          for extra in sec.extras:
398              page = extra["page"]
399              if page in pages1:          # its page is in the second half (or shared by both: tables follow text)
400                  half = 1
401              elif page in pages0:
402                  half = 0
403              else:                       # a page without text: the half holding the nearest earlier page
404                  half = 1 if page > max(pages0) else 0
405              extras_by_half[half].append(extra)
406          out = []
407          for n, part in enumerate(halves):
408              child = sec_mod.Section(f"{sec.id}{'ab'[n]}", f"{sec.title} ({'first' if n == 0 else 'second'} half)",
409                                      sec.headings, part, extras_by_half[n], source="split_after_cut_short")
410              child.tokens = self.count(sec_mod.target_text(child, self.records))
411              out.append(child)
412          return out
```

**What it does:** if a section's reply was too long and got cut off, the section is cut into two halves ("S07a",
"S07b"), and each half is asked again. A section with one long piece of text is cut at a line in the middle.
Tables and pictures go with the half that holds their page.

## The AI request helpers in `requests.py`

`app/protocol_v3/conditions/requests.py` lines 204–205

```python
204  def prefix_sha(messages: list[dict[str, Any]]) -> str:
205      return hashlib.sha256(json.dumps(messages[:2], ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
```

The fingerprint of the first two messages (instructions and protocol). Same fingerprint means the provider can serve
them from its cache.

`app/protocol_v3/conditions/requests.py` lines 208–209

```python
208  def with_task(prefix_messages: list[dict[str, Any]], task: str) -> list[dict[str, Any]]:
209      return [*prefix_messages, {"role": "user", "content": task}]
```

A request is the prefix messages plus one more message: the task.

## "No closed lists" in the condition list (changed 1 December)

The owner's rule: when what the protocol says fits none of the listed values, the AI writes its own and the program
keeps it. Before this change, an unlisted relation became "other" and unknown fields were dropped.

`app/protocol_v3/conditions/requests.py` lines 125–135

```python
125  #: ci-3 (2026-12-01): no closed lists. The owner's rule: when what the protocol says fits none of the listed
126  #: values, the AI writes its own and the program keeps it; a detail no field can hold goes in "more". Before, the
127  #: program renamed an unlisted relation to "other" (136 of 236 NCT02365467 links said nothing) and dropped any field
128  #: the shape did not name.
129  OPEN_VALUES = (
130      "- The values listed in SHAPES for modality, role, status, the field state \"s\" and the relation R are the\n"
131      "  usual ones, not a closed list. When none of them fits what the protocol says, write your own (a short\n"
132      "  snake_case word) and say what it means in the item's \"note\". Never force a value that does not fit and\n"
133      "  never use \"other\" for a relation you can name.\n"
134      "- A detail the protocol states that no field of the shape can hold goes in \"more\" on that item, as\n"
135      "  {\"name\":{\"v\":\"...\",\"ev\":[\"e2\"]}}. Nothing the protocol states is left out because no field fits.\n")
```

The paragraph added to the instructions (version ci-3): the listed values are the usual ones, not a closed list; a
new value is written as a short word and explained in "note"; a detail no field can hold goes in "more".

`app/protocol_v3/conditions/requests.py` lines 138–155

```python
138  def _v3() -> str:
139      text = _v2()
140      replacements = [
141          ("\nSHAPES\n", "\n" + OPEN_VALUES + "\nSHAPES\n"),
142          (' "status":"identified|ambiguous|unresolved","unresolved":["what is missing or unclear"]}\n',
143           ' "status":"identified|ambiguous|unresolved","unresolved":["what is missing or unclear"],\n'
144           ' "note":"what an unlisted value means","more":{"name":{"v":"...","ev":["e5"]}}}\n'),
145          ('"related":[{"rel":R,"ev":["e4"],"note":"<= 12 words"}]', '"related":[{"rel":R,"ev":["e4"],"note":"one sentence"}]'),
146          ('R: requires | defined_by | threshold_for | resumes_after | follows | exception_to | modifies | reporting_for |\n'
147           ' alternative_to | conflicts_with | other\n',
148           'R: requires | defined_by | threshold_for | resumes_after | follows | exception_to | modifies | reporting_for |\n'
149           ' alternative_to | conflicts_with, or your own snake_case word when none of these says it\n'),
150      ]
151      for old, new in replacements:
152          if old not in text:
153              raise RuntimeError("ci-2 text changed; ci-3 cannot be built from it")
154          text = text.replace(old, new, 1)
155      return text
```

Builds ci-3 from ci-2 by small text replacements. If ci-2 ever changed, `raise RuntimeError` stops it, so ci-2 stays
word for word (old saved replies depend on it).

`app/protocol_v3/conditions/run.py` lines 31–33

```python
31  #: The usual values. They are never a closed list (owner's rule, 2026-12-01): a value the model writes outside them
32  #: is kept exactly as written and listed in reports/open-values.json for the reviewer, never renamed or dropped.
33  STATES = {"stated", "na", "not_specified", "unresolved"}
```

`app/protocol_v3/conditions/run.py` lines 39–41

```python
39  #: Condition keys the program reads; anything else the model writes on a condition is kept under "more".
40  CONDITION_KEYS = {"id", "title", *FIELDS, "actions", "alternatives", "exceptions", "related", "ev", "status",
41                    "unresolved", "more"}
```

The usual values, and the keys the program reads on a condition. They are no longer used to reject or rename; only to
notice what is new.

`app/protocol_v3/conditions/run.py` lines 739–743

```python
739  def _written(value: Any, missing: str) -> str:
740      """The model's value as written; ``missing`` only when it wrote none. Never replaced by a listed value."""
741      if value in (None, "") or isinstance(value, (dict, list)) and not value:
742          return missing
743      return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
```

The heart of the rule: return the AI's value **as written**; use the default (`missing`) only when the AI wrote
nothing. A value that is not text (a list or object) is kept as JSON text.

`app/protocol_v3/conditions/run.py` lines 746–756

```python
746  def _clean_field(value: Any) -> dict[str, Any]:
747      if not isinstance(value, dict):
748          return {"s": "unresolved", "v": str(value)} if value not in (None, "") else {"s": "not_specified"}
749      state = _written(value.get("s"), "stated" if value.get("v") not in (None, "") else "not_specified")
750      out: dict[str, Any] = {"s": state}
751      for key, item in value.items():  # everything else the model wrote on the field is kept
752          if key not in ("s", "ev") and item not in (None, ""):
753              out[key] = item
754      if value.get("ev"):
755          out["ev"] = [e for e in value["ev"] if isinstance(e, str)]
756      return out
```

Cleans one F value. The state `s` is kept as written. Every other key the AI wrote on the field is kept too.

`app/protocol_v3/conditions/run.py` lines 759–766

```python
759  def _clean_action(action: Any) -> dict[str, Any] | None:
760      if not isinstance(action, dict) or not action.get("text"):
761          return None
762      out = dict(action)
763      out["modality"] = _written(action.get("modality"), "unstated")
764      out["role"] = _written(action.get("role"), "unstated")
765      out["timing"] = _clean_field(action.get("timing"))  # always explicit, like the condition's own fields
766      return out
```

Cleans one action. Modality and role are kept as written; "unstated" only when the AI wrote none. Before, a missing
role was set to "required", which was a guess.

`app/protocol_v3/conditions/run.py` lines 769–771

```python
769  def _relation(rel: dict[str, Any]) -> dict[str, Any]:
770      """A relation as the model named it (before 2026-12-01 an unlisted name became "other")."""
771      return {**rel, "rel": _written(rel.get("rel"), "not_named")}
```

A relation between two conditions keeps the AI's name for it.

`app/protocol_v3/conditions/run.py` lines 774–781

```python
774  def _more(raw: dict[str, Any]) -> dict[str, Any]:
775      """What the model wrote on a condition beyond the keys the program reads, kept whole."""
776      more = dict(raw["more"]) if isinstance(raw.get("more"), dict) else (
777          {} if raw.get("more") in (None, "", []) else {"more": raw["more"]})
778      for key, value in raw.items():
779          if key not in CONDITION_KEYS and value not in (None, "", [], {}):
780              more.setdefault(key, value)
781      return more
```

Any key the AI wrote on a condition that the program does not read is kept under `more`, not dropped.

`app/protocol_v3/conditions/run.py` lines 784–813

```python
784  def open_values(conditions: dict[str, Any], links: list[dict[str, Any]]) -> dict[str, Any]:
785      """Every value outside the usual lists, and every kept extra field, with where it is: for the reviewer, and to
786      see which new values keep appearing across protocols."""
787      found: dict[str, dict[str, list[str]]] = {}
788  
789      def note(kind: str, value: Any, where: str) -> None:
790          found.setdefault(kind, {}).setdefault(str(value), []).append(where)
791  
792      for cid, c in conditions.items():
793          if c.get("status") not in STATUSES:
794              note("status", c.get("status"), cid)
795          for name in FIELDS:
796              if (c.get(name) or {}).get("s") not in STATES:
797                  note("fieldState", (c.get(name) or {}).get("s"), f"{cid}.{name}")
798          actions = list(c.get("actions") or []) + [a for alt in c.get("alternatives") or [] for a in alt.get("actions") or []]
799          for i, a in enumerate(actions):
800              if a.get("modality") not in MODALITIES:
801                  note("modality", a.get("modality"), f"{cid}.action{i + 1}")
802              if a.get("role") not in ROLES:
803                  note("role", a.get("role"), f"{cid}.action{i + 1}")
804          for r in c.get("related") or []:
805              if r.get("rel") not in RELATIONS:
806                  note("relation", r.get("rel"), cid)
807          for key in c.get("more") or {}:
808              note("extraField", key, cid)
809      for link in links:
810          if link.get("rel") not in RELATIONS:
811              note("relation", link.get("rel"), f"{link.get('a')}~{link.get('b')}")
812      return {kind: {value: {"count": len(where), "where": where} for value, where in sorted(values.items())}
813              for kind, values in sorted(found.items())}
```

**What it does:** makes `reports/open-values.json`: every value outside the usual lists and every kept extra field,
with where it is and how often. A reviewer can read them, and across protocols you can see which new values keep
coming back.

# Part 3. Is the PDF the whole document? — `app/protocol_v3/document.py`

A PDF from a registry is sometimes only part of a protocol. NCT02365467's PDF was printed pages 51–100 of 200, and no
stage noticed. Nothing found in half a protocol can be complete, so this check runs first in the visits stage. It
needs no AI: it reads the page numbers the protocol prints in its headers or footers.

`app/protocol_v3/document.py` lines 1–10

```python
 1  """Is the PDF the whole document? Read from the document's own printed page numbers (program only, no AI).
 2  
 3  A protocol prints "Page 51 of 200" (or "51 of 200", "Page 51/200") in its header or footer. When the physical pages
 4  of the PDF carry printed numbers that do not start at 1 or stop before the stated total, the PDF holds only part of
 5  the document, and nothing extracted from it can be complete. NCT02365467's registry PDF was printed pages 51-100 of
 6  200 and no stage noticed (2026-12-01).
 7  
 8  ``printed_pages(pages_doc)`` -> {"numbered": n, "total": M, "first", "last", "missing": [[a, b], ...], "partial": bool,
 9  "note"}. A document without printed "N of M" numbers is reported as not numbered; nothing is assumed.
10  """
```

`app/protocol_v3/document.py` lines 12–16

```python
12  from __future__ import annotations
13  
14  from collections import Counter
15  import re
16  from typing import Any
```

## The two patterns

`app/protocol_v3/document.py` lines 18–18

```python
18  _N_OF_M = re.compile(r"\b(?:page\s*)?(\d{1,4})\s*(?:of|/)\s*(\d{1,4})\b", re.I)
```

`app/protocol_v3/document.py` lines 19–19

```python
19  _PAGE_WORD = re.compile(r"\bpage\s*(\d{1,4})\s*(?:of|/)\s*(\d{1,4})\b", re.I)
```

- `_PAGE_WORD` finds "Page 51 of 200" or "page 51/200" (the word "page" first).
- `_N_OF_M` also finds "51 of 200" without the word "page". It is only used on a page where `_PAGE_WORD` found
  nothing, because "3 of 5" can appear in normal text ("3 of 5 subjects").

## `_numbers`: the "N of M" on one page

`app/protocol_v3/document.py` lines 22–27

```python
22  def _numbers(text: str) -> list[tuple[int, int]]:
23      """Every "N of M" on the page, those written with the word "page" first (they are the page number)."""
24      found = [(int(a), int(b)) for a, b in _PAGE_WORD.findall(text or "")]
25      if found:
26          return found
27      return [(int(a), int(b)) for a, b in _N_OF_M.findall(text or "") if 0 < int(a) <= int(b)]
```

Returns every (N, M) pair on the page. Pairs with the word "page" win. Without them, only pairs where N is between 1
and M are kept.

## `printed_pages`: the whole check

`app/protocol_v3/document.py` lines 30–74

```python
30  def printed_pages(pages_doc: dict[str, Any]) -> dict[str, Any]:
31      records = pages_doc.get("pages") or []
32      candidates: dict[int, list[tuple[int, int]]] = {}
33      for record in records:
34          text = record.get("text") or record.get("ocrText") or ""
35          nums = [(n, m) for n, m in _numbers(text) if 0 < n <= m]
36          if nums:
37              candidates[record["page"]] = nums
38      totals = Counter(m for nums in candidates.values() for _, m in nums)
39      if not totals:
40          return {"numbered": 0, "pages": len(records), "partial": False,
41                  "note": "The document prints no 'page N of M' numbers; whether it is complete cannot be read from it."}
42      total, _ = totals.most_common(1)[0]
43      printed: dict[int, int] = {}
44      for page, nums in candidates.items():
45          same = [n for n, m in nums if m == total]
46          if same:
47              printed[page] = same[0]
48      if len(printed) < max(2, len(records) // 2):
49          return {"numbered": len(printed), "pages": len(records), "total": total, "partial": False,
50                  "note": f"Only {len(printed)} of {len(records)} pages print a number 'of {total}'; too few to judge."}
51      values = sorted(set(printed.values()))
52      missing: list[list[int]] = []
53      expected = 1
54      for n in values:
55          if n > expected:
56              missing.append([expected, n - 1])
57          expected = n + 1
58      if expected <= total:
59          missing.append([expected, total])
60      # Partial only when the PDF has fewer pages than the document says. A number not read on a page that is there
61      # (a scanned page, a picture) is not a missing page: NCT02365467 has 50 pages of 200; CRD-09 has 69 of 69 with
62      # one scanned page (2026-12-01).
63      partial = len(records) < total and bool(missing)
64      if partial:
65          note = (f"The PDF holds printed pages {values[0]}-{values[-1]} of {total}; missing: "
66                  + ", ".join(f"{a}-{b}" if a != b else f"{a}" for a, b in missing)
67                  + ". Nothing extracted from it can be complete.")
68      elif missing:
69          note = (f"The PDF has all {total} pages; the printed number could not be read on "
70                  f"{sum(b - a + 1 for a, b in missing)} of them (no readable text, e.g. a scanned page).")
71      else:
72          note = f"Printed pages 1-{total} are all present."
73      return {"numbered": len(printed), "pages": len(records), "total": total, "first": values[0], "last": values[-1],
74              "missing": missing, "partial": partial, "note": note}
```

**What it does:** works out how many pages the document says it has, which printed pages are in the PDF, and whether
some are missing.

**Line by line:**
1. For each physical page, keep its "N of M" pairs (`candidates`).
2. `totals = Counter(...)` and `total, _ = totals.most_common(1)[0]`: the total M is the one printed most often (a
   page can also print "Table 3 of 4", so the most common M is the page total).
3. `printed[page] = same[0]`: for each physical page, its printed number N with that total.
4. `if len(printed) < max(2, len(records) // 2)`: if fewer than half the pages print a number, it cannot judge, and
   says so. It never guesses.
5. The loop over `values` finds gaps: printed numbers that never appear. Example: pages print 51…100 of 200, so 1–50
   and 101–200 are missing.
6. `partial = len(records) < total and bool(missing)`: **partial only when the PDF has fewer physical pages than the
   document says.** This line was fixed during the dry run: a scanned page has no readable text, so its printed number
   cannot be read. That is a gap in the numbers, not a missing page. CRD-09 has 69 physical pages, prints "of 69",
   and has one scanned page: it is whole.
7. The note says it in words:
   - partial: "The PDF holds printed pages 51-100 of 200; missing: 1-50, 101-200. Nothing extracted from it can be
     complete." The visits stage makes this a blocking problem.
   - whole but a number not read: "The PDF has all 69 pages; the printed number could not be read on 1 of them".
   - whole: "Printed pages 1-69 are all present."

# Part 4. Stage 2b begins: the package, and the program's own table reading

## What the visits package holds — `app/protocol_v3/visits/__init__.py`

`app/protocol_v3/visits/__init__.py` lines 1–12

```python
 1  """Visit and path map (step 2, after the condition list): every visit, event, branch and link of a protocol with
 2  quotations, and every complete path through them, computed by the program.
 3  
 4  - ``tables``: the program's own reading of ruled schedule tables (a second reader, never the main source);
 5  - ``requests``: the AI instructions (vi-1) and tasks: FRAME, DETAIL per section, REPAIR, REVIEW per section;
 6  - ``model``: the store, and how replies are cleaned and merged (nothing the AI writes is dropped or renamed);
 7  - ``paths``: the checks and the path builder;
 8  - ``run``: the run (reuses the condition list's client, cache keys, quotation checks and replay);
 9  - ``report``: visits.md with the paths as one flowchart.
10  
11  Design: docs/protocol-v3-visit-path-inventory-design-2026-12-01.md.
12  """
```

The six files of stage 2b and their jobs. The order of Parts 4 to 9 follows them.

## The program's own reading of schedule tables — `app/protocol_v3/visits/tables.py`

The AI reads the whole protocol, tables included, and is the main source. This file is a **second reader**: the
program reads the ruled tables itself, with no AI, so the two readings can be compared. A visit column the AI has no
visit for, or a ✓ it did not carry, becomes a problem for a person to check. Neither reading overrides the other.

`app/protocol_v3/visits/tables.py` lines 1–16

```python
 1  """The program's own reading of the ruled schedule tables: a second reader, independent of the AI.
 2  
 3  The AI reads the whole protocol, tables included, and is the main source. This reader exists so the two can be
 4  compared: a visit column the AI has no visit for, or a mark it did not carry, is a problem for review. It never
 5  overrides the AI and it never decides alone; where they disagree, a person looks.
 6  
 7  It reads only tables drawn with lines (kit's reader: ``pdf_input.schedule_tables``, continuation pages linked).
 8  A table laid out with spacing only is not read here and the report says so; the AI's reading then stands alone.
 9  
10  Kept that a plain grid reading loses:
11  - **group rows**: a row with a name and no marks ("ADDITIONAL PROCEDURES REQUIRED IF A POST-OPERATIVE NEUROLOGICAL
12    CHANGE OCCURS") is the heading of the rows under it, often a condition; each row carries it as ``group``;
13  - **footnote numbers glued to a row name** ("Neurological Evaluation80" with footnote 80 on the page) are split off
14    and the footnote text attached, as are footnotes glued to a mark ("✓77").
15  No list of marks, words or headings is used: what is a mark is decided per table by repetition (kit's rule).
16  """
```

`app/protocol_v3/visits/tables.py` lines 18–21

```python
18  from __future__ import annotations
19  
20  import re
21  from typing import Any
```

`app/protocol_v3/visits/tables.py` lines 23–23

```python
23  ARROWS = ("←", "↑")
```

When the PDF reader finds a merged cell (one cell spanning several columns or rows), it fills the covered cells with
an arrow: `←` means "same as the cell to the left", `↑` means "same as the cell above".

### `_clean` and `_resolve`

`app/protocol_v3/visits/tables.py` lines 26–27

```python
26  def _clean(text: Any) -> str:
27      return " ".join(str(text or "").split())
```

Turns any cell into one line of text with single spaces.

`app/protocol_v3/visits/tables.py` lines 30–41

```python
30  def _resolve(grid: list[list[str]], r: int, c: int, top: int = 0) -> str:
31      """The text a merged-cell arrow stands for: follow ← left, ↑ up."""
32      seen = 0
33      while 0 <= r < len(grid) and 0 <= c < len(grid[r]) and grid[r][c] in ARROWS and seen < 200:
34          if grid[r][c] == "←":
35              c -= 1
36          else:
37              r -= 1
38              if r < top:
39                  return ""
40          seen += 1
41      return grid[r][c] if 0 <= r < len(grid) and 0 <= c < len(grid[r]) and grid[r][c] not in ARROWS else ""
```

**What it does:** finds the real text behind an arrow by walking left (`←`) or up (`↑`) until it reaches a cell with
text. `seen < 200` stops a broken table from looping forever. `if r < top: return ""`: when walking up, it does not go
into the column headings.

### `footnote_text`: the text a footnote marker points to

`app/protocol_v3/visits/tables.py` lines 44–63

```python
44  def footnote_text(marker: str, texts: list[str]) -> str | None:
45      """The footnote a marker points to: a line of the page (or the next) starting with the marker."""
46      if not marker:
47          return None
48      pattern = re.compile(r"^\s*" + re.escape(marker) + r"[\s.):]+(\S.{3,})$")
49      for text in texts:
50          lines = (text or "").splitlines()
51          for i, line in enumerate(lines):
52              m = pattern.match(line)
53              if m:
54                  body = m.group(1).strip()
55                  # A footnote runs on to the next line only while its sentence is unfinished (PDF text has no blank
56                  # line between a footnote and the paragraph after it).
57                  for nxt in lines[i + 1:i + 4]:
58                      if body.rstrip().endswith((".", ";", ":", "!", "?")) or not nxt.strip() \
59                              or re.match(r"^\s*(\d{1,3}|[a-z]|\*+)[\s.):]", nxt):
60                          break
61                      body += " " + nxt.strip()
62                  return body
63      return None
```

**What it does:** given a marker like `"80"`, finds the line on the page (or the next page) that starts with `80`
followed by text, for example `80 Refer to section 9.4 for neurological evaluation testing...`.

**Line by line:**
- `pattern = ... re.escape(marker) + r"[\s.):]+(\S.{3,})$"`: the line starts with the marker, then a space, dot,
  bracket or colon, then at least 4 characters of text.
- The inner loop adds the next lines to the footnote **only while its sentence is unfinished**. `if
  body.rstrip().endswith((".", ";", ":", "!", "?"))`: a finished sentence stops it. This was a real bug found by a
  test: PDF text has no empty line between a footnote and the next paragraph, so the old version glued the next
  paragraph and the page footer onto the footnote.
- It also stops at an empty line or at the next marker (`1.`, `a)`, `**`).

### `split_glued_marker`: "Neurological Evaluation80"

`app/protocol_v3/visits/tables.py` lines 66–78

```python
66  def split_glued_marker(name: str, texts: list[str]) -> tuple[str, list[str]]:
67      """A row name ending in a footnote number or stars ("Neurological Evaluation80", "Vital signs**"): the name,
68      and the markers whose footnote text is found on the page (a number not found as a footnote stays in the name)."""
69      markers: list[str] = []
70      stars = re.search(r"(\*+)$", name)
71      if stars:
72          markers.append(stars.group(1))
73          name = name[: stars.start()].rstrip()
74      digits = re.search(r"(?<=[A-Za-z)\]])(\d{1,3})$", name)
75      if digits and footnote_text(digits.group(1), texts):
76          markers.append(digits.group(1))
77          name = name[: digits.start()].rstrip()
78      return name, markers
```

**What it does:** in PDF text, a small raised footnote number is often stuck to the end of a row name:
"Neurological Evaluation80". This splits it into the name ("Neurological Evaluation") and the marker ("80").

**Line by line:**
- `stars = re.search(r"(\*+)$", name)`: stars at the end ("Vital signs**") are always markers.
- `digits = re.search(r"(?<=[A-Za-z)\]])(\d{1,3})$", name)`: 1 to 3 digits right after a letter or bracket.
- `if digits and footnote_text(digits.group(1), texts)`: the digits are a marker **only if a footnote with that
  number exists on the page**. Otherwise they stay in the name, so "Day 14" or "Cohort 2" are never cut.

### `table_from_grid`: one table, read cell by cell

`app/protocol_v3/visits/tables.py` lines 81–156

```python
 81  def table_from_grid(grid: list[list[str]], page: int, texts: list[str]) -> dict[str, Any] | None:
 82      from ...kit.pdf_input import mark_word, merge_letter_footnotes, table_marks
 83  
 84      grid = [[_clean(c) for c in row] for row in grid if row]
 85      if len(grid) < 2 or max(len(r) for r in grid) < 3:
 86          return None
 87      width = max(len(r) for r in grid)
 88      grid = [row + [""] * (width - len(row)) for row in grid]
 89      blank = [["" if c in ARROWS else c for c in row] for row in grid]
 90      used = table_marks(blank, min_cols=1)
 91      if not used:
 92          return None
 93      marks = set(merge_letter_footnotes(list(used)).values())
 94      main = max(used, key=lambda w: used[w])
 95      top = next((r for r in range(min(len(grid), 8)) if any(mark_word(c) == main for c in blank[r][1:])), 1) or 1
 96      columns = []
 97      for c in range(1, width):
 98          context, codes = [], []
 99          for r in range(top):
100              own = grid[r][c]
101              text = own if own not in ARROWS else _resolve(grid, r, c)
102              if text and text not in context and text not in codes:
103                  (codes if own not in ARROWS else context).append(text)
104          columns.append({"index": c, "context": context, "codes": codes})
105      columns = [col for col in columns if col["codes"]]
106      counts: dict[str, int] = {}
107      for col in columns:
108          for part in set(col["context"]):
109              counts[part] = counts.get(part, 0) + 1
110      shared = {part for part, n in counts.items() if n > len(columns) / 2}
111      for n, col in enumerate(columns, 1):
112          col["label"] = " · ".join([x for x in col.pop("context") if x not in shared] + col["codes"])
113          col["id"] = f"c{n}"
114      # A row between the column headings and the first marked row that has text only in its first cell is a group
115      # heading ("GENERAL", "ADDITIONAL PROCEDURES REQUIRED IF ..."), not part of the column headings.
116      label_rows = [r for r in range(top) if any(grid[r][col["index"]] not in ("",) + ARROWS for col in columns)]
117      group = None
118      for r in range((label_rows[-1] + 1) if label_rows else top, top):
119          if grid[r][0] and grid[r][0] not in ARROWS:
120              group = grid[r][0]
121      rows: list[dict[str, Any]] = []
122      for r in range(top, len(grid)):
123          raw = grid[r][0] if grid[r][0] not in ARROWS else _resolve(grid, r, 0, top)
124          if not raw:
125              continue
126          cells: dict[str, dict[str, Any]] = {}
127          for col in columns:
128              value = grid[r][col["index"]]
129              value = value if value not in ARROWS else _resolve(grid, r, col["index"], top)
130              word = mark_word(value)
131              if word is None:
132                  continue
133              as_mark = merge_letter_footnotes([word, *used]).get(word, word)
134              if as_mark not in marks:
135                  continue
136              extra = value[len(as_mark):].strip(" ,") if value.startswith(as_mark) else ""
137              cell_markers = [m for m in re.split(r"[,\s]+", extra) if m]
138              notes = [n for n in (footnote_text(m, texts) for m in cell_markers) if n]
139              cells[col["id"]] = {"mark": as_mark, **({"footnotes": cell_markers} if cell_markers else {}),
140                                  **({"notes": notes} if notes else {})}
141          if not cells:
142              # A named row with no mark in any visit column heads the rows below it (a group, often a condition).
143              # A row whose other cells hold text (not marks) is kept as a row with text only, never dropped.
144              texts_in_row = [grid[r][col["index"]] for col in columns if grid[r][col["index"]] not in ("",) + ARROWS]
145              if texts_in_row:
146                  rows.append({"name": raw, "group": group, "textOnly": texts_in_row})
147              else:
148                  group = raw
149              continue
150          name, markers = split_glued_marker(raw, texts)
151          notes = [n for n in (footnote_text(m, texts) for m in markers) if n]
152          rows.append({"name": name, "group": group, "marks": cells,
153                       **({"footnotes": markers} if markers else {}), **({"notes": notes} if notes else {})})
154      if not any(r.get("marks") for r in rows):
155          return None
156      return {"page": page, "columns": [{"id": c["id"], "label": c["label"]} for c in columns], "rows": rows}
```

**What it does:** turns the grid of cells the PDF reader found into visit columns and activity rows, and records
which activity is marked at which visit.

**Line by line:**
- `from ...kit.pdf_input import mark_word, merge_letter_footnotes, table_marks`: kit's rules for what counts as a
  mark. There is no list of allowed marks: a short symbol that repeats over rows and columns is a mark ("X", "✓",
  "●", anything).
- `used = table_marks(blank, min_cols=1)`: the marks of this table and how often each appears. No marks: not a
  schedule table, `return None`.
- `main = max(used, ...)`: the most common mark.
- `top = next(...)`: the first row that holds the main mark. Everything above it is column headings.
- The loop `for c in range(1, width)`: builds each column's label from its heading rows. `codes` is text written in
  the column itself ("Month 1", "±15 days"); `context` is text reached through an arrow (a heading spanning several
  columns, such as "Follow-up").
- `shared = {... if n > len(columns) / 2}`: a heading over most columns (the table's title) is left out of the labels.
- `col["label"] = " · ".join(...)`, `col["id"] = f"c{n}"`: the column's readable label, for example
  "6-Month FU · -30 /+56 days", and a short id (`c5`).
- `label_rows = ...` and the loop after it: **group headings just under the column headings.** A row with text only
  in its first cell, between the headings and the first marked row (for example "GENERAL" or "ADDITIONAL PROCEDURES
  REQUIRED IF A POST-OPERATIVE NEUROLOGICAL CHANGE OCCURS"), is a group heading. Without this fix (found when the
  reader was first tried on NCT02365467's Table 9-1), it was read as part of the column headings and lost.
- The loop `for r in range(top, len(grid))`: each body row.
  - For each column, `mark_word(value)` reads a mark; `as_mark` merges a footnote letter stuck to a mark ("Xa" is "X"
    with footnote "a").
  - `extra = value[len(as_mark):]`: what follows the mark in the cell ("✓77" gives "77"); `footnote_text` finds its
    text.
  - `if not cells:` a named row with no mark anywhere: if other cells hold text, it is kept as a text-only row; if
    not, it is a **group heading** for the rows under it (`group = raw`). Every marked row carries its group, so a
    condition like "IF A NEUROLOGICAL CHANGE OCCURS" is not lost.
  - `split_glued_marker(raw, texts)`: the row's real name and its footnotes.
- `if not any(r.get("marks") ...): return None`: a grid with no marked row is not a schedule table.

### `read_tables`: every ruled schedule table in the PDF

`app/protocol_v3/visits/tables.py` lines 159–196

```python
159  def read_tables(pdf_bytes: bytes) -> dict[str, Any]:
160      """{"tables": [{"id", "pages", "columns", "rows"}], "note"}; continuation pages with the same columns are one
161      table (its rows in page order)."""
162      from ...kit.pdf_input import link_continued_tables, open_pdf, schedule_tables
163  
164      try:
165          doc = open_pdf(pdf_bytes)
166      except Exception as error:  # noqa: BLE001 - an unreadable PDF leaves the AI's reading alone, and says so
167          return {"tables": [], "note": f"The program could not open the PDF to read its tables: {error}"}
168      with doc:
169          found: dict[int, list[dict[str, Any]]] = {}
170          for i, page in enumerate(doc):
171              tables = schedule_tables(page)
172              if tables:
173                  found[i] = tables
174          found = link_continued_tables(doc, found)
175          pieces = []
176          for i in sorted(found):
177              texts = [doc[i].get_text("text")] + ([doc[i + 1].get_text("text")] if i + 1 < len(doc) else [])
178              for t in sorted(found[i], key=lambda t: t["bbox"][1]):
179                  table = table_from_grid(t["grid"], i + 1, texts)
180                  if table:
181                      pieces.append(table)
182      tables: list[dict[str, Any]] = []
183      for piece in pieces:
184          last = tables[-1] if tables else None
185          labels = [c["label"] for c in piece["columns"]]
186          if last and last["pages"][-1] in (piece["page"] - 1, piece["page"]) and \
187                  [c["label"] for c in last["columns"]] == labels:
188              last["pages"].append(piece["page"]) if piece["page"] not in last["pages"] else None
189              last["rows"] += [{**row, "page": piece["page"]} for row in piece["rows"]]
190              continue
191          tables.append({"id": f"T{len(tables) + 1}", "pages": [piece["page"]], "columns": piece["columns"],
192                         "rows": [{**row, "page": piece["page"]} for row in piece["rows"]]})
193      note = (f"{len(tables)} ruled schedule table(s) read by the program." if tables else
194              "The program found no ruled schedule table (a table laid out with spacing only is not read by it); "
195              "the AI's reading of the tables has no second reader.")
196      return {"tables": tables, "note": note}
```

**What it does:** opens the PDF, finds the ruled tables on each page, reads each one, and joins a table that runs on
to the next page.

**Line by line:**
- `doc = open_pdf(pdf_bytes)`: kit's PDF opener. It also resets cropped pages, so text hidden by a crop is read.
- `schedule_tables(page)`: kit's finder of ruled tables (tables drawn with lines) that hold marks.
- `link_continued_tables(doc, found)`: a table continuing on the next page without its headings gets the headings of
  the page before.
- `texts = [doc[i].get_text("text")] + [next page]`: footnotes are looked for on the table's page and the next one.
- The loop over `pieces`: a table on the next page (or the same page) with exactly the same column labels is the
  same table; its rows are added to it. Each row remembers its `page`.
- `note`: says how many tables were read, or that none was found. **A table laid out with spaces only (no lines) is
  not read here**, and the note says so: then the AI's reading has no second reader.

### `tables_text`: the reading in a short form for the AI

`app/protocol_v3/visits/tables.py` lines 199–216

```python
199  def tables_text(reading: dict[str, Any]) -> str:
200      """The reading in a compact form for the AI (it is a check, the protocol pages are the source)."""
201      lines = ["PROGRAM READING OF THE RULED SCHEDULE TABLES (a second reader for checking; the protocol pages are the "
202               "source and are right where this differs):", reading.get("note") or ""]
203      for t in reading.get("tables") or []:
204          lines.append(f"{t['id']} (pages {', '.join(map(str, t['pages']))}) columns: "
205                       + " | ".join(f"[{c['id']}] {c['label']}" for c in t["columns"]))
206          group: Any = object()
207          for row in t["rows"]:
208              if row.get("group") != group:
209                  group = row.get("group")
210                  lines.append(f"  group: {group}" if group else "  (no group heading)")
211              marks = " ".join(f"{cid}{'(' + ','.join(cell['footnotes']) + ')' if cell.get('footnotes') else ''}"
212                               for cid, cell in (row.get("marks") or {}).items())
213              notes = "; ".join(row.get("notes") or [])
214              text = f" text: {row['textOnly']}" if row.get("textOnly") else ""
215              lines.append(f"  - {row['name']}{' [' + notes + ']' if notes else ''}: {marks}{text}")
216      return "\n".join(lines)
```

**What it does:** writes the reading as short lines, for example:

```
T1 (pages 10, 11) columns: [c1] Screening/ · Baseline | [c2] Procedure | ...
  group: GENERAL
  - Informed Consent: c1
  - Laboratory Tests ...: c1(77) c3(78) c4(78)
  group: ADDITIONAL PROCEDURES REQUIRED IF A POST-OPERATIVE NEUROLOGICAL CHANGE OCCURS
  - Neurological Evaluation [Refer to section 9.4 ...]: c3 c4 c5 c6 c7
```

The first line tells the AI this is a second reader for checking, and that **the protocol pages are right where they
differ**. This text goes into the shared block of every visits request.

# Part 5. What the AI is told in stage 2b — `app/protocol_v3/visits/requests.py`

This file holds the words sent to the AI: the instructions (version `vi-1`) and the four kinds of task. The program
around it (Parts 6 to 8) decides when to send each task and checks every reply.

`app/protocol_v3/visits/requests.py` lines 1–9

```python
1  """Requests for the visit and path inventory. Like the condition list, every request of a run starts with the same
2  two messages (the instructions, then the complete protocol) so the provider serves them from its cache; a second
3  shared block (the current map, the program's table reading and every condition's title) is identical for every
4  call of a stage and cached after the first; only the task differs.
5  
6  No closed lists (owner's rule, 2026-12-01): labels, link names and what a link changes are the AI's own words when
7  the examples do not fit; details no field can hold go in "more"; what no item can hold goes in "unplaced". The
8  program keeps all of it and shows it for review.
9  """
```

The important idea: every request starts with the **same two messages** (instructions, then the whole protocol), so
the provider can serve them from its cache. A second shared block (the map so far, the table reading, all condition
titles) is the same for every call of one stage and is cached after the first call. Only the task is new each time.

`app/protocol_v3/visits/requests.py` lines 11–14

```python
11  from __future__ import annotations
12  
13  import json
14  from typing import Any
```

`app/protocol_v3/visits/requests.py` lines 16–16

```python
16  INSTRUCTIONS_VERSION = "vi-1"
```

`app/protocol_v3/visits/requests.py` lines 17–17

```python
17  VERSIONS = ("vi-1",)
```

The version name is part of every saved reply's key. If the instructions change after a paid run, a new version
name must be added and the old text kept word for word, or the old saved replies can no longer be reused. No paid
reply exists for `vi-1` yet, so it could still be edited in place.

## The instructions

`app/protocol_v3/visits/requests.py` lines 19–138

```python
 19  COMMON = """\
 20  You map the VISITS of the clinical trial protocol given in the next message: every planned contact with a
 21  participant, when each happens and counted from what, its window, what is done at it, who gets it, how visits
 22  depend on each other and on events, and every route a participant can take from entry to the end of participation.
 23  You do not summarise the protocol and you do not write executable rules. Everything you report is supported by
 24  exact quotations from the protocol.
 25  
 26  READ THE WHOLE PROTOCOL
 27  - The schedule table is one source, not the only one. The synopsis, definitions, study design, procedures,
 28    treatment, dosing, safety, follow-up, withdrawal, early termination, sub-studies, appendices and the table's
 29    footnotes often state visits, time points, anchors, windows, repeats, conditions and routes the table does not
 30    show. Visits may be named differently in different places; one visit is one item with all its names as aliases.
 31  
 32  WHAT THE ITEMS ARE
 33  - VISIT: any planned contact or time point at which something is done for, given to or recorded about a
 34    participant: clinic visits, screening, procedure or dosing days, admissions and discharges, telephone or video
 35    calls, home visits, sample time points (pre-dose, +2 h), diary or questionnaire time points, follow-up contacts,
 36    unscheduled visits, early-termination and end-of-study visits. A visit that repeats (every cycle, annually) is
 37    one item with its repeat.
 38  - EVENT: something that happens that visits, timing or routes depend on but that is not itself a visit:
 39    randomisation, consent, first or last dose, the implant, a result, progression, pregnancy, an adverse event,
 40    withdrawal, death, loss to follow-up, a committee decision, study closure.
 41  - BRANCH: a point where participants go different ways: arms, cohorts, eligibility outcomes, decisions, or events
 42    that add, remove or end visits. Each way is an OPTION, with what it adds, removes or ends.
 43  - LINK: any relationship between two items: a visit's date counted from another visit or an event, an order, a
 44    repeat and what ends it, an event adding or removing visits or activities, visits held together, a minimum
 45    gap, a visit moving when another moves, a dependency. Describe every link by its parts; its name is a label.
 46  
 47  OPEN LABELS - NO CLOSED LISTS
 48  - "label" (visits, events, branches) and "name" (links) are your own words. The examples are not a list to choose
 49    from: when none fits exactly, write your own. Link names are UPPER_SNAKE_CASE (COUNTED_FROM, MIN_GAP,
 50    ENDS_FOLLOW_UP_AFTER, SHIFTS_WITH_PREVIOUS_VISIT, or a new one).
 51  - "changes" on a link says which part of its target it changes: "when" (date or time), "whether" (it happens at
 52    all), "what" (what is done at it), "how_many" (how often or how many times), "how" (how it is done: by phone, at
 53    home, by whom). Give every one that applies. If it changes something none of these says, write your own word and
 54    explain it in "plain".
 55  - A detail the protocol states that no field of a shape holds goes in "more" on that item, as
 56    {"name":{"v":"...","ev":["e2"]}}. Never leave out something the protocol states because no field fits.
 57  - Anything you cannot place on any item goes in "unplaced", with its quotation and why it does not fit.
 58  
 59  RULES FOR EVERY TASK
 60  - Use only the protocol. Never guess, round, convert or fill in a usual value. "6 months" stays "6 months"; give
 61    days only where the protocol itself gives them, quoting where.
 62  - Field values F: {"s":"stated","v":"...","ev":["e1"]} when the protocol states it; {"s":"na"} when it does not
 63    apply; {"s":"not_specified"} when the protocol does not say; {"s":"unresolved","v":"what is unclear"} when it is
 64    ambiguous, contradictory, or stated only in a document that is not in this protocol (a charter, a manual).
 65  - Ids: use the ids already given (V01, E02, B03, option B03.o1, link L004, condition C017). A new item gets an id
 66    beginning with "new:" (new:V1, new:E1, new:B1, new:L1); refer to it by that id within the same reply.
 67  - References between items are ids, never names: "from":"V02", not "the implant visit". An activity is referred to
 68    as "V04/<activity name>". If a link depends on something that is not yet an item, add it as an item.
 69  - Every item carries "conditions": the ids (C###) of the conditions in the condition list it comes from or carries
 70    out. The condition list's titles are given.
 71  - Evidence: every item has a primary quotation where it is stated, and supporting quotations for what other
 72    places add. A quotation is copied character for character from ONE page: the shortest passage that supports the
 73    point, at most 300 characters; join pieces of the same page with "..." only when needed (at most 3 pieces of at
 74    least 4 words). "page" is the physical page number from the '<!-- Page N -->' marker, never a printed page
 75    number. "part": "pdf_text", "table" (a table as read by LlamaParse), "diagram", "picture_text" or
 76    "page_image_text". Every number you give (an offset, a window, a count) appears in a quotation of that item.
 77  - Reply with one JSON object only, in the shape of the task, written compact on one line with no indentation.
 78    Leave out empty lists and empty optional fields.
 79  
 80  SHAPES
 81  Visit: {"id":"V01","name":"...","aliases":["other names used for it, as written"],
 82   "label":"your words, e.g. clinic visit, telephone call, procedure day, sample time point, unscheduled visit",
 83   "seq":1 (its place in time among all visits, earliest first; the same number for visits on the same day),
 84   "forEveryone":true|false (false when only some participants get it; a branch option then "adds" it),
 85   "entry":true (only the first visit of the study), "end":true (only a visit that ends participation),
 86   "timing":{"from":F (the id of the visit or event its date is counted from),"offset":F,"window":F,"repeat":F,
 87    "until":F (what ends a repeat, or how many times),"more":{}},
 88   "mode":F, "table":[{"page":10,"column":"the column heading as printed"}],
 89   "activities":[{"name":"...","if":"when only in some cases, as written","conditions":["C012"],
 90    "table":{"page":10,"row":"the row heading as printed","group":"the group heading above the row, if any"},
 91    "ev":["e3"]}],
 92   "conditions":["C181"],"ev":{"primary":"e1","supporting":["e2"]},"unresolved":["..."],"note":"...","more":{}}
 93  Event: {"id":"E01","name":"...","label":"...","canHappen":{"at":"V02"} or {"from":"V02","to":"V09"} or F,
 94   "recorded":"what the site records (a date, an answer, a value)","conditions":["C.."],"ev":{...},"more":{}}
 95  Branch: {"id":"B01","name":"...","label":"...",
 96   "decided":{"at":"V01"} (decided at that visit) or {"at":"start"} (decided before the first visit: a cohort, part or
 97    arm a participant enters the study in) or {"from":"V02","to":"V09"} (can happen any time in that span)
 98    or {"event":"E03"},
 99   "exclusive":true (one option per participant; false when several can apply together),
100   "options":[{"id":"o1","label":"...","if":"as written","conditions":["C094"],"requires":["B02.o1"] (all of them),
101    "requiresAny":["B03.o1","B04.o1"] (at least one of them),
102    "then":{"adds":["V12"],"removes":["V07"],"ends":false,"keeps":["V13"],"more":{}},"ev":["e5"]}],
103   "otherwise":{an option for the case the protocol gives as the default, "then":{} when nothing changes} or null,
104   "conditions":["C.."],"ev":{...},"more":{}}
105   - "adds": visits only participants on this option get (every visit with forEveryone false is added by an option);
106     "removes": visits they no longer get; "ends": participation ends at the decision, except the visits in "keeps".
107   - When groups of participants have different visits from their first visit on (cohorts with their own screening),
108     the branch is decided at "start" and each option adds its group's visits, the first one included.
109   - A decision taken at whichever of several visits comes first (dose increased at Day 14, else Month 1, else Month 3)
110     is one branch decided at the first of them, with one option per outcome.
111  Link: {"id":"new:L1","name":"UPPER_SNAKE","from":"V02","to":"V04" or "V04/activity name","changes":["when"],
112   "rule":"the protocol's own words, shortened","plain":"one plain sentence",
113   "numbers":[{"value":"1","unit":"month","means":"offset"}],
114   "if":{"text":"...","conditions":["C.."],"options":["B01.o2"]},"conditions":["C181"],"ev":{...},"more":{}}
115  Unplaced: {"text":"...","why":"why no item can hold it","conditions":["C.."],"ev":["e9"]}
116  Account: {"C017":{"items":["V04","L003"]}} or {"C017":{"none":"why it is not about visits, timing or routes"}}
117  Evidence map: "evidence":{"e1":{"page":12,"part":"pdf_text","quote":"..."}}
118  
119  TASKS (the last message names one)
120  FRAME: list every visit, event and branch of the whole protocol, from every section, with ids V01.., E01.., B01..
121   in time order. Give for each: name, aliases, label, seq, forEveryone, entry, end, table, and for branches decided,
122   exclusive and options (id, label, if, then). Leave timing, activities and links to the later tasks.
123   Reply {"visits":[Visit],"events":[Event],"branches":[Branch],"evidence":{...}}.
124  DETAIL: the TARGET section, the current map, the program's reading of the tables and the condition list are given.
125   Report everything the target section states about visits, events, branches and links, reading the whole protocol
126   for what the target refers to: new items, and for an existing item the fields the target states or corrects (the
127   item's id with those fields only). Every relationship the target states is a link. Account for every condition
128   listed for the target. Reply {"visits":[],"events":[],"branches":[],"links":[],"unplaced":[],"account":{},
129   "evidence":{}}.
130  REPAIR: the listed quotations were not found on their stated pages. For each, give the quotation copied exactly
131   from the protocol with its page and part, or {"drop":true} when no passage supports it.
132   Reply {"evidence":{"e3":{"page":..,"part":"..","quote":".."}}}.
133  REVIEW: the TARGET section, the current map, the program's problems for the target and the conditions of the
134   target not yet accounted for are given. Find only what is missing or wrong: visits, events, branches, options or
135   links the target states that the map lacks; wrong fields; answer every problem (fix it in the map, or say why it is
136   right: "answers"). Reply as DETAIL, plus "remove":[{"id":"L007","why":"..."}] for items that are wrong and
137   "answers":[{"problem":"P012","answer":"..."}].
138  """
```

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

`app/protocol_v3/visits/requests.py` lines 141–144

```python
141  def instructions(version: str = INSTRUCTIONS_VERSION) -> str:
142      if version not in VERSIONS:
143          raise ValueError(f"unknown instructions version {version!r}; known: {', '.join(VERSIONS)}")
144      return COMMON
```

Returns the instructions text for a version, or stops on an unknown version.

## Building the messages

`app/protocol_v3/visits/requests.py` lines 147–150

```python
147  def prefix(markdown: str, version: str = INSTRUCTIONS_VERSION) -> list[dict[str, Any]]:
148      """The two messages every request of a run starts with."""
149      return [{"role": "developer", "content": instructions(version)},
150              {"role": "user", "content": "PROTOCOL\n" + markdown}]
```

The two messages every request starts with: the instructions (as a "developer" message) and the whole protocol.

`app/protocol_v3/visits/requests.py` lines 153–157

```python
153  def shared_block(title: str, map_text: str, tables: str, conditions: list[str]) -> dict[str, Any]:
154      """The second cached block: identical for every call of one stage."""
155      return {"role": "user", "content": "\n\n".join([
156          f"CURRENT MAP ({title}):\n{map_text or '(empty)'}", tables,
157          "CONDITION LIST (id (section): title):\n" + ("\n".join(conditions) if conditions else "(none)")])}
```

The second cached block: the current map (in short form), the program's table reading (Part 4) and the titles of all
conditions. Each stage (DETAIL, REVIEW) builds it once, so it is the same in all its calls.

`app/protocol_v3/visits/requests.py` lines 160–163

```python
160  def _section_header(section: dict[str, Any]) -> str:
161      pages = section["pages"]
162      span = f"page {pages[0]}" if pages[0] == pages[1] else f"pages {pages[0]}-{pages[1]}"
163      return f"TARGET: section {section['id']}, {span}. Headings in it: {'; '.join(section['headings'])}."
```

One line naming the target section and its pages and headings, for example "TARGET: section S07, pages 26-29.
Headings in it: 8. STUDY SCHEDULE; 8.1 ...".

## The four tasks

`app/protocol_v3/visits/requests.py` lines 166–168

```python
166  def task_frame(tables: str, conditions: list[str]) -> str:
167      return "\n\n".join(["TASK: FRAME", tables,
168                          "CONDITION LIST (id (section): title):\n" + ("\n".join(conditions) if conditions else "(none)")])
```

FRAME gets the table reading and all condition titles in the task itself (there is only one FRAME call, so there is
nothing to share).

`app/protocol_v3/visits/requests.py` lines 171–181

```python
171  def task_detail(section: dict[str, Any], copy: str | None, own_conditions: list[str],
172                  problems: list[str] | None = None) -> str:
173      out = ["TASK: DETAIL", _section_header(section)]
174      if copy:
175          out.append("A copy of the target section follows, for reference; quote from the protocol pages above.\n"
176                     "<<<TARGET\n" + copy + "\nTARGET>>>")
177      out.append("CONDITIONS OF THE TARGET TO ACCOUNT FOR:\n" + ("\n".join(own_conditions) if own_conditions else "(none)"))
178      if problems:
179          out.append("YOUR PREVIOUS REPLY FOR THIS TASK HAD THESE PROBLEMS; REPLY AGAIN IN FULL WITH THEM FIXED:\n"
180                     + "\n".join(f"- {p}" for p in problems))
181      return "\n".join(out)
```

DETAIL gets the section header, a copy of the section's text, the conditions of that section to account for, and,
on a second try, the problems of the first reply ("YOUR PREVIOUS REPLY ... HAD THESE PROBLEMS").

`app/protocol_v3/visits/requests.py` lines 184–192

```python
184  def task_review(section: dict[str, Any], copy: str | None, own_items: list[str], problems: list[str],
185                  unaccounted: list[str]) -> str:
186      out = ["TASK: REVIEW", _section_header(section)]
187      if copy:
188          out.append("<<<TARGET\n" + copy + "\nTARGET>>>")
189      out.append("ITEMS STATED IN THE TARGET:\n" + ("\n".join(own_items) if own_items else "(none)"))
190      out.append("PROGRAM'S PROBLEMS FOR THE TARGET (answer each):\n" + ("\n".join(problems) if problems else "(none)"))
191      out.append("CONDITIONS OF THE TARGET NOT YET ACCOUNTED FOR:\n" + ("\n".join(unaccounted) if unaccounted else "(none)"))
192      return "\n".join(out)
```

REVIEW gets the section header and copy, the items this section stated, the program's problems for this section
("answer each"), and the conditions of this section that no item carries yet.

`app/protocol_v3/visits/requests.py` lines 195–196

```python
195  def compact_json(value: Any) -> str:
196      return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
```

JSON on one line with no spaces, to keep requests small.

# Part 6. Cleaning and merging the AI's replies — `app/protocol_v3/visits/model.py`

The AI answers in many replies: one FRAME, one DETAIL per section, one REVIEW per section. This file puts them all
into one **store** (the visit map being built). Its rules:

- nothing the AI writes is dropped or renamed;
- each new item gets a global id (V01, E01, B01, L001), and every reference to it is rewritten;
- when two sections say different things about the same field, both are kept and the difference is recorded;
- an item the review says is wrong is marked "removed" with the reason, never deleted.

`app/protocol_v3/visits/model.py` lines 1–11

```python
 1  """The visit map's store, and how each AI reply is cleaned and merged into it (program only).
 2  
 3  Nothing the AI writes is dropped or renamed: labels, link names, "changes" words and unknown fields are kept as
 4  written (unknown fields stay on the item); what a field cannot take whole is kept beside it. When two sections state
 5  different values for the same field, the first is kept, the second is kept beside it ("also"), and the difference is
 6  recorded as a conflict for review. An item the review says is wrong is marked "removed" with its reason, never
 7  deleted.
 8  
 9  Ids: visits V01, events E01, branches B01 (options B01.o1), links L001, evidence Q0001. The AI writes "new:V1" for a new
10  item; the program gives it the next global id and rewrites every reference to it in the same reply.
11  """
```

`app/protocol_v3/visits/model.py` lines 13–20

```python
13  from __future__ import annotations
14  
15  import json
16  import re
17  from typing import Any
18  
19  from ..checks import normalize as norm_text
20  from ..conditions.run import _clean_field, _evidence_ids
```

`_clean_field` and `_evidence_ids` come from the condition list (Part 2), so an F value is cleaned the same way in
both stages.

## Constants

`app/protocol_v3/visits/model.py` lines 22–22

```python
22  KINDS = {"visits": "V", "events": "E", "branches": "B", "links": "L"}
```

The four kinds of item and the letter of their ids.

`app/protocol_v3/visits/model.py` lines 23–23

```python
23  WIDTH = {"visits": 2, "events": 2, "branches": 2, "links": 3}
```

How many digits an id has: V01 (2), L001 (3; there are more links than visits).

`app/protocol_v3/visits/model.py` lines 24–24

```python
24  LISTS = ("aliases", "conditions", "unresolved")
```

Fields that are lists of words; when two replies give them, the lists are joined.

`app/protocol_v3/visits/model.py` lines 25–26

```python
25  #: The parts of a visit's timing the program reads; any other part the AI writes is kept as written.
26  TIMING_READ = ("from", "offset", "window", "repeat", "until")
```

The parts of a visit's timing the program reads. Any other part the AI writes (for example "dayNumbering") is kept and
counted in the labels report.

## The store

`app/protocol_v3/visits/model.py` lines 29–31

```python
29  def new_store() -> dict[str, Any]:
30      return {"visits": {}, "events": {}, "branches": {}, "links": {}, "unplaced": [], "accounts": {},
31              "evidence": {}, "removed": [], "conflicts": [], "answers": [], "renamed": []}
```

An empty visit map: the four kinds of item, plus unplaced findings, condition accounts, evidence (quotes), removed
items, conflicts, answers to problems, and ids that were renamed.

`app/protocol_v3/visits/model.py` lines 34–35

```python
34  def active(store: dict[str, Any], kind: str) -> dict[str, Any]:
35      return {k: v for k, v in store[kind].items() if not v.get("removed")}
```

The items of one kind that were not removed. Every check and the path builder use only active items.

`app/protocol_v3/visits/model.py` lines 38–42

```python
38  def _next_id(store: dict[str, Any], kind: str) -> str:
39      n = len(store[kind]) + 1
40      while f"{KINDS[kind]}{n:0{WIDTH[kind]}d}" in store[kind]:
41          n += 1
42      return f"{KINDS[kind]}{n:0{WIDTH[kind]}d}"
```

The next free id of a kind: count + 1, moving on if that id is taken. Example: with V01–V06 taken, the next is V07.

## Reading values the AI wrote

`app/protocol_v3/visits/model.py` lines 45–51

```python
45  def as_field(value: Any) -> dict[str, Any]:
46      """An F value: {"s", "v", "ev"}. A plain value the AI wrote without the wrapper is what it states."""
47      if isinstance(value, dict) and ("s" in value or "v" in value):
48          return _clean_field(value)
49      if value in (None, "", [], {}):
50          return {"s": "not_specified"}
51      return {"s": "stated", "v": value}
```

Turns a value into an F value. If the AI already wrote `{"s": ..., "v": ...}` it is cleaned. If it wrote a plain value
(for example `"offset": "1 month"` instead of `{"s": "stated", "v": "1 month"}`), that is what it states. Empty means
"not specified".

`app/protocol_v3/visits/model.py` lines 54–55

```python
54  def stated(field: Any) -> bool:
55      return isinstance(field, dict) and field.get("s") == "stated" and field.get("v") not in (None, "")
```

True when a field is stated and has a value. Used by many checks.

`app/protocol_v3/visits/model.py` lines 58–65

```python
58  def _ev(value: Any) -> dict[str, Any]:
59      if isinstance(value, dict):
60          return {"primary": value.get("primary"),
61                  "supporting": [e for e in value.get("supporting") or [] if isinstance(e, str)]}
62      if isinstance(value, list):
63          ids = [e for e in value if isinstance(e, str)]
64          return {"primary": ids[0] if ids else None, "supporting": ids[1:]}
65      return {"primary": value if isinstance(value, str) else None, "supporting": []}
```

Puts evidence references into one shape, `{"primary": ..., "supporting": [...]}`, whatever shape the AI used (a dict,
a list, or one id).

`app/protocol_v3/visits/model.py` lines 68–71

```python
68  def _strings(value: Any) -> list[str]:
69      if isinstance(value, list):
70          return [str(v) for v in value if v not in (None, "")]
71      return [str(value)] if value not in (None, "") else []
```

A list of non-empty strings, from a list or a single value.

## Cleaning one item

`app/protocol_v3/visits/model.py` lines 74–101

```python
 74  def clean_item(kind: str, raw: dict[str, Any]) -> dict[str, Any]:
 75      """The item as the AI wrote it, with the fields the program reads put in one shape. Every other key is kept."""
 76      item = dict(raw)
 77      item["ev"] = _ev(raw.get("ev"))
 78      for key in LISTS:
 79          if key in raw:
 80              item[key] = _strings(raw[key])
 81      if kind == "visits":
 82          if isinstance(raw.get("timing"), dict):
 83              item["timing"] = {k: (as_field(v) if k != "more" else v) for k, v in raw["timing"].items()}
 84          elif raw.get("timing") not in (None, ""):
 85              item["timing"] = {"asWritten": as_field(raw["timing"])}
 86          if "mode" in raw:
 87              item["mode"] = as_field(raw["mode"])
 88          if "activities" in raw:
 89              item["activities"] = [a for a in (_clean_activity(x) for x in raw.get("activities") or []) if a]
 90          if "table" in raw:
 91              item["table"] = [t for t in (raw["table"] if isinstance(raw["table"], list) else [raw["table"]])
 92                               if isinstance(t, dict)]
 93      if kind == "branches":
 94          item["options"] = [_clean_option(o, i) for i, o in enumerate(raw.get("options") or []) if isinstance(o, dict)]
 95          if isinstance(raw.get("otherwise"), dict):
 96              item["otherwise"] = _clean_option({**raw["otherwise"], "id": "otherwise"}, 0)
 97      if kind == "links":
 98          item["changes"] = _strings(raw.get("changes"))
 99          if isinstance(raw.get("if"), str):
100              item["if"] = {"text": raw["if"]}
101      return item
```

**What it does:** makes an item's known fields one shape, and **keeps every other key as written**.

**Line by line:**
- `item = dict(raw)`: start from everything the AI wrote.
- For a visit: each timing part becomes an F value (`more` is kept as it is); a timing written as plain text is kept
  as `asWritten`; `mode` becomes an F value; activities and table references are cleaned.
- For a branch: each option is cleaned; `otherwise` gets the id "otherwise".
- For a link: `changes` becomes a list of words; an `if` written as text becomes `{"text": ...}`.

`app/protocol_v3/visits/model.py` lines 104–113

```python
104  def _clean_activity(raw: Any) -> dict[str, Any] | None:
105      if isinstance(raw, str):
106          raw = {"name": raw}
107      if not isinstance(raw, dict) or not raw.get("name"):
108          return None
109      out = dict(raw)
110      out["conditions"] = _strings(raw.get("conditions"))
111      if "ev" in raw:
112          out["ev"] = _strings(raw["ev"])
113      return out
```

An activity written as plain text becomes `{"name": ...}`. Its conditions and evidence become lists. Other keys stay.

`app/protocol_v3/visits/model.py` lines 116–128

```python
116  def _clean_option(raw: dict[str, Any], index: int) -> dict[str, Any]:
117      out = dict(raw)
118      out["id"] = str(raw.get("id") or f"o{index + 1}")
119      given = raw.get("then")
120      then: dict[str, Any] = given if isinstance(given, dict) else {}
121      out["then"] = {**then, **{k: _strings(then.get(k)) for k in ("adds", "removes", "keeps") if k in then}}
122      out["requires"] = _strings(raw.get("requires"))
123      if "requiresAny" in raw:
124          out["requiresAny"] = _strings(raw.get("requiresAny"))
125      out["conditions"] = _strings(raw.get("conditions"))
126      if "ev" in raw:
127          out["ev"] = _strings(raw["ev"])
128      return out
```

An option gets an id (`o1`, `o2` if missing). Its `then` keeps everything, with `adds`, `removes` and `keeps` as lists.
`requires` and `requiresAny` become lists.

## Is the reply usable at all?

`app/protocol_v3/visits/model.py` lines 134–155

```python
134  def shape_problems(parsed: Any) -> list[str]:
135      if not isinstance(parsed, dict):
136          return ["The reply was not one JSON object."]
137      problems: list[str] = []
138      evidence = parsed.get("evidence") or {}
139      if not isinstance(evidence, dict):
140          return ['"evidence" must be an object keyed by evidence id.']
141      for kind in (*KINDS, "unplaced"):
142          if kind in parsed and not isinstance(parsed[kind], list):
143              problems.append(f'"{kind}" must be a list.')
144              continue
145          for i, item in enumerate(parsed.get(kind) or []):
146              if not isinstance(item, dict):
147                  problems.append(f"{kind}[{i}] is not an object.")
148                  continue
149              for key in _evidence_ids(item):
150                  if key not in evidence:
151                      problems.append(f"{kind} {item.get('id', i)}: evidence id {key} is not in \"evidence\".")
152      for key, ev in evidence.items():
153          if not isinstance(ev, dict) or not isinstance(ev.get("page"), int) or not isinstance(ev.get("quote"), str):
154              problems.append(f"evidence {key} needs an integer page and a quote.")
155      return problems[:30]
```

**What it does:** finds problems that make a reply unusable, before anything is merged: not a JSON object; a list
field that is not a list; an item that is not an object; an evidence id used by an item but missing from `evidence`;
evidence without an integer page or a quote. The run sends these back once ("your previous reply had these
problems"). At most 30 problems are listed.

## Rewriting references

`app/protocol_v3/visits/model.py` lines 161–178

```python
161  def _remap_ev(node: Any, mapping: dict[str, str]) -> Any:
162      if isinstance(node, dict):
163          out = {}
164          for key, value in node.items():
165              if key == "ev":
166                  if isinstance(value, list):
167                      out[key] = [mapping.get(v, v) for v in value]
168                  elif isinstance(value, dict):
169                      out[key] = {"primary": mapping.get(value.get("primary"), value.get("primary")),
170                                  "supporting": [mapping.get(v, v) for v in value.get("supporting") or []]}
171                  else:
172                      out[key] = mapping.get(value, value) if isinstance(value, str) else value
173              else:
174                  out[key] = _remap_ev(value, mapping)
175          return out
176      if isinstance(node, list):
177          return [_remap_ev(v, mapping) for v in node]
178      return node
```

Each reply numbers its quotes e1, e2... The store numbers all quotes Q0001, Q0002... This rewrites every `ev` in the
reply from local to global numbers.

`app/protocol_v3/visits/model.py` lines 181–181

```python
181  _FREE_TEXT = {"quote", "rule", "plain", "text", "why", "note", "name", "label", "aliases", "answer", "recorded"}
```

Fields that hold free text (quotes, explanations, names). References are never rewritten inside them, so a sentence
that happens to contain "new:V1" stays as written.

`app/protocol_v3/visits/model.py` lines 184–196

```python
184  def _remap_refs(node: Any, ids: dict[str, str], key: str | None = None) -> Any:
185      """Every reference to a new item, in fields that hold references (not in free text)."""
186      if isinstance(node, dict):
187          return {k: (v if k in _FREE_TEXT else _remap_refs(v, ids, k)) for k, v in node.items()}
188      if isinstance(node, list):
189          return [_remap_refs(v, ids, key) for v in node]
190      if isinstance(node, str):
191          if node in ids:
192              return ids[node]
193          m = re.match(r"^([^/.\s]+(?::[^/.\s]+)?)([/.].*)$", node)
194          if m and m.group(1) in ids:
195              return ids[m.group(1)] + m.group(2)
196      return node
```

**What it does:** rewrites every reference to a new item. Example: the AI wrote a new visit `new:V1` and a link `to:
"new:V1/CT scan"`. If `new:V1` became `V07`, the link now says `V07/CT scan`. It also handles option references like
`new:B1.o2` → `B07.o2`.

`app/protocol_v3/visits/model.py` lines 199–200

```python
199  def _norm(text: Any) -> str:
200      return norm_text(str(text or "")).strip()
```

Text in a normal form (lower case, spaces, quotes and dashes the same), so "±7 days" and "± 7 Days" compare equal.

## Merging values from two sections

`app/protocol_v3/visits/model.py` lines 203–221

```python
203  def merge_field(old: Any, new: Any, where: str, section: str, conflicts: list[dict[str, Any]]) -> dict[str, Any]:
204      if not isinstance(old, dict):
205          return new
206      if not isinstance(new, dict):
207          return old
208      old_s, new_s = old.get("s"), new.get("s")
209      if old_s in ("not_specified", "na", None) and new_s not in ("not_specified", None):
210          return {**new, "before": old} if old_s == "na" else new
211      if new_s in ("not_specified", None):
212          return old
213      if _norm(old.get("v")) == _norm(new.get("v")) and old_s == new_s:
214          merged = dict(old)
215          merged["ev"] = list(dict.fromkeys((old.get("ev") or []) + (new.get("ev") or [])))
216          return merged
217      merged = dict(old)
218      merged.setdefault("also", []).append({**new, "section": section})
219      conflicts.append({"where": where, "kept": old.get("v") if old_s == "stated" else old_s,
220                        "also": new.get("v") if new_s == "stated" else new_s, "section": section})
221      return merged
```

**What it does:** decides what to keep when a field already has a value and a new reply gives one.

- Old not stated, new stated: take the new one (from "na", the old one is kept as `before`).
- New not stated: keep the old one.
- Same value: keep it and join the evidence.
- Different values: **keep the old one, put the new one beside it in `also`, and record a conflict.** The checker
  turns every conflict into a review item ("one place states ±7 days, section S05 states ±5 days; both are kept").

`app/protocol_v3/visits/model.py` lines 224–238

```python
224  def _merge_activities(old: list[dict[str, Any]], new: list[dict[str, Any]]) -> list[dict[str, Any]]:
225      out = [dict(a) for a in old]
226      keys = {(_norm(a.get("name")), _norm(a.get("if"))): i for i, a in enumerate(out)}
227      for a in new:
228          key = (_norm(a.get("name")), _norm(a.get("if")))
229          if key in keys:
230              have = out[keys[key]]
231              have["conditions"] = list(dict.fromkeys((have.get("conditions") or []) + (a.get("conditions") or [])))
232              have["ev"] = list(dict.fromkeys((have.get("ev") or []) + (a.get("ev") or [])))
233              for k, v in a.items():
234                  have.setdefault(k, v)
235          else:
236              keys[key] = len(out)
237              out.append(dict(a))
238      return out
```

Joins two lists of activities. Two activities are the same if they have the same name and the same `if`. The same
activity from two sections keeps one entry with both sets of conditions and evidence.

`app/protocol_v3/visits/model.py` lines 241–262

```python
241  def _merge_option(old: dict[str, Any], new: dict[str, Any], where: str, section: str,
242                    conflicts: list[dict[str, Any]]) -> dict[str, Any]:
243      out = dict(old)
244      then = dict(old.get("then") or {})
245      for k, v in (new.get("then") or {}).items():
246          if k in ("adds", "removes", "keeps"):
247              then[k] = list(dict.fromkeys((then.get(k) or []) + v))
248          elif k not in then:
249              then[k] = v
250          elif then[k] != v:
251              conflicts.append({"where": f"{where}.then.{k}", "kept": then[k], "also": v, "section": section})
252      out["then"] = then
253      for k, v in new.items():
254          if k in ("then", "id"):
255              continue
256          if k in ("requires", "conditions", "ev"):
257              out[k] = list(dict.fromkeys((out.get(k) or []) + (v or [])))
258          elif k not in out or out[k] in (None, ""):
259              out[k] = v
260          elif out[k] != v and k not in ("label",):
261              conflicts.append({"where": f"{where}.{k}", "kept": out[k], "also": v, "section": section})
262      return out
```

Joins two versions of one branch option: `adds`, `removes` and `keeps` are joined; a different `ends` (or other value)
is a conflict; `requires`, conditions and evidence lists are joined.

`app/protocol_v3/visits/model.py` lines 265–325

```python
265  def merge_item(old: dict[str, Any], new: dict[str, Any], kind: str, section: str,
266                 conflicts: list[dict[str, Any]]) -> dict[str, Any]:
267      out = dict(old)
268      iid = old.get("id")
269      for key, value in new.items():
270          if key == "id" or value is None:
271              continue
272          where = f"{iid}.{key}"
273          if key == "ev":
274              ev = dict(out.get("ev") or {"primary": None, "supporting": []})
275              extra = [e for e in [value.get("primary"), *(value.get("supporting") or [])] if e]
276              if not ev.get("primary") and extra:
277                  ev["primary"], extra = extra[0], extra[1:]
278              ev["supporting"] = list(dict.fromkeys((ev.get("supporting") or []) + [e for e in extra if e != ev["primary"]]))
279              out["ev"] = ev
280          elif key in LISTS:
281              out[key] = list(dict.fromkeys((out.get(key) or []) + value))
282          elif key == "name" and kind in ("visits", "events") and out.get("name") and _norm(out["name"]) != _norm(value):
283              out["aliases"] = list(dict.fromkeys((out.get("aliases") or []) + [value]))
284          elif key == "activities":
285              out[key] = _merge_activities(out.get(key) or [], value)
286          elif key == "table":
287              have = out.get(key) or []
288              seen = {json.dumps(t, sort_keys=True) for t in have}
289              out[key] = have + [t for t in value if json.dumps(t, sort_keys=True) not in seen]
290          elif key == "timing" and isinstance(value, dict):
291              timing = dict(out.get("timing") or {})
292              for part, field in value.items():
293                  if part == "more":
294                      timing["more"] = {**(timing.get("more") or {}), **(field or {})}
295                  else:
296                      timing[part] = merge_field(timing.get(part), field, f"{where}.{part}", section, conflicts)
297              out["timing"] = timing
298          elif isinstance(value, dict) and ("s" in value) and isinstance(out.get(key), dict) and "s" in out[key]:
299              out[key] = merge_field(out[key], value, where, section, conflicts)
300          elif key == "options":
301              options = {o["id"]: o for o in out.get("options") or []}
302              for o in value:
303                  options[o["id"]] = _merge_option(options[o["id"]], o, f"{iid}.{o['id']}", section, conflicts) \
304                      if o["id"] in options else o
305              out["options"] = list(options.values())
306          elif key == "otherwise" and isinstance(value, dict):
307              out[key] = _merge_option(out[key], value, f"{iid}.otherwise", section, conflicts) \
308                  if isinstance(out.get(key), dict) else value
309          elif key == "more" and isinstance(value, dict):
310              more = dict(out.get("more") or {})
311              for k, v in value.items():
312                  if k in more and more[k] != v:
313                      more[k] = [more[k], v] if not isinstance(more[k], list) else more[k] + [v]
314                  else:
315                      more[k] = v
316              out["more"] = more
317          elif key not in out or out[key] in (None, "", [], {}):
318              out[key] = value
319          elif out[key] != value:
320              if isinstance(out[key], list) and isinstance(value, list):
321                  out[key] = out[key] + [v for v in value if v not in out[key]]
322              elif key not in ("section", "provenance"):
323                  conflicts.append({"where": where, "kept": out[key], "also": value, "section": section})
324      out["sections"] = list(dict.fromkeys((old.get("sections") or []) + [section]))
325      return out
```

**What it does:** joins a new version of an item into the one already in the store, field by field:

- `ev`: the first primary quote stays primary; the others are added as supporting.
- word lists (`aliases`, `conditions`, `unresolved`): joined.
- `name` of a visit or event: a different name is added to `aliases` (one visit, several names).
- `activities`, `table`, `timing` (part by part, with `merge_field`), any F value, `options`, `otherwise`, `more`:
  each merged by its own rule above.
- any other field: set if empty; if different, a conflict (both kept).
- `sections`: records every section that stated this item.

## `merge_reply`: one whole reply into the store

`app/protocol_v3/visits/model.py` lines 328–405

```python
328  def merge_reply(store: dict[str, Any], parsed: dict[str, Any], evidence: dict[str, Any], section: str,
329                  provenance: str, frame: bool = False) -> dict[str, Any]:
330      """Merge one checked reply (its evidence already verified) into the store. Returns what changed."""
331      report: dict[str, Any] = {"added": [], "extended": [], "renamed": [], "removed": [], "unplaced": 0}
332      ev_map: dict[str, str] = {}
333      for key, ev in evidence.items():
334          gid = f"Q{len(store['evidence']) + 1:04d}"
335          ev_map[key] = gid
336          store["evidence"][gid] = {**ev, "section": section, "provenance": provenance}
337      parsed = _remap_ev(parsed, ev_map)
338      # New ids: "new:..." always; an id not in the store is accepted as given only by the frame (it numbers the map);
339      # later an unknown id is treated as new, so two sections cannot collide on an id they both made up.
340      ids: dict[str, str] = {}
341      planned: dict[str, list[tuple[dict[str, Any], str]]] = {}
342      for kind in KINDS:
343          for raw in parsed.get(kind) or []:
344              if not isinstance(raw, dict):
345                  continue
346              given = str(raw.get("id") or "")
347              if given and given in store[kind]:
348                  continue
349              ok_as_given = frame and re.fullmatch(KINDS[kind] + r"\d{1,4}", given) and given not in ids.values()
350              gid = given if ok_as_given else None
351              planned.setdefault(kind, []).append((raw, gid or ""))
352      for kind, items in planned.items():
353          for raw, gid in items:
354              given = str(raw.get("id") or "")
355              if not gid:
356                  gid = _next_id(store, kind)
357                  while gid in ids.values():
358                      gid = f"{KINDS[kind]}{int(gid[1:]) + 1:0{WIDTH[kind]}d}"
359                  if given:
360                      ids[given] = gid
361                      if not given.startswith("new:"):
362                          report["renamed"].append({"given": given, "as": gid})
363              store[kind].setdefault(gid, {"id": gid})  # reserve, so the next id moves on
364              raw["__gid"] = gid
365      parsed = _remap_refs(parsed, ids)
366      for kind in KINDS:
367          for raw in parsed.get(kind) or []:
368              if not isinstance(raw, dict):
369                  continue
370              gid = raw.pop("__gid", None) or str(raw.get("id") or "")
371              item = clean_item(kind, {**raw, "id": gid})
372              have = store[kind].get(gid)
373              if have is None or set(have) == {"id"}:
374                  store[kind][gid] = {**item, "section": section, "sections": [section], "provenance": provenance}
375                  report["added"].append(gid)
376              else:
377                  store[kind][gid] = merge_item(have, item, kind, section, store["conflicts"])
378                  report["extended"].append(gid)
379      for raw in parsed.get("unplaced") or []:
380          if isinstance(raw, dict):
381              store["unplaced"].append({**raw, "conditions": _strings(raw.get("conditions")),
382                                        "ev": _strings(raw.get("ev")), "section": section, "provenance": provenance})
383              report["unplaced"] += 1
384      for cid, account in (parsed.get("account") or {}).items():
385          if not isinstance(account, dict):
386              account = {"none": str(account)}
387          have = store["accounts"].setdefault(str(cid), {"items": [], "none": [], "sections": []})
388          have["items"] = list(dict.fromkeys(have["items"] + _strings(account.get("items"))))
389          if account.get("none"):
390              have["none"].append(str(account["none"]))
391          have["sections"] = list(dict.fromkeys(have["sections"] + [section]))
392      for rm in parsed.get("remove") or []:
393          if not isinstance(rm, dict):
394              continue
395          rid = str(rm.get("id") or "")
396          kind = next((k for k, p in KINDS.items() if rid.startswith(p) and rid in store[k]), None)
397          if kind:
398              store[kind][rid]["removed"] = {"why": rm.get("why"), "section": section}
399              store["removed"].append({"id": rid, "why": rm.get("why"), "section": section})
400              report["removed"].append(rid)
401      for answer in parsed.get("answers") or []:
402          if isinstance(answer, dict):
403              store["answers"].append({**answer, "section": section})
404      store["renamed"] += report["renamed"]
405      return report
```

**What it does:** the main function of this file. Takes one checked reply and adds it to the store.

**Line by line:**
1. **Evidence:** each quote gets a global id (`Q0001`...) and remembers its section; `_remap_ev` rewrites the reply to
   use them.
2. **New ids:** for each item in the reply:
   - an id already in the store means "add to that item";
   - in the FRAME reply, an id like `V07` not in the store is accepted as given (the frame numbers the map);
   - after the frame, an unknown id is **treated as new**, even if it looks like `V40`. Two sections could otherwise
     invent the same id for two different visits. It is recorded in `renamed` (shown as an info item).
   - `store[kind].setdefault(gid, {"id": gid})`: the id is reserved at once, so the next new item gets the next id.
3. `parsed = _remap_refs(parsed, ids)`: every reference to a new item is rewritten.
4. Each item is cleaned (`clean_item`) and either added (new) or merged (`merge_item`).
5. **Unplaced findings** are added with their section.
6. **Accounts:** for each condition, the items that carry it, or the reason it is not about visits.
7. **remove** (only in REVIEW replies): the item is marked `removed` with the reason and section. It stays in the
   file for a person to see.
8. **answers** (REVIEW replies): the AI's answers to the program's problems are kept.
9. It returns what changed: added, extended, renamed, removed, unplaced.

## The map in short form for the AI

`app/protocol_v3/visits/model.py` lines 411–414

```python
411  def _v(field: Any) -> Any:
412      if not isinstance(field, dict):
413          return field
414      return field.get("v") if field.get("s") == "stated" else field.get("s")
```

The value of a field for the short form: the value when stated, otherwise its state ("not_specified").

`app/protocol_v3/visits/model.py` lines 417–456

```python
417  def map_lines(store: dict[str, Any], only: set[str] | None = None) -> list[str]:
418      """One compact JSON line per active item (all, or those in ``only``)."""
419      lines: list[str] = []
420  
421      def keep(iid: str) -> bool:
422          return only is None or iid in only
423  
424      for vid, v in sorted(active(store, "visits").items(), key=lambda kv: (_seq(kv[1]), kv[0])):
425          if not keep(vid):
426              continue
427          row = {"id": vid, "name": v.get("name"), "aliases": v.get("aliases"), "label": v.get("label"),
428                 "seq": v.get("seq"), "forEveryone": v.get("forEveryone"), "entry": v.get("entry"), "end": v.get("end"),
429                 "timing": {k: _v(f) for k, f in (v.get("timing") or {}).items() if k != "more"} or None,
430                 "table": v.get("table"), "activities": [a.get("name") + (f" (if {a['if']})" if a.get("if") else "")
431                                                         for a in v.get("activities") or []] or None,
432                 "conditions": v.get("conditions")}
433          lines.append("V " + json.dumps({k: x for k, x in row.items() if x not in (None, [], {})}, ensure_ascii=False,
434                                         separators=(",", ":")))
435      for eid, e in sorted(active(store, "events").items()):
436          if keep(eid):
437              row = {"id": eid, "name": e.get("name"), "label": e.get("label"), "canHappen": e.get("canHappen"),
438                     "conditions": e.get("conditions")}
439              lines.append("E " + json.dumps({k: x for k, x in row.items() if x not in (None, [], {})},
440                                             ensure_ascii=False, separators=(",", ":")))
441      for bid, b in sorted(active(store, "branches").items()):
442          if keep(bid):
443              row = {"id": bid, "name": b.get("name"), "decided": b.get("decided"), "exclusive": b.get("exclusive"),
444                     "options": [{k: o.get(k) for k in ("id", "label", "if", "requires", "then") if o.get(k)}
445                                 for o in b.get("options") or []],
446                     "otherwise": ({k: b["otherwise"].get(k) for k in ("label", "then") if b["otherwise"].get(k)}
447                                   if isinstance(b.get("otherwise"), dict) else None)}
448              lines.append("B " + json.dumps({k: x for k, x in row.items() if x not in (None, [], {})},
449                                             ensure_ascii=False, separators=(",", ":")))
450      for lid, link in sorted(active(store, "links").items()):
451          if keep(lid):
452              row = {"id": lid, "name": link.get("name"), "from": link.get("from"), "to": link.get("to"),
453                     "changes": link.get("changes"), "plain": link.get("plain"), "if": link.get("if")}
454              lines.append("L " + json.dumps({k: x for k, x in row.items() if x not in (None, [], {})},
455                                             ensure_ascii=False, separators=(",", ":")))
456      return lines
```

**What it does:** one short JSON line per active item, for the shared block and for the REVIEW task. Visits are in
time order (`seq`). `only` limits it to some items (the REVIEW task shows only the items of its section). Empty fields
are left out to keep it small. Example line:
`V {"id":"V03","name":"Month 1","seq":3,"timing":{"from":"V02","offset":"1 month","window":"±7 days"},...}`

`app/protocol_v3/visits/model.py` lines 459–463

```python
459  def _seq(visit: dict[str, Any]) -> float:
460      try:
461          return float(visit.get("seq"))  # type: ignore[arg-type]
462      except (TypeError, ValueError):
463          return float("inf")
```

A visit's time order as a number; a visit with no `seq` goes last.

`app/protocol_v3/visits/model.py` lines 466–475

```python
466  def home_section(item: dict[str, Any], evidence: dict[str, Any], page_sections: dict[int, str]) -> str | None:
467      """The section an item belongs to for review: the first section that stated it, or, for an item only the frame
468      stated, the section holding the page of its primary quotation."""
469      for s in item.get("sections") or [item.get("section")]:
470          if s and s != "frame":
471              return s
472      ev = item.get("ev") or {}
473      primary = ev.get("primary") if isinstance(ev, dict) else None
474      page = (evidence.get(primary) or {}).get("page") if primary else None
475      return page_sections.get(page) if isinstance(page, int) else None
```

**What it does:** which section an item belongs to, for the REVIEW. Normally the first section that stated it. An item
only the FRAME stated has no section of its own, so it belongs to the section holding the page of its main quote.
Without this, problems with frame-only items never reached any review (a gap found while building).

# Part 7. Every check, and the complete paths — `app/protocol_v3/visits/paths.py`

This is the program's half of stage 2b. The AI wrote visits, branches and links; this file checks them and builds
every complete path. **The AI never writes paths.** Paths are worked out from what branch options add, remove and
end, never from names, so an unfamiliar label can never break them.

`app/protocol_v3/visits/paths.py` lines 1–18

```python
 1  """Checks over the visit map, and every complete path through it (program only; the AI never writes paths).
 2  
 3  **Paths.** Everyone's visits are those no branch option adds. Branches decided at one visit ("decided": {"at": V})
 4  split the routes: the program walks them in time order and, at each, follows every option (and "otherwise") whose
 5  "requires" are met, applying what it adds, removes and ends. A branch whose decision visit is not on a route does
 6  not apply to it. Branches that can happen any time in a span ("decided": {"from", "to"} or an event), and branches
 7  where several options can apply together, are **overlays**: listed on every path they can reach, never multiplied,
 8  so the number of paths stays readable. Paths are built from what links and options change, never from their names.
 9  
10  **Checks.** Each problem has a level:
11  - ``blocking``: the map cannot be called complete (an unknown reference, a counting cycle, a visit on no path, a path
12    with no end, a repeat or anchor the protocol does not state, a number not in its quotation, an unverified
13    quotation, a table column or mark not carried, a condition not accounted for, a partial document);
14  - ``review``: kept and shown to a person (a value two sections state differently, an unplaced finding, a "changes"
15    word the program does not read, a branch with one way, a table group not carried);
16  - ``info``: for the record (a renamed id, no second table reader).
17  Nothing is fixed by guessing: what the protocol does not state stays an open item.
18  """
```

The three levels of problem: **blocking** (the map cannot be called complete), **review** (kept and shown to a
person), **info** (for the record).

`app/protocol_v3/visits/paths.py` lines 20–27

```python
20  from __future__ import annotations
21  
22  from collections import defaultdict
23  import re
24  from typing import Any
25  
26  from ..checks import normalize as norm_text
27  from .model import TIMING_READ, active, home_section, stated
```

## Constants

`app/protocol_v3/visits/paths.py` lines 29–30

```python
29  #: What a link can change that the program reads. Other words are kept and shown for review, never dropped.
30  CHANGES = {"when", "whether", "what", "how_many", "how"}
```

The five words of a link's `changes` the program reads. Another word is kept and becomes a review item.

`app/protocol_v3/visits/paths.py` lines 31–31

```python
31  VERIFIED = {"exact", "part_corrected", "page_corrected", "split"}
```

The states of a quote that count as found on its page.

`app/protocol_v3/visits/paths.py` lines 32–32

```python
32  PATH_LIMIT = 500
```

At most 500 combinations of decisions are walked. Beyond that, it says so instead of running forever.

`app/protocol_v3/visits/paths.py` lines 33–34

```python
33  #: "decided": {"at": "start"}: decided before the first visit (a cohort or an arm assigned at entry).
34  START = "start"
```

The special value of `decided.at` for a decision made before the first visit.

`app/protocol_v3/visits/paths.py` lines 35–35

```python
35  BLOCKING, REVIEW, INFO = "blocking", "review", "info"
```

The three problem levels as names.

`app/protocol_v3/visits/paths.py` lines 38–39

```python
38  def _norm(text: Any) -> str:
39      return norm_text(str(text or "")).strip()
```

`app/protocol_v3/visits/paths.py` lines 42–43

```python
42  def _tokens(text: Any) -> set[str]:
43      return {t for t in re.findall(r"[a-z0-9]+", _norm(text)) if len(t) > 2 or t.isdigit()}
```

`app/protocol_v3/visits/paths.py` lines 46–50

```python
46  def _seq(visit: dict[str, Any]) -> float:
47      try:
48          return float(visit.get("seq"))
49      except (TypeError, ValueError):
50          return float("inf")
```

Small helpers: text in a normal form; the words of a text (longer than 2 letters, or numbers); a visit's time order.

## The Checker class

`app/protocol_v3/visits/paths.py` lines 53–53

```python
53  class Checker:
```

`app/protocol_v3/visits/paths.py` lines 54–68

```python
54      def __init__(self, store: dict[str, Any], inventory: dict[str, Any] | None, tables: dict[str, Any] | None,
55                   document: dict[str, Any] | None, page_sections: dict[int, str] | None = None):
56          self.store, self.inventory, self.tables, self.document = store, inventory or {}, tables or {}, document or {}
57          self.page_sections = page_sections or {}
58          self.visits = active(store, "visits")
59          self.events = active(store, "events")
60          self.branches = active(store, "branches")
61          self.links = active(store, "links")
62          self.options: dict[str, tuple[str, dict[str, Any]]] = {}
63          for bid, b in self.branches.items():
64              for o in b.get("options") or []:
65                  self.options[f"{bid}.{o['id']}"] = (bid, o)
66              if isinstance(b.get("otherwise"), dict):
67                  self.options[f"{bid}.otherwise"] = (bid, b["otherwise"])
68          self.problems: list[dict[str, Any]] = []
```

**What it does:** gets the store, the condition list, the program's table reading, the document check and which
section owns each page. It keeps only active items, and makes one dictionary of every branch option by its full id
(`B01.o1`, `B01.otherwise`), because options are referred to from many places.

`app/protocol_v3/visits/paths.py` lines 70–78

```python
70      # ---------------------------------------------------------------------------------------------
71      def add(self, code: str, level: str, where: str | None, message: str, section: str | None = None) -> None:
72          if section is None and where:
73              head = where.split(".")[0].split("/")[0]
74              for kind in ("visits", "events", "branches", "links"):
75                  if head in self.store[kind]:
76                      section = home_section(self.store[kind][head], self.store["evidence"], self.page_sections)
77                      break
78          self.problems.append({"code": code, "level": level, "where": where, "section": section, "message": message})
```

**What it does:** records one problem. If no section is given, it finds the section of the item the problem is about
(`home_section`, Part 6), so the REVIEW of that section can answer it.

`app/protocol_v3/visits/paths.py` lines 80–94

```python
80      def kind_of(self, ref: Any) -> str | None:
81          if not isinstance(ref, str) or not ref:
82              return None
83          head = ref.split("/")[0]
84          if head in self.visits:
85              return "activity" if "/" in ref else "visit"
86          if head in self.events:
87              return "event"
88          if ref in self.options:
89              return "option"
90          if head in self.branches:
91              return "branch"
92          if head in self.links:
93              return "link"
94          return None
```

**What it does:** says what an id refers to: a visit, an activity of a visit (`V04/CT scan`), an event, a branch
option, a branch or a link. `None` means it refers to nothing in the map. Every reference check uses this.

`app/protocol_v3/visits/paths.py` lines 96–119

```python
 96      # ---------------------------------------------------------------------------------------------
 97      def run(self) -> dict[str, Any]:
 98          self.check_document()
 99          self.check_references()
100          self.check_timing()
101          self.check_evidence()
102          self.check_branches_and_links()
103          table = self.check_tables()
104          coverage = self.check_conditions()
105          paths = self.build_paths()
106          for i, item in enumerate(self.store["unplaced"]):
107              self.add("unplaced_finding", REVIEW, f"unplaced[{i}]",
108                       f"No item could hold this: {item.get('text')} (why: {item.get('why')})", item.get("section"))
109          for c in self.store["conflicts"]:
110              self.add("values_differ", REVIEW, c["where"], f"{c['where']}: one place states {c['kept']!r}, "
111                       f"section {c['section']} states {c['also']!r}; both are kept.")
112          for r in self.store["renamed"]:
113              self.add("id_renamed", INFO, r["as"], f"The AI wrote the unknown id {r['given']}; it was taken as new: {r['as']}.")
114          order = {BLOCKING: 0, REVIEW: 1, INFO: 2}
115          self.problems.sort(key=lambda p: (order[p["level"]], p["code"], str(p["where"])))
116          for n, p in enumerate(self.problems, 1):
117              p["id"] = f"P{n:03d}"
118          return {"problems": self.problems, "paths": paths, "tableCheck": table, "conditionCoverage": coverage,
119                  "labels": self.labels()}
```

**What it does:** runs every check in order and returns problems, paths, the table check, the condition coverage and
the labels. At the end:
- every unplaced finding becomes a review item;
- every conflict (two sections stating different values) becomes a review item;
- every renamed id becomes an info item;
- problems are sorted (blocking first) and numbered P001, P002…

## The checks

`app/protocol_v3/visits/paths.py` lines 121–124

```python
121      # ---------------------------------------------------------------------------------------------
122      def check_document(self) -> None:
123          if self.document.get("partial"):
124              self.add("document_is_partial", BLOCKING, None, self.document.get("note") or "The PDF is part of a document.")
```

A PDF that is part of a document (Part 3) is a blocking problem.

`app/protocol_v3/visits/paths.py` lines 126–176

```python
126      def check_references(self) -> None:
127          known_conditions = set((self.inventory.get("conditions") or {}))
128  
129          def conditions(owner: str, ids: Any) -> None:
130              for cid in ids or []:
131                  if known_conditions and cid not in known_conditions:
132                      self.add("condition_unknown", REVIEW, owner, f"{owner} names condition {cid}, which is not in the list.")
133  
134          for vid, v in self.visits.items():
135              conditions(vid, v.get("conditions"))
136              for a in v.get("activities") or []:
137                  conditions(f"{vid}/{a.get('name')}", a.get("conditions"))
138          for eid, e in self.events.items():
139              conditions(eid, e.get("conditions"))
140              span = e.get("canHappen")
141              if isinstance(span, dict) and "s" not in span:
142                  for key in ("at", "from", "to"):
143                      if span.get(key) and self.kind_of(span[key]) not in ("visit", "event"):
144                          self.add("reference_unknown", BLOCKING, eid, f"{eid}.canHappen.{key} names {span[key]!r}, "
145                                   "which is not a visit or event of the map.")
146          for bid, b in self.branches.items():
147              conditions(bid, b.get("conditions"))
148              decided = b.get("decided") if isinstance(b.get("decided"), dict) else {}
149              for key in ("at", "from", "to", "event"):
150                  if key == "at" and decided.get(key) == START:
151                      continue
152                  if decided.get(key) and self.kind_of(decided[key]) not in ("visit", "event"):
153                      self.add("reference_unknown", BLOCKING, bid, f"{bid}.decided.{key} names {decided[key]!r}, "
154                               "which is not a visit or event of the map.")
155          for oid, (bid, o) in self.options.items():
156              conditions(oid, o.get("conditions"))
157              for key in ("adds", "removes", "keeps"):
158                  for ref in (o.get("then") or {}).get(key) or []:
159                      if self.kind_of(ref) != "visit":
160                          self.add("reference_unknown", BLOCKING, oid, f"{oid}.then.{key} names {ref!r}, which is not a "
161                                   "visit of the map.", self.branches[bid].get("section"))
162              for field in ("requires", "requiresAny"):
163                  for ref in o.get(field) or []:
164                      if ref not in self.options:
165                          self.add("reference_unknown", BLOCKING, oid, f"{oid}.{field} names {ref!r}, which is not a "
166                                   "branch option of the map.", self.branches[bid].get("section"))
167          for lid, link in self.links.items():
168              conditions(lid, link.get("conditions"))
169              for key in ("from", "to"):
170                  if not self.kind_of(link.get(key)):
171                      self.add("reference_unknown", BLOCKING, lid, f"{lid}.{key} is {link.get(key)!r}: links join items "
172                               "of the map by id (add the item if it is missing).")
173              for ref in ((link.get("if") or {}).get("options") or []) if isinstance(link.get("if"), dict) else []:
174                  if ref not in self.options:
175                      self.add("reference_unknown", BLOCKING, lid, f"{lid}.if.options names {ref!r}, which is not a "
176                               "branch option of the map.")
```

**What it does:** checks every reference points at something real.
- Condition ids on items must exist in the condition list (a review item if not).
- An event's `canHappen` must name visits or events.
- A branch's `decided` must name a visit or event, **or be "start"** (`if key == "at" and decided.get(key) ==
  START: continue`).
- An option's `adds`, `removes` and `keeps` must name visits; its `requires` and `requiresAny` must name options.
- A link's `from` and `to` must be ids of the map ("links join items of the map by id (add the item if it is
  missing)").
All of these are blocking: the program cannot follow a reference to nothing.

`app/protocol_v3/visits/paths.py` lines 178–207

```python
178      def check_timing(self) -> None:
179          anchors: dict[str, str] = {}
180          for vid, v in self.visits.items():
181              timing = v.get("timing") or {}
182              source = timing.get("from")
183              dated = any(stated(timing.get(k)) for k in ("offset", "window", "repeat"))
184              if stated(source):
185                  ref = str(source["v"])
186                  if self.kind_of(ref) not in ("visit", "event"):
187                      self.add("anchor_not_an_item", BLOCKING, vid, f"{vid} is counted from {ref!r}; that must be the id "
188                               "of a visit or event of the map.")
189                  else:
190                      anchors[vid] = ref.split("/")[0]
191              elif dated and not v.get("entry"):
192                  what = (source or {}).get("s") or "not given"
193                  detail = f" ({source.get('v')})" if isinstance(source, dict) and source.get("v") else ""
194                  self.add("anchor_not_stated", BLOCKING, vid, f"{vid} ({v.get('name')}) has timing but what it is "
195                           f"counted from is {what}{detail}; the protocol must say, or this stays an open item.")
196              if stated(timing.get("repeat")) and not stated(timing.get("until")):
197                  until = timing.get("until") or {}
198                  self.add("repeat_end_not_stated", BLOCKING, vid, f"{vid} ({v.get('name')}) repeats "
199                           f"({timing['repeat'].get('v')}) but what ends it is {until.get('s') or 'not given'}"
200                           f"{' (' + str(until.get('v')) + ')' if until.get('v') else ''}.")
201          for start in anchors:  # counting cycles
202              seen, node = [], start
203              while node in anchors and node not in seen:
204                  seen.append(node)
205                  node = anchors[node]
206              if node in seen and node == start:
207                  self.add("anchor_cycle", BLOCKING, start, "Counted in a circle: " + " → ".join(seen + [node]) + ".")
```

**What it does:** checks each visit's timing.
- `if stated(source)`: "counted from" must be the id of a visit or event (`anchor_not_an_item`, blocking).
- `elif dated and not v.get("entry")`: a visit with an offset, window or repeat but **no stated anchor** is
  `anchor_not_stated`, blocking. The protocol must say what it is counted from, or it stays an open item. The first
  visit (entry) does not need one.
- `if stated(timing.get("repeat")) and not stated(timing.get("until"))`: a repeat with no stated end is
  `repeat_end_not_stated`, blocking.
- The last loop follows "counted from" from each visit. If it comes back to where it started (V03 from V04, V04 from
  V03), that is `anchor_cycle`, blocking.

`app/protocol_v3/visits/paths.py` lines 209–210

```python
209      def _quotes(self, ids: list[str]) -> str:
210          return " ".join(_norm(self.store["evidence"].get(e, {}).get("quote")) for e in ids)
```

`app/protocol_v3/visits/paths.py` lines 212–215

```python
212      def _item_ev(self, item: dict[str, Any]) -> list[str]:
213          ev = item.get("ev") or {}
214          ids = [ev.get("primary"), *(ev.get("supporting") or [])] if isinstance(ev, dict) else list(ev)
215          return [e for e in ids if e]
```

`_item_ev`: all the quote ids of an item. `_quotes`: their text joined in normal form.

`app/protocol_v3/visits/paths.py` lines 217–250

```python
217      def check_evidence(self) -> None:
218          for kind in ("visits", "events", "branches", "links"):
219              for iid, item in active(self.store, kind).items():
220                  ev = item.get("ev") or {}
221                  primary = ev.get("primary") if isinstance(ev, dict) else None
222                  if not primary or primary not in self.store["evidence"]:
223                      self.add("no_evidence", BLOCKING, iid, f"{iid} has no primary quotation.")
224                      continue
225                  state = (self.store["evidence"][primary].get("check") or {}).get("state")
226                  if state not in VERIFIED:
227                      self.add("quote_not_verified", BLOCKING, iid, f"{iid}'s primary quotation was not found on its page "
228                               f"({state}).")
229          # Every number the map states must be in a quotation of its item.
230          for vid, v in self.visits.items():
231              ids = self._item_ev(v)
232              for part, field in (v.get("timing") or {}).items():
233                  # "from" and any part naming an item hold references (V02), not numbers the protocol states.
234                  if part in ("more", "from") or not stated(field) or self.kind_of(str(field["v"])):
235                      continue
236                  quotes = self._quotes(ids + list(field.get("ev") or []))
237                  for number in re.findall(r"\d+(?:\.\d+)?", str(field["v"])):
238                      if not re.search(rf"(?<![\d.]){re.escape(number)}(?![\d])", quotes):
239                          self.add("number_not_in_quote", BLOCKING, vid, f"{vid}.timing.{part} says {field['v']!r}; "
240                                   f"{number} is in none of its quotations.")
241                          break
242          for lid, link in self.links.items():
243              quotes = self._quotes(self._item_ev(link))
244              for n in link.get("numbers") or []:
245                  value = str(n.get("value") if isinstance(n, dict) else n)
246                  for number in re.findall(r"\d+(?:\.\d+)?", value):
247                      if not re.search(rf"(?<![\d.]){re.escape(number)}(?![\d])", quotes):
248                          self.add("number_not_in_quote", BLOCKING, lid, f"{lid} gives the number {value!r}, which is in "
249                                   "none of its quotations.")
250                          break
```

**What it does:** checks the quotes and numbers.
- Every item needs a primary quote (`no_evidence`), and it must have been found on its page (`quote_not_verified`).
  Both blocking.
- **Every number in a visit's timing must appear in a quote of that visit** (`number_not_in_quote`, blocking). For
  example "±7 days" needs a 7 in a quote. `if part in ("more", "from") or ... self.kind_of(...)`: "from" holds an id
  like "V02", whose digits are not a number the protocol states (this was a bug found by a test).
- The same for the numbers a link gives.
This is what stops the AI from inventing a number.

`app/protocol_v3/visits/paths.py` lines 252–301

```python
252      def check_branches_and_links(self) -> None:
253          added_by = self.added_by()
254          if self.visits and not any(v.get("entry") for v in self.visits.values()):
255              self.add("no_entry", BLOCKING, None, "No visit is marked as where participants enter the study.")
256          for vid, v in self.visits.items():
257              if v.get("forEveryone") is False and vid not in added_by:
258                  self.add("restricted_visit_not_placed", BLOCKING, vid, f"{vid} ({v.get('name')}) is only for some "
259                           "participants, but no branch option adds it, so no path can include it.")
260              if v.get("forEveryone") is True and vid in added_by:
261                  self.add("everyone_visit_added_by_option", REVIEW, vid, f"{vid} is marked for everyone but "
262                           f"{', '.join(added_by[vid])} adds it.")
263          for bid, b in self.branches.items():
264              ways = len(b.get("options") or []) + (1 if isinstance(b.get("otherwise"), dict) else 0)
265              if ways < 2:
266                  self.add("one_way_branch", REVIEW, bid, f"{bid} ({b.get('name')}) has {ways} way(s): what happens "
267                           "otherwise is not drawn (an 'otherwise' with no change is enough when nothing changes).")
268              if not self.decision_visit(b) and not self.span(b):
269                  self.add("branch_timing_not_placed", REVIEW, bid, f"{bid}: when it is decided is not a visit, span or "
270                           "event of the map; it is shown as an overlay on every path.")
271          placed = {lid for o in (x for _, x in self.options.values()) for lid in o.get("links") or []}
272          moved = {ref for _, o in self.options.values() for k in ("adds", "removes", "keeps")
273                   for ref in (o.get("then") or {}).get(k) or []}
274          for lid, link in self.links.items():
275              changes = link.get("changes") or []
276              if not changes:
277                  self.add("changes_not_stated", REVIEW, lid, f"{lid} ({link.get('name')}) does not say what it changes.")
278              for word in changes:
279                  if word not in CHANGES:
280                      self.add("changes_not_understood", REVIEW, lid, f"{lid} changes {word!r} ({link.get('plain')}); "
281                               "the program reads when/whether/what/how_many/how, so this is kept for a person to read.")
282              if "whether" in changes:
283                  target = str(link.get("to") or "").split("/")[0]
284                  gated = isinstance(link.get("if"), dict) and (link["if"].get("options"))
285                  if lid not in placed and target not in moved and not gated:
286                      self.add("whether_link_not_on_a_branch", BLOCKING, lid, f"{lid} decides whether {link.get('to')} "
287                               "happens, but no branch option adds, removes or keeps it, so no path shows it.")
288          used = set()
289          for v in self.visits.values():
290              used.add(str((v.get("timing") or {}).get("from", {}).get("v") or "").split("/")[0])
291          for b in self.branches.values():
292              used.update(str(x) for x in (b.get("decided") or {}).values()) if isinstance(b.get("decided"), dict) else None
293          for link in self.links.values():
294              used.update(str(link.get(k) or "").split("/")[0] for k in ("from", "to"))
295          for e in self.events.values():
296              if isinstance(e.get("canHappen"), dict):
297                  used.update(str(x) for x in e["canHappen"].values() if isinstance(x, str))
298          for eid, e in self.events.items():
299              if eid not in used:
300                  self.add("event_not_used", REVIEW, eid, f"{eid} ({e.get('name')}) is not used by any timing, branch or "
301                           "link.")
```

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

`app/protocol_v3/visits/paths.py` lines 303–350

```python
303      # ---------------------------------------------------------------------------------------------
304      def check_tables(self) -> dict[str, Any]:
305          tables = (self.tables or {}).get("tables") or []
306          result: dict[str, Any] = {"note": (self.tables or {}).get("note"), "tables": []}
307          if not tables:
308              self.add("no_second_reader", INFO, None, (self.tables or {}).get("note") or "No ruled table was read.")
309              return result
310          for t in tables:
311              section = self.page_sections.get(t["pages"][0])
312              columns: dict[str, list[str]] = {}
313              for col in t["columns"]:
314                  columns[col["id"]] = self.visits_for_column(t, col)
315                  if not columns[col["id"]]:
316                      self.add("table_column_without_visit", BLOCKING, f"{t['id']}.{col['id']}", f"Table {t['id']} "
317                               f"(page {t['pages'][0]}) column {col['label']!r} matches no visit of the map.", section)
318              marks_total = carried = 0
319              for row in t["rows"]:
320                  for cid in row.get("marks") or {}:
321                      marks_total += 1
322                      owners = columns.get(cid) or []
323                      found = [(vid, a) for vid in owners for a in self.visits[vid].get("activities") or []
324                               if self.activity_matches(a, row)]
325                      if found:
326                          carried += 1
327                          if row.get("group") and not any(a.get("if") or (a.get("table") or {}).get("group")
328                                                          for _, a in found):
329                              self.add("table_group_not_carried", REVIEW, found[0][0], f"Row {row['name']!r} sits under "
330                                       f"{row['group']!r}; its activity at {found[0][0]} says neither the group nor a "
331                                       "condition.", section)
332                      elif owners:
333                          label = next(c["label"] for c in t["columns"] if c["id"] == cid)
334                          self.add("table_mark_not_carried", BLOCKING, owners[0], f"Table {t['id']} marks {row['name']!r} "
335                                   f"at {label!r} (page {row.get('page')}); {', '.join(owners)} has no such activity.",
336                                   section)
337              # Activities the AI took from this table at a visit whose column the program does not mark.
338              for vid, v in self.visits.items():
339                  mine = [cid for cid, owners in columns.items() if vid in owners]
340                  for a in v.get("activities") or []:
341                      at = a.get("table") or {}
342                      if not mine or not at or at.get("page") not in t["pages"]:
343                          continue
344                      rows = [r for r in t["rows"] if self.activity_matches(a, r)]
345                      if rows and not any(cid in (r.get("marks") or {}) for r in rows for cid in mine):
346                          self.add("activity_not_marked_in_table", REVIEW, vid, f"{vid} has {a.get('name')!r} from table "
347                                   f"{t['id']}, but the program reads no mark for it in {vid}'s column.", section)
348              result["tables"].append({"id": t["id"], "pages": t["pages"], "columns": columns,
349                                       "marks": marks_total, "marksCarried": carried})
350          return result
```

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

`app/protocol_v3/visits/paths.py` lines 352–368

```python
352      def visits_for_column(self, table: dict[str, Any], col: dict[str, Any]) -> list[str]:
353          label = _norm(col["label"])
354          label_bits = {_norm(p) for p in col["label"].split("·")}
355          out = []
356          for vid, v in self.visits.items():
357              for ref in v.get("table") or []:
358                  if ref.get("page") in table["pages"] or ref.get("page") is None:
359                      given = _norm(ref.get("column"))
360                      if given and (given == label or given in label or label in given
361                                    or any(b and (b == given or b in given) for b in label_bits)):
362                          out.append(vid)
363                          break
364              else:
365                  names = [_norm(v.get("name"))] + [_norm(a) for a in v.get("aliases") or []]
366                  if any(n and (n == label or n in label_bits) for n in names):
367                      out.append(vid)
368          return out
```

**What it does:** which visits are a table column. First, a visit that names the column itself in its `table` field
(page and column heading). Otherwise, a visit whose name or alias is the column's label.

`app/protocol_v3/visits/paths.py` lines 370–377

```python
370      @staticmethod
371      def activity_matches(activity: dict[str, Any], row: dict[str, Any]) -> bool:
372          at = activity.get("table") or {}
373          if at.get("row") and (_norm(at["row"]) == _norm(row["name"]) or _norm(row["name"]) in _norm(at["row"])
374                                or _norm(at["row"]) in _norm(row["name"])):
375              return True
376          a, b = _tokens(activity.get("name")), _tokens(row["name"])
377          return bool(a and b) and len(a & b) / min(len(a), len(b)) >= 0.6
```

**What it does:** does an activity match a table row? Yes if the activity names that row, or if at least 60% of the
shorter one's words are shared ("Physical exam" and "Physical Examination (Left arm assessment…)").

### Every condition must be accounted for

`app/protocol_v3/visits/paths.py` lines 379–410

```python
379      # ---------------------------------------------------------------------------------------------
380      def check_conditions(self) -> dict[str, Any]:
381          conditions = {cid: c for cid, c in (self.inventory.get("conditions") or {}).items() if not c.get("mergedInto")}
382          cited: dict[str, list[str]] = defaultdict(list)
383          for kind in ("visits", "events", "branches", "links"):
384              for iid, item in active(self.store, kind).items():
385                  for cid in item.get("conditions") or []:
386                      cited[cid].append(iid)
387                  for a in item.get("activities") or []:
388                      for cid in a.get("conditions") or []:
389                          cited[cid].append(f"{iid}/{a.get('name')}")
390          for oid, (_, o) in self.options.items():
391              for cid in o.get("conditions") or []:
392                  cited[cid].append(oid)
393          for i, u in enumerate(self.store["unplaced"]):
394              for cid in u.get("conditions") or []:
395                  cited[cid].append(f"unplaced[{i}]")
396          accounted, not_schedule, missing = [], [], []
397          for cid, c in conditions.items():
398              account = self.store["accounts"].get(cid) or {}
399              items = [i for i in account.get("items") or [] if self.kind_of(i) or i.startswith("unplaced")]
400              if cited.get(cid) or items:
401                  accounted.append(cid)
402              elif account.get("none"):
403                  not_schedule.append(cid)
404              else:
405                  missing.append(cid)
406                  self.add("condition_not_accounted", BLOCKING, cid, f"{cid} ({c.get('title')}) is neither on an item "
407                           "of the map nor said to be outside visits, timing and routes.", c.get("section"))
408          return {"conditions": len(conditions), "onTheMap": len(accounted), "notAboutVisits": len(not_schedule),
409                  "notAccounted": missing,
410                  "notAboutVisitsWhy": {cid: self.store["accounts"][cid]["none"] for cid in not_schedule}}
```

**What it does:** checks every condition of the condition list (not merged into another) is either:
- on the map: an item, activity, option or unplaced finding names it, or the AI's account names items that exist; or
- said not to be about visits, timing or routes, with a reason.
Anything else is `condition_not_accounted`, blocking, in the condition's own section. It returns the numbers and
the reasons given for "not about visits".

## Building the complete paths

`app/protocol_v3/visits/paths.py` lines 412–418

```python
412      # ---------------------------------------------------------------------------------------------
413      def added_by(self) -> dict[str, list[str]]:
414          out: dict[str, list[str]] = defaultdict(list)
415          for oid, (_, o) in self.options.items():
416              for vid in (o.get("then") or {}).get("adds") or []:
417                  out[vid].append(oid)
418          return out
```

For each visit, the options that add it.

`app/protocol_v3/visits/paths.py` lines 420–429

```python
420      def decision_visit(self, branch: dict[str, Any]) -> str | None:
421          """The visit a branch is decided at, or START for a decision made before the first visit (a cohort or an arm
422          assigned at entry)."""
423          decided = branch.get("decided") if isinstance(branch.get("decided"), dict) else {}
424          at = decided.get("at")
425          if decided.get("from") or not isinstance(at, str):
426              return None
427          if at == START:
428              return START
429          return at if at in self.visits else None
```

**What it does:** where a branch is decided. "start" means before the first visit. A visit id means at that visit. A
span (`from`/`to`) or an unknown visit means it is not decided at one point, so it will be an overlay.

`app/protocol_v3/visits/paths.py` lines 431–437

```python
431      def requirements_met(self, option: dict[str, Any], chosen: list[str], overlay_options: set[str]) -> bool:
432          """"requires": every one of them; "requiresAny": at least one. An option of an overlay can always happen."""
433          def met(r: str) -> bool:
434              return r in chosen or r in overlay_options
435          needs = option.get("requires") or []
436          any_of = option.get("requiresAny") or []
437          return all(met(r) for r in needs) and (not any_of or any(met(r) for r in any_of))
```

**What it does:** may this option be chosen now? Every option in `requires` must already be chosen, and at least one
in `requiresAny`. An option of an overlay counts as met (it can happen at any time).

`app/protocol_v3/visits/paths.py` lines 439–443

```python
439      def span(self, branch: dict[str, Any]) -> dict[str, Any] | None:
440          decided = branch.get("decided") if isinstance(branch.get("decided"), dict) else {}
441          if decided.get("from") or decided.get("to") or decided.get("event"):
442              return decided
443          return None
```

The span of a branch that can happen any time (`from`, `to` or `event`), or `None`.

`app/protocol_v3/visits/paths.py` lines 445–568

```python
445      def build_paths(self) -> dict[str, Any]:
446          visits = self.visits
447          if not visits:
448              return {"paths": [], "overlays": [], "truncated": False}
449          added_by = self.added_by()
450          # Everyone's visits: those no option adds, except a visit marked as only for some participants.
451          base = {vid for vid, v in visits.items() if vid not in added_by and v.get("forEveryone") is not False}
452          point = [bid for bid, b in self.branches.items()
453                   if self.decision_visit(b) and b.get("exclusive") is not False]
454  
455          def when(bid: str) -> float:
456              at = self.decision_visit(self.branches[bid])
457              return float("-inf") if at == START else _seq(visits[at])  # type: ignore[index]
458  
459          point.sort(key=lambda bid: (when(bid), bid))
460          overlay_ids = [bid for bid in self.branches if bid not in point]
461          overlay_options = {oid for oid, (bid, _) in self.options.items() if bid in overlay_ids}
462          paths: list[dict[str, Any]] = []
463          truncated = False
464  
465          def ways(bid: str) -> list[str]:
466              b = self.branches[bid]
467              out = [f"{bid}.{o['id']}" for o in b.get("options") or []]
468              return out + ([f"{bid}.otherwise"] if isinstance(b.get("otherwise"), dict) else [])
469  
470          def apply(current: set[str], oid: str, at: str) -> set[str]:
471              then = self.options[oid][1].get("then") or {}
472              result = (current | set(then.get("adds") or [])) - set(then.get("removes") or [])
473              if then.get("ends"):
474                  cut = float("-inf") if at == START else _seq(visits[at])
475                  result = {v for v in result if _seq(visits[v]) <= cut} | set(then.get("keeps") or []) | \
476                      set(then.get("adds") or [])
477              return {v for v in result if v in visits}
478  
479          def ending(oid: str) -> bool:
480              return bool((self.options[oid][1].get("then") or {}).get("ends"))
481  
482          def walk(i: int, chosen: list[str], current: set[str]) -> None:
483              nonlocal truncated
484              if len(paths) >= PATH_LIMIT:
485                  truncated = True
486                  return
487              if i == len(point):
488                  paths.append({"choices": list(chosen), "visits": set(current)})
489                  return
490              bid = point[i]
491              at = self.decision_visit(self.branches[bid])
492              # A branch does not apply when its decision visit is not on this route, or when participation has already
493              # ended on it (a screen failure takes no later decision).
494              if (at != START and at not in current) or any(ending(c) for c in chosen):
495                  walk(i + 1, chosen, current)
496                  return
497              for oid in ways(bid):
498                  if self.requirements_met(self.options[oid][1], chosen, overlay_options):
499                      walk(i + 1, chosen + [oid], apply(current, oid, at))  # type: ignore[arg-type]
500  
501          walk(0, [], base)
502          # Routes with the same visits and the same end are one path with several ways to it (the arm of a blinded
503          # randomisation, a sub-study that adds only activities): readable, and nothing is lost.
504          merged: dict[tuple[Any, ...], dict[str, Any]] = {}
505          for p in paths:
506              ordered = tuple(sorted(p["visits"], key=lambda v: (_seq(visits[v]), v)))
507              end = self.path_end(p["choices"], list(ordered))
508              key = (ordered, end.get("how"), end.get("option") and self.options[end["option"]][0])
509              merged.setdefault(key, {"visits": list(ordered), "end": end, "ways": []})["ways"].append(p["choices"])
510          overlays = []
511          for bid in overlay_ids:
512              b = self.branches[bid]
513              span = self.span(b) or ({"at": (b.get("decided") or {}).get("at")} if isinstance(b.get("decided"), dict) else {})
514              for oid in ways(bid):
515                  o = self.options[oid][1]
516                  overlays.append({"option": oid, "branch": bid, "name": b.get("name"), "label": o.get("label"),
517                                   "if": o.get("if"), "then": o.get("then"), "span": span})
518          out_paths = []
519          chosen_anywhere: set[str] = set()
520          on_a_path: set[str] = set()
521  
522          def described(choices: list[str]) -> list[dict[str, Any]]:
523              return [{"option": oid, "branch": self.options[oid][0], "label": self.options[oid][1].get("label")}
524                      for oid in choices]
525  
526          for n, p in enumerate(merged.values(), 1):
527              ordered, end, all_ways = p["visits"], p["end"], p["ways"]
528              for way in all_ways:
529                  chosen_anywhere.update(way)
530              on_a_path.update(ordered)
531              reach = []
532              for ov in overlays:
533                  span = ov["span"] or {}
534                  ends = [span.get(k) for k in ("from", "to", "at") if isinstance(span.get(k), str) and span.get(k) in visits]
535                  if not ends or any(v in ordered for v in ends):
536                      reach.append(ov["option"])
537              assumes = sorted({r for way in all_ways for oid in way
538                                for r in (self.options[oid][1].get("requires") or []) + (self.options[oid][1].get("requiresAny") or [])
539                                if r in overlay_options})
540              path = {"id": f"P{n:02d}", "choices": described(all_ways[0]), "visits": ordered, "end": end,
541                      "overlays": reach, **({"assumes": assumes} if assumes else {}),
542                      **({"ways": [described(w) for w in all_ways]} if len(all_ways) > 1 else {})}
543              out_paths.append(path)
544              if end.get("after"):
545                  self.add("visits_after_the_end", REVIEW, end["visit"], f"Path {path['id']} ({self.describe(path)}) ends "
546                           f"at {end['visit']}, but {', '.join(end['after'])} come(s) after it in time order (seq): check "
547                           "their order or the end.")
548              if end["how"] == "no_end":
549                  self.add("path_without_end", BLOCKING, ordered[-1] if ordered else None,
550                           f"Path {path['id']} ({self.describe(path)}) stops at {ordered[-1] if ordered else 'nothing'} "
551                           "with no end: that visit is not marked as the end, no option ends it, and it does not repeat "
552                           "until something stated.")
553          if truncated:
554              self.add("too_many_paths", REVIEW, None, f"More than {PATH_LIMIT} combinations of decisions: the paths shown "
555                       "are the first ones only, and coverage could not be checked.")
556          else:
557              reachable_by_overlay = {v for ov in overlays for v in (ov.get("then") or {}).get("adds") or []}
558              for vid, v in visits.items():
559                  if vid not in on_a_path and vid not in reachable_by_overlay:
560                      self.add("visit_on_no_path", BLOCKING, vid, f"{vid} ({v.get('name')}) is on no path: no route "
561                               "reaches it.")
562              for bid in point:
563                  for oid in ways(bid):
564                      if oid not in chosen_anywhere:
565                          self.add("option_on_no_path", BLOCKING, oid, f"{oid} ({self.options[oid][1].get('label')}) is "
566                                   "on no path: its decision visit is never reached or its 'requires' never met.",
567                                   self.branches[bid].get("section"))
568          return {"paths": out_paths, "overlays": overlays, "truncated": truncated}
```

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

`app/protocol_v3/visits/paths.py` lines 570–585

```python
570      def path_end(self, choices: list[str], ordered: list[str]) -> dict[str, Any]:
571          for oid in choices:
572              if (self.options[oid][1].get("then") or {}).get("ends"):
573                  return {"how": "ended_by_option", "option": oid}
574          if not ordered:
575              return {"how": "no_end"}
576          last = self.visits[ordered[-1]]
577          if last.get("end"):
578              return {"how": "end_visit", "visit": ordered[-1]}
579          marked = [v for v in ordered if self.visits[v].get("end")]
580          if marked:  # an end visit with visits ordered after it: an order problem for review, not a path without end
581              return {"how": "end_visit", "visit": marked[-1], "after": ordered[ordered.index(marked[-1]) + 1:]}
582          timing = last.get("timing") or {}
583          if stated(timing.get("repeat")) and stated(timing.get("until")):
584              return {"how": "repeats_until", "visit": ordered[-1], "until": timing["until"].get("v")}
585          return {"how": "no_end"}
```

**What it does:** how a path ends:
- an option chosen on it ends participation: `ended_by_option`;
- its last visit is marked `end`: `end_visit`;
- an end visit is on it but other visits come after it: `end_visit` with `after` (a review item, not "no end");
- its last visit repeats with a stated end: `repeats_until`;
- otherwise: `no_end`.

`app/protocol_v3/visits/paths.py` lines 587–588

```python
587      def describe(self, path: dict[str, Any]) -> str:
588          return ", ".join(c.get("label") or c["option"] for c in path["choices"]) or "everyone"
```

A path in words for messages: the labels of its choices, or "everyone".

## The labels report

`app/protocol_v3/visits/paths.py` lines 590–618

```python
590      # ---------------------------------------------------------------------------------------------
591      def labels(self) -> dict[str, Any]:
592          """Every label and name the AI used, counted: new ones are visible, none is rejected."""
593          counts: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
594          read = {"visits": {"id", "name", "aliases", "label", "seq", "forEveryone", "entry", "end", "timing", "mode",
595                             "table", "activities", "conditions", "ev", "unresolved", "note", "more", "section",
596                             "sections", "provenance", "removed"},
597                  "events": {"id", "name", "label", "canHappen", "recorded", "conditions", "ev", "more", "note", "section",
598                             "sections", "provenance", "removed", "aliases", "unresolved"},
599                  "branches": {"id", "name", "label", "decided", "exclusive", "options", "otherwise", "conditions", "ev",
600                               "more", "note", "section", "sections", "provenance", "removed", "unresolved"},
601                  "links": {"id", "name", "from", "to", "changes", "rule", "plain", "numbers", "if", "conditions", "ev",
602                            "more", "note", "section", "sections", "provenance", "removed", "unresolved"}}
603          for kind, label_key in (("visits", "label"), ("events", "label"), ("branches", "label"), ("links", "name")):
604              for item in active(self.store, kind).values():
605                  counts[f"{kind}.{label_key}"][str(item.get(label_key))] += 1
606                  for key in item:
607                      if key not in read[kind]:
608                          counts[f"{kind}.ownFields"][key] += 1
609                  for key in item.get("more") or {}:
610                      counts[f"{kind}.more"][key] += 1
611                  if kind == "visits":
612                      for part in item.get("timing") or {}:
613                          if part not in TIMING_READ and part != "more":
614                              counts["visits.timingOwnParts"][part] += 1
615          for link in self.links.values():
616              for word in link.get("changes") or []:
617                  counts["links.changes"][word] += 1
618          return {k: dict(sorted(v.items(), key=lambda kv: -kv[1])) for k, v in sorted(counts.items())}
```

**What it does:** counts every label and name the AI used: visit, event and branch labels, link names, `changes`
words, fields the AI invented on an item (`ownFields`), keys in `more`, and timing parts the program does not read.
Nothing is rejected; this report shows what is new, so labels that keep coming back across protocols can be looked
at.

# Part 8. Running stage 2b from start to end — `app/protocol_v3/visits/run.py`

This file puts Parts 4 to 7 together: it reads the inputs, asks the AI (FRAME, DETAIL, REVIEW), merges the replies,
runs the checks and paths, and writes the reports.

`app/protocol_v3/visits/run.py` lines 1–14

```python
 1  """Visit and path inventory over a step-1 folder and its finished condition list.
 2  
 3  Order: document check and table reading (program) -> prewarm -> FRAME (one call: every visit, event and branch of
 4  the whole protocol, numbered) -> DETAIL per section (parallel; timing, windows, anchors, repeats, activities, links,
 5  every condition of the section accounted for) -> checks and paths (program) -> REVIEW per section (what is missing
 6  or wrong, every problem answered) -> checks and paths again -> reports.
 7  
 8  Each request carries the complete protocol as a cached prefix (its own instructions, so its own cache, written once).
 9  The current map, the program's table reading and every condition's title are a second shared block, identical for
10  every call of a stage. Replies are merged in section order, so ids are the same on every rebuild, and every call is
11  saved: a later run reuses a saved reply with the same key and never pays twice (``--no-calls`` rebuilds for free).
12  The machinery (client, cache keys, quotation check and repair, splitting a section whose reply was cut short, usage
13  and cost) is the condition list's, reused unchanged.
14  """
```

The order: document check and table reading (program) → prewarm → FRAME → DETAIL per section → checks and paths →
REVIEW per section → checks and paths again → reports.

`app/protocol_v3/visits/run.py` lines 16–37

```python
16  from __future__ import annotations
17  
18  import concurrent.futures
19  from dataclasses import dataclass, field
20  import json
21  import math
22  from pathlib import Path
23  import threading
24  import time
25  from typing import Any, Callable
26  
27  from ..conditions import requests as crq
28  from ..conditions import sections as sec_mod
29  from ..conditions import usage as us
30  from ..conditions import verify
31  from ..conditions.client import CallError
32  from ..conditions.run import Run, Settings, StopRun, token_counter
33  from ..document import printed_pages
34  from . import model as mdl
35  from . import requests as vrq
36  from .paths import BLOCKING, REVIEW, Checker
37  from .tables import read_tables, tables_text
```

`Run`, `Settings`, `StopRun` and `token_counter` come from the condition list (Part 2). `VisitRun` is a `Run`.

`app/protocol_v3/visits/run.py` lines 40–45

```python
40  @dataclass
41  class VisitSettings(Settings):
42      instructions: str = vrq.INSTRUCTIONS_VERSION
43      #: Not measured yet (no live run): the first run's reports/usage.json gives the real sizes.
44      est_output: dict[str, int] = field(default_factory=lambda: {
45          "frame": 8000, "detail": 5000, "review": 3000, "repair": 1500})
```

The visits stage's settings: the condition list's settings, with its own instructions version (`vi-1`) and its own
guessed reply sizes (only for the estimate; the first real run will measure them).

## Setting up

`app/protocol_v3/visits/run.py` lines 48–48

```python
48  class VisitRun(Run):
```

`app/protocol_v3/visits/run.py` lines 49–99

```python
49      def __init__(self, step1: Path, out: Path, client: Any, settings: VisitSettings,
50                   conditions_path: Path | None = None, log: Callable[[str], None] = print, plan_only: bool = False):
51          """``plan_only``: an estimate may be made before the condition list exists (a dry run); a run may not."""
52          self.step1, self.out, self.client, self.s, self.log = Path(step1), Path(out), client, settings, log
53          self.pages_doc = json.loads((self.step1 / "pages.json").read_text(encoding="utf-8"))
54          self.markdown = (self.step1 / "protocol.md").read_text(encoding="utf-8")
55          pdf = self.step1 / "source.pdf"
56          self.pdf_bytes = pdf.read_bytes() if pdf.is_file() else b""
57          reply_path = self.step1 / "llamaparse.json"
58          self.reply = json.loads(reply_path.read_text(encoding="utf-8")).get("reply") if reply_path.is_file() else None
59          self.records = {r["page"]: r for r in self.pages_doc["pages"]}
60          self.index = verify.PageIndex(self.pages_doc)
61          self.conditions_path = Path(conditions_path) if conditions_path else self.step1 / "conditions" / "inventory.json"
62          self.inventory = json.loads(self.conditions_path.read_text(encoding="utf-8")) if self.conditions_path.is_file() else None
63          problem = (f"No condition list at {self.conditions_path}: build it first (python -m app.protocol_v3.conditions)."
64                     if self.inventory is None else
65                     "The condition list is unfinished (run.complete is false); finish it first, so every condition can be "
66                     "accounted for." if (self.inventory.get("run") or {}).get("complete") is False else None)
67          if problem and not plan_only:
68              raise StopRun(problem)
69          self.plan_note = problem
70          self.inventory = self.inventory or {"conditions": {}, "sections": []}
71          self.prefix = vrq.prefix(self.markdown, settings.instructions)
72          self.prefix_sha = crq.prefix_sha(self.prefix)
73          self.instructions_id = settings.instructions
74          self.count, self.counter_name = token_counter()
75          self.usage_records: list[dict[str, Any]] = []
76          self._lock = threading.Lock()
77          self._next_start = 0.0
78          self.sections = [sec_mod.Section(s["id"], s["title"], list(s.get("headings") or []), list(s["spans"]),
79                                           list(s.get("extras") or []), int(s.get("tokens") or 0), s.get("source") or "outline")
80                           for s in self.inventory.get("sections") or [] if s.get("spans")]
81          self.section_report = {"source": "the condition list's own sections", "count": len(self.sections)}
82          if not self.sections and plan_only:
83              # The same sections the condition list will build (program outline only; no AI outline in a dry run).
84              self.build_sections(allow_ai_outline=False)
85              self.section_report = {**self.section_report, "source": "built by the program for the estimate"}
86          if not self.sections:
87              raise StopRun("The condition list has no sections with their page spans; rebuild it with the current code.")
88          self.results: dict[str, dict[str, Any]] = {}
89          self.halted: CallError | None = None
90          self.failures: list[dict[str, Any]] = []
91          self.no_calls = False
92          self.store = mdl.new_store()
93          self.tables: dict[str, Any] = {"tables": [], "note": "not read yet"}
94          self.document: dict[str, Any] = {}
95          self.stage_reports: dict[str, Any] = {}
96          self.coverage_missing: list[str] = []
97          self.global_section = self.sections[0].id
98          (self.out / "calls").mkdir(parents=True, exist_ok=True)
99          (self.out / "reports").mkdir(parents=True, exist_ok=True)
```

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

`app/protocol_v3/visits/run.py` lines 101–104

```python
101      # ------------------------------------------------------------------------------------------------
102      def condition_lines(self) -> list[str]:
103          return [f"{cid} ({c.get('section')}): {c.get('title')}" for cid, c in (self.inventory.get("conditions") or {}).items()
104                  if not c.get("mergedInto")]
```

One line per condition: "C017 (S03): title". These go in the shared block, so the AI can cite any condition.

`app/protocol_v3/visits/run.py` lines 106–114

```python
106      def own_conditions(self, sec: sec_mod.Section) -> list[str]:
107          base = sec.id.rstrip("ab") if sec.source == "split_after_cut_short" else sec.id
108          out = []
109          for cid, c in (self.inventory.get("conditions") or {}).items():
110              if c.get("mergedInto") or c.get("section") not in (sec.id, base):
111                  continue
112              actions = "; ".join(f"{a.get('modality')} {a.get('text')}" for a in c.get("actions") or [])
113              out.append(f"{cid}: {c.get('title')} | when: {(c.get('trigger') or {}).get('v') or ''} | {actions}")
114          return out
```

The conditions of one section, with their trigger and actions, for the DETAIL and REVIEW tasks ("account for each of
these"). A half section made after a cut-short reply ("S07a") also gets the conditions of "S07".

`app/protocol_v3/visits/run.py` lines 116–119

```python
116      def whole(self) -> sec_mod.Section:
117          pages = sorted(self.records)
118          return sec_mod.Section("all", "Whole protocol", ["whole protocol"],
119                                 [{"page": pages[0], "start": 0, "end": 0}, {"page": pages[-1], "start": 0, "end": 0}])
```

A pretend section "all" covering the whole protocol, for the FRAME call (the shared methods expect a section).

`app/protocol_v3/visits/run.py` lines 121–128

```python
121      def page_sections(self) -> dict[int, str]:
122          out: dict[int, str] = {}
123          for sec in self.sections:
124              for s in sec.spans:
125                  out.setdefault(s["page"], sec.id)
126              for e in sec.extras:
127                  out.setdefault(e["page"], sec.id)
128          return out
```

Which section owns each page. Used to give a table's problems to the section holding the table.

`app/protocol_v3/visits/run.py` lines 130–133

```python
130      def read_inputs(self) -> None:
131          self.document = printed_pages(self.pages_doc)
132          self.tables = read_tables(self.pdf_bytes) if self.pdf_bytes else {
133              "tables": [], "note": "No source.pdf in the step-1 folder; the program could not read the tables."}
```

The two program-only readings: the document check (Part 3) and the table reading (Part 4).

## The cost estimate

`app/protocol_v3/visits/run.py` lines 138–187

```python
138      def plan(self) -> dict[str, Any]:
139          prefix_tokens = self.count(self.prefix[0]["content"]) + self.count(self.prefix[1]["content"])
140          tables = self.count(tables_text(self.tables))
141          conds = self.count("\n".join(self.condition_lines()))
142          n = len(self.sections)
143          est_map = 120 * max(10, 3 * n)  # the map's compact lines; measured on the first run
144          shared = est_map + tables + conds
145          calls: list[dict[str, Any]] = [{"stage": "prewarm", "section": "all", "input": prefix_tokens, "task": 0, "output": 0}]
146          calls.append({"stage": "frame", "section": "all", "task": tables + conds,
147                        "input": prefix_tokens + tables + conds, "output": self.s.est_output["frame"]})
148          for sec in self.sections:
149              copy = self._copy(sec) or ""
150              task = self.count(vrq.task_detail(sec.as_dict(), copy, self.own_conditions(sec)))
151              calls.append({"stage": "detail", "section": sec.id, "task": task, "shared": shared,
152                            "input": prefix_tokens + shared + task, "output": self.s.est_output["detail"]})
153              review = task + 1500
154              calls.append({"stage": "review", "section": sec.id, "task": review, "shared": shared,
155                            "input": prefix_tokens + shared + review, "output": self.s.est_output["review"]})
156          for i in range(math.ceil(0.25 * (n + 1))):
157              calls.append({"stage": "repair", "section": f"~{i + 1}", "task": 1500, "input": prefix_tokens + 1500,
158                            "output": self.s.est_output["repair"]})
159          table = us.prices()["models"].get(self.s.model)
160          made = calls[1:]
161          explicit = self.s.cache_mode == "explicit"
162          task_tokens = sum(c["task"] for c in made)
163          shared_calls = [c for c in made if c.get("shared")]
164          total = {"calls": len(made), "inputTokens": sum(c["input"] for c in made),
165                   "cacheWriteTokens": prefix_tokens + 2 * shared + (0 if explicit else task_tokens),
166                   "cachedTokens": prefix_tokens * len(made) + max(0, shared * (len(shared_calls) - 2)),
167                   "uncachedTokens": task_tokens if explicit else 0,
168                   "outputTokens": sum(c["output"] for c in calls)}
169          cost = None
170          if table:
171              long_tier = max(c["input"] for c in calls) > table["long_context_above"]
172              tier, rates = us.plan_rates(self.s.model, long=long_tier)
173              rates = rates or table["long" if long_tier else "standard"]
174              write = rates["cache_write_12h" if self.s.cache_ttl == "12h" else "cache_write_30m"]
175              cost = {"cacheWrite": round(total["cacheWriteTokens"] * write / 1e6, 4),
176                      "cached": round(total["cachedTokens"] * rates["cached_input"] / 1e6, 4),
177                      "uncached": round(total["uncachedTokens"] * rates["input"] / 1e6, 4),
178                      "output": round(total["outputTokens"] * rates["output"] / 1e6, 4), "longContext": long_tier}
179              cost["total"] = round(sum(v for k, v in cost.items() if k != "longContext"), 4)
180              cost["outputIfReasoningDoublesIt"] = round(cost["total"] + cost["output"], 4)
181              cost["tier"] = tier
182          return {"tokenCounter": self.counter_name, "prefixTokens": prefix_tokens, "sections": n, "totals": total,
183                  "cost": cost, "calls": calls,
184                  "beforeConditionList": self.plan_note,
185                  "assumptions": {"outputPerCall": self.s.est_output, "mapTokens": est_map,
186                                  "note": "output sizes are not measured yet; the first run's usage report gives them",
187                                  "repairs": "one for every fourth call", "instructions": self.instructions_id}}
```

**What it does:** lists every planned call with its tokens, and works out the cost with no call: one FRAME, one
DETAIL and one REVIEW per section, about one REPAIR for every fourth call. It counts the prefix once as a cache write
and then as cached reads, the shared block as written twice (once for DETAIL, once for REVIEW), and tasks as normal
input. The output sizes are guesses until a real run measures them, and the plan says so. `beforeConditionList`
says when the estimate was made without the condition list (its titles were not counted).

## One reply, checked

`app/protocol_v3/visits/run.py` lines 192–215

```python
192      def _ask(self, stage: str, sec: sec_mod.Section, task: Callable[[list[str] | None], str],
193               shared: dict[str, Any] | None) -> dict[str, Any]:
194          """A reply checked for shape (one retry with the problems) and quotations (one repair call)."""
195          problems: list[str] | None = None
196          for attempt in (0, 1):
197              parsed, reply = self.call(stage, sec.id, attempt, task(problems), shared)
198              if reply.get("status") == "cut_short":
199                  return {"cutShort": True}
200              shape = mdl.shape_problems(parsed)
201              if not shape:
202                  break
203              problems = shape
204              if attempt == 1:
205                  return {"failed": f"reply unusable after a retry: {shape[:3]}", "parsed": None}
206          assert isinstance(parsed, dict)
207          evidence = {str(k): {kk: v[kk] for kk in ("page", "part", "quote", "interpreted") if kk in v}
208                      for k, v in (parsed.get("evidence") or {}).items() if isinstance(v, dict)}
209          holder: dict[str, Any] = {}
210          for kind in (*mdl.KINDS, "unplaced"):
211              for i, item in enumerate(parsed.get(kind) or []):
212                  if isinstance(item, dict):
213                      holder[f"{kind}:{i}"] = {"ev": {"primary": None, "supporting": mdl._evidence_ids(item)}}
214          quotes = self.verify_and_repair(sec, holder, evidence, f"{stage}_repair")
215          return {"parsed": parsed, "evidence": evidence, "quotes": quotes}
```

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

`app/protocol_v3/visits/run.py` lines 217–229

```python
217      def _detail(self, sec: sec_mod.Section, shared: dict[str, Any]) -> list[tuple[sec_mod.Section, dict[str, Any]]]:
218          own = self.own_conditions(sec)
219          try:
220              result = self._ask("detail", sec, lambda p: vrq.task_detail(sec.as_dict(), self._copy(sec), own, p), shared)
221          except CallError as error:
222              return [(sec, {"failed": f"{error.code}: {error}"})]
223          if result.get("cutShort"):
224              self.log(f"  {sec.id}: reply cut short, splitting the section")
225              out = []
226              for half in self._split_section(sec):
227                  out += self._detail(half, shared)
228              return out
229          return [(sec, result)]
```

**What it does:** the DETAIL call for one section. A reply cut short splits the section into two halves and asks for
each. A call error (for example no credit) is recorded as a failed section.

`app/protocol_v3/visits/run.py` lines 231–247

```python
231      def _review(self, sec: sec_mod.Section, shared: dict[str, Any], problems: list[dict[str, Any]]) -> dict[str, Any]:
232          pages = self.page_sections()
233          mine = {iid for kind in mdl.KINDS for iid, item in mdl.active(self.store, kind).items()
234                  if sec.id in (item.get("sections") or []) or mdl.home_section(item, self.store["evidence"], pages) == sec.id}
235          own_items = mdl.map_lines(self.store, mine)
236          # A problem with no section of its own (no entry visit, a partial document) goes to the first review.
237          own_problems = [f"{p['id']} [{p['level']}] {p['message']}" for p in problems
238                          if p["level"] in (BLOCKING, REVIEW)
239                          and (p["section"] == sec.id or (p["section"] is None and sec.id == self.global_section))]
240          unaccounted = [line for line in self.own_conditions(sec)
241                         if line.split(":")[0] in set(self.coverage_missing)]
242          try:
243              return self._ask("review", sec, lambda p: vrq.task_review(sec.as_dict(), self._copy(sec), own_items,
244                                                                         own_problems + [f"(reply) {x}" for x in p or []],
245                                                                         unaccounted), shared)
246          except CallError as error:
247              return {"failed": f"{error.code}: {error}"}
```

**What it does:** the REVIEW call for one section. It finds:
- `mine`: the items of this section (stated by it, or frame-only items whose quote is on its pages);
- `own_problems`: the program's blocking and review problems for this section, plus problems with no section if
  this is the first section;
- `unaccounted`: this section's conditions no item carries yet.
Then it asks, with `task_review` (Part 5).

`app/protocol_v3/visits/run.py` lines 249–253

```python
249      # ------------------------------------------------------------------------------------------------
250      def check(self) -> dict[str, Any]:
251          result = Checker(self.store, self.inventory, self.tables, self.document, self.page_sections()).run()
252          self.coverage_missing = result["conditionCoverage"]["notAccounted"]
253          return result
```

Runs the Checker (Part 7) on the current store, and remembers which conditions are not accounted for (for the next
REVIEW tasks).

`app/protocol_v3/visits/run.py` lines 255–265

```python
255      def _parallel(self, fn: Callable[[sec_mod.Section], Any], sections: list[sec_mod.Section], first_alone: bool) -> dict[str, Any]:
256          out: dict[str, Any] = {}
257          rest = list(sections)
258          if first_alone and rest:  # writes the shared block to the cache before the parallel calls
259              first = rest.pop(0)
260              out[first.id] = fn(first)
261          with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, self.s.parallel)) as pool:
262              futures = {pool.submit(fn, sec): sec for sec in rest}
263              for future in concurrent.futures.as_completed(futures):
264                  out[futures[future].id] = future.result()
265          return out
```

**What it does:** runs one function on many sections at the same time (`self.s.parallel` threads). With
`first_alone=True`, the first section runs alone first: its call writes the shared block into the provider's cache, so
the other calls read it from the cache instead of all writing it.

`app/protocol_v3/visits/run.py` lines 267–283

```python
267      def _prewarm(self) -> bool:
268          if self.no_calls:
269              return False
270          path = self.out / "calls" / "prewarm.all.0.json"
271          if path.is_file() and json.loads(path.read_text(encoding="utf-8")).get("meta", {}).get("prefixSha") == self.prefix_sha:
272              return True
273          if all((self.out / "calls" / f"detail.{s.id}.0.json").is_file() for s in self.sections):
274              return False
275          self._throttle()
276          reply = self.client.prewarm(self.prefix, (1,))
277          if reply is None:
278              return False
279          reply = dict(reply)
280          path.write_text(json.dumps({"meta": {"prefixSha": self.prefix_sha}, "reply": reply}, ensure_ascii=False, indent=1),
281                          encoding="utf-8")
282          self._record("prewarm.all.0", "prewarm", "all", 0, reply, reused=False)
283          return True
```

**What it does:** one cheap call that only puts the prefix (instructions and protocol) into the provider's cache
before the parallel calls start. Skipped when nothing new will be called (`--no-calls`) or when every DETAIL reply is
already saved.

## The whole run

`app/protocol_v3/visits/run.py` lines 285–353

```python
285      def execute(self) -> dict[str, Any]:
286          started = time.strftime("%Y-%m-%dT%H:%M:%S")
287          text_tokens = self.check_size()
288          self.read_inputs()
289          plan = self.plan()
290          (self.out / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
291          self.log(f"{len(self.sections)} sections; estimate {plan['totals']['calls']} calls, "
292                   f"{(plan['cost'] or {}).get('total', 'unknown')} USD (excluding reasoning tokens)")
293          prewarmed = self._prewarm()
294          tables = tables_text(self.tables)
295          conditions = self.condition_lines()
296  
297          # 1. Frame: every visit, event and branch, numbered once for the whole run.
298          try:
299              frame = self._ask("frame", self.whole(), lambda p: vrq.task_frame(tables, conditions)
300                                + ("\nYOUR PREVIOUS REPLY HAD THESE PROBLEMS; REPLY AGAIN IN FULL WITH THEM FIXED:\n"
301                                   + "\n".join(f"- {x}" for x in p) if p else ""), None)
302          except CallError as error:
303              frame = {"failed": f"{error.code}: {error}"}
304          if frame.get("parsed") is not None:
305              self.stage_reports["frame"] = {**mdl.merge_reply(self.store, frame["parsed"], frame["evidence"], "frame",
306                                                               "frame", frame=True), "quotes": frame["quotes"]}
307          else:
308              self.stage_reports["frame"] = {"failed": frame.get("failed") or ("cut short" if frame.get("cutShort") else "no reply")}
309              if not any(f["key"].startswith("frame.") for f in self.failures):
310                  self.failures.append({"key": "frame.all", "code": "frame", "error": self.stage_reports["frame"]["failed"]})
311  
312          # 2. Detail per section, merged in section order (ids are the same on every rebuild).
313          shared = vrq.shared_block("after the frame", "\n".join(mdl.map_lines(self.store)), tables, conditions)
314          details = self._parallel(lambda sec: self._detail(sec, shared), self.sections, first_alone=True)
315          final_sections: list[sec_mod.Section] = []
316          detail_report: dict[str, Any] = {}
317          for sec in self.sections:
318              for part, result in details[sec.id]:
319                  final_sections.append(part)
320                  if result.get("parsed") is not None:
321                      detail_report[part.id] = {**mdl.merge_reply(self.store, result["parsed"], result["evidence"],
322                                                                  part.id, "detail"), "quotes": result["quotes"]}
323                  else:
324                      detail_report[part.id] = {"failed": result.get("failed")}
325                      if not any(f["key"].startswith(f"detail.{part.id}.") for f in self.failures):
326                          self.failures.append({"key": f"detail.{part.id}", "code": "detail", "error": result.get("failed")})
327          self.stage_reports["detail"] = detail_report
328  
329          # 3. Checks, then the review per section answers them.
330          first = self.check()
331          shared_review = vrq.shared_block("after every section's details", "\n".join(mdl.map_lines(self.store)), tables,
332                                           conditions)
333          reviews = self._parallel(lambda sec: self._review(sec, shared_review, first["problems"]), final_sections,
334                                   first_alone=True)
335          review_report: dict[str, Any] = {}
336          for sec in final_sections:
337              result = reviews[sec.id]
338              if result.get("parsed") is not None:
339                  review_report[sec.id] = {**mdl.merge_reply(self.store, result["parsed"], result["evidence"], sec.id,
340                                                             "review"), "quotes": result["quotes"]}
341              else:
342                  review_report[sec.id] = {"failed": result.get("failed")}
343                  if not any(f["key"].startswith(f"review.{sec.id}.") for f in self.failures):
344                      self.failures.append({"key": f"review.{sec.id}", "code": "review", "error": result.get("failed")})
345          self.stage_reports["review"] = review_report
346  
347          # 4. Final checks and paths.
348          final = self.check()
349          finished = time.strftime("%Y-%m-%dT%H:%M:%S")
350          return self._write(final_sections, final, first, plan, {
351              "started": started, "finished": finished, "protocolTokens": text_tokens, "prewarm": prewarmed,
352              "clientNotes": list(getattr(self.client, "notes", [])), "callsComplete": not self.failures,
353              "failedCalls": self.failures})
```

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

`app/protocol_v3/visits/run.py` lines 355–425

```python
355      # ------------------------------------------------------------------------------------------------
356      def _write(self, final_sections, final, first, plan, run_info) -> dict[str, Any]:
357          from .report import inventory_markdown
358  
359          summary = us.summarize(self.usage_records, self.s.hit_rate_floor)
360          all_saved = []
361          for path in sorted((self.out / "calls").glob("*.json")):
362              saved = json.loads(path.read_text(encoding="utf-8"))
363              reply = saved.get("reply") or {}
364              counts = us.normalize(reply.get("usage"))
365              all_saved.append({"key": path.stem, "stage": path.stem.split(".")[0], "usage": counts, "reused": False,
366                                "status": reply.get("status"),
367                                "cost": us.cost(self.s.model, counts, self.s.cache_ttl, tier=us.tier_of(reply))})
368          usage = {"estimated": plan, "actual": us.summarize(all_saved, self.s.hit_rate_floor),
369                   "actualNote": "every call saved in this output folder, across all invocations (each billed once)",
370                   "thisInvocation": summary, "calls": self.usage_records}
371          problems = final["problems"]
372          blocking = [p for p in problems if p["level"] == BLOCKING]
373          open_items = [p for p in problems if p["level"] in (BLOCKING, REVIEW)]
374          quote_states: dict[str, int] = {}
375          for ev in self.store["evidence"].values():
376              state = (ev.get("check") or {}).get("state", "unchecked")
377              quote_states[state] = quote_states.get(state, 0) + 1
378          complete = run_info["callsComplete"] and not blocking
379          inventory = {
380              "visitInventoryVersion": "1.0",
381              "source": {"sha256": self.pages_doc.get("sourceSha256"), "pages": len(self.records)},
382              "document": self.document,
383              "run": {"model": self.s.model, "reasoningEffort": self.s.reasoning_effort, "cacheTtl": self.s.cache_ttl,
384                      "cacheMode": self.s.cache_mode, "instructions": self.instructions_id, "prefixSha256": self.prefix_sha,
385                      **run_info, "complete": complete},
386              "conditionList": {"path": str(self.conditions_path), "conditions": len(self.condition_lines()),
387                                "instructions": (self.inventory.get("run") or {}).get("instructions")},
388              "sections": [s.as_dict() for s in final_sections],
389              "visits": self.store["visits"], "events": self.store["events"], "branches": self.store["branches"],
390              "links": self.store["links"], "unplaced": self.store["unplaced"], "accounts": self.store["accounts"],
391              "paths": final["paths"]["paths"], "overlays": final["paths"]["overlays"],
392              "pathsTruncated": final["paths"]["truncated"],
393              "tableCheck": final["tableCheck"], "conditionCoverage": final["conditionCoverage"],
394              "labels": final["labels"], "conflicts": self.store["conflicts"], "removed": self.store["removed"],
395              "answers": self.store["answers"], "renamed": self.store["renamed"],
396              "problems": problems, "evidence": self.store["evidence"],
397              "counts": {"visits": len(mdl.active(self.store, "visits")), "events": len(mdl.active(self.store, "events")),
398                         "branches": len(mdl.active(self.store, "branches")), "links": len(mdl.active(self.store, "links")),
399                         "paths": len(final["paths"]["paths"]), "overlays": len(final["paths"]["overlays"]),
400                         "unplaced": len(self.store["unplaced"]), "blocking": len(blocking),
401                         "review": sum(p["level"] == REVIEW for p in problems),
402                         "blockingBeforeReview": sum(p["level"] == BLOCKING for p in first["problems"])},
403          }
404          files = {
405              "visits.json": inventory,
406              "reports/problems.json": problems,
407              "reports/open-items.json": open_items,
408              "reports/tables.json": self.tables,
409              "reports/coverage.json": {"conditions": final["conditionCoverage"], "tables": final["tableCheck"],
410                                        "document": self.document,
411                                        "stages": self.stage_reports},
412              "reports/labels.json": final["labels"],
413              "reports/quotes.json": {"states": quote_states,
414                                      "failures": {k: v for k, v in self.store["evidence"].items()
415                                                   if (v.get("check") or {}).get("state") not in
416                                                   {"exact", "part_corrected", "page_corrected", "split"}}},
417              "reports/usage.json": usage,
418          }
419          for name, data in files.items():
420              (self.out / name).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
421          (self.out / "visits.md").write_text(inventory_markdown(inventory), encoding="utf-8")
422          return {"complete": complete, "callsComplete": run_info["callsComplete"], "failedCalls": self.failures,
423                  "counts": inventory["counts"], "quoteStates": quote_states, "usage": summary,
424                  "usageAllInvocations": usage["actual"], "estimate": plan["cost"], "document": self.document,
425                  "out": str(self.out)}
```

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

# Part 9. The readable report and the command line of stage 2b

## `visits.md` — `app/protocol_v3/visits/report.py`

`app/protocol_v3/visits/report.py` lines 1–2

```python
1  """visits.md: the visit map for a person to read — paths as one flowchart, then visits, events, branches, links,
2  what the table check and the condition list say, and every open item."""
```

`app/protocol_v3/visits/report.py` lines 4–6

```python
4  from __future__ import annotations
5  
6  from typing import Any
```

`app/protocol_v3/visits/report.py` lines 9–10

```python
 9  def _cell(value: Any) -> str:
10      return str(value if value not in (None, "") else "").replace("|", "/").replace("\n", " ")
```

Makes a value safe inside a Markdown table cell (no `|`, no line breaks).

`app/protocol_v3/visits/report.py` lines 13–16

```python
13  def _label(text: Any, size: int = 48) -> str:
14      text = " ".join(str(text or "").split())
15      text = text if len(text) <= size else text[: size - 1] + "…"
16      return text.replace('"', "'").replace("[", "(").replace("]", ")").replace("{", "(").replace("}", ")")
```

Makes a short label for the flowchart: one line, at most 48 characters, without the characters that would break the
Mermaid chart syntax (quotes and brackets).

`app/protocol_v3/visits/report.py` lines 19–25

```python
19  def _f(field: Any) -> str:
20      if not isinstance(field, dict):
21          return _cell(field)
22      if field.get("s") == "stated":
23          also = "; also stated: " + ", ".join(str(a.get("v") or a.get("s")) for a in field["also"]) if field.get("also") else ""
24          return _cell(f"{field.get('v')}{also}")
25      return _cell(f"({field.get('s')}{': ' + str(field.get('v')) if field.get('v') else ''})")
```

An F value in words: the value when stated (plus any other value another section stated: "also stated: …"),
otherwise the state in brackets, for example "(not_specified)".

`app/protocol_v3/visits/report.py` lines 28–29

```python
28  def _active(inv: dict[str, Any], kind: str) -> dict[str, Any]:
29      return {k: v for k, v in (inv.get(kind) or {}).items() if not v.get("removed")}
```

The items of one kind that were not removed.

### The flowchart of all paths

`app/protocol_v3/visits/report.py` lines 32–93

```python
32  def mermaid(inv: dict[str, Any]) -> list[str]:
33      visits, branches = _active(inv, "visits"), _active(inv, "branches")
34      lines = ["flowchart TD"]
35      nodes: dict[str, str] = {}
36      edges: list[tuple[str, str, str, bool]] = []
37  
38      def node(nid: str, text: str, shape: str = "box") -> str:
39          if nid not in nodes:
40              body = _label(text)
41              nodes[nid] = {"box": f'{nid}["{body}"]', "choice": f'{nid}{{"{body}"}}', "end": f'{nid}(["{body}"])',
42                            "overlay": f'{nid}>"{body}"]'}[shape]
43          return nid
44  
45      def edge(a: str, b: str, label: str = "", dotted: bool = False) -> None:
46          item = (a, b, _label(label, 30), dotted)
47          if item not in edges:
48              edges.append(item)
49  
50      for path in inv.get("paths") or []:
51          decided = {}
52          for choice in path["choices"]:
53              b = branches.get(choice["branch"]) or {}
54              at = (b.get("decided") or {}).get("at") if isinstance(b.get("decided"), dict) else None
55              decided.setdefault(at, []).append((choice["branch"], choice.get("label") or choice["option"]))
56          prev, pending = None, ""
57          for bid, label in decided.get("start", []):  # decided before the first visit (a cohort at entry)
58              prev = prev or node("START", "Start", "end")
59              node(bid, f"{bid} {(branches.get(bid) or {}).get('name')}", "choice")
60              edge(prev, bid, pending)
61              prev, pending = bid, label
62          for vid in path["visits"]:
63              v = visits.get(vid) or {}
64              node(vid, f"{vid} {v.get('name')}")
65              if prev:
66                  edge(prev, vid, pending)
67              prev, pending = vid, ""
68              for bid, label in decided.get(vid, []):
69                  node(bid, f"{bid} {(branches.get(bid) or {}).get('name')}", "choice")
70                  edge(prev, bid)
71                  prev, pending = bid, label
72          end = path.get("end") or {}
73          how = {"end_visit": "end of participation", "ended_by_option": "ends here", "repeats_until":
74                 f"repeats until {end.get('until')}", "no_end": "NO END STATED"}.get(end.get("how"), end.get("how"))
75          if prev:
76              edge(prev, node("END_" + path["id"], f"{path['id']}: {how}", "end"), pending)
77      for i, ov in enumerate(inv.get("overlays") or [], 1):
78          oid = f"O{i}"
79          then = ov.get("then") or {}
80          what = ", ".join(x for x in (
81              ("adds " + " ".join(then.get("adds") or [])) if then.get("adds") else "",
82              ("removes " + " ".join(then.get("removes") or [])) if then.get("removes") else "",
83              "ends participation" if then.get("ends") else "") if x) or "changes the schedule"
84          node(oid, f"{ov.get('name')}: {ov.get('label')} ({what})", "overlay")
85          span = ov.get("span") or {}
86          start = next((span.get(k) for k in ("from", "at") if isinstance(span.get(k), str) and span.get(k) in visits), None)
87          if start:
88              edge(start, oid, "can happen", True)
89      lines += [f"    {n}" for n in nodes.values()]
90      for a, b, label, dotted in edges:
91          arrow = "-.->" if dotted else "-->"
92          lines.append(f"    {a} {arrow}|{label}| {b}" if label else f"    {a} {arrow} {b}")
93      return lines
```

**What it does:** draws every path as one flowchart (Mermaid, which GitHub and many viewers show as a picture).

**Line by line:**
- `node(...)`: each item is drawn once: a visit as a box, a branch as a diamond, an end as a rounded box, an overlay
  as a flag.
- `edge(...)`: each arrow is drawn once, even if several paths use it.
- For each path: if it has decisions made at "start" (a cohort), it begins at a "Start" node, then the branch, then
  the first visit, with the option's label on the arrow. Then it walks the path's visits in order. After a visit where
  a branch is decided, it goes through that branch's diamond, and the next arrow carries the chosen option's label.
- At the end of each path, an end node says how it ends ("end of participation", "ends here", "repeats until …", or
  "NO END STATED").
- Each overlay is a flag linked by a dotted arrow ("can happen") from the first visit of its span.

### The whole report

`app/protocol_v3/visits/report.py` lines 96–189

```python
 96  def inventory_markdown(inv: dict[str, Any]) -> str:
 97      counts, run, doc = inv.get("counts") or {}, inv.get("run") or {}, inv.get("document") or {}
 98      visits, events, branches, links = (_active(inv, k) for k in ("visits", "events", "branches", "links"))
 99      out = ["# Visit and path map", "",
100             f"Model {run.get('model')} (reasoning {run.get('reasoningEffort')}), instructions {run.get('instructions')}, "
101             f"{(inv.get('source') or {}).get('pages')} pages. Condition list: {(inv.get('conditionList') or {}).get('conditions')} "
102             "conditions.", ""]
103      if doc.get("partial"):
104          out += [f"> **The PDF is only part of the protocol.** {doc.get('note')}", ""]
105      out += [f"**{'Complete' if run.get('complete') else 'Not complete'}:** {counts.get('visits')} visits, "
106              f"{counts.get('events')} events, {counts.get('branches')} branches, {counts.get('links')} links, "
107              f"{counts.get('paths')} paths, {counts.get('overlays')} overlays; {counts.get('blocking')} blocking and "
108              f"{counts.get('review')} review items open (blocking before the review: {counts.get('blockingBeforeReview')}).",
109              ""]
110      if not run.get("callsComplete", True):
111          failed = run.get("failedCalls") or []
112          out += [f"**{len(failed)} calls failed; their parts are missing:** "
113                  + "; ".join(f"{f.get('key')}: {str(f.get('error'))[:120]}" for f in failed[:5])
114                  + (f"; and {len(failed) - 5} more (reports/coverage.json)" if len(failed) > 5 else ""), ""]
115      out += ["## Paths", ""]
116      out += ["```mermaid", *mermaid(inv), "```", ""] if inv.get("paths") else ["No paths yet.", ""]
117      if inv.get("pathsTruncated"):
118          out += ["Only the first paths are shown: there are more combinations of decisions than the limit.", ""]
119      out += ["| Path | Decisions | Visits | End | Can also happen |", "|---|---|---|---|---|"]
120      for p in inv.get("paths") or []:
121          end = p.get("end") or {}
122          out.append(f"| {p['id']} | {_cell(', '.join(c.get('label') or c['option'] for c in p['choices']) or 'everyone')} | "
123                     f"{_cell(' → '.join(p['visits']))} | {_cell(end.get('how'))} {_cell(end.get('visit') or end.get('option') or '')} | "
124                     f"{_cell(', '.join(p.get('overlays') or []))} |")
125      out += ["", "## Visits", "", "| Id | Visit | Kind | Who | Counted from | Offset | Window | Repeat / until | "
126              "Activities | Conditions |", "|---|---|---|---|---|---|---|---|---|---|"]
127      for vid, v in sorted(visits.items(), key=lambda kv: (_seq(kv[1]), kv[0])):
128          t = v.get("timing") or {}
129          name = v.get("name") + (f" (also: {', '.join(v.get('aliases') or [])})" if v.get("aliases") else "")
130          who = "everyone" if v.get("forEveryone") is not False else "some (see branches)"
131          flags = " ".join(x for x in ("entry" if v.get("entry") else "", "end" if v.get("end") else "") if x)
132          acts = "; ".join(a.get("name") + (f" (if {a['if']})" if a.get("if") else "") for a in v.get("activities") or [])
133          out.append(f"| {vid} | {_cell(name)} | {_cell(v.get('label'))} {flags} | {who} | {_f(t.get('from'))} | "
134                     f"{_f(t.get('offset'))} | {_f(t.get('window'))} | {_f(t.get('repeat'))} / {_f(t.get('until'))} | "
135                     f"{_cell(acts)} | {_cell(', '.join(v.get('conditions') or []))} |")
136      if events:
137          out += ["", "## Events", "", "| Id | Event | Kind | Can happen | Recorded |", "|---|---|---|---|---|"]
138          for eid, e in sorted(events.items()):
139              out.append(f"| {eid} | {_cell(e.get('name'))} | {_cell(e.get('label'))} | {_cell(e.get('canHappen'))} | "
140                         f"{_cell(e.get('recorded'))} |")
141      if branches:
142          out += ["", "## Branches", ""]
143          for bid, b in sorted(branches.items()):
144              out.append(f"- **{bid} {b.get('name')}** ({b.get('label')}), decided {_cell(b.get('decided'))}"
145                         f"{'' if b.get('exclusive') is not False else ', several can apply'}:")
146              for o in (b.get("options") or []) + ([b["otherwise"]] if isinstance(b.get("otherwise"), dict) else []):
147                  then = o.get("then") or {}
148                  bits = [f"adds {', '.join(then['adds'])}" if then.get("adds") else "",
149                          f"removes {', '.join(then['removes'])}" if then.get("removes") else "",
150                          "ends participation" + (f" (keeps {', '.join(then.get('keeps') or [])})" if then.get("keeps") else "")
151                          if then.get("ends") else ""]
152                  out.append(f"  - {bid}.{o['id']} {o.get('label')}: {o.get('if') or ''} → "
153                             f"{'; '.join(x for x in bits if x) or 'no change'}"
154                             f"{' (requires ' + ', '.join(o['requires']) + ')' if o.get('requires') else ''}")
155      if links:
156          out += ["", "## Links", "", "| Id | Name | From → to | Changes | In plain words | Only if |", "|---|---|---|---|---|---|"]
157          for lid, link in sorted(links.items()):
158              cond = link.get("if") or {}
159              only = cond.get("text") if isinstance(cond, dict) else cond
160              out.append(f"| {lid} | {_cell(link.get('name'))} | {_cell(link.get('from'))} → {_cell(link.get('to'))} | "
161                         f"{_cell(', '.join(link.get('changes') or []))} | {_cell(link.get('plain') or link.get('rule'))} | "
162                         f"{_cell(only)} |")
163      table = inv.get("tableCheck") or {}
164      out += ["", "## Table check (the program's second reading)", "", _cell(table.get("note"))]
165      for t in table.get("tables") or []:
166          unmatched = [c for c, owners in (t.get("columns") or {}).items() if not owners]
167          out.append(f"- {t['id']} (pages {', '.join(map(str, t['pages']))}): {t.get('marksCarried')} of {t.get('marks')} "
168                     f"marks carried{'; columns with no visit: ' + ', '.join(unmatched) if unmatched else ''}.")
169      cov = inv.get("conditionCoverage") or {}
170      out += ["", "## Conditions", "",
171              f"{cov.get('onTheMap')} of {cov.get('conditions')} conditions are on the map; {cov.get('notAboutVisits')} are "
172              f"said not to be about visits, timing or routes; not accounted for: {', '.join(cov.get('notAccounted') or []) or 'none'}."]
173      labels = inv.get("labels") or {}
174      out += ["", "## Labels the AI used (none is a closed list)", ""]
175      for key in ("links.name", "links.changes", "visits.label", "events.label", "branches.label", "visits.ownFields",
176                  "links.ownFields", "visits.timingOwnParts"):
177          if labels.get(key):
178              out.append(f"- {key}: " + ", ".join(f"{k} ({n})" for k, n in labels[key].items()))
179      problems = [p for p in inv.get("problems") or [] if p["level"] != "info"]
180      out += ["", "## Open items", ""]
181      if not problems:
182          out.append("None.")
183      for p in problems:
184          out.append(f"- **{p['id']} {p['level']}** `{p['code']}` {_cell(p['message'])}")
185      if inv.get("unplaced"):
186          out += ["", "## Found but not placed on any item", ""]
187          for u in inv["unplaced"]:
188              out.append(f"- {_cell(u.get('text'))} — {_cell(u.get('why'))} ({u.get('section')})")
189      return "\n".join(out) + "\n"
```

**What it does:** writes `visits.md` in this order:
1. the model, instructions, pages and number of conditions;
2. a warning if the PDF is only part of the protocol;
3. one line: complete or not, how many visits, events, branches, links, paths and overlays, and how many blocking and
   review items are open (and how many were blocking before the review);
4. failed calls, if any (the first 5, then "and N more");
5. **Paths:** the flowchart, then a table of paths (decisions, visits, end, overlays that can reach it);
6. **Visits:** a table (name and aliases, kind, entry/end, who, counted from, offset, window, repeat and until,
   activities, conditions);
7. events, branches (each option with what it adds, removes or ends, and what it requires), links;
8. the table check (marks carried per table, columns with no visit);
9. conditions (on the map, not about visits, not accounted for);
10. the labels the AI used;
11. every open item, and every unplaced finding.

`app/protocol_v3/visits/report.py` lines 192–196

```python
192  def _seq(visit: dict[str, Any]) -> float:
193      try:
194          return float(visit.get("seq"))  # type: ignore[arg-type]
195      except (TypeError, ValueError):
196          return float("inf")
```

A visit's time order (the same helper as in the other files).

## The command line — `app/protocol_v3/visits/__main__.py`

`app/protocol_v3/visits/__main__.py` lines 1–13

```python
 1  """python -m app.protocol_v3.visits <step-1 folder> [--out <folder>] [--conditions <inventory.json>] [--plan | --no-calls]
 2  
 3  Builds the visit and path map from a step-1 folder (pages.json, protocol.md, source.pdf) and its finished condition
 4  list (default <step-1>/conditions/inventory.json): every visit, event, branch and link, with quotations; then every
 5  complete path, computed by the program. Writes to <out> (default <step-1 folder>/visits):
 6    plan.json                 every planned call, locally counted input tokens, estimated cost
 7    calls/                    every request's task and reply (reused by later runs)
 8    visits.json, visits.md    the map: visits, events, branches, links, paths, overlays, checks, open items
 9    reports/                  problems, open-items, tables (the program's own table reading), coverage, labels,
10                              quotes, usage (estimated and actual)
11  
12  --plan reads the tables and prints the estimate without calling the model; --no-calls rebuilds from saved replies.
13  """
```

`app/protocol_v3/visits/__main__.py` lines 15–24

```python
15  from __future__ import annotations
16  
17  import argparse
18  import json
19  from pathlib import Path
20  import sys
21  
22  from ..conditions.run import StopRun
23  from . import requests as vrq
24  from .run import VisitRun, VisitSettings
```

`app/protocol_v3/visits/__main__.py` lines 26–26

```python
26  BACKEND = Path(__file__).resolve().parents[3]
```

The `backend/` folder, to find `backend/.env`.

`app/protocol_v3/visits/__main__.py` lines 29–109

```python
 29  def main(argv: list[str] | None = None, client=None) -> int:
 30      parser = argparse.ArgumentParser(prog="python -m app.protocol_v3.visits", description=__doc__,
 31                                       formatter_class=argparse.RawDescriptionHelpFormatter)
 32      parser.add_argument("step1", type=Path, help="folder written by python -m app.protocol_v3 <pdf> --pages-only")
 33      parser.add_argument("--out", type=Path)
 34      parser.add_argument("--conditions", type=Path, help="the condition list (default <step-1>/conditions/inventory.json)")
 35      parser.add_argument("--plan", action="store_true", help="read the tables and print the estimate; no model calls")
 36      parser.add_argument("--no-calls", action="store_true", help="rebuild from saved replies only; never call the model")
 37      parser.add_argument("--model")
 38      parser.add_argument("--reasoning-effort", default="medium")
 39      parser.add_argument("--cache-ttl", choices=["30m", "12h"], default="12h")
 40      parser.add_argument("--cache-mode", choices=["explicit", "implicit"], default="explicit")
 41      parser.add_argument("--parallel", type=int, default=4)
 42      parser.add_argument("--per-minute", type=int, default=10)
 43      parser.add_argument("--full-text-max-tokens", type=int, default=255_000)
 44      parser.add_argument("--allow-long-context", action="store_true")
 45      parser.add_argument("--instructions", choices=list(vrq.VERSIONS), default=vrq.INSTRUCTIONS_VERSION)
 46      args = parser.parse_args(argv)
 47  
 48      try:
 49          from dotenv import load_dotenv
 50  
 51          load_dotenv(BACKEND / ".env")
 52      except ImportError:
 53          pass
 54      import os
 55  
 56      model = args.model or os.getenv("PROTOCOL_V3_MODEL") or os.getenv("KIT_EXTRACTION_MODEL") or "gpt-6-sol"
 57      settings = VisitSettings(model=model, reasoning_effort=args.reasoning_effort or None, cache_ttl=args.cache_ttl,
 58                               cache_mode=args.cache_mode, parallel=args.parallel, per_minute=args.per_minute,
 59                               full_text_max_tokens=args.full_text_max_tokens, allow_long_context=args.allow_long_context,
 60                               instructions=args.instructions)
 61      if client is None and not args.plan and not args.no_calls:
 62          from ..conditions.client import ResponsesClient
 63  
 64          client = ResponsesClient(model=model, reasoning_effort=settings.reasoning_effort, cache_ttl=settings.cache_ttl,
 65                                   cache_mode=settings.cache_mode, on_status=lambda m: print(f"  {m}"))
 66      out = args.out or (args.step1 / "visits")
 67      try:
 68          run = VisitRun(args.step1, out, client, settings, conditions_path=args.conditions, plan_only=args.plan)
 69          run.no_calls = args.no_calls
 70          if args.plan:
 71              run.check_size()
 72              run.read_inputs()
 73              plan = run.plan()
 74              (out / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
 75              (out / "reports" / "tables.json").write_text(json.dumps(run.tables, ensure_ascii=False, indent=1),
 76                                                           encoding="utf-8")
 77              t, c = plan["totals"], plan["cost"] or {}
 78              if run.plan_note:
 79                  print(f"Estimate made before the condition list: {run.plan_note} (its titles are not counted; a run "
 80                        "needs the finished list)")
 81              print(f"Document: {run.document.get('note')}")
 82              print(f"Tables read by the program: {run.tables.get('note')}")
 83              print(f"Sections: {plan['sections']}; planned calls: {t['calls']} + prewarm; prefix {plan['prefixTokens']:,} tokens")
 84              print(f"Estimated cost USD: total {c.get('total')} (write {c.get('cacheWrite')}, cached {c.get('cached')}, "
 85                    f"uncached {c.get('uncached')}, output {c.get('output')}); if reasoning doubles output "
 86                    f"{c.get('outputIfReasoningDoublesIt')}. Output sizes are not measured yet.")
 87              print(f"Wrote {out / 'plan.json'}")
 88              return 0
 89          result = run.execute()
 90      except StopRun as error:
 91          print(f"Stopped: {error}")
 92          return 2
 93      counts = result["counts"]
 94      if result["document"].get("partial"):
 95          print(f"WARNING: {result['document']['note']}")
 96      if not result["callsComplete"]:
 97          print("INCOMPLETE RUN: these calls failed and their parts are missing (reports say so):")
 98          for failure in result["failedCalls"]:
 99              print(f"  {failure['key']}: {str(failure.get('error'))[:300]}")
100      print(f"Visits {counts['visits']}, events {counts['events']}, branches {counts['branches']}, links {counts['links']}; "
101            f"paths {counts['paths']}, overlays {counts['overlays']}; unplaced {counts['unplaced']}")
102      print(f"Open items: {counts['blocking']} blocking (before the review {counts['blockingBeforeReview']}), "
103            f"{counts['review']} for review. {'COMPLETE' if result['complete'] else 'NOT COMPLETE'}")
104      print(f"Quotations: {result['quoteStates']}")
105      a = result["usageAllInvocations"]
106      print(f"ESTIMATED: {(result['estimate'] or {}).get('total')} USD; ACTUAL, every saved call: {a['calls']} calls, "
107            f"cost {a['cost']}, cache hit rate {a['cacheHitRate']}")
108      print(f"Wrote {result['out']}")
109      return 0
```

**What it does:** reads the options, builds the settings and the AI client, and runs the stage.

**Line by line:**
- The options: the step-1 folder, `--out`, `--conditions`, `--plan`, `--no-calls`, the model and its settings, the
  limits (`--parallel`, `--per-minute`, `--full-text-max-tokens`), and the instructions version.
- `load_dotenv(BACKEND / ".env")`: reads the API keys from `backend/.env`.
- `model = args.model or os.getenv(...)`: the model from the option, or the environment, or `gpt-6-sol`.
- `if client is None and not args.plan and not args.no_calls`: the real AI client is made only for a real run. A
  test passes its own fake client; `--plan` and `--no-calls` never need one.
- `VisitRun(..., plan_only=args.plan)`: an estimate may run without the condition list.
- **`--plan`:** checks the size, reads the document and the tables, writes `plan.json` and the table reading, and
  prints the estimate. No call is made.
- Otherwise `run.execute()`, then it prints: a warning for a partial PDF, any failed calls, the counts, the open
  items (blocking before and after the review), quote states, and the estimated and actual cost.
- `except StopRun`: a planned stop (no condition list, protocol too long) prints its reason and exits with 2.

`app/protocol_v3/visits/__main__.py` lines 112–113

```python
112  if __name__ == "__main__":
113      sys.exit(main())
```

# Part 10. Step 3 begins: the test cases — `app/protocol_v3/schedule/cases.py`

## What the schedule package holds — `app/protocol_v3/schedule/__init__.py`

`app/protocol_v3/schedule/__init__.py` lines 1–10

```python
 1  """Step 3, the schedule (2026-12-01): a protocol's dates come from one program written by the AI from the step-2b
 2  visit map, and accepted when it passes every case made from that map. General for every protocol; each protocol gets
 3  its own program, generated on upload.
 4  
 5  - ``cases``: the cases, made by the program from the visit map (every path, every any-time event), no AI;
 6  - ``requests``: the AI instructions (sp-1) and the WRITE / FIX tasks;
 7  - ``program``: taking the program out of a reply, running it on a record in the sandbox, the result's shape;
 8  - ``checks``: running the program on every case and saying what does not match;
 9  - ``run``: the stage (write, check, fix up to 3 times, save) and ``dates_for`` (one participant's dates).
10  """
```

The idea of step 3: the AI writes **one program per protocol** that turns a participant's record into dates. The
program is accepted when it passes every test case. The cases are made by the program from the visit map, with no
AI. Nothing in this code is written for one protocol: each protocol gets its own program on upload.

## How the cases are made

`app/protocol_v3/schedule/cases.py` lines 1–18

```python
 1  """Test cases for a protocol's schedule program, made by the program from the step-2b visit map (no AI).
 2  
 3  One case per complete path, and one per thing that can happen at any time (an overlay option: withdrawal, pregnancy,
 4  an adverse event...), applied in the middle of the longest path it can reach. Each case is a participant record (what
 5  staff would have recorded) and what must come out:
 6  - ``present``: visits that must be on the participant's schedule, with their dates where the map states them plainly;
 7  - ``absent``: visits that must not be (other routes, or cancelled by the event).
 8  
 9  A date is expected only when the map's wording can be read without any assumption: "14 days", "6 months",
10  "24 hours" (count forms), "Month 3" or "Months 3, 6, 9" (numbered months), and "Day 14" only when the visit it is
11  counted from is itself named "Day 0" or "Day 1" (the day numbering is then stated). Anything else ("one to three
12  weeks prior", "within 30 days", "annual until 3 years", "Week 2", "29.5 months") is checked for presence only; the
13  schedule program decides its date and the reviewer reads it. Nothing here guesses a convention.
14  
15  The first visit of a route is recorded on ``REFERENCE_DAY``. A visit whose date cannot be read from the map but that
16  other visits are counted from is recorded as done 7 days after the latest date so far, so the visits counted from it
17  can still be checked.
18  """
```

**The two kinds of case:**
- **one per complete path:** a pretend participant on that route;
- **one per thing that can happen at any time** (an overlay option such as withdrawal), applied in the middle of the
  longest path it can reach.

Each case is a **record** (what staff would have recorded) and **what must come out**: the visits that must be on
the schedule (with dates where the map states them plainly), and the visits that must not.

**The most important rule here:** a date is expected **only when the map's wording needs no convention**. "14 days",
"6 months" and "Months 3, 6, 9" are plain. "Day 14" is plain only when the visit it counts from is itself named "Day 0"
or "Day 1" (then the day numbering is stated). Anything else is checked only for presence, never with a guessed date.

`app/protocol_v3/schedule/cases.py` lines 20–25

```python
20  from __future__ import annotations
21  
22  import calendar
23  from datetime import date, timedelta
24  import re
25  from typing import Any
```

## Constants

`app/protocol_v3/schedule/cases.py` lines 27–28

```python
27  #: A Monday, day 4: every month has a 4th, so the cases never need a month-end rule.
28  REFERENCE_DAY = date(2027, 1, 4)
```

The date every case's first visit is recorded on: Monday 4 January 2027. Day 4 exists in every month, so adding
months never needs a month-end rule in the cases.

`app/protocol_v3/schedule/cases.py` lines 29–29

```python
29  GAP_FOR_RECORDED = 7
```

When a visit's date cannot be read from the map but other visits count from it, the case records it as done 7 days
after the latest date so far.

`app/protocol_v3/schedule/cases.py` lines 30–31

```python
30  NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
31                  "ten": 10, "eleven": 11, "twelve": 12, "fourteen": 14, "twenty": 20, "thirty": 30}
```

Number words that may appear in an offset ("one", "two", …).

`app/protocol_v3/schedule/cases.py` lines 32–35

```python
32  #: Wording that makes an offset a range, a bound or an approximation: not a single date.
33  NOT_EXACT = ("up to", "within", "approximately", "approx", "about", "±", "+/-", " to ", "between", "at least",
34               "no more than", "no later than", "no earlier than", " or ", "around", "roughly", "until", "every",
35               "annual", "quarterly", "monthly", "weekly", "daily", "end of", "following", "next")
```

Words that make an offset a range, a bound or an approximation: "up to", "within", "approximately", " to ",
"between", "every", "annual", "until", "following", "next" and so on. **An offset with any of them gives no expected
date.**

`app/protocol_v3/schedule/cases.py` lines 36–36

```python
36  UNIT = re.compile(r"\b(hour|hr|day|week|month|year)s?\b")
```

The units of time an offset can use: hour, day, week, month, year (singular or plural).

## Small readers

`app/protocol_v3/schedule/cases.py` lines 39–43

```python
39  def _seq(visit: dict[str, Any]) -> float:
40      try:
41          return float(visit.get("seq"))  # type: ignore[arg-type]
42      except (TypeError, ValueError):
43          return float("inf")
```

A visit's time order.

`app/protocol_v3/schedule/cases.py` lines 46–49

```python
46  def _value(field: Any) -> str:
47      if isinstance(field, dict):
48          return str(field.get("v") or "") if field.get("s") == "stated" else ""
49      return str(field or "")
```

The value of an F value when stated, otherwise empty text.

`app/protocol_v3/schedule/cases.py` lines 52–55

```python
52  def _numbers(text: str) -> list[float]:
53      found = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", text)]
54      found += [float(NUMBER_WORDS[w]) for w in re.findall(r"[a-z]+", text) if w in NUMBER_WORDS]
55      return found
```

All numbers in a text, written as digits or as words.

`app/protocol_v3/schedule/cases.py` lines 58–65

```python
58  def day_numbering(anchor: dict[str, Any]) -> int | None:
59      """0 or 1 when the anchor visit is itself named "Day 0" or "Day 1" (its numbering is then stated), else None."""
60      names = " ".join([str(anchor.get("name") or "")] + [str(a) for a in anchor.get("aliases") or []]).lower()
61      if re.search(r"\bday\s*0\b", names):
62          return 0
63      if re.search(r"\bday\s*1\b", names):
64          return 1
65      return None
```

**What it does:** is the visit named "Day 0" or "Day 1" (in its name or an alias)? Then the protocol's day numbering
is stated by that name: "Day 14" counted from "Day 0" is 14 days later; counted from "Day 1" it is 13 days later. If
the name says neither, it returns `None` (unknown).

## `parse_offset`: reading an offset only when it is exact

`app/protocol_v3/schedule/cases.py` lines 68–91

```python
68  def parse_offset(text: str, anchor: dict[str, Any] | None = None) -> dict[str, Any] | None:
69      """{"unit", "values", "sign"} when the offset is one or more exact amounts; None when it is not."""
70      t = " ".join(str(text or "").lower().split())
71      if not t or any(word in f" {t} " for word in NOT_EXACT):
72          return None
73      units = {u.replace("hr", "hour") for u in UNIT.findall(t)}
74      if len(units) != 1:
75          return None
76      unit = units.pop()
77      values = _numbers(t)
78      if not values:
79          return None
80      sign = -1 if re.search(r"\b(before|prior|preceding|earlier)\b", t) else 1
81      numbered = re.search(rf"\b{unit}s?\s+\d", t) is not None and not re.search(rf"\d+(?:\.\d+)?\s*{unit}", t)
82      if numbered:
83          if unit == "month" or unit == "year":
84              pass  # "Month 3" is 3 months after the anchor
85          elif unit == "day" and anchor is not None and day_numbering(anchor) is not None:
86              values = [v - day_numbering(anchor) for v in values]  # type: ignore[operator]
87          else:
88              return None  # "Day 14" or "Week 2" without a stated numbering
89      if unit in ("month", "year") and any(v != int(v) for v in values):
90          return None  # "29.5 months": half a calendar month is not defined
91      return {"unit": unit, "values": values, "sign": sign}
```

**What it does:** reads an offset as `{"unit", "values", "sign"}`, or returns `None` when it is not exact.

**Line by line:**
- `if ... any(word in f" {t} " for word in NOT_EXACT)`: a range or an approximation: no.
- `units = ...; if len(units) != 1`: exactly one unit, or no.
- `sign = -1 if ... before|prior|preceding|earlier`: "2 weeks before" counts backwards.
- `numbered = ...`: is it the **numbered** form ("Day 14", "Month 3", the unit first) or the **count** form ("14
  days", "3 months", the number first)?
  - Numbered months and years: "Month 3" is 3 months after the anchor.
  - Numbered days: only with a stated day numbering (`day_numbering`), adjusted by it.
  - Numbered weeks ("Week 2"), and days without a stated numbering: `None`. Is Week 2 day 7, 8 or 14? The map does not
    say, so the cases do not guess.
- `if unit in ("month", "year") and any(v != int(v) ...)`: "29.5 months" is `None`: half a calendar month is not
  defined.

Examples (from the tests): "14 days" → 14 days; "Months 3, 6, 9" → 3, 6, 9 months; "Day 14" from "Day 0" → 14 days;
"Day 14" from "Day 1" → 13 days; "Week 2", "one to three weeks prior", "within 30 days", "29.5 months", "annual" → none.

`app/protocol_v3/schedule/cases.py` lines 94–106

```python
 94  def add(day: date, unit: str, amount: float) -> date | None:
 95      if unit == "day":
 96          return day + timedelta(days=amount)
 97      if unit == "week":
 98          return day + timedelta(days=7 * amount)
 99      if unit in ("month", "year"):
100          months = int(amount) * (12 if unit == "year" else 1)
101          y, m = divmod(day.month - 1 + months, 12)
102          y, m = day.year + y, m + 1
103          if day.day > calendar.monthrange(y, m)[1]:
104              return None  # would need the protocol's month-end rule
105          return day.replace(year=y, month=m)
106      return None  # hours need a recorded time; the cases record dates only
```

**What it does:** adds an amount to a date. Days and weeks: plain calendar days. Months and years: calendar months
that **keep the day of the month**. If that day does not exist (31 April) it returns `None` (that would need the
protocol's month-end rule). Hours return `None`, because the cases record dates, not times.

`app/protocol_v3/schedule/cases.py` lines 109–112

```python
109  def _anchor(visit: dict[str, Any]) -> str | None:
110      source = (visit.get("timing") or {}).get("from")
111      value = _value(source)
112      return value.split("/")[0] if value else None
```

The id of the visit or event a visit is counted from (`timing.from`), without any "/activity" part.

## `dated_route`: one route with its dates

`app/protocol_v3/schedule/cases.py` lines 115–148

```python
115  def dated_route(route: list[str], visits: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any], dict[str, date]]:
116      """(recorded visits, present expectations, every known date) for one route."""
117      order = sorted(route, key=lambda v: (_seq(visits[v]), v))
118      anchors_used = {_anchor(visits[v]) for v in order}
119      known: dict[str, date] = {}
120      recorded: dict[str, Any] = {}
121      present: dict[str, Any] = {}
122      for i, vid in enumerate(order):
123          visit = visits[vid]
124          timing = visit.get("timing") or {}
125          if i == 0:
126              known[vid] = REFERENCE_DAY
127              recorded[vid] = [{"n": 1, "date": REFERENCE_DAY.isoformat(), "status": "done"}]
128              present[vid] = {"dates": [REFERENCE_DAY.isoformat()], "why": "recorded as done (the route's first visit)"}
129              continue
130          source = _anchor(visit)
131          offset = parse_offset(_value(timing.get("offset")), visits.get(source or "")) \
132              if source in known and not _value(timing.get("repeat")) else None
133          if offset:
134              dates = [add(known[source], offset["unit"], offset["sign"] * v) for v in offset["values"]]  # type: ignore[index]
135              if all(dates):
136                  present[vid] = {"dates": [d.isoformat() for d in dates],  # type: ignore[union-attr]
137                                  "why": f"counted from {source} ({known[source].isoformat()}): "  # type: ignore[index]
138                                         f"{_value(timing.get('offset'))}"}
139                  known[vid] = dates[0]  # type: ignore[assignment]
140                  continue
141          if vid in anchors_used:
142              day = max(known.values()) + timedelta(days=GAP_FOR_RECORDED)
143              known[vid] = day
144              recorded[vid] = [{"n": 1, "date": day.isoformat(), "status": "done"}]
145              present[vid] = {"dates": [day.isoformat()], "why": "recorded as done (other visits are counted from it)"}
146              continue
147          present[vid] = {"dates": None, "why": "on this route; its date is not stated plainly in the map"}
148      return recorded, present, known
```

**What it does:** for the visits of one route, decides which to record, which dates to expect, and which to check
only for presence.

**Line by line (visits in time order):**
1. The first visit is **recorded** as done on `REFERENCE_DAY`.
2. A visit counted from a visit with a known date, with an exact offset (and no repeat): its date is **expected**.
   Several values ("Months 3, 6, 9") give several expected dates.
3. Otherwise, if other visits on the route are counted from it (`anchors_used`), it is **recorded** as done 7 days
   after the latest known date, so the visits counted from it can still be checked.
4. Otherwise it must be **present**, with no date checked ("its date is not stated plainly in the map").

It returns the recorded visits (the record), what must be present, and every known date.

Example (the test protocol): Screening recorded 4 Jan; the implant has no offset but others count from it, so it is
recorded 11 Jan; Month 1 is "1 month" from the implant, so it must be on 11 Feb; Month 6 on 11 Jul; the annual
follow-up repeats, so it is checked for presence only.

`app/protocol_v3/schedule/cases.py` lines 151–152

```python
151  def _way(path: dict[str, Any]) -> list[dict[str, Any]]:
152      return list(path.get("choices") or [])
```

`app/protocol_v3/schedule/cases.py` lines 155–156

```python
155  def _choices(way: list[dict[str, Any]]) -> dict[str, Any]:
156      return {c["branch"]: {"option": c["option"].split(".", 1)[1]} for c in way}
```

`_way`: the decisions of a path. `_choices`: those decisions as the record's `choices` (`{"B01": {"option": "o1"}}`).

## `build_cases`: every case

`app/protocol_v3/schedule/cases.py` lines 159–220

```python
159  def build_cases(vmap: dict[str, Any]) -> list[dict[str, Any]]:
160      visits = {k: v for k, v in (vmap.get("visits") or {}).items() if not v.get("removed")}
161      branches = {k: v for k, v in (vmap.get("branches") or {}).items() if not v.get("removed")}
162      paths = vmap.get("paths") or []
163      cases: list[dict[str, Any]] = []
164      for path in paths:
165          route = [v for v in path["visits"] if v in visits]
166          if not route:
167              continue
168          recorded, present, _ = dated_route(route, visits)
169          cases.append({
170              "id": f"path-{path['id']}",
171              "about": f"Path {path['id']}: " + (", ".join(c.get("label") or c["option"] for c in _way(path)) or "everyone"),
172              "record": {"asOf": max(r[0]["date"] for r in recorded.values()), "visits": recorded,
173                         "choices": _choices(_way(path)), "events": {}},
174              "expect": {"present": present, "absent": sorted(set(visits) - set(route))},
175          })
176      for overlay in vmap.get("overlays") or []:
177          if overlay["option"].endswith(".otherwise"):
178              continue
179          reach = [p for p in paths if overlay["option"] in (p.get("overlays") or [])]
180          if not reach:
181              continue
182          path = max(reach, key=lambda p: (len(p["visits"]), p["id"]))
183          route = [v for v in path["visits"] if v in visits]
184          recorded, present, known = dated_route(route, visits)
185          dated = sorted(known.values())
186          when = dated[len(dated) // 2] + timedelta(days=1) if dated else REFERENCE_DAY + timedelta(days=30)
187          then = overlay.get("then") or {}
188          branch_id, option = overlay["option"].split(".", 1)
189          choices = _choices(_way(path))
190          choices[branch_id] = {"option": option, "date": when.isoformat()}
191          events: dict[str, Any] = {}
192          event = ((branches.get(branch_id) or {}).get("decided") or {}).get("event") \
193              if isinstance((branches.get(branch_id) or {}).get("decided"), dict) else None
194          if isinstance(event, str):
195              events[event] = [{"date": when.isoformat()}]
196          expect_present = dict(present)
197          absent = set(visits) - set(route)
198          if then.get("ends"):
199              last_before = max((_seq(visits[v]) for v, d in known.items() if d <= when), default=float("-inf"))
200              for vid in route:
201                  after = known[vid] > when if vid in known else _seq(visits[vid]) > last_before
202                  if after:
203                      expect_present.pop(vid, None)
204                      absent.add(vid)
205          for vid in then.get("removes") or []:
206              expect_present.pop(vid, None)
207              absent.add(vid)
208          for vid in list(then.get("adds") or []) + list(then.get("keeps") or []):
209              if vid in visits:
210                  absent.discard(vid)
211                  expect_present.setdefault(vid, {"dates": None, "why": f"added by {overlay['option']}"})
212          cases.append({
213              "id": f"event-{overlay['option']}-on-{path['id']}",
214              "about": f"{overlay.get('name')}: {overlay.get('label')} on {when.isoformat()}, on path {path['id']}",
215              "record": {"asOf": when.isoformat(), "visits": {v: r for v, r in recorded.items()
216                                                              if date.fromisoformat(r[0]["date"]) <= when},
217                         "choices": choices, "events": events},
218              "expect": {"present": expect_present, "absent": sorted(absent)},
219          })
220      return cases
```

**What it does:** makes the list of cases from the visit map.

**Line by line:**
- **Path cases:** for each path, `dated_route` gives the record and what must be present. Every visit not on the
  route must be **absent** (another route's visits, or visits only an overlay adds). The record's `choices` are the
  path's decisions.
- **Event cases:** for each overlay option (except "otherwise", which changes nothing):
  - `reach = ...; path = max(reach, ...)`: the longest path the overlay can reach;
  - `when = dated[len(dated) // 2] + timedelta(days=1)`: the event happens the day after the middle known date of
    that path;
  - the record gets the event in `choices` (with its date), and in `events` too if the branch is decided by an event;
  - if the option **ends** participation: every visit after the event date (or, for visits without a date, after
    the last dated visit before the event) must be **absent**;
  - visits it removes must be absent; visits it adds or keeps must be present;
  - only visits recorded on or before the event date stay in the record.

Example: withdrawal on 12 Feb, on the eligible path. Month 1 (11 Feb) must still be there; Month 6 and the annual
visits must be gone; the early-termination visit must be added.

## Which conditions the cases exercise

`app/protocol_v3/schedule/cases.py` lines 223–251

```python
223  def coverage(vmap: dict[str, Any], cases: list[dict[str, Any]]) -> dict[str, Any]:
224      """Which conditions on the map the cases exercise: through a visit that must be present, or a branch option a
225      case chooses. Conditions only on links or activities change what is done, not dates: listed apart."""
226      used_visits = {v for c in cases for v in c["expect"]["present"]}
227      used_options = {f"{b}.{o['option']}" for c in cases for b, o in c["record"]["choices"].items()}
228      by_condition: dict[str, set[str]] = {}
229  
230      def note(ids: Any, where: str) -> None:
231          for cid in ids or []:
232              by_condition.setdefault(str(cid), set()).add(where)
233  
234      for vid, v in (vmap.get("visits") or {}).items():
235          note(v.get("conditions"), vid)
236      for bid, b in (vmap.get("branches") or {}).items():
237          for o in (b.get("options") or []) + ([b["otherwise"]] if isinstance(b.get("otherwise"), dict) else []):
238              note(o.get("conditions") or b.get("conditions"), f"{bid}.{o.get('id')}")
239      exercised = sorted(c for c, places in by_condition.items() if places & (used_visits | used_options))
240      not_by_dates: dict[str, list[str]] = {}
241      for lid, link in (vmap.get("links") or {}).items():
242          for cid in link.get("conditions") or []:
243              if cid not in exercised:
244                  not_by_dates.setdefault(str(cid), []).append(lid)
245      for vid, v in (vmap.get("visits") or {}).items():
246          for a in v.get("activities") or []:
247              for cid in a.get("conditions") or []:
248                  if cid not in exercised:
249                      not_by_dates.setdefault(str(cid), []).append(f"{vid}/{a.get('name')}")
250      missing = sorted(c for c in by_condition if c not in exercised)
251      return {"exercised": exercised, "notExercised": missing, "onlyOnLinksOrActivities": not_by_dates}
```

**What it does:** shows which conditions of the map the cases test. A condition is exercised when it is on a visit
that must be present in some case, or on an option some case chooses. Conditions only on links or activities change
what is done at a visit, not its date, so they are listed apart. The report shows the conditions not exercised.

# Part 11. Asking for the program, running it, checking it

## What the AI is told — `app/protocol_v3/schedule/requests.py`

`app/protocol_v3/schedule/requests.py` lines 1–3

```python
1  """Requests for the schedule program (sp-1): the AI writes one program per protocol from its visit map and fixes it
2  until every case passes. Every request starts with the same two messages (instructions, then the complete protocol)
3  so the provider serves them from its cache; only the task differs."""
```

`app/protocol_v3/schedule/requests.py` lines 5–8

```python
5  from __future__ import annotations
6  
7  import json
8  from typing import Any
```

`app/protocol_v3/schedule/requests.py` lines 10–10

```python
10  INSTRUCTIONS_VERSION = "sp-1"
```

`app/protocol_v3/schedule/requests.py` lines 11–11

```python
11  VERSIONS = ("sp-1",)
```

Version `sp-1`. Like the other stages, a changed text after a paid run needs a new version name.

`app/protocol_v3/schedule/requests.py` lines 13–63

```python
13  COMMON = """\
14  You write the SCHEDULE PROGRAM of the clinical trial protocol in the next message: one Python function that takes one
15  participant's record and returns every visit of that participant with its date, or why its date is not known yet.
16  
17  THE VISIT MAP is given with the task. It was read from this protocol and checked: every visit (what it is counted
18  from, offset, window, repeat, until), event, branch point with its options (what each adds, removes or ends), link,
19  and every complete path. Follow it, and read the protocol for anything the map summarises. Use the map's ids.
20  
21  THE PROGRAM
22  - Define def compute(facts, this): facts is the participant's record, this is {}. Return the result below.
23  - Python with only: import datetime, calendar, math. No other import, no print, no file or network access, no
24    eval/exec/getattr/format, no names starting with "_", no global/nonlocal, no generators or async.
25  - Put helper functions at the top level; a top-level constant is fine. Keep it readable.
26  - Never guess. A date that depends on something not recorded yet is "waiting" and says what it needs. A value the
27    protocol does not state stays unknown ("waiting: the protocol does not state ...").
28  - Counting: days are calendar days. A month is a calendar month that keeps the day of the month, unless the protocol
29    defines a month as a number of days; a day that does not exist in the target month (31 April) follows the
30    protocol's month-end rule and is "waiting" when the protocol gives none. Day numbering (is the first day Day 0 or
31    Day 1) follows the protocol and the visit names. Hours count from a recorded time. Weekends and holidays are not
32    skipped unless the protocol says so. A stated window gives "earliest" and "latest" around the date.
33  - Recorded facts win: a visit recorded as done keeps its recorded date, and later visits counted from it use that date.
34  - Branch points decided at a point (cohort, eligibility, arm, sub-study) are in facts["choices"][branch] once
35    recorded; visits that depend on a decision not recorded yet are "waiting" for it. Things that can happen at any time
36    (withdrawal, pregnancy, an adverse event) appear in facts["choices"] with their date once they happen; until then
37    they have not happened. An option that ends participation cancels the visits after its date, except those it keeps
38    or adds.
39  
40  THE RECORD (facts)
41  {"asOf": "YYYY-MM-DD",
42   "visits":  {"V03": [{"n": 1, "date": "YYYY-MM-DD", "time": "HH:MM" or null, "status": "done", "answers": {}}]},
43   "choices": {"B01": {"option": "o1"}, "B07": {"option": "o1", "date": "YYYY-MM-DD", "answers": {}}},
44   "events":  {"E11": [{"date": "YYYY-MM-DD", "answers": {}}]},
45   "answers": {}}
46  Any key may be missing or empty.
47  
48  THE RESULT
49  {"visits": [{"visit": "V05", "n": 1, "status": "done|planned|waiting|cancelled|not_applicable",
50               "date": "YYYY-MM-DD" or null, "earliest": ... or null, "latest": ... or null, "time": "HH:MM" or null,
51               "waiting": "what it needs" or null, "because": "the rule in a few words, with the page"}],
52   "ended": null or {"date": "YYYY-MM-DD", "why": "..."},
53   "notes": ["anything a reviewer should know"]}
54  - List every visit on this participant's route as far as it is known; each occurrence of a repeating visit is its own
55    entry (n = 1, 2, ...). Leave out visits of other routes (or give them status "not_applicable").
56  - A visit no longer happening because of something recorded is "cancelled" and says why in "because".
57  
58  TASKS (the last message names one)
59  WRITE: the visit map and the test cases (records, and what must come out) are given. Reply with the whole program in
60   one ```python block and nothing else.
61  FIX: your program and the cases it failed are given. Reply with the whole corrected program in one ```python block
62   and nothing else.
63  """
```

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

`app/protocol_v3/schedule/requests.py` lines 66–69

```python
66  def instructions(version: str = INSTRUCTIONS_VERSION) -> str:
67      if version not in VERSIONS:
68          raise ValueError(f"unknown instructions version {version!r}; known: {', '.join(VERSIONS)}")
69      return COMMON
```

`app/protocol_v3/schedule/requests.py` lines 72–74

```python
72  def prefix(markdown: str, version: str = INSTRUCTIONS_VERSION) -> list[dict[str, Any]]:
73      return [{"role": "developer", "content": instructions(version)},
74              {"role": "user", "content": "PROTOCOL\n" + markdown}]
```

The two cached messages: these instructions and the whole protocol.

### The visit map in the form the AI needs

`app/protocol_v3/schedule/requests.py` lines 77–82

```python
77  def _v(field: Any) -> Any:
78      if isinstance(field, dict):
79          if field.get("s") == "stated":
80              return field.get("v")
81          return f"({field.get('s')}{': ' + str(field.get('v')) if field.get('v') else ''})"
82      return field
```

A field's value when stated, or its state in brackets ("(not_specified)").

`app/protocol_v3/schedule/requests.py` lines 85–88

```python
85  def _page(item: dict[str, Any], evidence: dict[str, Any]) -> Any:
86      ev = item.get("ev") or {}
87      primary = ev.get("primary") if isinstance(ev, dict) else None
88      return (evidence.get(primary) or {}).get("page") if primary else None
```

The page of an item's main quote.

`app/protocol_v3/schedule/requests.py` lines 91–125

```python
 91  def map_for_program(vmap: dict[str, Any]) -> dict[str, Any]:
 92      """The visit map without its evidence store and bookkeeping: what the program needs, with page numbers."""
 93      evidence = vmap.get("evidence") or {}
 94  
 95      def keep(d: dict[str, Any]) -> dict[str, Any]:
 96          return {k: v for k, v in d.items() if v not in (None, "", [], {})}
 97  
 98      def active(kind: str) -> dict[str, Any]:
 99          return {k: v for k, v in (vmap.get(kind) or {}).items() if not v.get("removed")}
100  
101      visits = [keep({"id": vid, "name": v.get("name"), "aliases": v.get("aliases"), "label": v.get("label"),
102                      "seq": v.get("seq"), "forEveryone": v.get("forEveryone"), "entry": v.get("entry"), "end": v.get("end"),
103                      "timing": {k: _v(f) for k, f in (v.get("timing") or {}).items() if k != "more"} or None,
104                      "timingMore": (v.get("timing") or {}).get("more"), "mode": _v(v.get("mode")),
105                      "activities": [a.get("name") + (f" (if {a['if']})" if a.get("if") else "") for a in v.get("activities") or []],
106                      "unresolved": v.get("unresolved"), "more": v.get("more"), "page": _page(v, evidence)})
107                for vid, v in active("visits").items()]
108      events = [keep({"id": eid, "name": e.get("name"), "label": e.get("label"), "canHappen": e.get("canHappen"),
109                      "recorded": e.get("recorded"), "page": _page(e, evidence)}) for eid, e in active("events").items()]
110      branches = [keep({"id": bid, "name": b.get("name"), "decided": b.get("decided"), "exclusive": b.get("exclusive"),
111                        "options": [keep({k: o.get(k) for k in ("id", "label", "if", "requires", "requiresAny", "then")})
112                                    for o in b.get("options") or []],
113                        "otherwise": keep({k: b["otherwise"].get(k) for k in ("label", "then")})
114                        if isinstance(b.get("otherwise"), dict) else None, "page": _page(b, evidence)})
115                  for bid, b in active("branches").items()]
116      links = [keep({"id": lid, "name": l.get("name"), "from": l.get("from"), "to": l.get("to"), "changes": l.get("changes"),
117                     "rule": l.get("rule"), "plain": l.get("plain"), "numbers": l.get("numbers"), "if": l.get("if"),
118                     "more": l.get("more"), "page": _page(l, evidence)}) for lid, l in active("links").items()]
119      paths = [keep({"id": p["id"], "visits": p["visits"], "decisions": [c.get("label") or c["option"] for c in p.get("choices") or []],
120                     "end": p.get("end"), "canAlsoHappen": p.get("overlays")}) for p in vmap.get("paths") or []]
121      open_items = [p["message"] for p in vmap.get("problems") or [] if p.get("level") in ("blocking", "review")]
122      return {"visits": sorted(visits, key=lambda v: (v.get("seq") if isinstance(v.get("seq"), (int, float)) else 1e9, v["id"])),
123              "events": events, "branches": branches, "links": links, "paths": paths,
124              "overlays": vmap.get("overlays") or [], "unplaced": [u.get("text") for u in vmap.get("unplaced") or []],
125              "openItems": open_items[:80]}
```

**What it does:** the visit map without its big evidence store and its bookkeeping (sections, provenance), keeping
what the program needs: visits (with timing, activities, unresolved points and page), events, branches with their
options, links, paths with their decisions and ends, overlays, unplaced findings, and the open items (blocking and
review messages, at most 80) so the AI knows what is still unclear. Empty fields are left out.

`app/protocol_v3/schedule/requests.py` lines 128–129

```python
128  def _j(value: Any) -> str:
129      return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
```

JSON on one line with no spaces.

`app/protocol_v3/schedule/requests.py` lines 132–134

```python
132  def task_write(program_map: dict[str, Any], cases: list[dict[str, Any]]) -> str:
133      return "\n\n".join(["TASK: WRITE", "VISIT MAP:\n" + _j(program_map),
134                          "TEST CASES (record, and what must come out):\n" + "\n".join(_j(c) for c in cases)])
```

The WRITE task: the map, then the cases, one per line.

`app/protocol_v3/schedule/requests.py` lines 137–141

```python
137  def task_fix(program_map: dict[str, Any], cases: list[dict[str, Any]], code: str | None, failures: list[str]) -> str:
138      return "\n\n".join(["TASK: FIX", "VISIT MAP:\n" + _j(program_map),
139                          "TEST CASES (record, and what must come out):\n" + "\n".join(_j(c) for c in cases),
140                          "YOUR PROGRAM:\n```python\n" + (code or "(no program was found in your reply)") + "```",
141                          f"FAILED ({len(failures)}):\n" + "\n".join(f"- {f}" for f in failures)])
```

The FIX task: the map, the cases, the AI's last program, and the list of failures in plain sentences.

## The program and how it runs — `app/protocol_v3/schedule/program.py`

`app/protocol_v3/schedule/program.py` lines 1–22

```python
 1  """A protocol's schedule program: taking it out of the AI's reply, and running it on one participant's record.
 2  
 3  The program is one Python function, ``compute(facts, this)``: ``facts`` is the participant's record, ``this`` is
 4  empty. It runs in the existing sandbox (``app/flowmap/sandbox.py``: checked source, separate process, standard
 5  library datetime/calendar/math only, time limit), because it is code an AI wrote from an uploaded PDF and it runs on
 6  the server. Its result must have the shape below; ``result_problems`` says what is wrong with one that does not.
 7  
 8  Record (``facts``)::
 9  
10      {"asOf": "2027-03-01",
11       "visits":  {"V03": [{"n": 1, "date": "2027-01-04", "time": "09:00", "status": "done", "answers": {...}}]},
12       "choices": {"B01": {"option": "o1"}, "B07": {"option": "o1", "date": "2027-06-10", "answers": {...}}},
13       "events":  {"E11": [{"date": "2027-06-10", "answers": {...}}]},
14       "answers": {...}}
15  
16  Result::
17  
18      {"visits": [{"visit": "V05", "n": 1, "status": "planned", "date": "2027-01-18", "earliest": null,
19                   "latest": null, "time": null, "waiting": null, "because": "Day 0 + 14 days (p27)"}],
20       "ended": null or {"date": "...", "why": "..."},
21       "notes": []}
22  """
```

The record and the result, in full. A visit's `status` is one of: `done` (recorded), `planned` (date worked out),
`waiting` (date not known yet; says what it needs), `cancelled` (no longer happens; says why), `not_applicable`.

`app/protocol_v3/schedule/program.py` lines 24–29

```python
24  from __future__ import annotations
25  
26  import re
27  from typing import Any
28  
29  from ...flowmap import sandbox
```

`app/protocol_v3/schedule/program.py` lines 31–32

```python
31  #: A whole protocol's schedule is longer than a single code tool.
32  MAX_PROGRAM = 150_000
```

A whole protocol's program may be up to 150,000 characters (a single code tool in the flow map was limited to 20,000).

`app/protocol_v3/schedule/program.py` lines 33–33

```python
33  STATUSES = {"done", "planned", "waiting", "cancelled", "not_applicable"}
```

`app/protocol_v3/schedule/program.py` lines 34–34

```python
34  LIVE = {"done", "planned", "waiting"}
```

`LIVE`: the statuses that mean "on the participant's schedule" (done, planned, waiting).

`app/protocol_v3/schedule/program.py` lines 37–44

```python
37  def extract(text: str | None) -> str | None:
38      """The program in a reply: the first ```python block, or the whole reply when it is bare code."""
39      if not text:
40          return None
41      block = re.search(r"```(?:python|py)?\s*\n(.*?)```", text, re.S)
42      if block:
43          return block.group(1).strip() + "\n"
44      return text.strip() + "\n" if "def compute" in text else None
```

**What it does:** takes the program out of the AI's reply: the first ```python block, or the whole reply when it is
bare code with `def compute`. No code: `None`.

`app/protocol_v3/schedule/program.py` lines 47–50

```python
47  def source_problems(code: str | None) -> list[str]:
48      if not code:
49          return ["The reply had no ```python block with the program."]
50      return sandbox.validate(code, MAX_PROGRAM)
```

Why the program may not run: no code, or what the sandbox's check refuses (Part 13).

`app/protocol_v3/schedule/program.py` lines 53–55

```python
53  def run(code: str, record: dict[str, Any]) -> dict[str, Any]:
54      """{"ok": True, "value": result} or {"ok": False, "error": ...}; never raises."""
55      return sandbox.run(code, record, {}, MAX_PROGRAM)
```

Runs the program on one record in the sandbox. Never raises: an error comes back as `{"ok": False, "error": ...}`.

`app/protocol_v3/schedule/program.py` lines 58–74

```python
58  def result_problems(value: Any) -> list[str]:
59      if not isinstance(value, dict) or not isinstance(value.get("visits"), list):
60          return ['the result must be {"visits": [...], "ended": ..., "notes": [...]}']
61      problems = []
62      for i, entry in enumerate(value["visits"]):
63          if not isinstance(entry, dict) or not isinstance(entry.get("visit"), str):
64              problems.append(f"visits[{i}] must be an object with a visit id")
65              continue
66          if entry.get("status") not in STATUSES:
67              problems.append(f"visits[{i}] ({entry.get('visit')}): status must be one of {sorted(STATUSES)}")
68          if entry.get("status") == "waiting" and not entry.get("waiting"):
69              problems.append(f"visits[{i}] ({entry.get('visit')}): a waiting visit must say what it waits for")
70          for key in ("date", "earliest", "latest"):
71              day = entry.get(key)
72              if day is not None and not (isinstance(day, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", day[:10])):
73                  problems.append(f"visits[{i}] ({entry.get('visit')}): {key} must be YYYY-MM-DD or null")
74      return problems[:20]
```

**What it does:** checks the result has the agreed shape: a `visits` list; each entry with a visit id and a known
status; a waiting entry must say what it waits for; dates as YYYY-MM-DD. At most 20 problems.

`app/protocol_v3/schedule/program.py` lines 77–80

```python
77  def live_entries(value: dict[str, Any], visit: str) -> list[dict[str, Any]]:
78      """The entries of a visit that is on the participant's schedule (not cancelled or not applicable)."""
79      return [e for e in value.get("visits") or [] if isinstance(e, dict) and e.get("visit") == visit
80              and e.get("status") in LIVE]
```

The entries of one visit that are on the schedule (status done, planned or waiting).

## Checking the program on every case — `app/protocol_v3/schedule/checks.py`

`app/protocol_v3/schedule/checks.py` lines 1–1

```python
1  """Run a schedule program on every case and say, in plain words, what does not match."""
```

`app/protocol_v3/schedule/checks.py` lines 3–7

```python
3  from __future__ import annotations
4  
5  from typing import Any
6  
7  from . import program as prog
```

`app/protocol_v3/schedule/checks.py` lines 10–42

```python
10  def check_case(code: str, case: dict[str, Any], names: dict[str, str]) -> tuple[list[str], dict[str, Any] | None]:
11      """(failures, the program's result) for one case."""
12      label = f"Case {case['id']} ({case['about']})"
13      ran = prog.run(code, case["record"])
14      if not ran.get("ok"):
15          return [f"{label}: the program failed: {ran.get('error')}"], None
16      value = ran["value"]
17      shape = prog.result_problems(value)
18      if shape:
19          return [f"{label}: {p}" for p in shape], value
20      failures: list[str] = []
21      for vid, want in case["expect"]["present"].items():
22          name = f"{vid} ({names.get(vid, '?')})"
23          entries = prog.live_entries(value, vid)
24          if not entries:
25              failures.append(f"{label}: {name} must be on this schedule ({want['why']}) but is missing, cancelled or "
26                              "not applicable.")
27              continue
28          if want.get("dates"):
29              got = sorted(e.get("date") for e in entries if e.get("date"))
30              missing = [d for d in want["dates"] if d not in got]
31              if missing:
32                  waiting = [e.get("waiting") for e in entries if e.get("status") == "waiting"]
33                  failures.append(f"{label}: {name} must be on {', '.join(missing)} ({want['why']}); the program gives "
34                                  f"{', '.join(got) or 'no date'}" + (f" and says it waits for: {waiting[0]}" if waiting else "")
35                                  + ".")
36      for vid in case["expect"]["absent"]:
37          entries = prog.live_entries(value, vid)
38          if entries:
39              failures.append(f"{label}: {vid} ({names.get(vid, '?')}) must not be on this schedule (another route, or "
40                              f"ended by what was recorded) but is listed as {entries[0].get('status')}"
41                              f"{' on ' + str(entries[0].get('date')) if entries[0].get('date') else ''}.")
42      return failures, value
```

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

`app/protocol_v3/schedule/checks.py` lines 45–58

```python
45  def check_all(code: str | None, cases: list[dict[str, Any]], names: dict[str, str]) -> dict[str, Any]:
46      problems = prog.source_problems(code)
47      if problems:
48          return {"passed": 0, "of": len(cases), "failures": [f"The program cannot run: {p}" for p in problems],
49                  "results": {}}
50      failures: list[str] = []
51      results: dict[str, Any] = {}
52      passed = 0
53      for case in cases:
54          case_failures, value = check_case(code, case, names)  # type: ignore[arg-type]
55          results[case["id"]] = {"passed": not case_failures, "failures": case_failures, "result": value}
56          failures += case_failures
57          passed += not case_failures
58      return {"passed": passed, "of": len(cases), "failures": failures, "results": results}
```

**What it does:** first checks the program may run at all (`source_problems`). Then runs every case and returns how
many passed, every failure (these go back to the AI in FIX), and each case's result (saved in `cases.json`).

# Part 12. Running step 3, and the command line

## The run — `app/protocol_v3/schedule/run.py`

`app/protocol_v3/schedule/run.py` lines 1–12

```python
 1  """Step 3: a protocol's schedule program, written by the AI from the step-2b visit map, accepted when it passes every
 2  case made from that map.
 3  
 4  Order: cases (program, from visits.json) -> WRITE (one call) -> run every case -> FIX with the failures, at most
 5  ``max_rounds`` times -> save. Each request carries the complete protocol as a cached prefix and the visit map, the
 6  cases and (for FIX) the program and its failures as the task. Every call is saved under calls/ and reused on a later
 7  run with the same request, so ``--no-calls`` rebuilds the result for free. The client, cache keys and cost accounting
 8  are the condition list's.
 9  
10  Output (<step-1>/schedule): schedule.py (the program), cases.json (every case with the program's result), report.json
11  and report.md (cases passed, rounds, failures left, conditions exercised), plan.json, calls/.
12  """
```

The loop: make the cases → WRITE → run every case → FIX with the failures, at most 3 times → save.

`app/protocol_v3/schedule/run.py` lines 14–30

```python
14  from __future__ import annotations
15  
16  from dataclasses import dataclass
17  import json
18  from pathlib import Path
19  import threading
20  import time
21  from typing import Any, Callable
22  
23  from ..conditions import requests as crq
24  from ..conditions import usage as us
25  from ..conditions.client import CallError
26  from ..conditions.run import Run, Settings, StopRun, token_counter
27  from . import cases as case_mod
28  from . import checks
29  from . import program as prog
30  from . import requests as srq
```

`app/protocol_v3/schedule/run.py` lines 33–39

```python
33  @dataclass
34  class ScheduleSettings(Settings):
35      instructions: str = srq.INSTRUCTIONS_VERSION
36      max_rounds: int = 3
37      #: Not measured yet: the first live run's usage report gives the real sizes.
38      est_program_tokens: int = 12_000
39      max_failures_sent: int = 60
```

**The settings:** instructions `sp-1`; `max_rounds = 3` (at most 3 FIX calls after the first program); a guessed
program size of 12,000 tokens (for the estimate only); at most 60 failures sent back in one FIX (a very broken program
could otherwise make a huge request).

`app/protocol_v3/schedule/run.py` lines 42–42

```python
42  class ScheduleRun(Run):
```

`app/protocol_v3/schedule/run.py` lines 43–66

```python
43      def __init__(self, step1: Path, out: Path, client: Any, settings: ScheduleSettings,
44                   visits_path: Path | None = None, log: Callable[[str], None] = print):
45          self.step1, self.out, self.client, self.s, self.log = Path(step1), Path(out), client, settings, log
46          self.markdown = (self.step1 / "protocol.md").read_text(encoding="utf-8")
47          self.visits_path = Path(visits_path) if visits_path else self.step1 / "visits" / "visits.json"
48          if not self.visits_path.is_file():
49              raise StopRun(f"No visit map at {self.visits_path}: build it first (python -m app.protocol_v3.visits).")
50          self.vmap = json.loads(self.visits_path.read_text(encoding="utf-8"))
51          if not (self.vmap.get("run") or {}).get("callsComplete", True):
52              raise StopRun("The visit map is unfinished (some of its calls failed); finish it first.")
53          self.prefix = srq.prefix(self.markdown, settings.instructions)
54          self.prefix_sha = crq.prefix_sha(self.prefix)
55          self.instructions_id = settings.instructions
56          self.count, self.counter_name = token_counter()
57          self.usage_records: list[dict[str, Any]] = []
58          self._lock = threading.Lock()
59          self._next_start = 0.0
60          self.halted: CallError | None = None
61          self.failures: list[dict[str, Any]] = []
62          self.no_calls = False
63          self.program_map = srq.map_for_program(self.vmap)
64          self.cases = case_mod.build_cases(self.vmap)
65          self.names = {vid: v.get("name") or "" for vid, v in (self.vmap.get("visits") or {}).items()}
66          (self.out / "calls").mkdir(parents=True, exist_ok=True)
```

**What it does:** loads the protocol and the visit map, and makes the cases.

**Line by line:**
- `if not self.visits_path.is_file(): raise StopRun(...)`: no visit map, no schedule program.
- `if not ... callsComplete`: a visit map whose calls failed is unfinished; the stage stops.
- The prefix and the fields the shared `Run.call` needs (as in Part 8).
- `self.program_map = srq.map_for_program(self.vmap)`: the map in the form the AI gets (Part 11).
- `self.cases = case_mod.build_cases(self.vmap)`: **the cases, made once by the program.**
- `self.names`: each visit's name, for readable failure messages.

`app/protocol_v3/schedule/run.py` lines 68–97

```python
68      # ------------------------------------------------------------------------------------------------
69      def plan(self) -> dict[str, Any]:
70          prefix_tokens = self.count(self.prefix[0]["content"]) + self.count(self.prefix[1]["content"])
71          write = self.count(srq.task_write(self.program_map, self.cases))
72          fix = write + self.s.est_program_tokens + 3_000
73          calls = [{"stage": "write", "task": write, "input": prefix_tokens + write, "output": self.s.est_program_tokens}]
74          calls += [{"stage": "fix", "task": fix, "input": prefix_tokens + fix, "output": self.s.est_program_tokens}
75                    for _ in range(min(2, self.s.max_rounds))]
76          table = us.prices()["models"].get(self.s.model)
77          explicit = self.s.cache_mode == "explicit"
78          total = {"calls": len(calls), "inputTokens": sum(c["input"] for c in calls),
79                   "cacheWriteTokens": prefix_tokens + (0 if explicit else sum(c["task"] for c in calls)),
80                   "cachedTokens": prefix_tokens * (len(calls) - 1),
81                   "uncachedTokens": sum(c["task"] for c in calls) if explicit else 0,
82                   "outputTokens": sum(c["output"] for c in calls)}
83          cost = None
84          if table:
85              long_tier = max(c["input"] for c in calls) > table["long_context_above"]
86              tier, rates = us.plan_rates(self.s.model, long=long_tier)
87              rates = rates or table["long" if long_tier else "standard"]
88              write_rate = rates["cache_write_12h" if self.s.cache_ttl == "12h" else "cache_write_30m"]
89              cost = {"cacheWrite": round(total["cacheWriteTokens"] * write_rate / 1e6, 4),
90                      "cached": round(total["cachedTokens"] * rates["cached_input"] / 1e6, 4),
91                      "uncached": round(total["uncachedTokens"] * rates["input"] / 1e6, 4),
92                      "output": round(total["outputTokens"] * rates["output"] / 1e6, 4), "tier": tier}
93              cost["total"] = round(sum(v for k, v in cost.items() if k != "tier"), 4)
94          return {"tokenCounter": self.counter_name, "prefixTokens": prefix_tokens, "cases": len(self.cases),
95                  "totals": total, "cost": cost, "calls": calls,
96                  "assumptions": {"programTokens": self.s.est_program_tokens, "fixRounds": "2 of at most "
97                                  f"{self.s.max_rounds}", "note": "sizes are not measured yet"}}
```

**What it does:** the cost estimate with no call: one WRITE and two FIX calls (each FIX also carries the program and
the failures). The prefix is written to the cache once and read by the later calls.

`app/protocol_v3/schedule/run.py` lines 99–129

```python
 99      # ------------------------------------------------------------------------------------------------
100      def execute(self) -> dict[str, Any]:
101          started = time.strftime("%Y-%m-%dT%H:%M:%S")
102          self.check_size()
103          plan = self.plan()
104          (self.out / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
105          self.log(f"{len(self.cases)} cases; estimate {plan['totals']['calls']} calls, "
106                   f"{(plan['cost'] or {}).get('total', 'unknown')} USD")
107          code: str | None = None
108          check: dict[str, Any] = {"passed": 0, "of": len(self.cases), "failures": ["no program yet"], "results": {}}
109          rounds: list[dict[str, Any]] = []
110          for attempt in range(self.s.max_rounds + 1):
111              stage = "write" if attempt == 0 else "fix"
112              task = srq.task_write(self.program_map, self.cases) if attempt == 0 else \
113                  srq.task_fix(self.program_map, self.cases, code, check["failures"][:self.s.max_failures_sent])
114              try:
115                  _, reply = self.call(stage, "all", attempt, task)
116              except CallError as error:
117                  rounds.append({"round": attempt, "stage": stage, "failed": f"{error.code}: {error}"})
118                  break
119              if reply.get("status") != "complete":
120                  rounds.append({"round": attempt, "stage": stage, "failed": f"reply {reply.get('status')}"})
121                  break
122              code = prog.extract(reply.get("text")) or code
123              check = checks.check_all(prog.extract(reply.get("text")), self.cases, self.names)
124              rounds.append({"round": attempt, "stage": stage, "passed": check["passed"], "of": check["of"],
125                             "failures": len(check["failures"])})
126              self.log(f"  {stage} {attempt}: {check['passed']}/{check['of']} cases pass")
127              if not check["failures"]:
128                  break
129          return self._write(code, check, rounds, plan, started)
```

**What it does:** the loop.

**Line by line:**
- `for attempt in range(self.s.max_rounds + 1)`: attempt 0 is WRITE, attempts 1 to 3 are FIX.
- `task = srq.task_write(...) if attempt == 0 else srq.task_fix(..., code, check["failures"][:60])`.
- `_, reply = self.call(stage, "all", attempt, task)`: one call, saved as `write.all.0.json`, `fix.all.1.json` and so
  on (so `--no-calls` gives the same result for free). A call error (no credit) stops the loop.
- `code = prog.extract(reply.get("text")) or code`: the new program (if the reply had none, the last one is kept).
- `check = checks.check_all(...)`: run every case.
- `if not check["failures"]: break`: **every case passes, so it is done.**

`app/protocol_v3/schedule/run.py` lines 131–157

```python
131      def _write(self, code, check, rounds, plan, started) -> dict[str, Any]:
132          summary = us.summarize(self.usage_records, self.s.hit_rate_floor)
133          saved = []
134          for path in sorted((self.out / "calls").glob("*.json")):
135              reply = (json.loads(path.read_text(encoding="utf-8")).get("reply") or {})
136              counts = us.normalize(reply.get("usage"))
137              saved.append({"key": path.stem, "stage": path.stem.split(".")[0], "usage": counts, "reused": False,
138                            "status": reply.get("status"),
139                            "cost": us.cost(self.s.model, counts, self.s.cache_ttl, tier=us.tier_of(reply))})
140          calls_ok = not self.failures and not any(r.get("failed") for r in rounds)
141          complete = calls_ok and not check["failures"]
142          cover = case_mod.coverage(self.vmap, self.cases)
143          report = {"scheduleVersion": "1.0", "instructions": self.instructions_id, "model": self.s.model,
144                    "started": started, "finished": time.strftime("%Y-%m-%dT%H:%M:%S"),
145                    "visitMap": str(self.visits_path), "complete": complete, "callsComplete": calls_ok,
146                    "cases": {"passed": check["passed"], "of": check["of"]}, "rounds": rounds,
147                    "failuresLeft": check["failures"], "conditions": cover,
148                    "visitMapOpenItems": (self.vmap.get("counts") or {}).get("blocking"),
149                    "usage": {"estimated": plan, "actual": us.summarize(saved, self.s.hit_rate_floor),
150                              "thisInvocation": summary}, "failedCalls": self.failures}
151          if code:
152              (self.out / "schedule.py").write_text(code, encoding="utf-8")
153          cases_out = [{**c, "outcome": check["results"].get(c["id"])} for c in self.cases]
154          (self.out / "cases.json").write_text(json.dumps(cases_out, ensure_ascii=False, indent=1), encoding="utf-8")
155          (self.out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
156          (self.out / "report.md").write_text(report_markdown(report, cases_out, self.names), encoding="utf-8")
157          return {**report, "out": str(self.out)}
```

**What it does:** saves the results:
- `schedule.py`: the program itself;
- `cases.json`: every case with the program's result;
- `report.json` and `report.md`: complete or not, cases passed, each round, the failures left, which conditions the
  cases exercise, the visit map's open items, and the estimated and actual cost.
**Complete** means every call worked and every case passed.

`app/protocol_v3/schedule/run.py` lines 160–184

```python
160  def report_markdown(report: dict[str, Any], cases: list[dict[str, Any]], names: dict[str, str]) -> str:
161      lines = ["# Schedule program", "",
162               f"**{'Complete' if report['complete'] else 'Not complete'}:** {report['cases']['passed']} of "
163               f"{report['cases']['of']} cases pass. Model {report['model']}, instructions {report['instructions']}.", "",
164               "| Round | Stage | Cases passing | Failures |", "|---|---|---|---|"]
165      for r in report["rounds"]:
166          lines.append(f"| {r['round']} | {r['stage']} | {r.get('passed', '—')}/{r.get('of', '—')} | "
167                       f"{r.get('failures', r.get('failed'))} |")
168      if report["failuresLeft"]:
169          lines += ["", "## Failures left", ""] + [f"- {f}" for f in report["failuresLeft"][:100]]
170      cover = report["conditions"]
171      lines += ["", "## Conditions", "",
172                f"{len(cover['exercised'])} conditions are exercised by the cases; not exercised: "
173                f"{', '.join(cover['notExercised']) or 'none'}; on links or activities only (they change what is done, "
174                f"not dates): {len(cover['onlyOnLinksOrActivities'])}."]
175      first = next((c for c in cases if c["id"].startswith("path-") and (c.get("outcome") or {}).get("result")), None)
176      if first:
177          lines += ["", f"## Example: {first['about']}", "", "| Visit | n | Status | Date | Window | Waiting for | Because |",
178                    "|---|---|---|---|---|---|---|"]
179          for e in first["outcome"]["result"].get("visits") or []:
180              window = f"{e.get('earliest') or ''}–{e.get('latest') or ''}" if e.get("earliest") or e.get("latest") else ""
181              lines.append(f"| {e.get('visit')} {names.get(e.get('visit'), '')} | {e.get('n', '')} | {e.get('status')} | "
182                           f"{e.get('date') or ''} | {window} | {e.get('waiting') or ''} | "
183                           f"{str(e.get('because') or '').replace('|', '/')} |")
184      return "\n".join(lines) + "\n"
```

**What it does:** the readable report: a table of rounds (cases passing after each), the failures left, the
conditions exercised, and, as an example, the program's full schedule for the first path case (each visit, status,
date, window, what it waits for, and why).

`app/protocol_v3/schedule/run.py` lines 187–194

```python
187  def dates_for(schedule_dir: Path, record: dict[str, Any]) -> dict[str, Any]:
188      """One participant's dates from a protocol's saved schedule program."""
189      code = (Path(schedule_dir) / "schedule.py").read_text(encoding="utf-8")
190      ran = prog.run(code, record)
191      if not ran.get("ok"):
192          return {"ok": False, "error": ran.get("error")}
193      problems = prog.result_problems(ran["value"])
194      return {"ok": not problems, "problems": problems, "result": ran["value"]}
```

**What it does:** **one participant's dates.** It reads the saved `schedule.py`, runs it on the participant's record in
the sandbox, and checks the result's shape. This is how the app would get a patient's schedule: recomputed from the
record every time.

## The command line — `app/protocol_v3/schedule/__main__.py`

`app/protocol_v3/schedule/__main__.py` lines 1–9

```python
1  """python -m app.protocol_v3.schedule <step-1 folder> [--out <folder>] [--plan | --no-calls] [--record <record.json>]
2  
3  Writes a protocol's schedule program from its visit map (<step-1>/visits/visits.json) and checks it on every case made
4  from that map, fixing it up to --rounds times. Writes to <out> (default <step-1>/schedule): schedule.py, cases.json,
5  report.json, report.md, plan.json, calls/.
6  
7  --plan prints the estimate with no call; --no-calls rebuilds from saved replies; --record runs the saved program on one
8  participant's record and prints their dates (no AI).
9  """
```

`app/protocol_v3/schedule/__main__.py` lines 11–20

```python
11  from __future__ import annotations
12  
13  import argparse
14  import json
15  from pathlib import Path
16  import sys
17  
18  from ..conditions.run import StopRun
19  from . import requests as srq
20  from .run import ScheduleRun, ScheduleSettings, dates_for
```

`app/protocol_v3/schedule/__main__.py` lines 22–22

```python
22  BACKEND = Path(__file__).resolve().parents[3]
```

`app/protocol_v3/schedule/__main__.py` lines 25–85

```python
25  def main(argv: list[str] | None = None, client=None) -> int:
26      parser = argparse.ArgumentParser(prog="python -m app.protocol_v3.schedule", description=__doc__,
27                                       formatter_class=argparse.RawDescriptionHelpFormatter)
28      parser.add_argument("step1", type=Path)
29      parser.add_argument("--out", type=Path)
30      parser.add_argument("--visits", type=Path, help="the visit map (default <step-1>/visits/visits.json)")
31      parser.add_argument("--plan", action="store_true")
32      parser.add_argument("--no-calls", action="store_true")
33      parser.add_argument("--record", type=Path, help="a participant record: print their dates from the saved program")
34      parser.add_argument("--rounds", type=int, default=3, help="fix rounds after the first program (default 3)")
35      parser.add_argument("--model")
36      parser.add_argument("--reasoning-effort", default="medium")
37      parser.add_argument("--cache-ttl", choices=["30m", "12h"], default="12h")
38      parser.add_argument("--cache-mode", choices=["explicit", "implicit"], default="explicit")
39      parser.add_argument("--instructions", choices=list(srq.VERSIONS), default=srq.INSTRUCTIONS_VERSION)
40      args = parser.parse_args(argv)
41      out = args.out or (args.step1 / "schedule")
42  
43      if args.record:
44          result = dates_for(out, json.loads(args.record.read_text(encoding="utf-8")))
45          print(json.dumps(result, ensure_ascii=False, indent=1))
46          return 0 if result.get("ok") else 1
47  
48      try:
49          from dotenv import load_dotenv
50  
51          load_dotenv(BACKEND / ".env")
52      except ImportError:
53          pass
54      import os
55  
56      model = args.model or os.getenv("PROTOCOL_V3_MODEL") or os.getenv("KIT_EXTRACTION_MODEL") or "gpt-6-sol"
57      settings = ScheduleSettings(model=model, reasoning_effort=args.reasoning_effort or None, cache_ttl=args.cache_ttl,
58                                  cache_mode=args.cache_mode, instructions=args.instructions, max_rounds=args.rounds)
59      if client is None and not args.plan and not args.no_calls:
60          from ..conditions.client import ResponsesClient
61  
62          client = ResponsesClient(model=model, reasoning_effort=settings.reasoning_effort, cache_ttl=settings.cache_ttl,
63                                   cache_mode=settings.cache_mode, on_status=lambda m: print(f"  {m}"))
64      try:
65          run = ScheduleRun(args.step1, out, client, settings, visits_path=args.visits)
66          run.no_calls = args.no_calls
67          if args.plan:
68              run.check_size()
69              plan = run.plan()
70              (out / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
71              (out / "cases.json").write_text(json.dumps(run.cases, ensure_ascii=False, indent=1), encoding="utf-8")
72              print(f"Cases made from the visit map: {len(run.cases)}; planned calls {plan['totals']['calls']}; "
73                    f"estimated cost USD {(plan['cost'] or {}).get('total')} (sizes not measured yet)")
74              print(f"Wrote {out / 'plan.json'} and {out / 'cases.json'}")
75              return 0
76          result = run.execute()
77      except StopRun as error:
78          print(f"Stopped: {error}")
79          return 2
80      print(f"Cases passing: {result['cases']['passed']} of {result['cases']['of']}; "
81            f"{'COMPLETE' if result['complete'] else 'NOT COMPLETE'}")
82      for failure in result["failuresLeft"][:10]:
83          print(f"  - {failure}")
84      print(f"Wrote {result['out']}")
85      return 0
```

**What it does:** reads the options and does one of three things:
- **`--record record.json`:** no AI at all; runs the saved program on that record and prints the dates (`dates_for`).
- **`--plan`:** makes the cases and the estimate, writes `plan.json` and `cases.json`, and prints them. No call.
- **otherwise:** a real run (or `--no-calls` to rebuild from saved replies). It prints how many cases pass, whether it
  is complete, and up to 10 failures left.

`except StopRun`: no visit map, or an unfinished one, prints the reason and exits with 2.

`app/protocol_v3/schedule/__main__.py` lines 88–89

```python
88  if __name__ == "__main__":
89      sys.exit(main())
```

# Part 13. Where the AI-written program runs — `app/flowmap/sandbox.py`

The schedule program is code an AI wrote from a PDF someone uploaded, and it runs on the server, next to patient data.
So it runs in a **sandbox**: its source is checked first, and it runs in a separate, locked-down Python process with a
time limit. This file already existed for the flow map's "code tools". The only change for step 3 is an optional
`max_source` (a whole schedule program is longer than a code tool).

`app/flowmap/sandbox.py` lines 1–28

```python
 1  """Code tools (keyword creation step 5): a small Python function an AI writes when no keyword, combination or
 2  formula can express a protocol rule.
 3  
 4  A code tool is used only when ALL of these hold:
 5  1. `validate` accepts the source. The checks:
 6     - one `compute(facts, this)` function;
 7     - imports only from `datetime`, `calendar` and `math`;
 8     - no names or attributes starting with "_";
 9     - no eval/exec/open/getattr/globals and similar, no `global`/`nonlocal`;
10     - at most 20,000 characters.
11  2. Its tests pass. They must be written independently of the code (`testsWrittenBy: "independent"`), and there must
12     be at least 2.
13  3. It runs in a separate Python process:
14     - started with `-I -S` (isolated, no site packages);
15     - with only safe builtins;
16     - with JSON in and JSON out;
17     - with a time limit (`TIMEOUT_S`) and an output size limit.
18  
19  It never sees the database, files, the network or other participants: only the facts it declares (`reads`), passed as
20  JSON. The result is cached by (code, facts, this), so the same inputs always give the same answer.
21  
22  **Limits, stated plainly:**
23  - A Python-level sandbox is a strong safeguard, not a proof.
24  - Memory is not capped on Windows: there is no `resource` module. The time limit stops runaway work.
25  - In production, run the same runner inside an OS-level sandbox (a container with no network) as well.
26  - A tool that is AI-written stays limited to its protocol until a developer has reviewed it
27    (`developerReviewed: true`).
28  """
```

The checks, and the honest limits: a Python-level sandbox is a strong safeguard, not a proof; on Windows memory is not
capped; in production the same runner should also run inside an OS-level sandbox (a container with no network).

`app/flowmap/sandbox.py` lines 30–37

```python
30  from __future__ import annotations
31  
32  import ast
33  import hashlib
34  import json
35  import subprocess
36  import sys
37  from typing import Any
```

## What is allowed

`app/flowmap/sandbox.py` lines 39–39

```python
39  ALLOWED_MODULES = {"datetime", "calendar", "math"}
```

The only modules the code may import: `datetime`, `calendar`, `math`. Enough to count dates; nothing that reaches
files, the network or the system.

`app/flowmap/sandbox.py` lines 40–44

```python
40  FORBIDDEN_NAMES = {
41      "eval", "exec", "compile", "open", "__import__", "globals", "locals", "vars", "getattr", "setattr", "delattr",
42      "input", "breakpoint", "help", "exit", "quit", "memoryview", "object", "type", "super", "classmethod",
43      "staticmethod", "property", "dir", "id", "hash", "print", "bytearray", "bytes",
44  }
```

Names the code may not use: running other code (`eval`, `exec`, `compile`, `__import__`), reading the inside of
Python (`globals`, `getattr`, `type`, `object`…), input and output (`open`, `input`, `print`), and others.

`app/flowmap/sandbox.py` lines 45–45

```python
45  FORBIDDEN_ATTRS = {"format", "format_map"}  # str.format can reach attributes through its format string
```

`format` and `format_map` are forbidden too: a format string can reach an object's hidden attributes.

`app/flowmap/sandbox.py` lines 46–46

```python
46  MAX_SOURCE = 20_000
```

`app/flowmap/sandbox.py` lines 47–47

```python
47  TIMEOUT_S = 5
```

`app/flowmap/sandbox.py` lines 48–48

```python
48  MAX_OUTPUT = 1_000_000
```

The limits: 20,000 characters of code by default (the schedule program passes 150,000), 5 seconds per run, 1,000,000
characters of output.

## The small program that runs the code

`app/flowmap/sandbox.py` lines 50–84

```python
50  _RUNNER = r'''
51  import json, sys
52  import datetime as _dt, calendar as _cal, math as _math
53  _MODULES = {"datetime": _dt, "calendar": _cal, "math": _math}
54  
55  def _imp(name, globals=None, locals=None, fromlist=(), level=0):
56      if level != 0 or name not in _MODULES:
57          raise ImportError("only datetime, calendar and math may be imported")
58      return _MODULES[name]
59  
60  _SAFE = {n: __builtins__[n] if isinstance(__builtins__, dict) else getattr(__builtins__, n) for n in (
61      "abs", "all", "any", "bool", "dict", "divmod", "enumerate", "filter", "float", "frozenset", "int", "isinstance",
62      "len", "list", "map", "max", "min", "range", "reversed", "round", "set", "sorted", "str", "sum", "tuple", "zip",
63      "ValueError", "TypeError", "KeyError", "IndexError", "ZeroDivisionError", "Exception", "True", "False", "None")
64      if (isinstance(__builtins__, dict) and n in __builtins__) or hasattr(__builtins__, n)}
65  _SAFE["__import__"] = _imp
66  
67  def _plain(v):
68      if isinstance(v, (_dt.date, _dt.datetime)):
69          return v.isoformat()
70      if isinstance(v, (list, tuple)):
71          return [_plain(x) for x in v]
72      if isinstance(v, dict):
73          return {str(k): _plain(x) for k, x in v.items()}
74      return v
75  
76  payload = json.loads(sys.stdin.read())
77  ns = {"__builtins__": _SAFE}
78  try:
79      exec(compile(payload["code"], "<code tool>", "exec"), ns)
80      out = ns["compute"](payload["facts"], payload["this"])
81      sys.stdout.write(json.dumps({"ok": True, "value": _plain(out)}))
82  except Exception as exc:
83      sys.stdout.write(json.dumps({"ok": False, "error": type(exc).__name__ + ": " + str(exc)}))
84  '''
```

**What it does:** this text is a tiny Python program started in a **new process** for every run. It:
- `_imp`: replaces Python's import, so only `datetime`, `calendar` and `math` can be imported;
- `_SAFE`: builds the only built-in functions the code may use (len, min, max, sorted, dict, list, str and similar
  safe ones), with no `open`, no `eval`, nothing else;
- `payload = json.loads(sys.stdin.read())`: gets the code and the record as JSON on its input;
- `exec(compile(payload["code"], ...), ns)`: runs the code with only those safe built-ins;
- `out = ns["compute"](payload["facts"], payload["this"])`: calls `compute` with the record;
- `_plain(out)`: turns dates into text, so the result is plain JSON;
- writes `{"ok": True, "value": ...}` or `{"ok": False, "error": ...}` on its output.

`app/flowmap/sandbox.py` lines 86–86

```python
86  _CACHE: dict[str, dict] = {}
```

Results already worked out, by a fingerprint of (code, record). The same code on the same record gives the same
answer, so it is not run twice.

## Checking the code before it runs

`app/flowmap/sandbox.py` lines 89–125

```python
 89  def validate(code: Any, max_source: int = MAX_SOURCE) -> list[str]:
 90      """Reasons the source may not run; empty when it may. ``max_source``: a whole schedule program is longer than a
 91      code tool (2026-12-01); every other check is the same."""
 92      if not isinstance(code, str) or not code.strip():
 93          return ["the code is empty"]
 94      if len(code) > max_source:
 95          return [f"the code is longer than {max_source} characters"]
 96      try:
 97          tree = ast.parse(code)
 98      except SyntaxError as exc:
 99          return [f"syntax error: {exc.msg} (line {exc.lineno})"]
100      problems: list[str] = []
101      computes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "compute"]
102      if len(computes) != 1:
103          problems.append("define exactly one function: compute(facts, this)")
104      elif len(computes[0].args.args) != 2:
105          problems.append("compute must take two arguments: facts and this")
106      for node in tree.body:
107          if not isinstance(node, (ast.FunctionDef, ast.Import, ast.ImportFrom, ast.Assign, ast.Expr)):
108              problems.append(f"line {node.lineno}: only imports, constants and functions may be at the top level")
109      for node in ast.walk(tree):
110          if isinstance(node, ast.Import):
111              for alias in node.names:
112                  if alias.name not in ALLOWED_MODULES:
113                      problems.append(f"line {node.lineno}: import of {alias.name!r} is not allowed")
114          elif isinstance(node, ast.ImportFrom):
115              if node.level != 0 or node.module not in ALLOWED_MODULES:
116                  problems.append(f"line {node.lineno}: import from {node.module!r} is not allowed")
117          elif isinstance(node, ast.Attribute) and (node.attr.startswith("_") or node.attr in FORBIDDEN_ATTRS):
118              problems.append(f"line {node.lineno}: attribute {node.attr!r} is not allowed")
119          elif isinstance(node, ast.Name) and (node.id in FORBIDDEN_NAMES or node.id.startswith("_")):
120              problems.append(f"line {node.lineno}: {node.id!r} is not allowed")
121          elif isinstance(node, (ast.Global, ast.Nonlocal)):
122              problems.append(f"line {node.lineno}: global/nonlocal are not allowed")
123          elif isinstance(node, (ast.AsyncFunctionDef, ast.Await, ast.Yield, ast.YieldFrom)):
124              problems.append(f"line {node.lineno}: async code and generators are not allowed")
125      return problems
```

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

`app/flowmap/sandbox.py` lines 128–152

```python
128  def run(code: str, facts: dict, this: dict | None = None, max_source: int = MAX_SOURCE) -> dict:
129      """{"ok": True, "value": ...} or {"ok": False, "error": ...}. Never raises."""
130      problems = validate(code, max_source)
131      if problems:
132          return {"ok": False, "error": "; ".join(problems)}
133      payload = json.dumps({"code": code, "facts": facts, "this": this or {}}, sort_keys=True, default=str)
134      key = hashlib.sha256(payload.encode("utf-8")).hexdigest()
135      if key in _CACHE:
136          return _CACHE[key]
137      try:
138          proc = subprocess.run([sys.executable, "-I", "-S", "-c", _RUNNER], input=payload, capture_output=True,
139                                text=True, timeout=TIMEOUT_S, encoding="utf-8")
140      except subprocess.TimeoutExpired:
141          result = {"ok": False, "error": f"the code took longer than {TIMEOUT_S} s"}
142      else:
143          out = proc.stdout or ""
144          if len(out) > MAX_OUTPUT:
145              result = {"ok": False, "error": "the code returned too much output"}
146          else:
147              try:
148                  result = json.loads(out)
149              except json.JSONDecodeError:
150                  result = {"ok": False, "error": (proc.stderr or "no output").strip()[-500:]}
151      _CACHE[key] = result
152      return result
```

**What it does:**
1. `validate(code, max_source)`: refused code never runs.
2. The cache: the same code and record give the saved answer.
3. `subprocess.run([sys.executable, "-I", "-S", "-c", _RUNNER], input=payload, timeout=TIMEOUT_S, ...)`: a new Python
   process. `-I` isolates it (no environment variables, no user site folder, no current folder on its path); `-S`
   skips the site packages. The code and the record go in as JSON; nothing else is shared.
4. Too slow: "the code took longer than 5 s". Too much output, or no readable output: an error with the last lines of
   its error output.
It never raises: every problem comes back as `{"ok": False, "error": ...}`.

`app/flowmap/sandbox.py` lines 155–169

```python
155  def run_tests(tool: dict) -> list[str]:
156      """Failures of a code tool's own tests; empty when all pass."""
157      tests = tool.get("tests") or []
158      failures: list[str] = []
159      if len(tests) < 2:
160          failures.append("a code tool needs at least 2 tests")
161      if tool.get("testsWrittenBy") != "independent":
162          failures.append('the tests must be written independently of the code (testsWrittenBy: "independent")')
163      for i, test in enumerate(tests, 1):
164          result = run(tool.get("code", ""), test.get("facts", {}), test.get("this"))
165          if not result.get("ok"):
166              failures.append(f"test {i}: {result.get('error')}")
167          elif result.get("value") != test.get("expect"):
168              failures.append(f"test {i}: expected {test.get('expect')!r}, got {result.get('value')!r}")
169      return failures
```

Used by the flow map's code tools, not by step 3: runs a code tool's own tests (at least 2, written independently).
Step 3 does not need it: its cases are made by the program from the visit map (Part 10).

# Appendix. What this file does not explain line by line

These files are used by the pipeline but were not written for it, or are large and unchanged. Their code is in
`docs/schedule-pipeline-code-2026-12-01.md` (all lines, numbered). One paragraph each:

- **`app/protocol_v3/__main__.py` and `parse.py` (step 1, pages):** opens the PDF (resetting cropped pages), keeps
  each physical page's own text exactly, adds LlamaParse's table layout and the text it reads in pictures and scanned
  pages (marked as LlamaParse's reading), and writes `pages.json` and `protocol.md` (the whole protocol with
  `<!-- Page N -->` markers, which is what every AI request carries). It checks every word of every page reached its
  page section, and stops before any AI call if not. LlamaParse's reply is saved in `llamaparse.json` and reused.
- **`app/protocol_v3/checks.py`:** text normalisation for quote checks: spaces, line breaks, hyphenated line ends,
  typographic quotes and dashes, table markup. Wording, numbers and order are never normalised away.
- **`app/protocol_v3/conditions/sections.py`:** finds headings from four sources (bold or large text, LlamaParse's
  headings, PDF bookmarks confirmed on their page, the printed contents page), keeps the ones whose numbering
  continues, and cuts sections of about 800 to 8,000 tokens. Every character belongs to exactly one section. The
  schedule table stays with its footnotes.
- **`app/protocol_v3/conditions/verify.py`:** `PageIndex` keeps every page's parts (PDF text, table, picture text) in
  normal form; `check` says whether a quote is in one part of one page, and fixes a wrong part, a wrong page or a
  quote over two pages. "..." may join at most 3 pieces of at least 4 words, so distant words cannot be stitched
  together.
- **`app/protocol_v3/conditions/client.py`:** the OpenAI client. It sends the messages with cache breakpoints after
  the shared blocks, asks for the Flex tier (half price, slower) and falls back to Standard when Flex is refused or
  busy, retries with waits (10, 30, 60, 120 s), and turns provider errors into codes (`no_credits`, `auth`,
  `cut_short`…). It records the tier each reply was billed at.
- **`app/protocol_v3/conditions/usage.py`:** reads the provider's token counts and works out the cost from
  `prices.json` (input, cached input, cache writes, output; Flex prices when billed at Flex).
- **The rest of `app/protocol_v3/conditions/run.py` and `requests.py`:** the condition list's own steps: EXTRACT per
  section, REVIEW per section (with one shared list of all condition titles), CONSOLIDATE (duplicates, links,
  conflicts), and its reports. The instructions ci-1 and ci-2 are kept word for word (their hashes are pinned in
  tests); ci-3 is the default.
- **`app/kit/pdf_input.py`:** kit's PDF reader. Used here: `open_pdf`, `schedule_tables`, `link_continued_tables`,
  `mark_word`, `table_marks`, `merge_letter_footnotes` (Part 4).
- **The older flow map (`app/flowmap/draw/`, `check.py`, `follow.py`, `timing.py`…):** stage 4 in the app today. It
  still runs beside the new step 3 and still draws from the condition list.

## The tests

All use a scripted AI (no network, no cost):
- `tests/test_protocol_v3_visits.py` (20): the table reader, the partial-PDF check, a whole stage 2b run, nothing
  dropped or renamed, rebuild with no calls, cached prefix and shared blocks, every check, merging, the condition list
  keeping unlisted values (ci-3), and the theory test (the answer key's own structure forms exactly its 9 paths).
- `tests/test_protocol_v3_schedule.py` (6): the cases, exact offsets only, a wrong program fixed until every case
  passes, the sandbox refusing `import os`, rebuild with no calls, one participant's dates.
- `tests/test_visit_path_score.py` (4): the scorer used to test a real run against the answer key.
- `tests/test_flowmap_pipeline.py`, `tests/test_flowmap_trial_routes.py`: the stages in the one-command pipeline and in
  Add Trial.
