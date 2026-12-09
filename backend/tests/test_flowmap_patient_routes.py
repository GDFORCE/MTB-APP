"""Patients on a flow-map trial (flowmap_patient_routes.py): enrol, record, read schedules, study-level record.

The database is a small in-memory stand-in for the collections these routes use, so no Mongo is needed. Dates in the
expectations were worked out by hand from the cycles example: Cycle 1 Day 1 on Mon 5 Jan 2026, 21-day cycles,
±2-day windows."""

import asyncio
import copy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, Header, HTTPException
from fastapi.testclient import TestClient

import flowmap_patient_routes as routes

EXAMPLE = Path(__file__).resolve().parents[1] / "app" / "flowmap" / "examples" / "cycles_toxicity.map.json"
MAP = json.loads(EXAMPLE.read_text(encoding="utf-8"))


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
        if sort:
            key, direction = sort[0]
            hits.sort(key=lambda d: d.get(key) or "", reverse=direction < 0)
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
            self.docs.append({**{k: v for k, v in flt.items()}, **copy.deepcopy(update.get("$setOnInsert") or {}),
                              **copy.deepcopy(update.get("$set") or {})})
        return SimpleNamespace(matched_count=0)


class DB:
    def __init__(self):
        for name in ("trial_flowmaps", "trial_flowmap_history", "trial_flowmap_study", "patients"):
            setattr(self, name, Coll())


TRIALS = {"T1", "T2", "T3"}


def roles(*names):
    def dependency(x_role: str = Header("crc")):
        if x_role not in names:
            raise HTTPException(403, "Insufficient role")
    return dependency


def current_user(x_role: str = Header("crc"), x_user: str = Header("u1")):
    return {"id": x_user, "role": x_role}


async def trial_for(user, trial_id):
    if trial_id not in TRIALS:
        raise HTTPException(404, "Trial not found")
    return {"id": trial_id}


def make(db):
    audit_log = []

    async def require_patient(user, patient_id):
        p = await db.patients.find_one({"id": patient_id})
        if not p:
            raise HTTPException(404, "Patient not found")
        return p

    async def audit(user, action, details, **kw):
        audit_log.append(action)

    app = FastAPI()
    app.include_router(routes.create_router(roles, current_user, db=db, trial_for=trial_for,
                                            require_patient=require_patient, audit=audit))
    return TestClient(app), audit_log


@pytest.fixture
def setup():
    db = DB()
    db.trial_flowmaps.docs += [
        {"trial_id": "T1", "version": 1, "status": "approved", "map": copy.deepcopy(MAP)},
        {"trial_id": "T2", "version": 1, "status": "draft", "map": copy.deepcopy(MAP)},
    ]
    client, audit_log = make(db)
    return db, client, audit_log


def run(coro):
    return asyncio.run(coro)


C1D1 = {"id": "e1", "input": "c1d1", "dates": {"effective": "2026-01-05"}, "fields": {}}


def enrol(db, record=None, role="crc", version=1, trial="T1"):
    return run(routes.enrolment_fields(db, trial, {"record": record or {"entries": [C1D1]}, "site": {}}, version,
                                       {"id": "u1", "role": role}))


def test_enrolment_needs_an_approved_unblocked_map_and_the_version_the_screen_showed(setup):
    db, client, _ = setup
    assert run(routes.enrolment_fields(db, "T3", None, None, {"id": "u1", "role": "crc"})) is None  # any other trial
    for trial, flowmap, version, status, text in (
            ("T3", {"record": {}}, None, 409, "no flow map"),
            ("T2", {"record": {}}, 1, 409, "draft"),
            ("T1", None, 1, 409, "reopen Add Patient"),
            ("T1", {"record": {}}, 0, 409, "has changed")):
        with pytest.raises(HTTPException) as caught:
            run(routes.enrolment_fields(db, trial, flowmap, version, {"id": "u1", "role": "crc"}))
        assert caught.value.status_code == status and text in str(caught.value.detail)
    with pytest.raises(HTTPException) as caught:
        enrol(db, {"entries": [{**C1D1, "input": "nope"}]})
    assert caught.value.status_code == 422
    with pytest.raises(HTTPException) as caught:  # an organisation admin enrols; the PI or CRC records what happened
        enrol(db, role="smo")
    assert caught.value.status_code == 422 and "PI or CRC" in caught.value.detail
    fields = enrol(db)
    assert fields["flowmap_version"] == 1 and fields["flowmap_revision"] == 0
    assert fields["flowmap"]["record"]["entries"][0]["recorded"]["role"] == "crc"

    assert client.get("/api/trials/T1/flowmap/enrolment").json()["problem"] is None
    assert "draft" in client.get("/api/trials/T2/flowmap/enrolment").json()["problem"]
    assert client.get("/api/trials/T3/flowmap/enrolment").status_code == 404


