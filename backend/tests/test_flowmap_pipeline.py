"""The whole pipeline in one command (PDF → pages → conditions → flow map → review), with no paid call."""

import json

import fitz

from app.flowmap.pipeline import run_pipeline

import test_flowmap_draw as d  # the scripted model and synthetic inventory of the drawing tests


def protocol_pdf(path):
    doc = fitz.open()
    for text in ("1 INTRODUCTION\nDrug A is given on Day 1 of each 21-day cycle for 4 cycles (±2 days).",
                 "2 SAFETY\nReport any SAE within 24 hours of awareness. Distribute this document only to investigators."):
        page = doc.new_page()
        page.insert_text((72, 72), text)
    doc.save(path)


def test_without_live_nothing_paid_runs(tmp_path):
    pdf = tmp_path / "protocol.pdf"
    protocol_pdf(pdf)
    result = run_pipeline(pdf, tmp_path / "run", log=lambda m: None)
    assert [s["status"] for s in result["stages"]] == ["needs_approval"]  # LlamaParse is paid
    result = run_pipeline(pdf, tmp_path / "run", no_llamaparse=True, log=lambda m: None)
    by = {s["stage"]: s for s in result["stages"]}
    assert by["pages"]["status"] == "done"
    assert by["conditions"]["status"] in ("planned", "incomplete")  # estimated only; no client was given
    assert by["flowmap"]["status"] == "waiting" and not result["readyForReview"]
    assert (tmp_path / "run" / "pipeline-report.md").is_file()


def test_a_finished_condition_list_is_drawn_reviewed_and_reported(tmp_path):
    out = tmp_path / "run"
    step1 = out / "step1"
    (step1 / "conditions").mkdir(parents=True)
    (step1 / "protocol.md").write_text("\n\n".join(f"<!-- Page {n} -->\n{t}" for n, t in d.PAGES.items()), encoding="utf-8")
    (step1 / "pages.json").write_text("{}", encoding="utf-8")
    (step1 / "conditions" / "inventory.json").write_text(json.dumps(d.inventory()), encoding="utf-8")
    client = d.full_client()
    result = run_pipeline(tmp_path / "unused.pdf", out, live=True, clients={"draw": client}, log=lambda m: None)
    by = {s["stage"]: s for s in result["stages"]}
    assert [by[s]["status"] for s in ("pages", "conditions", "flowmap", "review")] == ["reused", "reused", "done", "ready"]
    assert result["readyForReview"] and result["proof"]["requirements"] == {"implemented": 2, "not_scheduling": 1}
    for name in ("problems.json", "inputs.json", "graph.json", "questions.json"):
        assert (out / "review" / name).is_file()
    # Run again without --live: everything is reused from saved replies, no call is made.
    again = d.Scripted({})
    result = run_pipeline(tmp_path / "unused.pdf", out, clients={"draw": again}, log=lambda m: None)
    assert again.calls == [] and {s["stage"]: s["status"] for s in result["stages"]}["flowmap"] == "rebuilt"


def test_a_reviewer_answer_becomes_a_correction_for_the_ai(tmp_path):
    drawer = d.make(tmp_path, d.full_client())
    drawer.execute()
    step = next(s for s in drawer.state.map["steps"] if s["id"] == "dose")
    step["timing"]["window"] = {"kind": "WINDOW", "pending": "Q1"}
    drawer.state.map["questions"].append({"id": "Q1", "text": "What window applies to the dose visit?"})
    (tmp_path / "out" / "answers.json").write_text(json.dumps(
        {"Q1": {"text": "±3 days, protocol amendment 2, page 14", "by": "reviewer", "date": "2026-11-28"}}), encoding="utf-8")
    drawer.apply_answers()
    answered = [p for p in drawer.problems() if p["code"] == "answered_question"]
    assert answered and answered[0]["where"] == "steps.dose" and "±3 days" in answered[0]["message"]
    task, refs, _ = drawer.correct_task("frame.1", answered)
    assert "steps.dose" in refs and "±3 days" in task


def test_an_unfinished_condition_list_is_resumed_with_its_own_instructions(tmp_path, monkeypatch):
    # The first NCT01852942 run was made with ci-1; resuming it with the default version would reuse nothing.
    import app.protocol_v3.conditions.__main__ as conditions_cli
    seen = []
    monkeypatch.setattr(conditions_cli, "main", lambda argv, client=None: seen.append(list(argv)) or 1)
    out = tmp_path / "run"
    step1 = out / "step1"
    (step1 / "conditions" / "calls").mkdir(parents=True)
    (step1 / "protocol.md").write_text("<!-- Page 1 -->\nx", encoding="utf-8")
    (step1 / "pages.json").write_text("{}", encoding="utf-8")
    (step1 / "conditions" / "calls" / "section.S1.0.json").write_text("{}", encoding="utf-8")
    (step1 / "conditions" / "inventory.json").write_text(json.dumps({"run": {"complete": False, "instructions": "ci-1"}}),
                                                         encoding="utf-8")
    run_pipeline(tmp_path / "unused.pdf", out, log=lambda m: None)
    assert seen[-1] == [str(step1), "--no-calls", "--instructions", "ci-1"]
    run_pipeline(tmp_path / "unused.pdf", out, instructions="ci-2", log=lambda m: None)
    assert seen[-1] == [str(step1), "--no-calls", "--instructions", "ci-2"]


def test_the_visits_stage_follows_the_condition_list_and_never_stops_the_map(tmp_path, monkeypatch):
    import app.protocol_v3.visits.__main__ as visits_cli
    seen = []

    def failing(argv, client=None):
        seen.append(list(argv))
        raise RuntimeError("boom")

    monkeypatch.setattr(visits_cli, "main", failing)
    out = tmp_path / "run"
    step1 = out / "step1"
    (step1 / "conditions").mkdir(parents=True)
    (step1 / "protocol.md").write_text("\n\n".join(f"<!-- Page {n} -->\n{t}" for n, t in d.PAGES.items()), encoding="utf-8")
    (step1 / "pages.json").write_text("{}", encoding="utf-8")
    (step1 / "conditions" / "inventory.json").write_text(json.dumps(d.inventory()), encoding="utf-8")
    result = run_pipeline(tmp_path / "unused.pdf", out, live=True, clients={"draw": d.full_client()}, log=lambda m: None)
    by = {s["stage"]: s for s in result["stages"]}
    assert [s["stage"] for s in result["stages"]] == ["pages", "conditions", "visits", "schedule", "flowmap", "review"]
    assert by["schedule"]["status"] == "waiting"  # no visit map: the visits stage failed
    assert seen == [[str(step1)]]  # live: paid calls allowed, no mode flag
    assert by["visits"]["status"] == "failed" and "boom" in by["visits"]["detail"]
    assert by["flowmap"]["status"] == "done" and result["readyForReview"]  # the map does not wait for it
    # Without --live and no saved visit calls: only an estimate. --no-visits skips the stage.
    monkeypatch.setattr(visits_cli, "main", lambda argv, client=None: seen.append(list(argv)) or 0)
    run_pipeline(tmp_path / "unused.pdf", out, clients={"draw": d.Scripted({})}, log=lambda m: None)
    assert seen[-1] == [str(step1), "--plan"]
    seen.clear()
    result = run_pipeline(tmp_path / "unused.pdf", out, clients={"draw": d.Scripted({})}, log=lambda m: None, visits=False)
    assert seen == [] and "visits" not in {s["stage"] for s in result["stages"]}
