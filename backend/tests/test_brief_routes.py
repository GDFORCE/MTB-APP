"""The brief engine in the app (brief_routes.py): Add Trial upload -> reviewer questions -> answers -> template ->
save -> enrolment -> a patient's record and dates -> summaries.

The pipeline is a scripted stand-in (no AI calls): "extract" stops at one question, then writes a small but real
handoff (brief.json + report.md); "template" writes a small real schedule.py and checks it with the real
template_runner. Everything after that is real: engine_cli view, the sandboxed template run, record cleaning, the
schedule shape. The database is the in-memory stand-in in fake_db.py."""

import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import brief_routes as routes
import brief_service as bs
from fake_db import DB, Coll, current_user, roles

BRIEF = {
    "protocol": {"id": "BR-01", "title": "Tiny study", "version": "1", "sponsor": "S", "design": "d", "max_duration_weeks": 3},
    "time_convention": {"anchor_visit": "V2", "day_zero_exists": False, "week_to_day": "day = 7*week + 1",
                        "target_date": "anchor_date + (day - 1)", "targets_from": "actual_anchor",
                        "src": {"pages": [1], "blocks": [], "rules": []}},
    "schedules": [{"id": "main", "name": "Main", "table_ids": [], "who": "all", "selected_by": None,
                   "src": {"pages": [1], "blocks": [], "rules": []}}],
    "periods": [{"id": "TP", "name": "Treatment", "from_visit": "V2", "to_visit": "V3", "max_weeks": 3,
                 "extendable_by": None, "src": {"pages": [1], "blocks": [], "rules": []}}],
    "visits": [
        {"id": "V1", "name": "Screening", "schedule": "main", "period": "SCR", "week": "-1", "day": None, "day_from": -7,
         "day_to": -1, "window_before": None, "window_after": None, "anchor": "V2", "mode": "onsite", "dose": None,
         "last_dose": False, "note": None, "src": {"pages": [2], "blocks": [], "rules": []}},
        {"id": "V2", "name": "Baseline", "schedule": "main", "period": "TP", "week": "0", "day": 1, "day_from": None,
         "day_to": None, "window_before": None, "window_after": None, "anchor": "V2", "mode": "onsite", "dose": 1,
         "last_dose": False, "note": None, "src": {"pages": [2], "blocks": [], "rules": []}},
        {"id": "V3", "name": "Week 2", "schedule": "main", "period": "TP", "week": "2", "day": 15, "day_from": None,
         "day_to": None, "window_before": 3, "window_after": 3, "anchor": "V2", "mode": "onsite", "dose": None,
         "last_dose": False, "note": None, "src": {"pages": [2], "blocks": [], "rules": []}}],
    "activities": [{"schedule": "main", "activity": "vital_signs", "variant": None, "visits": ["V1", "V2", "V3"],
                    "condition": None, "note": None, "src": {"pages": [2], "blocks": [], "rules": []}}],
    "relations": [], "decisions": [],
    "events": [{"id": "E1", "name": "Withdrawal", "trigger": "leaves the study", "inputs": [], "changes_dates": True,
                "effects": [{"case": "default", "effect": "later visits cancelled"}], "note": None,
                "src": {"pages": [3], "blocks": [], "rules": []}}],
    "inputs": [{"id": "screening_date", "type": "date", "stage": "initial", "choices": None, "triggers": [], "note": None},
               {"id": "eligible", "type": "bool", "stage": "V1", "choices": None, "triggers": [], "note": None},
               {"id": "actual_visit_dates", "type": "map", "stage": "ongoing", "choices": None, "triggers": [], "note": None}],
    "conflicts": [{"id": "C1", "issue": "i", "side_a": None, "side_b": None, "assumption": "Target from actual V2",
                   "needs_human": True, "question": "Are targets counted from the actual baseline?",
                   "options": ["Target from actual V2", "Target from planned V2"], "answer": "Target from actual V2",
                   "resolved_by": "human"}],
    "not_scheduling": [], "dropped": [],
}
BRIEF_MD = """# Protocol Brief — BR-01
### 8. Scheduling rules for the programmer
S1 [V2] WHEN always -> V2 = Day 1 | inputs: actual_visit_dates | if input missing: undated | source: (p2)
S2 [V3] WHEN always -> V3 = V2 + 14 days, window -3/+3 | inputs: - | if input missing: undated | source: (p2)
S3 [E1] WHEN withdrawal -> later visits cancelled | inputs: events | if input missing: - | source: (p3)
### 9. All patient paths
P1 normal: V1 -> V2 -> V3. P2 withdrawal after V2.
### 10. Inputs the user must supply
"""
TEMPLATE = '''
from datetime import date, timedelta

def nominal_dates(anchor):
    return {"V2": anchor.isoformat(), "V3": (anchor + timedelta(days=14)).isoformat()}  # S1 S2

def generate_schedule(inputs, today):
    actual = inputs.get("actual_visit_dates") or {}
    base = actual.get("V2")
    gone = next((e["date"] for e in inputs.get("events") or [] if e["id"] == "E1"), None)  # S3
    visits = [{"id": "V1", "visit": "V1", "n": 1, "name": "Screening", "status": "done" if "V1" in actual else "planned",
               "target": inputs.get("screening_date"), "window_start": None, "window_end": None, "actual": actual.get("V1"),
               "dose_status": None, "rules": [], "note": ""}]
    if not base:
        visits.append({"id": "V2", "visit": "V2", "n": 1, "name": "Baseline", "status": "undated", "target": None,
                       "window_start": None, "window_end": None, "actual": None, "dose_status": None, "rules": ["S1"],
                       "note": "baseline date"})
        return {"schedule": ["main"], "path": ["P1"], "visits": visits, "ended": None, "pending_inputs": [], "flags": []}
    b = date.fromisoformat(base)
    t = b + timedelta(days=14)  # S2
    visits.append({"id": "V2", "visit": "V2", "n": 1, "name": "Baseline", "status": "done", "target": base,
                   "window_start": None, "window_end": None, "actual": base, "dose_status": "given", "rules": ["S1"], "note": ""})
    status = "cancelled" if gone and gone < t.isoformat() else "planned"
    visits.append({"id": "V3", "visit": "V3", "n": 1, "name": "Week 2", "status": status, "target": t.isoformat(),
                   "window_start": (t - timedelta(days=3)).isoformat(), "window_end": (t + timedelta(days=3)).isoformat(),
                   "actual": None, "dose_status": None, "rules": ["S2"], "note": ""})
    return {"schedule": ["main"], "path": ["P2" if gone else "P1"], "visits": visits,
            "ended": {"date": gone, "why": "withdrawal"} if gone else None, "pending_inputs": [], "flags": []}

PATH_EXAMPLES = {"P1": {"actual_visit_dates": {"V2": "2027-01-04"}, "today": "2027-01-05"},
                 "P2": {"actual_visit_dates": {"V2": "2027-01-04"}, "events": [{"id": "E1", "date": "2027-01-08"}],
                        "today": "2027-01-09"}}
SKIPPED = {}
'''


