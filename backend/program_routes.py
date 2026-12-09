"""The protocol as code in the app (2026-12-01): Add Trial reads the protocol into a schedule rule book (step 2) and a
schedule program (step 3), a person reviews and approves it, and every patient's dates are worked out on the server by
that program, from what the site has entered, on each read.

Which engine Add Trial uses is the server setting ``ADD_TRIAL_ENGINE``: ``program`` (the default) or ``flowmap``.
Trials already saved with a kit model or a flow map keep working on their own routes; a trial uses one engine only.

Routes (all under ``/api``):
- ``GET  /program/readiness``                 whether this server can make a real run, and which engine Add Trial uses
- ``POST /program/analyze``                   a PDF -> a job: pages, rule book, schedule program (paid calls start here)
- ``GET  /program/jobs/{job_id}``             its stages and, when done, what the reviewer sees
- ``PUT  /trials/{id}/program``               save with the trial, as a draft or approved (answers to settings included)
- ``GET  /trials/{id}/program``               the saved program's review
- ``POST /trials/{id}/program/answers``       answer settings: a new draft version, tests rerun with no AI
- ``POST /trials/{id}/program/approve``       approve the saved draft once it is ready for use
- ``GET  /trials/{id}/program/enrolment``     whether patients can be enrolled, and what Add Patient asks
- ``POST /trials/{id}/program/preview``       the schedule an enrolment record would give (nothing is stored)
- ``GET  /patients/{id}/program``             the patient's record and schedule (staff with access, or the patient)
- ``PUT  /patients/{id}/program``             save the record (PI, CRC); returns the new schedule
- ``GET  /me/program``                        the signed-in patient's own schedule
- ``POST /program/patients/summary``          status and next visit for several patients (list screens)

Storage, new collections only: ``trial_programs`` (a trial's current program, with everything needed to rerun its
tests), ``trial_program_history`` (replaced versions) and ``patient_program_revisions`` (each replaced patient record,
so a correction never loses what was there). Patients and pending invitations carry ``program`` ``{record}``,
``program_version`` (pinned: a later approval never moves them) and ``program_revision`` (409 on a stale save).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import threading
import time
import uuid
from datetime import date
from pathlib import Path
from typing import Any, Callable, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from app.flowmap import preflight
from app.flowmap.pipeline import run_pipeline
from app.protocol_v3.schedule import service
from flowmap_trial_routes import _add_uploader, _job_path, _own_folder, _persist, _short, _uploaders, work_root

MAX_BYTES = 25 * 1024 * 1024
EDIT_ROLES = ("sponsor", "cro", "pi")
READ_ROLES = ("sponsor", "cro", "pi", "crc")
STAFF_READ = ("sponsor", "cro", "pi", "crc", "smo", "site")
RECORD_ROLES = ("pi", "crc")
STAGES = (("pages", "Reading every page"), ("visits", "Finding every visit, input and rule"),
          ("schedule", "Writing and testing the schedule program"))
FINISHED = {"done", "reused", "rebuilt"}
ISO_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def engine() -> str:
    """The engine Add Trial uses for a new upload: ``brief`` (the default since 2026-12-07, brief_routes.py),
    ``program`` or ``flowmap``."""
    value = (os.environ.get("ADD_TRIAL_ENGINE") or "brief").strip().lower()
    return value if value in ("brief", "program", "flowmap") else "brief"


def _stamp() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _as_of(value: Optional[str]) -> str:
    if value in (None, ""):
        return date.today().isoformat()
    if not ISO_DAY.match(value):
        raise HTTPException(400, "asOf must be YYYY-MM-DD")
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as error:
        raise HTTPException(400, "asOf is not a real date") from error


def _record_error(error: service.RecordError) -> HTTPException:
    return HTTPException(422, str(error))


def bundle_of(doc: dict) -> dict:
    return {**doc["bundle"], "answers": doc.get("answers") or {}}


async def program_doc(db: Any, trial_id: str, version: Optional[int] = None) -> Optional[dict]:
    """A trial's saved program: the current one, or an earlier version from the history."""
    current = await db.trial_programs.find_one({"trial_id": trial_id}, {"_id": 0})
    if current is None or version is None or int(current.get("version") or 0) == int(version):
        return current
    return await db.trial_program_history.find_one({"_id": f"{trial_id}:{int(version)}"}, {"_id": 0})


