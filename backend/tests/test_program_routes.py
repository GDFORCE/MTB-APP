"""The protocol as code in the app (program_routes.py): Add Trial upload, review, settings, approval, enrolment, a
patient's record and dates, the patient's own view and the list summaries.

The pipeline is a stand-in that builds a real rule book (step 2) and a real program (step 3) with the scripted model of
the step-2 and step-3 tests, so every route below works on real outputs. The database is a small in-memory stand-in."""

import asyncio
import copy
import json
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, Header, HTTPException
from fastapi.testclient import TestClient

import program_routes as routes
from app.protocol_v3.schedule.run import ScheduleRun, ScheduleSettings
from app.protocol_v3.visits.run import VisitRun, VisitSettings

import test_protocol_v3_rulebook as rb
import test_protocol_v3_schedule as ts
from test_protocol_v3_visits import Scripted, build_step1, protocol_pdf


def _match(doc, flt):
    for key, want in flt.items():
        if isinstance(want, dict) and "$exists" in want:
            if (key in doc) != want["$exists"]:
                return False
        elif doc.get(key) != want:
            return False
    return True


class Coll:
    def __init__(self):
        self.docs = []

    async def find_one(self, flt, projection=None, sort=None):
        hits = [d for d in self.docs if _match(d, flt)]
        return copy.deepcopy({k: v for k, v in hits[0].items() if k != "_id"}) if hits else None

    async def replace_one(self, flt, doc, upsert=False):
        for i, d in enumerate(self.docs):
            if _match(d, flt):
                self.docs[i] = copy.deepcopy(doc)
                return SimpleNamespace(matched_count=1)
        if upsert:
            self.docs.append(copy.deepcopy(doc))
        return SimpleNamespace(matched_count=0)

    async def update_one(self, flt, update, upsert=False):
        for d in self.docs:
            if _match(d, flt):
                d.update(copy.deepcopy(update.get("$set") or {}))
                return SimpleNamespace(matched_count=1)
        if upsert:
            self.docs.append({**flt, **copy.deepcopy(update.get("$setOnInsert") or {}),
                              **copy.deepcopy(update.get("$set") or {})})
        return SimpleNamespace(matched_count=0)


class DB:
    def __init__(self):
        for name in ("trial_programs", "trial_program_history", "trial_flowmaps", "trial_kit_models", "patients",
                     "patient_program_revisions", "trials", "trial_briefs"):
            setattr(self, name, Coll())


def roles(*names):
    def dependency(x_role: str = Header("sponsor")):
        if x_role not in names:
            raise HTTPException(403, "Insufficient role")
    return dependency


def current_user(x_role: str = Header("sponsor"), x_user: str = Header("u1")):
    return {"id": x_user, "role": x_role}


def make_pipeline(declare=None):
    """A stand-in for the real pipeline: steps 2 and 3 on the test protocol, with the scripted model."""
    calls = []

    def pipeline(source, folder, *, live, no_llamaparse, log, on_stage, conditions, flowmap, visits, schedule):
        calls.append({"conditions": conditions, "flowmap": flowmap, "visits": visits, "schedule": schedule})
        step1 = folder / "step1"
        if not (step1 / "pages.json").is_file():
            build_step1(step1, protocol_pdf())
        for stage in ("pages", "visits", "schedule"):
            on_stage(stage, "running", "")
        VisitRun(step1, step1 / "visits", Scripted(rb.responder()), VisitSettings(parallel=2, per_minute=6000),
                 log=lambda m: None).execute()
        ScheduleRun(step1, step1 / "schedule", ts.Client(ts.responder()), ScheduleSettings(per_minute=6000),
                    log=lambda m: None).execute()
        if declare:
            path = step1 / "schedule" / "settings.json"
            path.write_text(json.dumps({"declared": declare, "answers": {}}), encoding="utf-8")
        stages = [{"stage": s, "status": "done", "detail": "ok"} for s in ("pages", "visits", "schedule")]
        for s in stages:
            on_stage(s["stage"], s["status"], s["detail"])
        return {"stages": stages}
    pipeline.calls = calls
    return pipeline