def scripted_engine():
    calls = []

    def engine(cmd, run, stdin=None):
        calls.append(cmd)
        if cmd == "extract":
            answered = (run / "50_answers.json").exists()
            (run / "progress.json").write_text(json.dumps({"stages": {
                s: "done" for s in ("parse", "render", "skeleton", "tables", "sweep", "merge", "fix")} | (
                {"review": "done", "apply": "done", "narrative": "done", "handoff": "done"} if answered else {"review": "waiting"})}))
            if not answered:
                return {"status": "awaiting_review", "pending": ["C1"]}
            h = run / "handoff"
            h.mkdir(exist_ok=True)
            (h / "brief.json").write_text(json.dumps(BRIEF), encoding="utf-8")
            (h / "brief.md").write_text(BRIEF_MD, encoding="utf-8")
            (h / "report.md").write_text("# Extraction report\n\nOpen errors: 0   warnings: 0\n", encoding="utf-8")
            return {"status": "done", "pending": []}
        if cmd == "questions":
            return {"questions": [] if (run / "50_answers.json").exists() else [
                {"id": "C1", "question": BRIEF["conflicts"][0]["question"], "issue": "i", "allow_custom": True,
                 "options": [{"index": 0, "text": "Target from actual V2", "recommended": True},
                             {"index": 1, "text": "Target from planned V2", "recommended": False}],
                 "side_a": {"pages": [2], "summary": "a", "protocol_text": "quote a"}, "side_b": None}], "pending": []}
        if cmd == "answer":
            assert stdin == {"C1": {"option": 0}}
            (run / "50_answers.json").write_text(json.dumps(stdin))
            return {"pending": []}
        if cmd == "template":
            t = run / "template"
            t.mkdir(exist_ok=True)
            (t / "schedule.py").write_text(TEMPLATE, encoding="utf-8")
            metadata = {"notes": "Template writer notes"}
            (t / "status.json").write_text(json.dumps(metadata), encoding="utf-8")
            return metadata
        return bs.cli(cmd, run)                                # "view": the real engine_cli
    engine.calls = calls
    return engine


