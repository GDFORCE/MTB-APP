"""Patients on a flow-map trial (stage D, step 2): enrol, record, and read schedules worked out on the server.

A flow-map patient's record is stored on the patient document, like kit's ``kit`` field:
- ``flowmap``: ``{"record": {entries, steps, answers, bookings, protocolVersion}, "site": {...}}``;
- ``flowmap_version``: the approved map version the patient follows. A later approval never moves them;
- ``flowmap_revision``: increases with every save, so two people saving at once cannot overwrite each other.

Pending invitations carry the same fields in ``patient_data``; acceptance copies them to the patient and creates no
visit rows. Every date is computed by the follower (``app/flowmap/follow.py``) on each read, from scratch.

Routes (all under ``/api``):
- ``GET  /trials/{id}/flowmap/enrolment``      whether patients can be enrolled, and what to record at enrolment
- ``POST /trials/{id}/flowmap/preview``        the schedule an enrolment record would give (nothing is stored)
- ``GET  /patients/{id}/flowmap``              the patient's map, record and schedule (staff with access, or the
  patient)
- ``PUT  /patients/{id}/flowmap``              save the record (PI, CRC); returns the new schedule
- ``GET  /me/flowmap``                         the signed-in patient's own schedule
- ``POST /flowmap/patients/summary``           status and next visit for several patients (list screens)
- ``GET/PUT /trials/{id}/flowmap/study``       the trial's study-level record (enrolment closure, …)
- ``POST /trials/{id}/flowmap/rules/{rule}/confirm``  confirm a rule created at runtime (one tap)

The patient routes need no switch: they only ever act on trials that already have a saved flow map, which only
exists when a flow map has been saved for the trial."""

from __future__ import annotations

import re
import time
from datetime import date
from typing import Any, Callable, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from app.flowmap import check_map, follow, required_inputs
from app.flowmap.graph import graph
from app.flowmap.record import RecordError, clean_record, clean_site, clean_study_record

STAFF_READ = ("sponsor", "cro", "pi", "crc", "smo", "site")
ENROL_ROLES = ("pi", "crc", "smo", "site")
RECORD_ROLES = ("pi", "crc")
STUDY_ROLES = ("sponsor", "cro", "pi")
CONFIRM_ROLES = ("sponsor", "cro", "pi", "crc")
# What a participant goes to: shown as their visits and used for "next visit". Reports, checks and decisions are
# staff work and never appear in the patient's own list.
PATIENT_KINDS = {"VISIT", "CONTACT", "DOSE", "PROCEDURE", "SAMPLE", "DISPENSE"}
OPEN = {"upcoming", "due", "overdue"}
ISO_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _stamp(user: dict) -> dict:
    return {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "by": user.get("id"), "role": user.get("role")}


def _as_of(value: Optional[str]) -> str:
    """The day the schedule is worked out for: the caller's own date (their device), else the server's."""
    if value in (None, ""):
        return date.today().isoformat()
    if not ISO_DAY.match(value):
        raise HTTPException(400, "asOf must be YYYY-MM-DD")
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as error:
        raise HTTPException(400, "asOf is not a real date") from error


def _record_error(error: RecordError) -> HTTPException:
    return HTTPException(422, str(error))


async def map_doc(db: Any, trial_id: str, version: Optional[int] = None) -> Optional[dict]:
    """A trial's saved flow map: the current one, or an earlier version from the history."""
    current = await db.trial_flowmaps.find_one({"trial_id": trial_id}, {"_id": 0})
    if current is None or version is None or int(current.get("version") or 0) == int(version):
        return current
    return await db.trial_flowmap_history.find_one({"_id": f"{trial_id}:{int(version)}"}, {"_id": 0})


async def study_doc(db: Any, trial_id: str) -> dict:
    doc = await db.trial_flowmap_study.find_one({"trial_id": trial_id}, {"_id": 0})
    return doc or {"trial_id": trial_id, "record": {"entries": []}, "revision": 0}


