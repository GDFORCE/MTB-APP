"""Add Trial with the flow map (stage D, step 1): upload → pipeline job → review → save with the trial.

The pipeline is scripted (no paid call) and the database is a small in-memory stand-in for the two new collections
and the kit lookup, so these tests need neither a model nor Mongo."""

import json
from pathlib import Path

import fitz
from fastapi import FastAPI, Header, HTTPException
from fastapi.testclient import TestClient

import flowmap_trial_routes as routes

EXAMPLE = Path(__file__).resolve().parents[1] / "app" / "flowmap" / "examples" / "cycles_toxicity.map.json"


class Coll:
    def __init__(self):
        self.docs = {}

    async def find_one(self, flt, projection=None):
        for d in self.docs.values():
            if all(d.get(k) == v for k, v in flt.items()):
                return {k: v for k, v in d.items() if k != "_id"}
        return None

    async def replace_one(self, flt, doc, upsert=False):
        self.docs[json.dumps(flt, sort_keys=True)] = dict(doc)

    async def update_one(self, flt, update, upsert=False):
        self.docs.setdefault(flt["_id"], {"_id": flt["_id"], **update["$setOnInsert"]})


class DB:
    def __init__(self):
        self.trial_flowmaps, self.trial_flowmap_history, self.trial_kit_models = Coll(), Coll(), Coll()
        self.trial_programs = Coll()  # a trial uses one schedule only (program_routes.py)
        self.trial_briefs = Coll()    # ... or a protocol brief (brief_routes.py)


class Pipeline:
    """Stands in for run_pipeline: reports its stages and writes a drawn map, or stops at the condition list."""

    def __init__(self, fmap=None, fail=False):
        self.fmap = fmap or json.loads(EXAMPLE.read_text(encoding="utf-8"))
        self.fail, self.calls = fail, []

    def __call__(self, source, out, *, live, no_llamaparse, log, on_stage, **options):
        self.calls.append({"source": Path(source), "out": Path(out), "live": live, "no_llamaparse": no_llamaparse,
                           "answers": (Path(out) / "step1" / "flowmap" / "answers.json").is_file()})
        assert Path(source).is_file()
        stages = []
        for name, status, detail in (("pages", "done", "pages.json"),
                                     ("conditions", "incomplete" if self.fail else "done",
                                      "failedCalls: no_credits" if self.fail else "394 conditions")):
            on_stage(name, "running", "")
            on_stage(name, status, detail)
            stages.append({"stage": name, "status": status, "detail": detail})
        if self.fail:
            on_stage("flowmap", "waiting", "needs a finished condition list first")
            return {"stages": stages + [{"stage": "flowmap", "status": "waiting", "detail": "needs a finished list"}]}
        path = Path(out) / "step1" / "flowmap" / "map.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.fmap), encoding="utf-8")
        for name, status in (("visits", "done"), ("flowmap", "done"), ("review", "ready")):
            on_stage(name, "running", "")
            on_stage(name, status, "ok")
            stages.append({"stage": name, "status": status, "detail": "ok"})
        return {"stages": stages}


def roles(*names):
    def dependency(x_role: str = Header("sponsor")):
        if x_role not in names:
            raise HTTPException(403, "Insufficient role")
    return dependency


def current_user(x_role: str = Header("sponsor"), x_user: str = Header("u1")):
    return {"id": x_user, "role": x_role}


async def trial_for(user, trial_id):
    if trial_id == "missing":
        raise HTTPException(404, "Trial not found")
    return {"id": trial_id}


def make(monkeypatch, tmp_path, pipeline=None, preflight_check=None):
    monkeypatch.setenv("FLOWMAP_WORK_DIR", str(tmp_path / "work"))
    monkeypatch.delenv("LLAMA_CLOUD_API_KEY", raising=False)
    db, audits = DB(), []

    async def audit(user, action, text):
        audits.append(action)
    pipeline = pipeline or Pipeline()
    app = FastAPI()
    app.include_router(routes.create_router(roles, current_user, db=db, trial_for=trial_for, audit=audit,
                                            pipeline=pipeline, background=False, preflight_check=preflight_check))
    return TestClient(app), db, pipeline, audits


def pdf_bytes():
    doc = fitz.open()
    doc.new_page().insert_text((72, 72), "Drug A on Day 1 of each 21-day cycle.")
    return doc.tobytes()