def make(monkeypatch, tmp_path, engine):
    monkeypatch.setenv("FLOWMAP_WORK_DIR", str(tmp_path / "work"))
    db = DB()
    for name in ("trial_briefs", "trial_brief_history", "patient_brief_revisions"):
        setattr(db, name, Coll())
    DB.__getitem__ = lambda self, name: getattr(self, name)
    db.trials.docs.append({"id": "T1", "protocol_id": "BR-01", "title": "Tiny study"})
    audits = []

    async def trial_for(user, trial_id, work=True):
        return {"id": trial_id}

    async def require_patient(user, patient_id):
        p = await db.patients.find_one({"id": patient_id})
        if not p:
            from fastapi import HTTPException
            raise HTTPException(404, "Patient not found")
        return p

    async def audit(user, action, text, **kw):
        audits.append(action)

    events = []

    async def notify(event, **details):
        import copy
        events.append((event, copy.deepcopy(details)))      # the job dict changes later

    app = FastAPI()
    app.include_router(routes.create_router(roles, current_user, db=db, trial_for=trial_for, require_patient=require_patient,
                                            audit=audit, engine=engine, background=False,
                                            preflight_check=lambda: [{"id": "ai_key", "ok": True, "blocking": True, "detail": "set"}],
                                            notify=notify))
    client = TestClient(app)
    client.events = events
    return client, db, audits


def upload(client):
    return client.post("/api/brief/analyze", files={"file": ("p.pdf", b"%PDF-1.4 tiny", "application/pdf")})