def enrol_problem(doc: Optional[dict]) -> Optional[str]:
    """Why nobody can be enrolled on this saved map yet (None = they can)."""
    if doc is None:
        return None
    if doc.get("status") != "approved":
        return "This trial's flow map is a draft. Approve it on the trial's flow map screen before enrolling patients."
    blocking = sum(1 for p in check_map(doc["map"]) if p.blocking)
    if blocking:
        return f"This trial's flow map has {blocking} blocking problem{'s' if blocking != 1 else ''}. Fix and approve it again."
    return None


async def enrolment_fields(db: Any, trial_id: str, flowmap: Optional[dict], version: Optional[int],
                           user: dict) -> Optional[dict]:
    """For ``POST /patients/invite``: the fields a flow-map trial's invitation stores, or None for any other trial.
    Raises 409 when the trial has a flow map but nobody can be enrolled on it yet, or when the screen enrolled on an
    older version; 422 when the record does not fit the map."""
    doc = await map_doc(db, trial_id)
    if doc is None:
        if flowmap is not None:
            raise HTTPException(409, "This trial has no flow map")
        return None
    problem = enrol_problem(doc)
    if problem:
        raise HTTPException(409, problem)
    if flowmap is None:
        raise HTTPException(409, "This trial's schedule is a flow map: reopen Add Patient to enrol on it")
    if version != doc.get("version"):
        raise HTTPException(409, "The trial's approved flow map has changed. Reopen Add Patient.")
    if not isinstance(flowmap, dict):
        raise HTTPException(422, "flowmap must be an object")
    raw = flowmap.get("record") or {}
    if user.get("role") not in RECORD_ROLES and any(raw.get(k) for k in ("entries", "steps", "answers", "bookings")):
        # An organisation admin enrols on the PI's behalf; what happened is recorded by the PI or CRC.
        raise HTTPException(422, "Only the PI or CRC records what happened; enrol without entries and they add them")
    try:
        site = clean_site(doc["map"], flowmap.get("site"))
        record = clean_record(doc["map"], raw, role=user.get("role"), stamp=_stamp(user))
    except RecordError as error:
        raise _record_error(error) from error
    return {"flowmap": {"record": record, "site": site}, "flowmap_version": int(doc["version"]),
            "flowmap_revision": 0}


def schedule_summary(schedule: dict) -> dict:
    """A patient's status and next visit, in the shape the patient list shows for everyone."""
    occs = [o for o in schedule.get("occurrences") or [] if o.get("kind") not in ("CHECK", "END")]
    if schedule.get("error"):
        return {"status": "no_visits", "next_visit": None, "error": schedule["error"]}
    visits = [o for o in occs if o.get("kind") in PATIENT_KINDS]
    if schedule.get("participation"):  # built-in end of participation (app/flowmap/participation.py)
        status = "ended"
    elif any(o.get("status") == "overdue" for o in occs):
        status = "overdue"
    elif not occs:
        status = "no_visits"
    elif not any(o.get("status") in OPEN or o.get("status") == "waiting" for o in occs):
        status = "completed"
    else:
        status = "active"
    ended = (schedule.get("participation") or {}).get("ended")
    # After the end, only what the protocol starts because of it (an early-termination visit) is a next visit; a visit
    # left overdue from before the end is for staff to record, not to book.
    nxt = next((o for o in visits if o.get("status") in OPEN
                and not (ended and str(o.get("booked") or o.get("target") or "") < ended)), None)
    return {"status": status, "next_visit": {
        "id": nxt["key"], "name": nxt.get("name") or nxt["step"], "seq": visits.index(nxt) + 1,
        "scheduled_date": nxt.get("booked") or nxt.get("target") or "", "status": "scheduled",
        "window_start": nxt.get("earliest"), "window_end": nxt.get("latest"),
    } if nxt else None}


async def schedule_for(db: Any, patient: dict, as_of: str) -> tuple[Optional[dict], dict]:
    """(the patient's map doc, the follower's result) on ``as_of``."""
    doc = await map_doc(db, patient["trial_id"], patient.get("flowmap_version"))
    if doc is None:
        return None, {"asOf": as_of, "error": "The trial's flow map is missing", "occurrences": []}
    data = patient.get("flowmap") or {}
    study = (await study_doc(db, patient["trial_id"]))["record"]
    try:
        result = await run_in_threadpool(follow, doc["map"], data.get("record") or {}, as_of,
                                         data.get("site") or None, study)
    except (KeyError, ValueError, TypeError) as error:  # a stored record the map can no longer read
        result = {"asOf": as_of, "error": f"The schedule could not be worked out: {type(error).__name__}: {error}",
                  "occurrences": []}
    return doc, result