def enrol_problem(doc: Optional[dict]) -> Optional[str]:
    """Why nobody can be enrolled on this saved program yet (None = they can)."""
    if doc is None:
        return None
    if doc.get("status") != "approved":
        return "This trial's schedule program is a draft. Approve it on the trial's schedule screen before enrolling patients."
    if not (doc.get("state") or {}).get("readyForUse"):
        return "This trial's schedule program is not ready for use: " + " ".join((doc.get("state") or {}).get("blockers") or [])
    return None


async def enrolment_fields(db: Any, trial_id: str, program: Optional[dict], version: Optional[int],
                           user: dict) -> Optional[dict]:
    """For ``POST /patients/invite``: the fields a program trial's invitation stores, or None for any other trial."""
    doc = await program_doc(db, trial_id)
    if doc is None:
        if program is not None:
            raise HTTPException(409, "This trial has no schedule program")
        return None
    problem = enrol_problem(doc)
    if problem:
        raise HTTPException(409, problem)
    if program is None:
        raise HTTPException(409, "This trial's schedule is a schedule program: reopen Add Patient to enrol on it")
    if version != doc.get("version"):
        raise HTTPException(409, "The trial's approved schedule program has changed. Reopen Add Patient.")
    if not isinstance(program, dict):
        raise HTTPException(422, "program must be an object")
    raw = program.get("record") or {}
    if user.get("role") not in RECORD_ROLES and any((raw or {}).get(k) for k in ("inputs", "visits")):
        raise HTTPException(422, "Only the PI or CRC records what happened; enrol without entries and they add them")
    try:
        record = service.clean_record(doc["bundle"]["ruleBook"], raw)
    except service.RecordError as error:
        raise _record_error(error) from error
    return {"program": {"record": record}, "program_version": int(doc["version"]), "program_revision": 0}


async def schedule_for(db: Any, patient: dict, as_of: str) -> tuple[Optional[dict], dict]:
    """(the patient's program doc, their schedule on ``as_of``)."""
    doc = await program_doc(db, patient["trial_id"], patient.get("program_version"))
    if doc is None:
        return None, {"asOf": as_of, "error": "The trial's schedule program is missing", "visits": [], "ended": None,
                      "notes": []}
    record = (patient.get("program") or {}).get("record") or {}
    result = await run_in_threadpool(service.dates, doc["bundle"].get("code"), doc.get("answers") or {},
                                     doc["bundle"]["ruleBook"], record, as_of)
    return doc, result


async def summarize_patients(db: Any, patients: List[dict], as_of: Optional[str] = None) -> None:
    """Fill ``status``, ``next_visit`` and ``program_schedule`` on the program patients of a list, in place."""
    day = as_of or date.today().isoformat()
    for p in patients:
        if not p.get("program"):
            continue
        _, result = await schedule_for(db, p, day)
        summary = service.summary(result)
        p["status"], p["next_visit"], p["program_schedule"] = summary["status"], summary["next_visit"], True


class SaveIn(BaseModel):
    fileSha256: str
    action: Literal["draft", "approve"] = "draft"
    answers: Dict[str, Any] = Field(default_factory=dict)
    expectedVersion: int = 0


class AnswersIn(BaseModel):
    answers: Dict[str, Any] = Field(default_factory=dict)
    expectedVersion: int


class ApproveIn(BaseModel):
    expectedVersion: int


class PreviewIn(BaseModel):
    record: Dict[str, Any] = Field(default_factory=dict)
    asOf: Optional[str] = None


class RecordIn(BaseModel):
    record: Dict[str, Any] = Field(default_factory=dict)
    revision: int


class SummaryIn(BaseModel):
    ids: List[str] = Field(default_factory=list, max_length=500)
    asOf: Optional[str] = None