def upload(c, headers=None):
    return c.post("/api/flowmap/analyze", files={"file": ("protocol.pdf", pdf_bytes(), "application/pdf")},
                  headers=headers or {})


def test_upload_requires_a_trial_editor(monkeypatch, tmp_path):
    c, _, pipeline, _ = make(monkeypatch, tmp_path)
    assert upload(c, {"x-role": "patient"}).status_code == 403
    assert upload(c, {"x-role": "crc"}).status_code == 403  # crc reads maps but does not add trials
    assert pipeline.calls == []


def test_add_trial_upload_runs_the_flow_map_pipeline_by_default(monkeypatch, tmp_path):
    c, _, pipeline, audits = make(monkeypatch, tmp_path)
    started = upload(c).json()
    job = c.get(f"/api/flowmap/jobs/{started['job_id']}").json()
    assert job["status"] == "done", job
    assert [s["id"] for s in job["stages"]] == ["pages", "conditions", "visits", "flowmap", "review"]
    assert [s["status"] for s in job["stages"]] == ["done", "done", "done", "done", "done"]
    result = job["result"]
    assert result["fileSha256"] == started["fileSha256"] and result["check"]["blocking"] == 0
    assert result["details"]["protocol_number"] == "SYNTHETIC-CYCLES"
    assert {n["id"] for n in result["check"]["graph"]["nodes"]} >= {"lanes.treatment", "steps.dose"}
    assert [i["id"] for i in result["check"]["requiredInputs"]["inputs"]] == ["c1d1", "ae", "tox_assessment", "sae",
                                                                            "participation_ended"]
    assert "LlamaParse is not set up" in result["warnings"][0]
    call = pipeline.calls[0]
    assert call["live"] and call["no_llamaparse"] and call["out"].name == started["fileSha256"]
    assert audits == ["trial.flowmap_analyze"]
    # Only the uploader sees the job; a file that is not a PDF is refused.
    assert c.get(f"/api/flowmap/jobs/{started['job_id']}", headers={"x-user": "u2"}).status_code == 404
    bad = c.post("/api/flowmap/analyze", files={"file": ("p.pdf", b"hello", "application/pdf")})
    assert bad.status_code == 400


def test_a_pipeline_that_stops_says_where_and_why(monkeypatch, tmp_path):
    c, _, _, _ = make(monkeypatch, tmp_path, pipeline=Pipeline(fail=True))
    job = c.get(f"/api/flowmap/jobs/{upload(c).json()['job_id']}").json()
    assert job["status"] == "failed"
    assert job["error"]["code"] == "conditions_incomplete"
    assert job["error"]["message"].startswith("Listing every condition did not finish (incomplete)")
    assert "no_credits" in job["error"]["message"]
    assert [s["status"] for s in job["stages"]] == ["done", "wait", "wait", "wait", "wait"]


def test_answers_are_saved_and_the_map_redrawn(monkeypatch, tmp_path):
    c, _, pipeline, _ = make(monkeypatch, tmp_path)
    sha = upload(c).json()["fileSha256"]
    answer = {"Q1": {"text": "Use ±7 days, as for the safety visit (p. 1).", "by": "pi", "date": "2026-03-05"}}
    redrawn = c.post(f"/api/flowmap/files/{sha}/answers", json={"answers": answer}).json()
    assert c.get(f"/api/flowmap/jobs/{redrawn['job_id']}").json()["status"] == "done"
    saved = json.loads((tmp_path / "work" / sha / "step1" / "flowmap" / "answers.json").read_text(encoding="utf-8"))
    assert saved == {"Q1": {"text": "Use ±7 days, as for the safety visit (p. 1).", "by": "pi", "date": "2026-03-05"}}
    assert pipeline.calls[-1]["answers"] is True
    assert c.post(f"/api/flowmap/files/{sha}/answers", json={"answers": {"Q9": answer["Q1"]}}).status_code == 400
    assert c.post(f"/api/flowmap/files/{sha}/answers", json={"answers": answer}, headers={"x-user": "u2"}).status_code == 404