def test_preview_shows_the_dates_an_enrolment_would_give_and_stores_nothing(setup):
    db, client, _ = setup
    r = client.post("/api/trials/T1/flowmap/preview", json={"record": {"entries": [C1D1]}, "asOf": "2026-01-04"})
    assert r.status_code == 200
    occ = {o["key"]: o for o in r.json()["schedule"]["occurrences"]}
    # Cycle 1 Day 1 on 5 Jan; cycle 2 is 21 days later: 5 Jan + 21 = 26 Jan; windows ±2 days.
    assert (occ["dose#c1"]["target"], occ["dose#c1"]["earliest"], occ["dose#c1"]["latest"]) == \
        ("2026-01-05", "2026-01-03", "2026-01-07")
    assert occ["dose#c2"]["target"] == "2026-01-26"
    assert client.post("/api/trials/T1/flowmap/preview", json={"site": {"timezone": "Nowhere/City"}}).status_code == 422
    assert db.patients.docs == []


def patient(db, **extra):
    doc = {"id": "p1", "trial_id": "T1", "user_id": "pu1", "full_name": "A Patient", "subject_id": "SUBJ-1",
           "created_at": "2026-01-01", **enrol(db), **extra}
    db.patients.docs.append(doc)
    return doc


def test_staff_record_what_happened_and_the_server_works_the_dates_out(setup):
    db, client, audit_log = setup
    patient(db)
    r = client.get("/api/patients/p1/flowmap", params={"asOf": "2026-01-20"})
    body = r.json()
    assert r.status_code == 200 and body["revision"] == 0 and body["version"] == 1
    occ = {o["key"]: o for o in body["schedule"]["occurrences"]}
    # 20 Jan is after the window closed on 7 Jan and nothing was recorded.
    assert occ["dose#c1"]["status"] == "overdue"

    record = body["record"]
    record["steps"] = [{"key": "dose#c1", "status": "done", "date": "2026-01-06T09:15"}]
    saved = client.put("/api/patients/p1/flowmap", params={"asOf": "2026-01-20"},
                       json={"record": record, "site": {}, "revision": 0})
    assert saved.status_code == 200, saved.text
    occ = {o["key"]: o for o in saved.json()["schedule"]["occurrences"]}
    assert occ["dose#c1"]["status"] == "done" and saved.json()["revision"] == 1
    assert audit_log == ["patient.flowmap_record"]

    stale = client.put("/api/patients/p1/flowmap", json={"record": record, "site": {}, "revision": 0})
    assert stale.status_code == 409
    removed = client.put("/api/patients/p1/flowmap", json={"record": {**record, "entries": []}, "site": {}, "revision": 1})
    assert removed.status_code == 422 and "cannot be removed" in removed.json()["detail"]
    as_pi = client.put("/api/patients/p1/flowmap", headers={"x-role": "pi"}, json={
        "record": {**saved.json()["record"], "entries": saved.json()["record"]["entries"]
                   + [{"id": "e9", "input": "c1d1", "dates": {"effective": "2026-01-07"}, "fields": {}}]},
        "site": {}, "revision": 1})
    assert as_pi.status_code == 422 and "CRC only" in as_pi.json()["detail"]
    assert client.put("/api/patients/p1/flowmap", headers={"x-role": "sponsor"},
                      json={"record": record, "site": {}, "revision": 1}).status_code == 403


def test_the_patient_sees_their_own_schedule_without_the_record(setup):
    db, client, _ = setup
    patient(db)
    mine = client.get("/api/me/flowmap", headers={"x-role": "patient", "x-user": "pu1"}, params={"asOf": "2026-01-04"})
    assert mine.status_code == 200
    body = mine.json()
    assert "record" not in body and body["protocol"]["id"] == "SYNTHETIC-CYCLES"
    assert body["schedule"]["occurrences"][0]["key"] == "dose#c1"
    assert client.get("/api/patients/p1/flowmap", headers={"x-role": "patient", "x-user": "someone-else"}).status_code == 404
    assert client.get("/api/me/flowmap", headers={"x-role": "patient", "x-user": "nobody"}).status_code == 404