def make(monkeypatch, tmp_path, pipeline=None):
    monkeypatch.setenv("FLOWMAP_WORK_DIR", str(tmp_path / "work"))
    db = DB()
    db.trials.docs.append({"id": "T1", "protocol_id": "VX-01", "title": "Implant study"})
    audits = []

    async def trial_for(user, trial_id):
        if trial_id not in ("T1", "T2"):
            raise HTTPException(404, "Trial not found")
        return {"id": trial_id}

    async def require_patient(user, patient_id):
        patient = await db.patients.find_one({"id": patient_id})
        if not patient:
            raise HTTPException(404, "Patient not found")
        return patient

    async def audit(user, action, details, **kw):
        audits.append(action)

    app = FastAPI()
    app.include_router(routes.create_router(roles, current_user, db=db, trial_for=trial_for,
                                            require_patient=require_patient, audit=audit,
                                            pipeline=pipeline or make_pipeline(), background=False,
                                            preflight_check=lambda: []))
    return TestClient(app), db, audits


def upload(c):
    return c.post("/api/program/analyze", files={"file": ("protocol.pdf", protocol_pdf(), "application/pdf")})


def analysed(c):
    started = upload(c)
    assert started.status_code == 200, started.text
    job = c.get(f"/api/program/jobs/{started.json()['job_id']}").json()
    assert job["status"] == "done", job
    return job["result"]


def approved_trial(c):
    result = analysed(c)
    saved = c.put("/api/trials/T1/program", json={"fileSha256": result["fileSha256"], "action": "approve",
                                                  "expectedVersion": 0})
    assert saved.status_code == 200, saved.text
    return saved.json()


# ------------------------------------------------------------------------------------------------
# Add Trial

def test_add_trial_reads_the_protocol_into_a_program_and_saves_it_approved(monkeypatch, tmp_path):
    pipeline = make_pipeline()
    c, db, audits = make(monkeypatch, tmp_path, pipeline)
    result = analysed(c)
    # Only pages, the rule book and the program run: no condition list and no flow map are paid for.
    assert pipeline.calls == [{"conditions": False, "flowmap": False, "visits": True, "schedule": True}]
    state = result["state"]
    assert state["complete"] and state["readyForUse"], state["blockers"]
    assert state["tests"]["passed"] == state["tests"]["of"] == 8 and state["typical"]
    assert [v["id"] for v in result["ruleBook"]["visits"]] == ["V01", "V02", "V03", "V04", "V05", "V06"]
    assert {r["name"] for r in result["ruleBook"]["rules"]} >= {"Early termination visit after withdrawal"}
    paths = result["ruleBook"]["paths"]
    assert any(p["visits"] == ["V01"] and p["ending"] == "screen failure" for p in paths)
    eligibility = next(b for b in result["ruleBook"]["decisions"] if b["id"] == "B01")
    assert eligibility["at"] == "V01" and any(o["ends"] for o in eligibility["options"])
    assert any("V06" in o["adds"] for b in result["ruleBook"]["decisions"] for o in b["options"])
    cached_book = f"/api/program/analyses/{result['fileSha256']}/rule-book"
    assert c.get(cached_book).json() == result["ruleBook"]
    assert c.get(cached_book, headers={"x-user": "other"}).status_code == 404
    saved = c.put("/api/trials/T1/program", json={"fileSha256": result["fileSha256"], "action": "approve",
                                                  "expectedVersion": 0}).json()
    assert (saved["version"], saved["status"]) == (1, "approved")
    again = c.get("/api/trials/T1/program").json()
    assert again["state"]["readyForUse"] and again["ruleBook"]["counts"]["rules"] == 3
    assert again["ruleBook"]["paths"] == paths
    assert "trial.program_save" in audits
    stale = c.put("/api/trials/T1/program", json={"fileSha256": result["fileSha256"], "expectedVersion": 0})
    assert stale.status_code == 409