def test_saving_with_the_trial_versions_the_map_and_approval_needs_no_blockers(monkeypatch, tmp_path):
    c, db, _, audits = make(monkeypatch, tmp_path)
    sha = upload(c).json()["fileSha256"]
    body = {"fileSha256": sha, "action": "draft", "expectedVersion": 0,
            "answers": {"Q1": {"text": "±7 days", "by": "pi", "date": "2026-03-05"}},
            "raisedQuestions": [{"id": "S1", "text": "Does the safety visit count from the last dose given?",
                                 "about": "safety_visit", "date": "2026-03-04"}]}
    first = c.put("/api/trials/t1/flowmap", json=body).json()
    assert (first["version"], first["status"]) == (1, "draft")
    saved = c.get("/api/trials/t1/flowmap", headers={"x-role": "crc"}).json()
    questions = {q["id"]: q for q in saved["map"]["questions"]}
    assert questions["Q1"]["answer"]["text"] == "±7 days"
    assert questions["S1"]["raisedBy"] == "sponsor" and questions["S1"]["about"] == "safety_visit"
    assert saved["status"] == "draft" and saved["check"]["graph"]["nodes"]
    # A stale version is refused; the next save keeps the old one in history.
    assert c.put("/api/trials/t1/flowmap", json={**body, "raisedQuestions": [], "action": "approve"}).status_code == 409
    approved = c.put("/api/trials/t1/flowmap", json={**body, "raisedQuestions": [], "action": "approve", "expectedVersion": 1}).json()
    assert (approved["version"], approved["status"]) == (2, "approved")
    assert list(db.trial_flowmap_history.docs) == ["t1:1"]
    assert audits.count("trial.flowmap_save") == 2
    # Raised questions must be new and about a real step; unknown trials and other people's files are refused.
    bad = {**body, "expectedVersion": 2, "raisedQuestions": [{"id": "S1", "text": "x", "about": "nowhere"}]}
    assert c.put("/api/trials/t1/flowmap", json=bad).status_code == 400
    assert c.put("/api/trials/missing/flowmap", json=body).status_code == 404
    assert c.put("/api/trials/t2/flowmap", json=body, headers={"x-user": "u2"}).status_code == 404


def test_a_map_with_blocking_problems_is_saved_as_a_draft_only(monkeypatch, tmp_path):
    broken = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    broken["steps"][0].pop("source", None)  # a step with no protocol quote blocks approval
    c, _, _, _ = make(monkeypatch, tmp_path, pipeline=Pipeline(broken))
    job = c.get(f"/api/flowmap/jobs/{upload(c).json()['job_id']}").json()
    assert job["status"] == "done" and job["result"]["check"]["blocking"] >= 1
    body = {"fileSha256": job["result"]["fileSha256"], "action": "approve", "expectedVersion": 0}
    refused = c.put("/api/trials/t1/flowmap", json=body)
    assert refused.status_code == 409 and refused.json()["detail"]["problems"]
    assert c.put("/api/trials/t1/flowmap", json={**body, "action": "draft"}).json()["status"] == "draft"


def test_a_trial_uses_kit_or_the_flow_map_not_both(monkeypatch, tmp_path):
    c, db, _, _ = make(monkeypatch, tmp_path)
    sha = upload(c).json()["fileSha256"]
    db.trial_kit_models.docs["k"] = {"trial_id": "t1", "version": 3}
    refused = c.put("/api/trials/t1/flowmap", json={"fileSha256": sha, "expectedVersion": 0})
    assert refused.status_code == 409 and "kit schedule" in refused.json()["detail"]


def test_a_saved_draft_is_redrawn_and_approved_from_the_trial_screen(monkeypatch, tmp_path):
    good = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    broken = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    broken["steps"][0].pop("source", None)
    pipeline = Pipeline(broken)
    c, db, _, audits = make(monkeypatch, tmp_path, pipeline=pipeline)
    sha = upload(c).json()["fileSha256"]
    assert c.put("/api/trials/t1/flowmap", json={"fileSha256": sha, "action": "draft", "expectedVersion": 0}).json()["version"] == 1
    blocked = c.post("/api/trials/t1/flowmap/approve", json={"expectedVersion": 1})
    assert blocked.status_code == 409 and blocked.json()["detail"]["problems"]
    # Another editor of the trial (not the uploader) answers a question and redraws; the AI's new map has no blocker.
    pipeline.fmap = good
    answer = {"Q1": {"text": "Use ±7 days (p. 1).", "by": "pi", "date": "2026-03-05"}}
    redrawn = c.post("/api/trials/t1/flowmap/redraw", json={"answers": answer}, headers={"x-user": "u2"})
    assert redrawn.status_code == 200, redrawn.text
    job = c.get(f"/api/flowmap/jobs/{redrawn.json()['job_id']}", headers={"x-user": "u2"}).json()
    assert job["status"] == "done" and job["result"]["check"]["blocking"] == 0 and pipeline.calls[-1]["answers"]
    second = c.put("/api/trials/t1/flowmap", headers={"x-user": "u2"},
                   json={"fileSha256": sha, "action": "draft", "expectedVersion": 1, "answers": answer}).json()
    assert (second["version"], second["status"]) == (2, "draft")
    assert c.post("/api/trials/t1/flowmap/approve", json={"expectedVersion": 1}).status_code == 409  # stale
    approved = c.post("/api/trials/t1/flowmap/approve", json={"expectedVersion": 2}).json()
    assert (approved["version"], approved["status"]) == (3, "approved")
    saved = c.get("/api/trials/t1/flowmap").json()
    assert saved["status"] == "approved" and {q["id"]: q for q in saved["map"]["questions"]}["Q1"]["answer"]
    assert set(db.trial_flowmap_history.docs) == {"t1:1", "t1:2"}
    assert c.post("/api/trials/t1/flowmap/approve", json={"expectedVersion": 3}).status_code == 409  # already approved
    assert c.post("/api/trials/nothing/flowmap/redraw", json={"answers": {}}).status_code == 404
    assert "trial.flowmap_approve" in audits