async def summarize_patients(db: Any, patients: List[dict], as_of: Optional[str] = None) -> None:
    """Fill ``status``, ``next_visit`` and ``flowmap_schedule`` on the flow-map patients of a list, in place."""
    day = as_of or date.today().isoformat()
    for p in patients:
        if not p.get("flowmap"):
            continue
        _, result = await schedule_for(db, p, day)
        summary = schedule_summary(result)
        p["status"], p["next_visit"], p["flowmap_schedule"] = summary["status"], summary["next_visit"], True


class PreviewIn(BaseModel):
    record: Dict[str, Any] = Field(default_factory=dict)
    site: Dict[str, Any] = Field(default_factory=dict)
    asOf: Optional[str] = None


class RecordIn(BaseModel):
    record: Dict[str, Any] = Field(default_factory=dict)
    site: Dict[str, Any] = Field(default_factory=dict)
    revision: int


class StudyIn(BaseModel):
    record: Dict[str, Any] = Field(default_factory=dict)
    revision: int


class SummaryIn(BaseModel):
    ids: List[str] = Field(default_factory=list, max_length=500)
    asOf: Optional[str] = None


class ConfirmIn(BaseModel):
    version: int


def create_router(roles: Callable[..., Any], current_user: Callable[..., Any], *, db: Any,
                  trial_for: Callable[[dict, str], Any], require_patient: Callable[[dict, str], Any],
                  audit: Callable[..., Any]) -> APIRouter:
    """``roles(*names)``/``current_user`` are the server's auth dependencies; ``trial_for``/``require_patient`` its
    access checks (404/403); ``audit(user, action, details, **kw)`` its audit log."""
    router = APIRouter(prefix="/api")

    def staff_payload(patient: dict, doc: Optional[dict], result: dict, latest: Optional[dict], study: dict,
                      user: dict) -> dict:
        fmap = (doc or {}).get("map") or {}
        data = patient.get("flowmap") or {}
        # The sponsor's view is de-identified: no name.
        shown = ("id", "subject_id", "trial_id", "avatar_initials") if user.get("role") in ("sponsor", "cro")             else ("id", "full_name", "subject_id", "trial_id", "avatar_initials")
        return {
            "patient": {k: patient.get(k) for k in shown},
            "version": patient.get("flowmap_version"), "revision": int(patient.get("flowmap_revision") or 0),
            "latest": {"version": latest.get("version"), "status": latest.get("status")} if latest else None,
            "map": fmap, "graph": graph(fmap) if fmap else None,
            "requiredInputs": required_inputs(fmap) if fmap else None,
            "record": data.get("record") or {"entries": [], "steps": [], "answers": [], "bookings": []},
            "site": data.get("site") or {}, "study": study.get("record") or {"entries": []},
            "schedule": result,
        }

    async def load_patient(user: dict, patient_id: str) -> dict:
        if user["role"] == "patient":
            patient = await db.patients.find_one({"id": patient_id, "user_id": user["id"]}, {"_id": 0})
            if not patient:
                raise HTTPException(404, "Patient not found")
        else:
            patient = await require_patient(user, patient_id)
        if not patient.get("flowmap"):
            raise HTTPException(404, "This patient is not on a flow-map schedule")
        return patient

    async def patient_view(patient: dict, as_of: str) -> dict:
        doc, result = await schedule_for(db, patient, as_of)
        fmap = (doc or {}).get("map") or {}
        protocol = fmap.get("protocol") or {}
        return {"patient": {k: patient.get(k) for k in ("id", "full_name", "subject_id", "trial_id")},
                "protocol": {"id": protocol.get("id"), "title": protocol.get("title")},
                "version": patient.get("flowmap_version"), "graph": graph(fmap) if fmap else None,
                "schedule": result}

    @router.get("/trials/{trial_id}/flowmap/enrolment", dependencies=[Depends(roles(*STAFF_READ))])
    async def enrolment(trial_id: str, user=Depends(current_user)):
        await trial_for(user, trial_id)
        doc = await map_doc(db, trial_id)
        if doc is None:
            raise HTTPException(404, "This trial has no flow map")
        fmap = doc["map"]
        return {"version": doc["version"], "status": doc["status"], "problem": enrol_problem(doc),
                "protocol": fmap.get("protocol") or {}, "requiredInputs": required_inputs(fmap), "graph": graph(fmap)}

    @router.post("/trials/{trial_id}/flowmap/preview", dependencies=[Depends(roles(*STAFF_READ))])
    async def preview(trial_id: str, body: PreviewIn, user=Depends(current_user)):
        await trial_for(user, trial_id)
        doc = await map_doc(db, trial_id)
        if doc is None:
            raise HTTPException(404, "This trial has no flow map")
        try:
            site = clean_site(doc["map"], body.site)
            record = clean_record(doc["map"], body.record)
        except RecordError as error:
            raise _record_error(error) from error
        result = await run_in_threadpool(follow, doc["map"], record, _as_of(body.asOf), site or None,
                                         (await study_doc(db, trial_id))["record"])
        return {"version": doc["version"], "schedule": result}

    @router.get("/patients/{patient_id}/flowmap")
    async def read_patient(patient_id: str, asOf: Optional[str] = Query(None), user=Depends(current_user)):
        patient = await load_patient(user, patient_id)
        day = _as_of(asOf)
        if user["role"] == "patient":
            return await patient_view(patient, day)
        doc, result = await schedule_for(db, patient, day)
        latest = await db.trial_flowmaps.find_one({"trial_id": patient["trial_id"]}, {"_id": 0, "version": 1, "status": 1})
        return staff_payload(patient, doc, result, latest, await study_doc(db, patient["trial_id"]), user)

    @router.get("/me/flowmap", dependencies=[Depends(roles("patient"))])
    async def read_mine(asOf: Optional[str] = Query(None), user=Depends(current_user)):
        mine = await db.patients.find_one({"user_id": user["id"], "flowmap": {"$exists": True}}, {"_id": 0},
                                          sort=[("created_at", -1)])
        if not mine:
            raise HTTPException(404, "You are not on a flow-map schedule")
        return await patient_view(mine, _as_of(asOf))

    @router.put("/patients/{patient_id}/flowmap", dependencies=[Depends(roles(*RECORD_ROLES))])
    async def save_patient(patient_id: str, body: RecordIn, asOf: Optional[str] = Query(None),
                           user=Depends(current_user)):
        patient = await load_patient(user, patient_id)
        revision = int(patient.get("flowmap_revision") or 0)
        if body.revision != revision:
            raise HTTPException(409, "Someone else saved this patient's record. Reload it before saving.")
        doc = await map_doc(db, patient["trial_id"], patient.get("flowmap_version"))
        if doc is None:
            raise HTTPException(409, "The trial's flow map is missing")
        old = patient.get("flowmap") or {}
        try:
            site = clean_site(doc["map"], body.site)
            record = clean_record(doc["map"], body.record, previous=old.get("record"), role=user["role"],
                                  stamp=_stamp(user))
        except RecordError as error:
            raise _record_error(error) from error
        done = await db.patients.update_one(
            {"id": patient_id, "flowmap_revision": patient.get("flowmap_revision", 0)},
            {"$set": {"flowmap": {"record": record, "site": site}, "flowmap_revision": revision + 1}})
        if getattr(done, "matched_count", 1) != 1:
            raise HTTPException(409, "Someone else saved this patient's record. Reload it before saving.")
        added = len(record["entries"]) - len((old.get("record") or {}).get("entries") or [])
        await audit(user, "patient.flowmap_record",
                    f"Saved the flow-map record of patient {patient_id} (revision {revision + 1}, {added} new entries)",
                    target_id=patient_id, trial_id=patient["trial_id"])
        patient = {**patient, "flowmap": {"record": record, "site": site}, "flowmap_revision": revision + 1}
        doc, result = await schedule_for(db, patient, _as_of(asOf))
        latest = await db.trial_flowmaps.find_one({"trial_id": patient["trial_id"]}, {"_id": 0, "version": 1, "status": 1})
        return staff_payload(patient, doc, result, latest, await study_doc(db, patient["trial_id"]), user)

    @router.post("/flowmap/patients/summary", dependencies=[Depends(roles(*STAFF_READ))])
    async def summaries(body: SummaryIn, user=Depends(current_user)):
        out: Dict[str, Any] = {}
        day = _as_of(body.asOf)
        for pid in dict.fromkeys(body.ids):
            try:
                patient = await require_patient(user, pid)
            except HTTPException:
                continue
            if patient.get("flowmap"):
                _, result = await schedule_for(db, patient, day)
                out[pid] = schedule_summary(result)
        return out

    @router.get("/trials/{trial_id}/flowmap/study", dependencies=[Depends(roles(*STAFF_READ))])
    async def read_study(trial_id: str, user=Depends(current_user)):
        await trial_for(user, trial_id)
        doc = await map_doc(db, trial_id)
        if doc is None:
            raise HTTPException(404, "This trial has no flow map")
        study = await study_doc(db, trial_id)
        return {"record": study["record"], "revision": int(study.get("revision") or 0),
                "studyInputs": required_inputs(doc["map"])["studyInputs"]}

    @router.put("/trials/{trial_id}/flowmap/study", dependencies=[Depends(roles(*STUDY_ROLES))])
    async def save_study(trial_id: str, body: StudyIn, user=Depends(current_user)):
        await trial_for(user, trial_id)
        doc = await map_doc(db, trial_id)
        if doc is None:
            raise HTTPException(404, "This trial has no flow map")
        study = await study_doc(db, trial_id)
        revision = int(study.get("revision") or 0)
        if body.revision != revision:
            raise HTTPException(409, "Someone else saved the study record. Reload it before saving.")
        try:
            record = clean_study_record(doc["map"], body.record, previous=study["record"], stamp=_stamp(user))
        except RecordError as error:
            raise _record_error(error) from error
        if revision == 0 and not await db.trial_flowmap_study.find_one({"trial_id": trial_id}, {"_id": 0, "trial_id": 1}):
            await db.trial_flowmap_study.replace_one({"trial_id": trial_id},
                                                     {"trial_id": trial_id, "record": record, "revision": 1}, upsert=True)
        else:
            done = await db.trial_flowmap_study.update_one({"trial_id": trial_id, "revision": revision},
                                                           {"$set": {"record": record, "revision": revision + 1}})
            if getattr(done, "matched_count", 1) != 1:
                raise HTTPException(409, "Someone else saved the study record. Reload it before saving.")
        await audit(user, "trial.flowmap_study_record", f"Saved the study-level flow-map record of trial {trial_id}",
                    trial_id=trial_id)
        return {"record": record, "revision": revision + 1}

    @router.post("/trials/{trial_id}/flowmap/rules/{rule_id}/confirm", dependencies=[Depends(roles(*CONFIRM_ROLES))])
    async def confirm_rule(trial_id: str, rule_id: str, body: ConfirmIn, user=Depends(current_user)):
        """One tap: a rule created at runtime is confirmed on the map version it belongs to. It already applied."""
        await trial_for(user, trial_id)
        doc = await map_doc(db, trial_id, body.version)
        if doc is None:
            raise HTTPException(404, "No such flow map version")
        fmap = doc["map"]
        hit = False
        for coll in ("arrows", "steps"):
            for item in fmap.get(coll, []):
                if item.get("id") == rule_id and item.get("origin") == "runtime":
                    item["confirmed"], hit = True, True
        if not hit:
            raise HTTPException(404, "No rule created at runtime has that id")
        current = await db.trial_flowmaps.find_one({"trial_id": trial_id}, {"_id": 0, "version": 1})
        if current and int(current.get("version") or 0) == int(body.version):
            await db.trial_flowmaps.update_one({"trial_id": trial_id, "version": body.version}, {"$set": {"map": fmap}})
        else:
            await db.trial_flowmap_history.update_one({"_id": f"{trial_id}:{body.version}"}, {"$set": {"map": fmap}})
        await audit(user, "trial.flowmap_rule_confirm", f"Confirmed runtime rule {rule_id} of flow map version "
                    f"{body.version}", trial_id=trial_id)
        return {"confirmed": rule_id, "version": body.version}

    return router