def test_add_trial_questions_template_save_enrol_dates(monkeypatch, tmp_path):
    engine = scripted_engine()
    client, db, audits = make(monkeypatch, tmp_path, engine)

    started = upload(client).json()
    job = client.get(f"/api/brief/jobs/{started['job_id']}").json()
    assert job["status"] == "questions" and job["questions"][0]["id"] == "C1"
    assert [s["status"] for s in job["stages"]][:3] == ["done", "done", "done"]
    assert client.post("/api/trials/T1/brief", json={"fileSha256": started["fileSha256"]}).status_code == 405
    assert client.put("/api/trials/T1/brief", json={"fileSha256": started["fileSha256"]}).status_code == 409   # no brief yet

    job = client.post(f"/api/brief/jobs/{started['job_id']}/answers", json={"answers": {"C1": {"option": 0}}}).json()
    assert job["status"] == "done" and engine.calls[-2:] == ["template", "view"]
    result = job["result"]
    assert result["template"] == {"notes": "Template writer notes"}
    assert [v["id"] for v in result["visits"]] == ["V1", "V2", "V3"] and result["openErrors"] == 0
    assert [i["id"] for i in result["inputs"]] == ["screening_date", "eligible", "actual_visit_dates"]

    saved = client.put("/api/trials/T1/brief", json={"fileSha256": started["fileSha256"]}).json()
    assert saved["status"] == "ready" and saved["version"] == 1 and saved["template"] == result["template"]
    assert client.get("/api/trials/T1/brief").json()["view"]["protocol"]["id"] == "BR-01"
    assert client.put("/api/trials/T1/brief", json={"fileSha256": started["fileSha256"]}).status_code == 409  # stale version

    en = client.get("/api/trials/T1/brief/enrolment", headers={"x-role": "crc"}).json()
    assert en["problem"] is None and en["entryVisits"] == [{"id": "V1", "name": "Screening"}]
    assert [i["id"] for i in en["startInputs"]] == ["screening_date"]
    assert {i["id"] for i in en["inputs"]} == {"screening_date", "eligible", "E1"}     # visits entered as visits

    rec = {"inputs": {"screening_date": [{"value": "2027-01-01"}]}, "visits": {"V2": [{"n": 1, "date": "2027-01-04", "status": "done"}]}}
    pv = client.post("/api/trials/T1/brief/preview", json={"record": rec, "asOf": "2027-01-05"}, headers={"x-role": "crc"}).json()
    rows = {v["visit"]: v for v in pv["schedule"]["visits"]}
    assert rows["V3"]["date"] == "2027-01-18" and rows["V3"]["earliest"] == "2027-01-15" and rows["V3"]["latest"] == "2027-01-21"
    assert rows["V3"]["activities"] == ["vital signs"]
    bad = client.post("/api/trials/T1/brief/preview", json={"record": {"inputs": {"nope": [{"value": 1, "date": "2027-01-01"}]}}},
                      headers={"x-role": "crc"})
    assert bad.status_code == 422

    # invitation fields (what server.py stores), then a patient on the brief
    import asyncio
    fields = asyncio.run(routes.enrolment_fields(db, "T1", {"record": rec}, 1, {"role": "crc"}))
    assert fields["brief_version"] == 1 and fields["brief"]["record"]["visits"]["V2"][0]["date"] == "2027-01-04"
    with pytest.raises(Exception):
        asyncio.run(routes.enrolment_fields(db, "T1", None, 1, {"role": "crc"}))       # must enrol on the brief
    db.patients.docs.append({"id": "P1", "trial_id": "T1", "user_id": "pu", "full_name": "Ann", "subject_id": "S-1", **fields})

    view = client.get("/api/patients/P1/brief", params={"asOf": "2027-01-05"}, headers={"x-role": "crc"}).json()
    assert view["revision"] == 0 and view["enrolment"]["visits"][0]["id"] == "V1"
    withdrawn = {**rec, "inputs": {**rec["inputs"], "E1": [{"value": "2027-01-08"}]}}
    after = client.put("/api/patients/P1/brief", json={"record": withdrawn, "revision": 0}, params={"asOf": "2027-01-09"},
                       headers={"x-role": "crc"}).json()
    rows = {v["visit"]: v for v in after["schedule"]["visits"]}
    assert rows["V3"]["status"] == "cancelled" and after["schedule"]["ended"]["date"] == "2027-01-08"
    assert db.patient_brief_revisions.docs[0]["record"] == fields["brief"]["record"]           # replaced record kept
    assert client.put("/api/patients/P1/brief", json={"record": withdrawn, "revision": 0},
                      headers={"x-role": "crc"}).status_code == 409                               # stale revision
    assert client.put("/api/patients/P1/brief", json={"record": withdrawn, "revision": 1},
                      headers={"x-role": "sponsor"}).status_code == 403                           # sponsor cannot record

    mine = client.get("/api/me/brief", params={"asOf": "2027-01-09"}, headers={"x-role": "patient", "x-user": "pu"}).json()
    assert mine["protocol"]["id"] == "BR-01" and mine["schedule"]["visits"]
    sponsor = client.get("/api/patients/P1/brief", headers={"x-role": "sponsor"}).json()
    assert "full_name" not in sponsor["patient"]

    p2 = {**rec, "visits": {**rec["visits"], "V1": [{"n": 1, "date": "2027-01-01", "status": "done"}]}}
    db.patients.docs.append({"id": "P2", "trial_id": "T1", **{**fields, "brief": {"record": p2}}})
    summary = client.post("/api/brief/patients/summary", json={"ids": ["P1", "P2"], "asOf": "2027-01-05"},
                          headers={"x-role": "crc"}).json()
    assert summary["P2"]["status"] == "active" and summary["P2"]["next_visit"]["scheduled_date"] == "2027-01-18"
    assert summary["P1"]["status"] == "ended"
    patients = [dict(p) for p in db.patients.docs]
    asyncio.run(routes.summarize_patients(db, patients, "2027-01-05"))
    assert all(p["brief_schedule"] for p in patients)
    assert {"trial.brief_analyze", "trial.brief_answers", "trial.brief_save", "patient.brief_record"} <= set(audits)
    # notifications (2026-12-21): analysis finished (questions, then done) and a record saved with its schedules
    finished = [d["job"]["status"] for e, d in client.events if e == "job_finished"]
    assert finished[:2] == ["questions", "done"]
    saved = next(d for e, d in client.events if e == "record_saved")
    assert saved["new"]["inputs"]["E1"] and not saved["old"]["inputs"].get("E1")
    assert saved["before"]["visits"] and saved["after"]["ended"]["date"] == "2027-01-08"