def test_a_server_restart_during_a_run_is_reported_and_a_finished_job_still_opens(monkeypatch, tmp_path):
    c, _, _, _ = make(monkeypatch, tmp_path)
    started = upload(c).json()
    restarted, _, _, _ = make(monkeypatch, tmp_path)  # a new process: its in-memory job list is empty
    job = restarted.get(f"/api/flowmap/jobs/{started['job_id']}").json()
    assert job["status"] == "done" and job["result"]["fileSha256"] == started["fileSha256"]
    stuck = json.loads((tmp_path / "work" / "jobs" / f"{started['job_id']}.json").read_text(encoding="utf-8"))
    stuck.update({"id": "f" * 32, "status": "running"})
    (tmp_path / "work" / "jobs" / f"{'f' * 32}.json").write_text(json.dumps(stuck), encoding="utf-8")
    lost = restarted.get(f"/api/flowmap/jobs/{'f' * 32}").json()
    assert lost["status"] == "failed" and lost["error"]["code"] == "interrupted"
    assert "Upload the same file again" in lost["error"]["message"]
    assert restarted.get(f"/api/flowmap/jobs/{'f' * 32}", headers={"x-user": "u2"}).status_code == 404
    assert restarted.get("/api/flowmap/jobs/..%2Fx").status_code == 404


def test_an_upload_is_refused_before_anything_is_kept_when_the_server_cannot_finish(monkeypatch, tmp_path):
    missing_key = [{"id": "ai_key", "ok": False, "blocking": True, "detail": "OPENAI_API_KEY is not set."},
                   {"id": "llamaparse", "ok": False, "blocking": False, "detail": "LLAMA not set"}]
    c, _, pipeline, _ = make(monkeypatch, tmp_path, preflight_check=lambda: missing_key)
    refused = upload(c)
    assert refused.status_code == 503 and "OPENAI_API_KEY" in refused.json()["detail"]["message"]
    assert pipeline.calls == [] and not (tmp_path / "work").exists()
    ready = c.get("/api/flowmap/readiness").json()
    assert ready["ready"] is False and [x["id"] for x in ready["checks"]] == ["ai_key", "llamaparse"]
    assert c.get("/api/flowmap/readiness", headers={"x-role": "crc"}).status_code == 403


def test_offline_mode_refuses_uploads_and_redraws_even_with_an_api_key(monkeypatch, tmp_path):
    env = {"FLOWMAP_WORK_DIR": str(tmp_path / "work"), "OPENAI_API_KEY": "unused"}
    c, _, pipeline, _ = make(monkeypatch, tmp_path, preflight_check=lambda: routes.preflight.readiness(env))
    sha = upload(c).json()["fileSha256"]
    assert c.put("/api/trials/t1/flowmap", json={"fileSha256": sha}).status_code == 200

    env["KIT_OFFLINE"] = "1"
    for response in (
        upload(c),
        c.post(f"/api/flowmap/files/{sha}/answers", json={}),
        c.post("/api/trials/t1/flowmap/redraw", json={}),
    ):
        assert response.status_code == 503
        assert [check["id"] for check in response.json()["detail"]["checks"]] == ["offline_mode"]
    assert len(pipeline.calls) == 1