def test_list_screens_get_status_and_next_visit(setup):
    db, client, _ = setup
    patient(db)
    out = client.post("/api/flowmap/patients/summary", json={"ids": ["p1", "missing"], "asOf": "2026-01-04"}).json()
    assert list(out) == ["p1"]
    assert out["p1"]["status"] == "active"
    assert out["p1"]["next_visit"]["id"] == "dose#c1" and out["p1"]["next_visit"]["scheduled_date"] == "2026-01-05"
    late = client.post("/api/flowmap/patients/summary", json={"ids": ["p1"], "asOf": "2026-01-20"}).json()
    assert late["p1"]["status"] == "overdue"
    rows = [{"id": "p1", "trial_id": "T1", "flowmap": db.patients.docs[0]["flowmap"], "flowmap_version": 1},
            {"id": "kit", "trial_id": "T9", "status": "active"}]
    run(routes.summarize_patients(db, rows, "2026-01-04"))
    assert rows[0]["flowmap_schedule"] is True and rows[0]["next_visit"]["id"] == "dose#c1"
    assert "flowmap_schedule" not in rows[1] and rows[1]["status"] == "active"


def test_a_patient_stays_on_the_version_they_were_enrolled_on(setup):
    db, client, _ = setup
    patient(db)
    v1 = copy.deepcopy(db.trial_flowmaps.docs[0])
    v2_map = copy.deepcopy(MAP)
    v2_map["protocol"] = {**v2_map["protocol"], "title": "Version two"}
    db.trial_flowmap_history.docs.append({"_id": "T1:1", **v1})
    db.trial_flowmaps.docs[0] = {"trial_id": "T1", "version": 2, "status": "approved", "map": v2_map}
    body = client.get("/api/patients/p1/flowmap").json()
    assert body["version"] == 1 and body["map"]["protocol"]["title"] == MAP["protocol"]["title"]
    assert body["latest"] == {"version": 2, "status": "approved"}


def test_study_level_events_are_recorded_once_for_the_trial(setup):
    db, client, audit_log = setup
    db.trial_flowmaps.docs[0]["map"]["inputs"].append({
        "id": "closure", "kind": "INPUT-EVENT", "scope": "study", "name": "Enrolment closed", "dates": ["effective"],
        "recordedBy": ["sponsor"], "source": {"page": 1, "quote": "x"}})
    got = client.get("/api/trials/T1/flowmap/study").json()
    assert got["revision"] == 0 and [i["id"] for i in got["studyInputs"]] == ["closure"]
    entry = {"id": "s1", "input": "closure", "dates": {"effective": "2026-03-01"}, "fields": {}}
    saved = client.put("/api/trials/T1/flowmap/study", headers={"x-role": "sponsor"},
                       json={"record": {"entries": [entry]}, "revision": 0})
    assert saved.status_code == 200 and saved.json()["revision"] == 1
    assert client.put("/api/trials/T1/flowmap/study", headers={"x-role": "sponsor"},
                      json={"record": {"entries": [entry]}, "revision": 0}).status_code == 409
    assert client.put("/api/trials/T1/flowmap/study", headers={"x-role": "crc"},
                      json={"record": {"entries": [entry]}, "revision": 1}).status_code == 403
    assert "trial.flowmap_study_record" in audit_log


def test_a_rule_created_at_runtime_is_confirmed_on_its_map_version(setup):
    db, client, _ = setup
    db.trial_flowmaps.docs[0]["map"]["arrows"][0]["origin"] = "runtime"
    rule = db.trial_flowmaps.docs[0]["map"]["arrows"][0]["id"]
    r = client.post(f"/api/trials/T1/flowmap/rules/{rule}/confirm", json={"version": 1})
    assert r.status_code == 200
    assert db.trial_flowmaps.docs[0]["map"]["arrows"][0]["confirmed"] is True
    assert client.post("/api/trials/T1/flowmap/rules/nope/confirm", json={"version": 1}).status_code == 404


def test_the_patient_list_shows_ended_once_participation_ended():
    schedule = {"occurrences": [{"key": "v#1", "step": "v", "kind": "VISIT", "status": "overdue", "target": "2026-01-05"},
                                {"key": "v#2", "step": "v", "kind": "VISIT", "status": "cancelled", "ended": True,
                                 "target": "2026-03-05"}],
                "participation": {"ended": "2026-02-01", "reason": "death", "entry": "end1"}}
    assert routes.schedule_summary(schedule) == {"status": "ended", "next_visit": None}