def test_a_setting_the_protocol_does_not_state_must_be_answered_before_approval(monkeypatch, tmp_path):
    declare = [{"name": "month_end", "question": "Which day when the month has no such day?",
                "choices": ["the last day of the month", "the first day of the next month"]}]
    c, db, _ = make(monkeypatch, tmp_path, make_pipeline(declare))
    result = analysed(c)
    assert not result["state"]["readyForUse"] and result["state"]["settings"]["unanswered"] == ["month_end"]
    refused = c.put("/api/trials/T1/program", json={"fileSha256": result["fileSha256"], "action": "approve",
                                                    "expectedVersion": 0})
    assert refused.status_code == 409 and "setting" in json.dumps(refused.json())
    draft = c.put("/api/trials/T1/program", json={"fileSha256": result["fileSha256"], "expectedVersion": 0}).json()
    assert draft["status"] == "draft"
    wrong = c.post("/api/trials/T1/program/answers", json={"answers": {"month_end": "whenever"}, "expectedVersion": 1})
    assert wrong.status_code == 400 and "choose one of" in wrong.text
    answered = c.post("/api/trials/T1/program/answers", json={"answers": {"month_end": "The last day of the month"},
                                                              "expectedVersion": 1}).json()
    assert answered["answers"] == {"month_end": "the last day of the month"} and answered["state"]["readyForUse"]
    approved = c.post("/api/trials/T1/program/approve", json={"expectedVersion": 2}).json()
    assert (approved["version"], approved["status"]) == (3, "approved")
    assert len(db.trial_program_history.docs) == 2  # versions 1 and 2 kept


def test_a_trial_uses_one_schedule_only(monkeypatch, tmp_path):
    c, db, _ = make(monkeypatch, tmp_path)
    db.trial_flowmaps.docs.append({"trial_id": "T1", "version": 1})
    result = analysed(c)
    refused = c.put("/api/trials/T1/program", json={"fileSha256": result["fileSha256"], "expectedVersion": 0})
    assert refused.status_code == 409 and "flow map" in refused.text


def test_readiness_says_which_engine_add_trial_uses(monkeypatch, tmp_path):
    c, _, _ = make(monkeypatch, tmp_path)
    monkeypatch.delenv("ADD_TRIAL_ENGINE", raising=False)
    assert c.get("/api/program/readiness").json()["engine"] == "brief"      # the default since 2026-12-07 (brief_routes.py)
    monkeypatch.setenv("ADD_TRIAL_ENGINE", "program")
    assert c.get("/api/program/readiness").json()["engine"] == "program"
    monkeypatch.setenv("ADD_TRIAL_ENGINE", "flowmap")
    assert c.get("/api/program/readiness").json()["engine"] == "flowmap"


# ------------------------------------------------------------------------------------------------
# Patients

def enrol(db, record, role="crc"):
    fields = asyncio.run(routes.enrolment_fields(db, "T1", {"record": record}, 1, {"id": "u2", "role": role}))
    db.patients.docs.append({"id": "P1", "trial_id": "T1", "user_id": "pat1", "full_name": "Asha Rao",
                             "subject_id": "SUBJ-0001", "created_at": "2027-01-04", **fields})
    return fields


def test_enrolment_asks_what_is_known_at_the_start_and_checks_the_record(monkeypatch, tmp_path):
    c, db, _ = make(monkeypatch, tmp_path)
    approved_trial(c)
    info = c.get("/api/trials/T1/program/enrolment", headers={"x-role": "crc"}).json()
    assert info["problem"] is None and info["entryVisits"] == [{"id": "V01", "name": "Screening"}]
    assert [i["id"] for i in info["startInputs"]] == ["I01"]  # eligibility is decided at the entry visit
    preview = c.post("/api/trials/T1/program/preview", headers={"x-role": "crc"},
                     json={"record": ts.record("2027-01-11"), "asOf": "2027-01-11"}).json()
    v03 = next(e for e in preview["schedule"]["visits"] if e["visit"] == "V03")
    assert v03["date"] == "2027-02-11" and v03["name"] == "Month 1"
    bad = c.post("/api/trials/T1/program/preview", headers={"x-role": "crc"},
                 json={"record": {"inputs": {"I99": [{"value": "x", "date": "2027-01-04"}]}}})
    assert bad.status_code == 422 and "I99" in bad.text
    choice = c.post("/api/trials/T1/program/preview", headers={"x-role": "crc"},
                    json={"record": {"inputs": {"I01": [{"value": "maybe", "date": "2027-01-04"}]}}})
    assert choice.status_code == 422 and "yes or no" in choice.text
    with pytest.raises(HTTPException) as refused:  # an organisation admin enrols; the PI or CRC records what happened
        enrol(db, ts.record("2027-01-11"), role="site")
    assert refused.value.status_code == 422