def test_legacy_template_verdict_does_not_gate_use(monkeypatch, tmp_path):
    import asyncio

    engine = scripted_engine()
    client, db, _ = make(monkeypatch, tmp_path, engine)
    started = upload(client).json()
    client.post(f"/api/brief/jobs/{started['job_id']}/answers", json={"answers": {"C1": {"option": 0}}})
    run = routes.run_dir(started["fileSha256"])
    legacy = {"passed": False, "rounds": 4, "report": ["Legacy check failed"], "notes": "Legacy notes"}
    (run / "template" / "status.json").write_text(json.dumps(legacy), encoding="utf-8")
    (run / "progress.json").write_text(json.dumps({"stages": {"template": "error"}}), encoding="utf-8")
    engine.calls.clear()
    resumed = upload(client).json()
    job = client.get(f"/api/brief/jobs/{resumed['job_id']}").json()
    assert "template" not in engine.calls
    assert job["stages"][-1]["status"] == "done"
    assert job["result"]["template"] == {"notes": "Legacy notes"}

    saved = client.put("/api/trials/T1/brief", json={"fileSha256": started["fileSha256"]}).json()
    assert saved["status"] == "ready" and saved["template"] == {"notes": "Legacy notes"}
    stored = db.trial_briefs.docs[0]
    stored["status"] = "template_failed"
    stored["template"].update(legacy)
    stored["view"]["template"] = legacy
    fetched = client.get("/api/trials/T1/brief").json()
    assert fetched["status"] == "ready" and fetched["view"]["template"] == {"notes": "Legacy notes"}
    en = client.get("/api/trials/T1/brief/enrolment", headers={"x-role": "crc"}).json()
    assert en["status"] == "ready" and en["problem"] is None
    assert asyncio.run(routes.enrolment_fields(db, "T1", {"record": {}}, 1, {"role": "crc"}))["brief_version"] == 1
    pv = client.post("/api/trials/T1/brief/preview", json={"record": {}}, headers={"x-role": "crc"}).json()
    assert pv["schedule"]["visits"] and not pv["schedule"].get("error")

    fixed = scripted_engine()
    client2, _, _ = make(monkeypatch, tmp_path, fixed)        # same work folder: the analysis is reused
    job2 = client2.post(f"/api/brief/analyses/{started['fileSha256']}/template").json()
    assert job2["status"] == "done" and job2["result"]["template"] == {"notes": "Template writer notes"}
    assert fixed.calls[0] == "template"

    stored["template"]["code"] = None
    missing = client.get("/api/trials/T1/brief/enrolment", headers={"x-role": "crc"}).json()
    assert missing["status"] == "template_missing" and missing["problem"]


def test_template_sandbox_refuses_unsafe_code(tmp_path):
    out = bs.run_template("import os\ndef generate_schedule(i, t):\n    return {}\n", {}, "2027-01-01", tmp_path)
    assert not out["ok"] and "import of os is not allowed" in out["error"]
    out = bs.run_template("def generate_schedule(i, t):\n    return open('x')\n", {}, "2027-01-01", tmp_path)
    assert not out["ok"] and "open is not allowed" in out["error"]
    out = bs.run_template("def generate_schedule(i, t):\n    while True: pass\n", {}, "2027-01-01", tmp_path)
    assert not out["ok"] and "did not finish" in out["error"]
    out = bs.run_template("def generate_schedule(i, t):\n    raise NotImplementedError('brief silent: X')\n", {}, "2027-01-01", tmp_path)
    assert not out["ok"] and "brief silent" in out["error"]


