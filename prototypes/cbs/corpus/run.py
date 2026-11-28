"""Sequential source-grounded CBS representation tests. NO provider requests; no clinical release."""

from pathlib import Path
import argparse
import importlib.util
import json
import os
import re
import sys
import uuid

os.environ["CBS_OFFLINE_ONLY"] = "1"
for name in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY"):
    os.environ.pop(name, None)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cbs.contracts import (
    Artifact,
    CBSError,
    Citation,
    Coverage,
    Input,
    Oracle,
    Question,
    Reading,
    Requirement,
    canonical,
)
from cbs.documents import read, read_for_review
from cbs.store import Store
from cbs.validation import evaluate, release_problems, trace_diagram, verify_oracle
from source import MANIFEST, OUT, SOURCES, cache


def citation(document, page, quote):
    norm = lambda x: re.sub(r"\s+", " ", x).strip()
    for unit in document.units:
        if unit.page == page and norm(quote) in norm(unit.text):
            return Citation(unit=unit.id, page=page, quote=quote)
    raise CBSError(
        "corpus_quote", f"Quote on PDF page {page} was not found: {quote[:90]}"
    )


def run(case, root=None, sources=None, out=None):
    """One protocol. ``root`` holds cases/ and programs/; the defaults are the eleven supplied protocols."""
    root = Path(root) if root else Path(__file__).parent
    sources = Path(sources) if sources else SOURCES
    out = Path(out) if out else OUT
    folder = out / case["id"]
    folder.mkdir(parents=True, exist_ok=True)
    module_path = root / "cases" / (case["id"].replace("-", "_") + ".py")
    spec = importlib.util.spec_from_file_location("corpus_case", module_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    raw = (sources / case["file"]).read_bytes()
    try:
        read(raw, case["file"])
        native = {"status": "accepted"}
    except CBSError as error:
        native = {"status": "blocked", "code": error.code, "detail": str(error)}
    document = read_for_review(raw, case["file"], getattr(module, "VISUAL", {}))
    config = module.definition()
    requirements = []
    for item in config["requirements"]:
        item = dict(item)
        quotes = item.pop("quotes")
        requirements.append(
            Requirement(**item, citations=[citation(document, p, q) for p, q in quotes])
        )
    coverage = []
    for unit in document.units:
        linked = [
            r.id for r in requirements if any(c.unit == unit.id for c in r.citations)
        ]
        coverage.append(
            Coverage(
                unit=unit.id,
                classification="scheduling" if linked else "not_reviewed",
                rules=linked,
                reason=(
                    "Contains a tested schedule requirement; not a full unit interpretation certificate"
                    if linked
                    else "Outside the tested requirement subset; not certified as nonscheduling"
                ),
            )
        )
    reading = Reading(
        requirements=requirements,
        inputs=[Input.model_validate(i) for i in config["inputs"]],
        coverage=coverage,
    )
    questions = [
        Question(
            id="protocol." + r.id,
            text=r.question,
            scope="protocol",
            rules=[r.id],
            citations=r.citations,
        )
        for r in requirements
        if r.state == "DOUBT"
    ]
    program = (root / "programs" / (case["id"] + ".js")).read_text(encoding="utf-8")
    support = (Path(__file__).parent / "support.js").read_text(encoding="utf-8")
    artifact = Artifact(
        id=str(uuid.uuid4()),
        protocol_id=case["id"],
        version=1,
        document=document,
        reading=reading,
        questions=questions,
        program=support + "\n" + program,
        checks={
            "origin": "assistant_authored_offline",
            "api_calls": 0,
            "coverage_scope": "tested requirements; all original source pages retained",
            "native_ingestion": native,
            "second_reading_complete": False,
            "comparison_passed": False,
        },
    )
    # Expected values were authored from source before the program and are never regenerated from output.
    oracle = Oracle.model_validate(config["oracle"])
    if oracle.provenance != "assistant_source_review":
        raise CBSError(
            "corpus_provenance",
            "Assistant-authored source expectations must not claim independent human review",
        )
    report = verify_oracle(artifact, oracle)
    rejections = []
    for test in config.get("rejections", []):
        try:
            evaluate(artifact, test["input"])
            passed = False
            code = None
        except (CBSError, ValueError) as error:
            passed = True
            code = getattr(error, "code", type(error).__name__)
        rejections.append({"id": test["id"], "passed": passed, "rejection": code})
    store = Store(out / "cbs.sqlite3")
    saved = store.add(artifact, "assistant source review")
    # Recompute the binding after allocating an immutable stored version/id.
    report["artifact_hash"] = __import__("cbs.contracts", fromlist=["digest"]).digest(
        saved
    )
    store.save_report(saved.id, report, "assistant source review")
    problems = release_problems(saved, report)
    details = {
        "case": case["id"],
        "file": case["file"],
        "source_sha256": document.sha256,
        "source_pages": len(document.pages),
        "artifact_id": saved.id,
        "api_calls": 0,
        "authoring": "assistant authored; not API extraction",
        "native_ingestion": native,
        "requirements": len(requirements),
        "scenarios": len(oracle.scenarios),
        "unreviewed_units": sum(c.classification == "not_reviewed" for c in coverage),
        "questions": [q.model_dump() for q in questions],
        "passed": report["passed"] and all(r["passed"] for r in rejections),
        "checks": report["count"],
        "failures": [c for c in report["checks"] if not c["passed"]],
        "rejections": rejections,
        "release_blockers": problems,
        "verification": report,
        "notes": config.get("notes", []),
        "review": config.get("review"),
    }
    (folder / "report.json").write_text(
        json.dumps(details, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    preview = evaluate(saved, oracle.scenarios[0].input)
    (folder / "sample-schedule.json").write_text(canonical(preview), encoding="utf-8")
    (folder / "trace.mmd").write_text(trace_diagram(saved, preview), encoding="utf-8")
    summary_path = out / "summary.json"
    summary = (
        json.loads(summary_path.read_text(encoding="utf-8"))
        if summary_path.exists()
        else {}
    )
    summary[case["id"]] = {
        k: v for k, v in details.items() if k not in ("verification", "questions")
    }
    summary[case["id"]]["open_questions"] = len(questions)
    summary_path.write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(
        f"{case['id']}: {report['count']-len(details['failures'])}/{report['count']} checks; {len(rejections)} negative cases; {len(questions)} protocol questions; API calls=0",
        flush=True,
    )
    if not details["passed"]:
        raise CBSError("corpus_failures", json.dumps(details["failures"]))
    return details


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser()
    p.add_argument("--only")
    args = p.parse_args()
    for case in MANIFEST:
        if args.only and case["id"] != args.only:
            continue
        run(case)
