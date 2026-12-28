"""The app's entry point to the brief pipeline (backend/brief_routes.py runs it as its own process, so the pipeline's
modules - schema, render, checks, output ... - never mix with the backend's). Every command prints one JSON object.

    python engine_cli.py identity <run_dir>    parse (once) + which protocol, version and date this file is (first pages only)
    python engine_cli.py extract  <run_dir>    parse (once) + extract; stops at the reviewer questions or finishes
    python engine_cli.py questions <run_dir>   the open multiple-choice questions, with both protocol quotes
    python engine_cli.py answered <run_dir>    the questions a person answered, each with its answer
    python engine_cli.py answer   <run_dir>    stdin {"C1": {"option": 0}, "C3": {"text": "..."}} -> {"pending": [...]}
    python engine_cli.py template <run_dir>    write the trial's template (schedule.py)
    python engine_cli.py view     <run_dir>    what the review screen shows (brief summary, report, writer notes)
    python engine_cli.py recheck  <run_dir>    check the saved template again (every rule acts and is shown at its visits)

<run_dir>/00_source.pdf is the upload. Parsing uses LlamaParse when LLAMA_CLOUD_API_KEY is set, else the PDF's own text
(pypdf: no table layout, reported as a warning). progress.json carries every stage for the screen.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from fileio import has_content, write_atomic  # noqa: E402


def _out(obj) -> int:
    # ASCII-escaped JSON: safe whatever the console's code page is (Windows defaults to cp1252)
    sys.stdout.write(json.dumps(obj, ensure_ascii=True, default=str) + "\n")
    sys.stdout.flush()
    return 0


def _progress(run: Path, stage: str, state: str, **extra):
    from run_extract import progress
    progress(run, stage, state, **extra)


def parse(run: Path) -> None:
    """01_parse.json, once (never paid twice). Warnings for the screen go to warnings.json."""
    if has_content(run / "01_parse.json"):
        return
    _progress(run, "parse", "running")
    if (os.environ.get("LLAMA_CLOUD_API_KEY") or "").strip():
        from parse_pdf import parse as llama_parse
        llama_parse(run / "00_source.pdf", run)
        warnings = []
    else:
        sys.path.insert(0, str(HERE / "tools"))
        from pypdf_to_llamaparse import main as pypdf_parse
        pypdf_parse(str(run / "00_source.pdf"), str(run / "01_parse.json"))
        warnings = ["LlamaParse is not set up (LLAMA_CLOUD_API_KEY), so the protocol was read from the PDF's own text: "
                    "schedule tables lose their layout and the visit grid may be incomplete."]
    if warnings:
        write_atomic(run / "warnings.json", json.dumps(warnings))
    _progress(run, "parse", "done")


def identity(run: Path) -> dict:
    from identity import read
    from llm import LLM
    parse(run)
    return read(run, LLM(run))


def spec_method() -> bool:
    """BRIEF_METHOD=spec (2026-12-10, docs/brief-production-approach-2026-12-10.md): the model reads the protocol into
    one spec; every later pipeline request is answered from it by code; the template is the engine + per-protocol
    hooks, written and tested by the coder agent against locked expectations."""
    return (os.environ.get("BRIEF_METHOD") or "").strip().lower() == "spec"


def _extract_spec(run: Path, llm_cls):
    import resolve
    from run_extract import run_pipeline
    from specmethod.answerer import SpecAnswerer
    from specmethod.engine import build
    from specmethod.reader import apply_answers, read
    _progress(run, "skeleton", "running")
    spec = asyncio.run(read(run, llm_cls(run)))
    saved = json.loads((run / resolve.ANSWERS).read_text(encoding="utf-8")) if (run / resolve.ANSWERS).exists() else {}
    if saved and (run / "40_brief_merged.json").exists() and not resolve.pending(run):
        answered = [{"id": k, "question": v.get("question"), "answer": v.get("answer")} for k, v in saved.items()]
        new = asyncio.run(apply_answers(run, llm_cls(run), spec, answered))
        if {k: v for k, v in new.items() if not k.startswith("_")} != {k: v for k, v in spec.items() if not k.startswith("_")} \
                and not (run / "spec" / "42_rebuilt").exists():
            for name in ("10_skeleton.json", "10_skeleton_core.json", "11_skeleton_details.json", "11_skeleton_logic.json", "11_skeleton_inputs.json", "20_tables.json", "30_rules.json", "40_brief_merged.json", "45_brief_fixed.json",
                         "45_fix_log.json", "55_brief_final.json", "55_apply_log.json", "60_narrative.md"):
                (run / name).unlink(missing_ok=True)       # rebuilt from the answered spec, by code (no model cost)
            (run / "spec" / "42_rebuilt").write_text("rebuilt after reviewer answers", encoding="utf-8")
        spec = new
    asyncio.run(run_pipeline(run, SpecAnswerer(run, build(spec))))


def extract(run: Path) -> dict:
    from llm import LLM
    from run_extract import run_pipeline
    parse(run)
    if spec_method():
        _extract_spec(run, LLM)
    else:
        from memory import wrap
        asyncio.run(run_pipeline(run, wrap(LLM(run), run)))
    return json.loads((run / "review_status.json").read_text(encoding="utf-8"))


def template(run: Path) -> dict:
    from llm import LLM
    _progress(run, "template", "running")
    if spec_method() and (run / "spec" / "40_final_spec.json").exists():
        from specmethod.coder import build_template
        metadata = asyncio.run(build_template(run, LLM(run)))
    else:
        from memory import wrap
        from template_writer import write_template
        metadata = asyncio.run(write_template(run, wrap(LLM(run), run)))
    _progress(run, "template", "done")
    return metadata


def view(run: Path) -> dict:
    """The finished brief as the review screen reads it (handoff/ files), plus the writer's notes."""
    h = run / "handoff"
    if not (h / "brief.json").exists():
        return {"ready": False}
    from llm import cost_summary
    from protocol_words import of_run
    brief = json.loads((h / "brief.json").read_text(encoding="utf-8"))
    template_dir = run / "template"
    status_file = template_dir / "status.json"
    metadata = json.loads(status_file.read_text(encoding="utf-8")) if has_content(status_file) else {}
    report = (h / "report.md").read_text(encoding="utf-8")
    return {
        "ready": True,
        "protocol": brief["protocol"],
        "timeConvention": {k: v for k, v in brief["time_convention"].items() if k != "src"},
        "schedules": [{k: s[k] for k in ("id", "name", "who", "selected_by")} for s in brief["schedules"]],
        "periods": [{k: p[k] for k in ("id", "name", "from_visit", "to_visit")} for p in brief["periods"]],
        "visits": [{k: v[k] for k in ("id", "name", "period", "week", "day", "day_from", "day_to", "window_before",
                                      "window_after", "mode", "note")} | {"pages": sorted(set(v["src"]["pages"]))}
                   for v in brief["visits"]],
        "activities": [{k: a[k] for k in ("activity", "variant", "visits", "condition")} for a in brief["activities"]],
        "inputs": [{k: i[k] for k in ("id", "type", "stage", "choices", "triggers", "note")} for i in brief["inputs"]],
        "events": [{"id": e["id"], "name": e["name"], "trigger": e["trigger"], "changes_dates": e["changes_dates"],
                    "effects": e["effects"], "pages": sorted(set(e["src"]["pages"]))} for e in brief["events"]],
        "decisions": [{k: d[k] for k in ("id", "what", "at", "values", "changes_dates", "effect")} for d in brief["decisions"]],
        "conflicts": [{k: c[k] for k in ("id", "question", "assumption", "needs_human", "answer")} for c in brief["conflicts"]],
        "dropped": brief.get("dropped") or [],
        "words": of_run(run, brief),
        "report": report,
        "openErrors": int((report.split("Open errors: ")[1].split()[0]) if "Open errors: " in report else 0),
        "template": ({"notes": metadata.get("notes")} | ({"check": metadata["check"]} if metadata.get("check") else {}))
                    if has_content(template_dir / "schedule.py") else None,
        "cost": (cost_summary(run).get("TOTAL") or {}).get("usd"),
    }