def test_another_paths_visits_stay_not_applicable():
    """NCT00090064: an MDMA participant saw every placebo-only Stage 2 visit because the template's "not_applicable"
    was turned into "waiting"; the screens leave not_applicable visits out."""
    import brief_service as bs

    brief = {"visits": [{"id": "V17", "name": "Visit 17"}, {"id": "V2_18", "name": "Visit 2-18"}], "decisions": [],
             "events": [], "inputs": []}
    value = {"visits": [{"visit": "V17", "status": "done", "actual": "2026-04-13"},
                        {"visit": "V2_18", "status": "not_applicable", "note": "not needed (arm = MDMA)"}]}
    out = bs.normalize(brief, value, "2026-12-09")
    assert [(v["visit"], v["status"]) for v in out["visits"]] == [("V17", "done"), ("V2_18", "not_applicable")]


def test_every_status_a_template_may_return_reaches_the_screens():
    """The template contract lists the statuses; the server must pass each one on (an unknown one became "waiting",
    which is how an MDMA participant saw every placebo-only Stage 2 visit, 2026-12-09)."""
    import re
    from pathlib import Path
    import brief_service as bs

    text = (Path(__file__).resolve().parents[1] / "brief_engine" / "prompts" / "template_writer.md").read_text(encoding="utf-8")
    listed = re.search(r"`status`:\s*([a-z_ |]+)", text).group(1)
    statuses = [x.strip() for x in listed.split("|") if x.strip()]
    assert "not_applicable" in statuses
    assert not [x for x in statuses if x not in bs.STATUS], "add these to brief_service.STATUS"
    assert bs.STATUS["not_applicable"] == "not_applicable"


def test_a_visit_due_before_the_end_and_not_recorded_is_missed_not_cancelled():
    import brief_service as bs

    brief = {"visits": [{"id": "V6"}, {"id": "V11"}], "decisions": [], "events": [], "inputs": []}
    value = {"visits": [{"visit": "V6", "status": "planned", "target": "2026-01-16"},
                        {"visit": "V11", "status": "planned", "target": "2026-02-12"}],
             "ended": {"date": "2026-01-20", "why": "withdrawal"}}
    out = bs.normalize(brief, value, "2026-01-21")
    assert [(v["visit"], v["status"]) for v in out["visits"]] == [("V6", "missed"), ("V11", "cancelled")]


def test_the_patient_view_follows_the_template_before_the_brief_fields():
    """2026-12-09: the app takes per-patient placement from the template's answer (where a question is asked, which are
    not asked, the procedures at a visit) and uses brief.json's fields only when the answer is silent."""
    import brief_service as bs

    brief = {"visits": [{"id": "A_W4"}, {"id": "B_W8"}], "decisions": [], "events": [], "inputs": [],
             "activities": [{"activity": "biopsy", "visits": ["B_W8"]}, {"activity": "ecg", "visits": ["B_W8"]}]}
    value = {"visits": [{"visit": "A_W4", "status": "not_applicable"},
                        {"visit": "B_W8", "status": "planned", "target": "2027-03-01", "activities": ["ecg"]}],
             "inputs_at": {"resp": "B_W8"}, "inputs_not_needed": ["arm_a_only"]}
    out = bs.normalize(brief, value, "2027-01-05")
    assert out["askedAt"] == {"resp": "B_W8"} and out["notAsked"] == ["arm_a_only"]
    assert [v["activities"] for v in out["visits"]] == [[], ["ecg"]]          # the template's own list for B_W8
    value["visits"][1].pop("activities")
    assert bs.normalize(brief, value, "2027-01-05")["visits"][1]["activities"] == ["biopsy", "ecg"]   # the fallback