def test_a_patients_dates_are_worked_out_on_the_server_from_what_the_site_enters(monkeypatch, tmp_path):
    c, db, _ = make(monkeypatch, tmp_path)
    approved_trial(c)
    fields = enrol(db, {"inputs": {"I01": [{"value": "yes", "date": "2027-01-04"}]},
                        "visits": {"V01": [{"n": 1, "date": "2027-01-04", "status": "done"}],
                                   "V02": [{"n": 1, "date": "2027-01-11", "status": "done"}]}})
    assert fields["program_version"] == 1 and "asOf" not in fields["program"]["record"]
    staff = c.get("/api/patients/P1/program?asOf=2027-01-20", headers={"x-role": "crc"}).json()
    by = {(e["visit"], e["n"]): e for e in staff["schedule"]["visits"]}
    assert by[("V03", 1)]["date"] == "2027-02-11" and by[("V04", 1)]["status"] == "planned"
    assert staff["patient"]["full_name"] == "Asha Rao" and staff["revision"] == 0
    # Month 1 done two days late, then the participant withdraws: later visits are cancelled, the early termination
    # visit is planned within 30 days, and the record that was replaced is kept.
    record = copy.deepcopy(staff["record"])
    record["visits"]["V03"] = [{"n": 1, "date": "2027-02-13", "status": "done"}]
    record["inputs"]["I03"] = [{"value": "2027-03-01", "date": "2027-03-01"}]
    saved = c.put("/api/patients/P1/program?asOf=2027-03-02", headers={"x-role": "crc"},
                  json={"record": record, "revision": 0}).json()
    by = {(e["visit"], e["n"]): e for e in saved["schedule"]["visits"]}
    assert by[("V03", 1)]["date"] == "2027-02-13" and by[("V04", 1)]["status"] == "cancelled"
    assert by[("V06", 1)]["latest"] == "2027-03-31" and saved["schedule"]["ended"]["date"] == "2027-03-01"
    assert saved["revision"] == 1 and db.patient_program_revisions.docs[0]["revision"] == 0
    stale = c.put("/api/patients/P1/program", headers={"x-role": "crc"}, json={"record": record, "revision": 0})
    assert stale.status_code == 409
    assert c.put("/api/patients/P1/program", headers={"x-role": "sponsor"},
                 json={"record": record, "revision": 1}).status_code == 403
    # The sponsor sees no name; the patient sees their own schedule; the list shows status and next visit.
    sponsor = c.get("/api/patients/P1/program", headers={"x-role": "sponsor"}).json()
    assert "full_name" not in sponsor["patient"]
    mine = c.get("/api/me/program?asOf=2027-03-02", headers={"x-role": "patient", "x-user": "pat1"}).json()
    assert mine["protocol"]["id"] == "VX-01" and any(e["visit"] == "V06" for e in mine["schedule"]["visits"])
    summary = c.post("/api/program/patients/summary", headers={"x-role": "crc"},
                     json={"ids": ["P1"], "asOf": "2027-03-02"}).json()
    assert summary["P1"]["status"] == "ended" and summary["P1"]["next_visit"]["name"] == "Early termination"


def test_a_draft_or_an_older_version_cannot_be_enrolled_on(monkeypatch, tmp_path):
    c, db, _ = make(monkeypatch, tmp_path)
    result = analysed(c)
    c.put("/api/trials/T1/program", json={"fileSha256": result["fileSha256"], "expectedVersion": 0})
    with pytest.raises(HTTPException) as draft:
        asyncio.run(routes.enrolment_fields(db, "T1", {"record": {}}, 1, {"id": "u2", "role": "crc"}))
    assert draft.value.status_code == 409 and "draft" in draft.value.detail
    c.post("/api/trials/T1/program/approve", json={"expectedVersion": 1})
    with pytest.raises(HTTPException) as older:
        asyncio.run(routes.enrolment_fields(db, "T1", {"record": {}}, 1, {"id": "u2", "role": "crc"}))
    assert older.value.status_code == 409 and "changed" in older.value.detail
    assert asyncio.run(routes.enrolment_fields(db, "T2", None, None, {"id": "u2", "role": "crc"})) is None