def recheck(run: Path) -> dict:
    """Check the saved template again (no model call) and keep the verdict in status.json."""
    from template_writer import run_check
    template_dir = run / "template"
    status_file = template_dir / "status.json"
    metadata = json.loads(status_file.read_text(encoding="utf-8")) if has_content(status_file) else {}
    if metadata.get("method") == "spec" and (template_dir / "expectations_used.json").exists():
        from specmethod.coder import recheck as spec_recheck
        return spec_recheck(run)
    result = run_check(template_dir / "schedule.py", run / "handoff")
    metadata["check"] = {"passed": result.get("passed"), "report": result.get("report") or [], "rules": result.get("rules") or {}}
    import code_tests
    docs = code_tests.load_docs(run)
    tests = None
    if docs:                                  # the saved test patients run again too (no model call)
        tests = code_tests.evaluate(run, template_dir / "schedule.py", docs, result.get("simulation"))
        if not code_tests.single():
            metadata["check"]["report"] += code_tests.report_lines(tests, docs)
        metadata["tests"] = code_tests.summary(tests)
        if tests["fails"] or tests["second_fails"] or tests["coverage_missing"]:
            metadata["check"]["passed"] = False
    if code_tests.single():                   # the one test: one table, one test.py
        import single_test
        found = single_test.rows(result, tests, docs)
        metadata["check"]["report"] += single_test.table(found, result, tests)
        metadata["check"]["passed"] = not single_test.failures(found)
        single_test.export(run, docs)
    if result.get("simulation"):
        write_atomic(template_dir / "simulation.json", json.dumps(result["simulation"], ensure_ascii=False))
    if result.get("walkthrough"):
        write_atomic(template_dir / "walkthrough.md", result["walkthrough"])
    write_atomic(status_file, json.dumps(metadata, ensure_ascii=False))
    return metadata["check"]


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    cmd, run = argv[0], Path(argv[1])
    if cmd == "identity":
        return _out(identity(run))
    if cmd == "extract":
        return _out(extract(run))
    if cmd == "questions":
        import resolve
        return _out({"questions": resolve.questions(run), "pending": resolve.pending(run)})
    if cmd == "answered":
        import resolve
        return _out({"questions": resolve.answered(run)})
    if cmd == "answer":
        import resolve
        try:
            return _out({"pending": resolve.apply(run, json.loads(sys.stdin.read() or "{}"))})
        except (KeyError, ValueError) as error:
            return _out({"error": str(error).strip("'\"")})
    if cmd == "template":
        return _out(template(run))
    if cmd == "view":
        return _out(view(run))
    if cmd == "recheck":
        return _out(recheck(run))
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