def create_router(roles: Callable[..., Any], current_user: Callable[..., Any], *, db: Any,
                  trial_for: Callable[[dict, str], Any], require_patient: Callable[[dict, str], Any],
                  audit: Callable[..., Any], pipeline: Callable[..., Dict[str, Any]] = run_pipeline,
                  background: bool = True,
                  preflight_check: Optional[Callable[[], List[Dict[str, Any]]]] = None) -> APIRouter:
    """``roles``/``current_user`` are the server's auth dependencies, ``trial_for``/``require_patient`` its access checks
    and ``audit`` its audit log; ``pipeline``/``background`` let tests run a scripted pipeline in the request."""
    router = APIRouter(prefix="/api")
    if preflight_check is None:
        preflight_check = preflight.readiness if pipeline is run_pipeline else (lambda: [])
    jobs: Dict[str, Dict[str, Any]] = {}
    running: Dict[str, str] = {}
    lock = threading.Lock()

    # ------------------------------------------------------------------------------------------------
    # Add Trial

    async def require_readiness() -> None:
        missing = [c for c in await run_in_threadpool(preflight_check) if c["blocking"]]
        if missing:
            raise HTTPException(503, {"message": "This server cannot read a protocol yet: "
                                      + " ".join(c["detail"] for c in missing), "checks": missing})

    def result_of(folder: Path, job: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        bundle = service.load_folder(folder / "step1")
        if bundle is None or not bundle.get("code"):
            return None
        return {**service.review(bundle), "fileSha256": job["sha"], "fileName": job.get("file_name"),
                "warnings": job.get("warnings") or [], "details": {"protocol_number": "", "title": ""}}

    def work(job: Dict[str, Any]) -> None:
        folder = work_root() / job["sha"]

        def on_stage(name: str, status: str, detail: str) -> None:
            for s in job["stages"]:
                if s["id"] == name:
                    s["status"] = "run" if status == "running" else "done" if status in FINISHED else "wait"
                    s["detail"] = "" if status == "running" else _short(detail) if status in FINISHED \
                        else f"{status.replace('_', ' ')}: {_short(detail)}"
            _persist(job)

        no_llamaparse = not os.environ.get("LLAMA_CLOUD_API_KEY") and not (folder / "step1" / "llamaparse.json").is_file()
        if no_llamaparse:
            job["warnings"].append("Read with the PDF's own text only: LlamaParse is not set up (LLAMA_CLOUD_API_KEY), "
                                   "so tables and pictures are read from the PDF text alone.")
        result = pipeline(folder / "source.pdf", folder, live=True, no_llamaparse=no_llamaparse,
                          log=lambda message: None, on_stage=on_stage, conditions=False, flowmap=False,
                          visits=True, schedule=True)
        found = result_of(folder, job)
        if found is not None:
            job["result"], job["status"] = found, "done"
            return
        stuck = next((s for s in result.get("stages", []) if s["status"] not in FINISHED), None)
        label = dict(STAGES).get(stuck["stage"], "The pipeline") if stuck else "The pipeline"
        job["status"] = "failed"
        job["error"] = {"code": f"{stuck['stage']}_{stuck['status']}" if stuck else "internal",
                        "message": f"{label} did not finish ({stuck['status'].replace('_', ' ')}): "
                                   f"{_short(stuck['detail'], 600)}" if stuck else "The pipeline stopped without a result."}

    async def execute(job: Dict[str, Any]) -> None:
        try:
            await run_in_threadpool(work, job)
        except Exception as error:  # noqa: BLE001 - recorded on the job, never raised into the request
            job["status"], job["error"] = "failed", {"code": "internal",
                                                     "message": f"The schedule program could not be built: {error}"}
        finally:
            with lock:
                running.pop(job["sha"], None)
            for s in job["stages"]:
                if s["status"] == "run":
                    s["status"] = "wait"
            _persist(job)

    async def start(user: dict, sha: str, file_name: str) -> Dict[str, Any]:
        with lock:
            if sha in running and running[sha] in jobs:
                return jobs[running[sha]]
            job = {"id": uuid.uuid4().hex, "engine": "program", "user_id": user["id"], "sha": sha, "file_name": file_name,
                   "status": "running", "started": time.time(), "warnings": [],
                   "stages": [{"id": i, "label": label, "status": "wait", "detail": ""} for i, label in STAGES]}
            jobs[job["id"]] = job
            running[sha] = job["id"]
        _persist(job)
        if background:
            asyncio.create_task(execute(job))
        else:
            await execute(job)
        return job

    @router.get("/program/readiness", dependencies=[Depends(roles(*EDIT_ROLES, "admin"))])
    async def readiness():
        checks = await run_in_threadpool(preflight_check)
        return {"ready": preflight.ready(checks), "checks": checks, "model": preflight.model_name(os.environ),
                "engine": engine()}

    @router.post("/program/analyze", dependencies=[Depends(roles(*EDIT_ROLES))])
    async def analyze(file: UploadFile = File(...), expected_protocol_id: Optional[str] = Form(None),
                      user=Depends(current_user)):
        await require_readiness()
        name = file.filename or "protocol.pdf"
        if (file.content_type or "").lower() != "application/pdf" and not name.lower().endswith(".pdf"):
            raise HTTPException(400, "Upload the protocol as a PDF")
        data = await file.read(MAX_BYTES + 1)
        if not data:
            raise HTTPException(400, "The uploaded file is empty")
        if len(data) > MAX_BYTES:
            raise HTTPException(413, "Protocol is too large (maximum 25 MB)")
        if not data.startswith(b"%PDF"):
            raise HTTPException(400, "This file is not a PDF")
        sha = hashlib.sha256(data).hexdigest()
        folder = work_root() / sha
        folder.mkdir(parents=True, exist_ok=True)
        if not (folder / "source.pdf").is_file():
            (folder / "source.pdf").write_bytes(data)
        _add_uploader(folder, user["id"])
        job = await start(user, sha, name)
        await audit(user, "trial.program_analyze", f"Started schedule-program analysis of {name}")
        return {"job_id": job["id"], "stages": job["stages"], "fileSha256": sha}

    @router.get("/program/jobs/{job_id}", dependencies=[Depends(roles(*EDIT_ROLES))])
    async def get_job(job_id: str, user=Depends(current_user)):
        job = jobs.get(job_id)
        if job is None and re.fullmatch(r"[0-9a-f]{32}", job_id or "") and _job_path(job_id).is_file():
            job = json.loads(_job_path(job_id).read_text(encoding="utf-8"))
            if job.get("engine") != "program":
                raise HTTPException(404, "Analysis not found")
            if job.get("status") == "running":
                job["status"] = "failed"
                job["error"] = {"code": "interrupted", "message": "The server restarted while this protocol was being "
                                "read. Upload the same file again: everything already read is reused, nothing is paid "
                                "twice."}
            elif job.get("status") == "done":
                found = await run_in_threadpool(result_of, work_root() / job["sha"], job)
                if found is None:
                    raise HTTPException(404, "Analysis not found")
                job["result"] = found
        if not job or user["id"] not in _uploaders(work_root() / job["sha"]):
            raise HTTPException(404, "Analysis not found")
        out = {"job_id": job["id"], "status": job["status"], "stages": job["stages"], "file_name": job["file_name"]}
        if job["status"] == "failed":
            out["error"] = job["error"]
        if job["status"] == "done":
            out["result"] = job["result"]
        return out

    @router.get("/program/analyses/{sha}/rule-book", dependencies=[Depends(roles(*EDIT_ROLES))])
    def analyzed_rule_book(sha: str, user=Depends(current_user)):
        path = _own_folder(sha, user) / "step1" / "visits" / "visits.json"
        try:
            vmap = json.loads(path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            raise HTTPException(404, "The rule book is still being built")
        return service.rule_book_summary(vmap)

    async def store(trial_id: str, user: dict, previous: Optional[dict], bundle: dict, answers: dict, sha: str,
                    status: str, state: dict) -> dict:
        version = int((previous or {}).get("version") or 0)
        stamp = _stamp()
        doc = {"trial_id": trial_id, "version": version + 1, "status": status, "file_sha256": sha,
               "bundle": {k: v for k, v in bundle.items() if k != "answers"}, "answers": answers,
               "state": {k: state[k] for k in ("complete", "readyForUse", "blockers", "warnings", "tests",
                                               "failuresLeft", "rulesNotExercised", "settings", "onHold", "typical",
                                               "verdicts", "ruleBookWrong", "missingFromRuleBook")},
               "saved_by": user["id"], "saved_at": stamp,
               "approved_by": user["id"] if status == "approved" else None,
               "approved_at": stamp if status == "approved" else None}
        if previous:
            await db.trial_program_history.update_one({"_id": f"{trial_id}:{version}"}, {"$setOnInsert": previous},
                                                      upsert=True)
        await db.trial_programs.replace_one({"trial_id": trial_id}, doc, upsert=True)
        return doc

    def saved_view(doc: dict) -> dict:
        return {"state": doc.get("state") or {}, "ruleBook": service.rule_book_summary(doc["bundle"]["ruleBook"]),
                "version": doc["version"], "status": doc["status"], "answers": doc.get("answers") or {},
                "fileSha256": doc.get("file_sha256"), "savedAt": doc.get("saved_at"), "approvedAt": doc.get("approved_at")}

    @router.put("/trials/{trial_id}/program", dependencies=[Depends(roles(*EDIT_ROLES))])
    async def save(trial_id: str, body: SaveIn, user=Depends(current_user)):
        await trial_for(user, trial_id)
        if await db.trial_kit_models.find_one({"trial_id": trial_id}, {"_id": 0, "trial_id": 1}):
            raise HTTPException(409, "This trial already has a kit schedule; a trial uses one schedule only")
        if await db.trial_flowmaps.find_one({"trial_id": trial_id}, {"_id": 0, "trial_id": 1}):
            raise HTTPException(409, "This trial already has a flow map; a trial uses one schedule only")
        if await db.trial_briefs.find_one({"trial_id": trial_id}, {"_id": 0, "trial_id": 1}):
            raise HTTPException(409, "This trial already has a protocol brief; a trial uses one schedule only")
        folder = _own_folder(body.fileSha256, user)
        bundle = await run_in_threadpool(service.load_folder, folder / "step1")
        if bundle is None or not bundle.get("code"):
            raise HTTPException(409, "This protocol has no schedule program yet")
        try:
            answers = service.clean_answers(bundle["declared"], body.answers)
        except service.RecordError as error:
            raise HTTPException(400, str(error)) from error
        state = await run_in_threadpool(service.state, bundle, answers)
        if body.action == "approve" and not state["readyForUse"]:
            raise HTTPException(409, {"message": "Not ready for use; save a draft instead", "blockers": state["blockers"]})
        previous = await db.trial_programs.find_one({"trial_id": trial_id}, {"_id": 0})
        if body.expectedVersion != int((previous or {}).get("version") or 0):
            raise HTTPException(409, "This trial has a newer schedule program. Reopen it before saving.")
        doc = await store(trial_id, user, previous, bundle, answers, body.fileSha256,
                          "approved" if body.action == "approve" else "draft", state)
        await audit(user, "trial.program_save", f"Saved schedule program version {doc['version']} ({doc['status']}) "
                                                f"for trial {trial_id}")
        return saved_view(doc)

    @router.get("/trials/{trial_id}/program", dependencies=[Depends(roles(*READ_ROLES))])
    async def get_saved(trial_id: str, user=Depends(current_user)):
        await trial_for(user, trial_id)
        doc = await db.trial_programs.find_one({"trial_id": trial_id}, {"_id": 0})
        if not doc:
            raise HTTPException(404, "This trial has no schedule program")
        return saved_view(doc)

    @router.post("/trials/{trial_id}/program/answers", dependencies=[Depends(roles(*EDIT_ROLES))])
    async def answer(trial_id: str, body: AnswersIn, user=Depends(current_user)):
        """Answer the program's settings: a new draft version; every saved test is run again with the answers (no AI)."""
        await trial_for(user, trial_id)
        previous = await db.trial_programs.find_one({"trial_id": trial_id}, {"_id": 0})
        if not previous:
            raise HTTPException(404, "This trial has no schedule program")
        if body.expectedVersion != int(previous.get("version") or 0):
            raise HTTPException(409, "This trial has a newer schedule program. Reopen it before saving.")
        bundle = previous["bundle"]
        try:
            answers = service.clean_answers(bundle.get("declared") or [], body.answers)
        except service.RecordError as error:
            raise HTTPException(400, str(error)) from error
        state = await run_in_threadpool(service.state, bundle, answers)
        doc = await store(trial_id, user, previous, bundle, answers, previous.get("file_sha256"), "draft", state)
        await audit(user, "trial.program_answers", f"Answered {len(answers)} setting(s) of trial {trial_id}'s schedule "
                                                   f"program (version {doc['version']})")
        return saved_view(doc)

    @router.post("/trials/{trial_id}/program/approve", dependencies=[Depends(roles(*EDIT_ROLES))])
    async def approve(trial_id: str, body: ApproveIn, user=Depends(current_user)):
        await trial_for(user, trial_id)
        previous = await db.trial_programs.find_one({"trial_id": trial_id}, {"_id": 0})
        if not previous:
            raise HTTPException(404, "This trial has no schedule program")
        if body.expectedVersion != int(previous.get("version") or 0):
            raise HTTPException(409, "This trial has a newer schedule program. Reopen it before approving.")
        if previous.get("status") == "approved":
            raise HTTPException(409, "This schedule program is already approved")
        state = previous.get("state") or {}
        if not state.get("readyForUse"):
            raise HTTPException(409, {"message": "Not ready for use", "blockers": state.get("blockers") or []})
        doc = await store(trial_id, user, previous, previous["bundle"], previous.get("answers") or {},
                          previous.get("file_sha256"), "approved", state)
        await audit(user, "trial.program_approve", f"Approved schedule program version {doc['version']} for trial {trial_id}")
        return saved_view(doc)

    # ------------------------------------------------------------------------------------------------
    # Patients

    async def load_patient(user: dict, patient_id: str) -> dict:
        if user["role"] == "patient":
            patient = await db.patients.find_one({"id": patient_id, "user_id": user["id"]}, {"_id": 0})
            if not patient:
                raise HTTPException(404, "Patient not found")
        else:
            patient = await require_patient(user, patient_id)
        if not patient.get("program"):
            raise HTTPException(404, "This patient is not on a schedule program")
        return patient

    def staff_payload(patient: dict, doc: Optional[dict], result: dict, latest: Optional[dict], user: dict) -> dict:
        shown = ("id", "subject_id", "trial_id", "avatar_initials") if user.get("role") in ("sponsor", "cro") \
            else ("id", "full_name", "subject_id", "trial_id", "avatar_initials")
        book = (doc or {}).get("bundle", {}).get("ruleBook") or {}
        return {"patient": {k: patient.get(k) for k in shown}, "version": patient.get("program_version"),
                "revision": int(patient.get("program_revision") or 0),
                "latest": {"version": latest.get("version"), "status": latest.get("status")} if latest else None,
                "enrolment": service.enrolment(book) if book else None,
                "record": (patient.get("program") or {}).get("record") or {"inputs": {}, "visits": {}},
                "schedule": result}

    async def patient_view(patient: dict, as_of: str) -> dict:
        _, result = await schedule_for(db, patient, as_of)
        trial = await db.trials.find_one({"id": patient["trial_id"]}, {"_id": 0, "protocol_id": 1, "title": 1}) or {}
        return {"patient": {k: patient.get(k) for k in ("id", "full_name", "subject_id", "trial_id")},
                "protocol": {"id": trial.get("protocol_id"), "title": trial.get("title")},
                "version": patient.get("program_version"), "schedule": result}

    @router.get("/trials/{trial_id}/program/enrolment", dependencies=[Depends(roles(*STAFF_READ))])
    async def enrolment(trial_id: str, user=Depends(current_user)):
        await trial_for(user, trial_id)
        doc = await program_doc(db, trial_id)
        if doc is None:
            raise HTTPException(404, "This trial has no schedule program")
        return {"version": doc["version"], "status": doc["status"], "problem": enrol_problem(doc),
                **service.enrolment(doc["bundle"]["ruleBook"])}

    @router.post("/trials/{trial_id}/program/preview", dependencies=[Depends(roles(*STAFF_READ))])
    async def preview(trial_id: str, body: PreviewIn, user=Depends(current_user)):
        await trial_for(user, trial_id)
        doc = await program_doc(db, trial_id)
        if doc is None:
            raise HTTPException(404, "This trial has no schedule program")
        try:
            record = service.clean_record(doc["bundle"]["ruleBook"], body.record)
        except service.RecordError as error:
            raise _record_error(error) from error
        result = await run_in_threadpool(service.dates, doc["bundle"].get("code"), doc.get("answers") or {},
                                         doc["bundle"]["ruleBook"], record, _as_of(body.asOf))
        return {"version": doc["version"], "schedule": result}

    @router.get("/patients/{patient_id}/program")
    async def read_patient(patient_id: str, asOf: Optional[str] = Query(None), user=Depends(current_user)):
        patient = await load_patient(user, patient_id)
        day = _as_of(asOf)
        if user["role"] == "patient":
            return await patient_view(patient, day)
        doc, result = await schedule_for(db, patient, day)
        latest = await db.trial_programs.find_one({"trial_id": patient["trial_id"]}, {"_id": 0, "version": 1, "status": 1})
        return staff_payload(patient, doc, result, latest, user)

    @router.get("/me/program", dependencies=[Depends(roles("patient"))])
    async def read_mine(asOf: Optional[str] = Query(None), user=Depends(current_user)):
        mine = await db.patients.find_one({"user_id": user["id"], "program": {"$exists": True}}, {"_id": 0},
                                          sort=[("created_at", -1)])
        if not mine:
            raise HTTPException(404, "You are not on a schedule program")
        return await patient_view(mine, _as_of(asOf))

    @router.put("/patients/{patient_id}/program", dependencies=[Depends(roles(*RECORD_ROLES))])
    async def save_patient(patient_id: str, body: RecordIn, asOf: Optional[str] = Query(None),
                           user=Depends(current_user)):
        patient = await load_patient(user, patient_id)
        revision = int(patient.get("program_revision") or 0)
        if body.revision != revision:
            raise HTTPException(409, "Someone else saved this patient's record. Reload it before saving.")
        doc = await program_doc(db, patient["trial_id"], patient.get("program_version"))
        if doc is None:
            raise HTTPException(409, "The trial's schedule program is missing")
        try:
            record = service.clean_record(doc["bundle"]["ruleBook"], body.record)
        except service.RecordError as error:
            raise _record_error(error) from error
        old = (patient.get("program") or {}).get("record") or {"inputs": {}, "visits": {}}
        # The record a save replaces is kept, so a correction never loses what was there.
        await db.patient_program_revisions.update_one(
            {"_id": f"{patient_id}:{revision}"},
            {"$setOnInsert": {"patient_id": patient_id, "revision": revision, "record": old, "replaced_at": _stamp(),
                              "replaced_by": user["id"]}}, upsert=True)
        done = await db.patients.update_one({"id": patient_id, "program_revision": patient.get("program_revision", 0)},
                                            {"$set": {"program": {"record": record}, "program_revision": revision + 1}})
        if getattr(done, "matched_count", 1) != 1:
            raise HTTPException(409, "Someone else saved this patient's record. Reload it before saving.")
        await audit(user, "patient.program_record", f"Saved the schedule-program record of patient {patient_id} "
                                                    f"(revision {revision + 1})", target_id=patient_id,
                    trial_id=patient["trial_id"])
        patient = {**patient, "program": {"record": record}, "program_revision": revision + 1}
        doc, result = await schedule_for(db, patient, _as_of(asOf))
        latest = await db.trial_programs.find_one({"trial_id": patient["trial_id"]}, {"_id": 0, "version": 1, "status": 1})
        return staff_payload(patient, doc, result, latest, user)

    @router.post("/program/patients/summary", dependencies=[Depends(roles(*STAFF_READ))])
    async def summaries(body: SummaryIn, user=Depends(current_user)):
        out: Dict[str, Any] = {}
        day = _as_of(body.asOf)
        for pid in dict.fromkeys(body.ids):
            try:
                patient = await require_patient(user, pid)
            except HTTPException:
                continue
            if patient.get("program"):
                _, result = await schedule_for(db, patient, day)
                out[pid] = service.summary(result)
        return out

    return router
