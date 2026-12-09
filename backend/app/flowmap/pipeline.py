"""The whole pipeline in one command: protocol PDF → checked flow map → schedules for test participants.

    python -m app.flowmap.pipeline <protocol.pdf> --out <dir> [--live] [--no-llamaparse | --llamaparse-json <file>]
                                   [--participants <dir>]

The stages, each in its own folder and each resumable (a stage reuses every saved reply, so a rerun repeats nothing):
1. **pages** (`<out>/step1`): every PDF page kept exactly; LlamaParse adds table layout and picture text
   (`app.protocol_v3`, `--pages-only`).
2. **conditions** (`<out>/step1/conditions`): every "if X happens, Y changes" requirement, with page quotes
   (`app.protocol_v3.conditions`).
2b. **visits** (`<out>/step1/visits`): the schedule rule book (vi-2): every visit, event, branch, input, if-then rule
   and link with page quotes, questions for a person, and every complete path, computed by the program
   (`app.protocol_v3.visits`; `--no-visits` skips it). It finds the conditions itself and does not wait for stage 2,
   which only the flow map (3) still reads. The flow map does not read the rule book.
2c. **schedule** (`<out>/step1/schedule`): the protocol as code: one Python program written by the AI from the rule
   book, checked against tests a separate request writes from the protocol pages alone, with a judge deciding who is
   wrong when they disagree (`app.protocol_v3.schedule`; `--no-schedule` skips it).
3. **flow map** (`<out>/step1/flowmap`): the map drawn from the conditions, checked, corrected, with traceability and
   the proof report (`app.flowmap.draw`).
4. **review** (`<out>/review`): the checker's problems, the inputs the app must collect, the flowchart, and the
   questions to answer.
5. **report** (`<out>/pipeline-report.md`, `pipeline.json`).

**Paid calls happen only with `--live`.** Without it:
- a stage with saved replies is rebuilt from them (`--no-calls`);
- a stage without them is only estimated (`--plan`);
- LlamaParse runs only with `--live`, unless `--no-llamaparse`, `--llamaparse-json` or a saved reply is used.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
from pathlib import Path
import sys
import time
from typing import Any, Callable

from .check import check_map, required_inputs
from .graph import graph


def _call(main: Callable[..., int], argv: list[str], log_path: Path, **kwargs) -> tuple[int, str]:
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        try:
            code = main(argv, **kwargs)
        except SystemExit as exc:  # argparse errors
            code = int(exc.code or 2)
    text = buffer.getvalue()
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(text, encoding="utf-8")
    return int(code or 0), text


def _has_saved_calls(folder: Path) -> bool:
    calls = folder / "calls"
    return calls.is_dir() and any(p.stem != "prewarm" for p in calls.glob("*.json"))


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def _tail(text: str, n: int = 6) -> str:
    return "\n".join(line for line in text.strip().splitlines()[-n:])


def _visits_stage(step1: Path, logs: Path, live: bool, clients: dict[str, Any],
                  stage: Callable[..., dict[str, Any]], begin: Callable[[str], None]) -> None:
    from ..protocol_v3.visits.__main__ import main as visits_main

    begin("visits")
    visit_dir = step1 / "visits"
    # The rule book (vi-2, the stage's default) finds the conditions itself: it does not wait for the condition list,
    # which only the older flow map below still reads. Without --live: rebuilt from saved replies, or only estimated.
    mode = [] if live else (["--no-calls"] if _has_saved_calls(visit_dir) else ["--plan"])
    try:
        code, text = _call(visits_main, [str(step1), *mode], logs / "2b-visits.log", client=clients.get("visits"))
    except Exception as error:  # noqa: BLE001 - recorded on the stage; the later stages still run
        stage("visits", "failed", f"{type(error).__name__}: {error}")
        return
    found = _load(visit_dir / "visits.json")
    if mode == ["--plan"]:
        plan = _load(visit_dir / "plan.json") or {}
        tables = _load(visit_dir / "reports" / "tables.json") or {}
        stage("visits", "planned", f"no calls made; estimate {(plan.get('cost') or {}).get('total')} USD; "
                                   f"{tables.get('note') or 'tables not read'}"
                                   + (" (estimated before the condition list)" if plan.get("beforeConditionList") else "")
                                   + ". Rerun with --live to build it.", exitCode=code)
    elif code == 0 and found:
        counts = found.get("counts") or {}
        partial = (found.get("document") or {}).get("partial")
        rules = (f"{counts.get('inputs')} inputs, {counts.get('rules')} rules, {counts.get('questions')} questions; "
                 if "rules" in counts else "")
        detail = (f"{counts.get('visits')} visits, {counts.get('links')} links, {rules}{counts.get('paths')} paths, "
                  f"{counts.get('overlays')} overlays; {counts.get('blocking')} blocking and {counts.get('review')} "
                  "review items open" + ("; THE PDF IS ONLY PART OF THE PROTOCOL" if partial else ""))
        calls_ok = (found.get("run") or {}).get("callsComplete", True)
        stage("visits", ("done" if live else "rebuilt") if calls_ok else "incomplete", detail, exitCode=code,
              blocking=counts.get("blocking"), complete=(found.get("run") or {}).get("complete"))
    else:
        stage("visits", "failed", _tail(text), exitCode=code)


def _schedule_stage(step1: Path, logs: Path, live: bool, clients: dict[str, Any],
                    stage: Callable[..., dict[str, Any]], begin: Callable[[str], None]) -> None:
    from ..protocol_v3.schedule.__main__ import main as schedule_main

    begin("schedule")
    folder = step1 / "schedule"
    found = _load(step1 / "visits" / "visits.json")
    if not found or not (found.get("run") or {}).get("callsComplete", True):
        stage("schedule", "waiting", "needs a finished rule book first")
        return
    if found.get("visitInventoryVersion") != "2.0":
        stage("schedule", "waiting", "needs the schedule rule book (step 2, vi-2); this is an older visit map")
        return
    mode = [] if live else (["--no-calls"] if _has_saved_calls(folder) else ["--plan"])
    try:
        code, text = _call(schedule_main, [str(step1), *mode], logs / "2c-schedule.log", client=clients.get("schedule"))
    except Exception as error:  # noqa: BLE001 - recorded on the stage; the later stages still run
        stage("schedule", "failed", f"{type(error).__name__}: {error}")
        return
    report = _load(folder / "report.json")
    if mode == ["--plan"]:
        plan = _load(folder / "plan.json") or {}
        stage("schedule", "planned", f"no calls made; {(plan.get('totals') or {}).get('calls')} calls planned; estimate "
                                     f"{(plan.get('cost') or {}).get('total')} USD. Rerun with --live to write it.",
              exitCode=code)
    elif code == 0 and report:
        tests = report.get("tests") or {}
        detail = (f"{tests.get('passed')} of {tests.get('of')} independent tests pass "
                  f"({(tests.get('hidden') or {}).get('passed')} of {(tests.get('hidden') or {}).get('of')} hidden); "
                  f"{len(report.get('questions') or [])} questions for a person"
                  + ("" if report.get("readyForUse") else "; not ready for use"))
        status = ("done" if live else "rebuilt") if report.get("callsComplete") else "incomplete"
        stage("schedule", status, detail, exitCode=code, complete=report.get("complete"))
    else:
        stage("schedule", "failed", _tail(text), exitCode=code)


def run_pipeline(source: Path, out: Path, *, live: bool = False, no_llamaparse: bool = False,
                 llamaparse_json: Path | None = None, participants: Path | None = None,
                 instructions: str | None = None, clients: dict[str, Any] | None = None,
                 log: Callable[[str], None] = print,
                 on_stage: Callable[[str, str, str], None] | None = None, visits: bool = True,
                 schedule: bool = True, conditions: bool = True, flowmap: bool = True) -> dict[str, Any]:
    """``conditions`` and ``flowmap`` switch off the older condition list and flow map: the protocol-as-code engine
    (Add Trial with ADD_TRIAL_ENGINE=program) needs only pages, the rule book and the schedule program."""
    from ..protocol_v3.__main__ import main as pages_main
    from ..protocol_v3.conditions.__main__ import main as conditions_main
    from .draw.__main__ import main as draw_main

    clients = clients or {}
    out = Path(out)
    step1 = out / "step1"
    logs = out / "logs"
    stages: list[dict[str, Any]] = []
    started = time.strftime("%Y-%m-%dT%H:%M:%S")

    def stage(name: str, status: str, detail: str, **extra) -> dict[str, Any]:
        item = {"stage": name, "status": status, "detail": detail, **extra}
        stages.append(item)
        log(f"[{name}] {status}: {detail}")
        if on_stage:
            on_stage(name, status, detail)
        return item

    def begin(name: str) -> None:  # lets a caller (the upload screen) show the stage that is running
        if on_stage:
            on_stage(name, "running", "")

    # 1. pages
    begin("pages")
    if (step1 / "protocol.md").is_file() and (step1 / "pages.json").is_file():
        stage("pages", "reused", f"{step1 / 'pages.json'} already built")
    else:
        cached = (step1 / "llamaparse.json").is_file()
        if not (live or no_llamaparse or llamaparse_json or cached):
            stage("pages", "needs_approval", "LlamaParse is a paid service: rerun with --live, or use --no-llamaparse "
                                             "(PDF text only) or --llamaparse-json <saved reply>")
            return _report(out, started, stages, live)
        argv = [str(source), "--out", str(step1), "--pages-only"]
        if no_llamaparse:
            argv.append("--no-llamaparse")
        if llamaparse_json:
            argv += ["--llamaparse-json", str(llamaparse_json)]
        code, text = _call(pages_main, argv, logs / "1-pages.log")
        if code != 0:
            stage("pages", "failed", _tail(text), exitCode=code)
            return _report(out, started, stages, live)
        stage("pages", "done", f"{step1 / 'pages.json'} and {step1 / 'protocol.md'}")

    # 2. conditions (read by the flow map only)
    cond_dir = step1 / "conditions"
    inventory = _load(cond_dir / "inventory.json")
    if not conditions:
        pass
    elif inventory and (inventory.get("run") or {}).get("complete") is not False:
        begin("conditions")
        stage("conditions", "reused", f"{len(inventory.get('conditions') or {})} conditions in "
                                      f"{cond_dir / 'inventory.json'}")
    else:
        begin("conditions")
        mode = [] if live else (["--no-calls"] if _has_saved_calls(cond_dir) else ["--plan"])
        # Resume with the instructions the saved replies were made with: a reply is reused only for the same request,
        # so a different version would quietly start the list again (and, with --live, pay for it again).
        version = instructions or ((inventory or {}).get("run") or {}).get("instructions")
        argv = [str(step1), *mode, *(["--instructions", version] if version else [])]
        code, text = _call(conditions_main, argv, logs / "2-conditions.log", client=clients.get("conditions"))
        inventory = _load(cond_dir / "inventory.json")
        if mode == ["--plan"]:
            plan = _load(cond_dir / "plan.json") or {}
            stage("conditions", "planned", "no calls made; estimate "
                  f"{(plan.get('cost') or {}).get('total')} USD. Rerun with --live to build it.", exitCode=code)
        elif inventory and (inventory.get("run") or {}).get("complete") is not False:
            stage("conditions", "done" if live else "rebuilt", f"{len(inventory.get('conditions') or {})} conditions",
                  exitCode=code)
        else:
            stage("conditions", "incomplete", _tail(text), exitCode=code)

    # 2b. visits and paths (step 2, after the condition list). The flow map does not read it yet, so a failure here
    # is reported and the later stages still run.
    if visits:
        _visits_stage(step1, logs, live, clients, stage, begin)
    # 2c. the schedule program from the visit map (the new step 3; the flow map below still runs beside it).
    if visits and schedule:
        _schedule_stage(step1, logs, live, clients, stage, begin)

    # 3. flow map
    map_dir = step1 / "flowmap"
    if not flowmap:
        return _report(out, started, stages, live)
    begin("flowmap")
    if not inventory or (inventory.get("run") or {}).get("complete") is False:
        stage("flowmap", "waiting", "needs a finished condition list first")
    else:
        mode = [] if live else (["--no-calls"] if _has_saved_calls(map_dir) else ["--plan"])
        argv = [str(step1), "--out", str(map_dir), *mode]
        if participants:
            argv += ["--participants", str(participants)]
        code, text = _call(draw_main, argv, logs / "3-flowmap.log", client=clients.get("draw"))
        if mode == ["--plan"]:
            plan = _load(map_dir / "plan.json") or {}
            stage("flowmap", "planned", f"no calls made; estimate {(plan.get('cost') or {}).get('total')} USD for "
                  f"{(plan.get('totals') or {}).get('calls')} calls. Rerun with --live to draw it.", exitCode=code)
        elif (map_dir / "map.json").is_file():
            stage("flowmap", "done" if live else "rebuilt", _tail(text, 3), exitCode=code)
        else:
            stage("flowmap", "failed", _tail(text), exitCode=code)

    # 4. review
    fmap = _load(map_dir / "map.json")
    if fmap:
        begin("review")
        review = out / "review"
        review.mkdir(parents=True, exist_ok=True)
        problems = [p.as_dict() for p in check_map(fmap)]
        (review / "problems.json").write_text(json.dumps(problems, ensure_ascii=False, indent=1), encoding="utf-8")
        (review / "inputs.json").write_text(json.dumps(required_inputs(fmap), ensure_ascii=False, indent=1),
                                            encoding="utf-8")
        (review / "graph.json").write_text(json.dumps(graph(fmap), ensure_ascii=False, indent=1), encoding="utf-8")
        questions = [q for q in fmap.get("questions", []) if not (q.get("answer") or {}).get("text")]
        (review / "questions.json").write_text(json.dumps(questions, ensure_ascii=False, indent=1), encoding="utf-8")
        blocking = sum(p["blocking"] for p in problems)
        stage("review", "ready" if not blocking else "blocked",
              f"{blocking} blocking problems; {len(questions)} reviewer questions to answer", blocking=blocking,
              questions=len(questions))
    return _report(out, started, stages, live)


def _report(out: Path, started: str, stages: list[dict[str, Any]], live: bool) -> dict[str, Any]:
    step1 = out / "step1"
    estimates = {name: ((_load(step1 / folder / "plan.json") or {}).get("cost") or {}).get("total")
                 for name, folder in (("conditions", "conditions"), ("visits", "visits"), ("schedule", "schedule"),
                                      ("flowmap", "flowmap"))}
    proof = _load(step1 / "flowmap" / "reports" / "proof.json")
    review = next((s for s in stages if s["stage"] == "review"), None)
    ready = bool(review and review["status"] == "ready")
    result = {"started": started, "live": live, "stages": stages, "estimatesUsd": estimates, "proof": proof,
              "readyForReview": ready, "out": str(out)}
    out.mkdir(parents=True, exist_ok=True)
    (out / "pipeline.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    lines = ["# Protocol pipeline report", "", f"Started {started}; paid calls {'allowed (--live)' if live else 'not made'}.",
             "", "| Stage | Status | Detail |", "|---|---|---|"]
    for s in stages:
        lines.append(f"| {s['stage']} | {s['status']} | {str(s['detail']).replace(chr(10), ' ').replace('|', '/')} |")
    lines += ["", f"Estimates (USD): condition list {estimates['conditions']}, visits and paths {estimates['visits']}, "
                  f"schedule program {estimates['schedule']}, flow map {estimates['flowmap']}."]
    if proof:
        lines.append(f"Proof: {json.dumps(proof)}")
    lines.append("")
    lines.append("Ready for the reviewer: **yes**" if ready else "Ready for the reviewer: **not yet** (see the stages above)")
    (out / "pipeline-report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.flowmap.pipeline", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", type=Path, help="the protocol PDF")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--live", action="store_true", help="allow paid calls (LlamaParse, the model)")
    parser.add_argument("--no-llamaparse", action="store_true", help="use the PDF's own text only")
    parser.add_argument("--llamaparse-json", type=Path, help="a saved LlamaParse reply")
    parser.add_argument("--participants", type=Path, help="test participants with hand-checked expected dates")
    parser.add_argument("--instructions", help="condition-list instructions version (default: the version an "
                                               "unfinished list in --out was made with, else the stage's default)")
    parser.add_argument("--no-visits", action="store_true", help="skip the visits-and-paths stage (step 2b)")
    parser.add_argument("--no-schedule", action="store_true", help="skip the schedule-program stage (step 2c)")
    args = parser.parse_args(argv)
    result = run_pipeline(args.source, args.out, live=args.live, no_llamaparse=args.no_llamaparse,
                          llamaparse_json=args.llamaparse_json, participants=args.participants,
                          instructions=args.instructions, visits=not args.no_visits, schedule=not args.no_schedule)
    print(f"Wrote {Path(result['out']) / 'pipeline-report.md'}")
    return 0 if result["readyForReview"] else 1


if __name__ == "__main__":
    sys.exit(main())
