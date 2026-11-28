"""Add Trial with the flow map (stage D, step 1): the protocol upload runs the whole flow-map pipeline, and the
reviewed map is saved with the trial. Off unless ``FLOWMAP_UPLOAD=1``; with it off, Add Trial uses kit exactly as
before, so kit trials (S-103 among them) are untouched.

- ``GET  /api/flowmap/upload-mode``            whether Add Trial's upload uses the flow map
- ``POST /api/flowmap/analyze``                a PDF → a job running the pipeline. Paid calls (the model, and
  LlamaParse when ``LLAMA_CLOUD_API_KEY`` is set) start when the person presses "Analyse protocol", as with kit.
- ``GET  /api/flowmap/jobs/{job_id}``          its stages and, when done, the map, its check and its questions
- ``POST /api/flowmap/files/{sha256}/answers``  save reviewer answers and redraw (only the correction calls are new)
- ``PUT  /api/trials/{trial_id}/flowmap``       save the map with the trial, as a draft or approved
- ``GET  /api/trials/{trial_id}/flowmap``       the saved map with a fresh check
- ``POST /api/trials/{trial_id}/flowmap/redraw``  redraw a saved trial's map with reviewer answers (from its screen)
- ``POST /api/trials/{trial_id}/flowmap/approve`` approve a saved draft once nothing blocks it
- ``GET  /api/flowmap/readiness``               whether this server can make a real run (``app/flowmap/preflight``)

A job's state is also written to ``<work folder>/jobs/<id>.json``, so a server restart during a long run is reported
as interrupted (upload the same file again: every saved reply is reused) instead of as an unknown job.

Storage is new collections only: ``trial_flowmaps`` (the current map of a trial) and ``trial_flowmap_history``
(replaced versions). No existing collection changes. Each uploaded file has a work folder named by its SHA-256 under
``FLOWMAP_WORK_DIR`` (default ``.tmp/flowmap-uploads``): the PDF, every saved model reply and the drawn map. Uploading
the same file again reuses the saved replies instead of paying again. Patients are not enrolled on flow-map trials
yet; that is the next step.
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

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from app.flowmap import check_map, required_inputs
from app.flowmap import preflight
from app.flowmap.graph import graph
from app.flowmap.pipeline import run_pipeline

MAX_BYTES = 25 * 1024 * 1024
EDIT_ROLES = ("sponsor", "cro", "pi")
READ_ROLES = ("sponsor", "cro", "pi", "crc")
STAGES = (("pages", "Reading every page"), ("conditions", "Listing every condition"),
          ("flowmap", "Drawing the flow map"), ("review", "Checking the map"))
FINISHED = {"done", "reused", "rebuilt", "ready", "blocked"}
SHA = re.compile(r"^[0-9a-f]{64}$")


def upload_enabled() -> bool:
    return os.environ.get("FLOWMAP_UPLOAD", "").strip() == "1"


def work_root() -> Path:
    return preflight.work_root(os.environ)


def _job_path(job_id: str) -> Path:
    return work_root() / "jobs" / f"{job_id}.json"


def _persist(job: Dict[str, Any]) -> None:
    """The job as the screen polls it, on disk: it outlives the server process (the result is rebuilt from the map)."""
    try:
        path = _job_path(job["id"])
        path.parent.mkdir(parents=True, exist_ok=True)
        keep = {k: v for k, v in job.items() if k != "result"}
        path.write_text(json.dumps(keep, ensure_ascii=False, default=str), encoding="utf-8")
    except OSError:
        pass  # the in-memory job still works; only a restart would lose it


def _folder(sha: str) -> Path:
    if not SHA.match(sha or ""):
        raise HTTPException(400, "Unknown protocol file")
    return work_root() / sha


def _uploaders(folder: Path) -> List[str]:
    path = folder / "uploaders.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []


def _add_uploader(folder: Path, user_id: str) -> None:
    ids = _uploaders(folder)
    if user_id not in ids:
        (folder / "uploaders.json").write_text(json.dumps(ids + [user_id]), encoding="utf-8")


def _own_folder(sha: str, user: dict) -> Path:
    folder = _folder(sha)
    if not folder.is_dir() or user["id"] not in _uploaders(folder):
        raise HTTPException(404, "This protocol file was not uploaded by you")
    return folder


def review_payload(fmap: Dict[str, Any]) -> Dict[str, Any]:
    """What the reviewer sees: the map, the checker's problems, what staff will record and the flowchart."""
    problems = [p.as_dict() for p in check_map(fmap)]
    protocol = fmap.get("protocol") or {}
    return {
        "map": fmap,
        "check": {"blocking": sum(1 for p in problems if p["blocking"]), "problems": problems,
                  "requiredInputs": required_inputs(fmap), "graph": graph(fmap)},
        "details": {"protocol_number": str(protocol.get("id") or ""), "title": str(protocol.get("title") or "")},
    }


def _short(text: str, n: int = 240) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


def clean_answers(raw: Dict[str, Any], question_ids: set) -> Dict[str, Dict[str, str]]:
    out: Dict[str, Dict[str, str]] = {}
    for qid, answer in (raw or {}).items():
        if qid not in question_ids:
            raise HTTPException(400, f"Unknown question {qid}")
        text = str((answer or {}).get("text") or "").strip()
        if not text or len(text) > 4000:
            raise HTTPException(400, f"The answer to {qid} must be 1 to 4000 characters")
        when = str((answer or {}).get("date") or "")
        try:
            date.fromisoformat(when[:10])
        except ValueError as error:
            raise HTTPException(400, f"The answer to {qid} needs a date (YYYY-MM-DD)") from error
        out[qid] = {"text": text, "by": str((answer or {}).get("by") or "")[:40], "date": when[:10]}
    return out


def clean_raised(raw: List[Dict[str, Any]], fmap: Dict[str, Any], user: dict) -> List[Dict[str, str]]:
    """Questions staff raised about a step on the review screen (ids S1, S2, …), checked before they join the map."""
    steps = {s.get("id") for s in fmap.get("steps", [])}
    taken = {q.get("id") for q in fmap.get("questions", [])}
    out = []
    for q in raw or []:
        qid, text, about = str(q.get("id") or ""), str(q.get("text") or "").strip(), str(q.get("about") or "")
        if not re.match(r"^S\d+$", qid) or qid in taken:
            raise HTTPException(400, f"A raised question needs a new id S<n> (got {qid or 'none'})")
        if not text or len(text) > 2000:
            raise HTTPException(400, f"Question {qid} must be 1 to 2000 characters")
        if about not in steps:
            raise HTTPException(400, f"Question {qid} is about an unknown step")
        taken.add(qid)
        out.append({"id": qid, "text": text, "about": about, "raisedBy": user.get("role", ""),
                    "date": str(q.get("date") or date.today().isoformat())[:10]})
    return out


class AnswersIn(BaseModel):
    answers: Dict[str, Dict[str, Any]] = Field(default_factory=dict)


class ApproveIn(BaseModel):
    expectedVersion: int


class SaveIn(BaseModel):
    fileSha256: str
    action: Literal["draft", "approve"] = "draft"
    answers: Dict[str, Dict[str, Any]] = Field(default_factory=dict)
    raisedQuestions: List[Dict[str, Any]] = Field(default_factory=list)
    expectedVersion: int = 0


def create_router(roles: Callable[..., Any], current_user: Callable[..., Any], *, db: Any,
                  trial_for: Callable[[dict, str], Any], audit: Callable[..., Any],
                  pipeline: Callable[..., Dict[str, Any]] = run_pipeline, background: bool = True,
                  preflight_check: Optional[Callable[[], List[Dict[str, Any]]]] = None) -> APIRouter:
    """``roles(*names)`` and ``current_user`` are the server's auth dependencies; ``pipeline`` and ``background`` let
    tests run a scripted pipeline in the request itself. ``preflight_check`` lists what would stop a real run (by
    default ``preflight.readiness`` for the real pipeline, nothing for a scripted one)."""
    router = APIRouter(prefix="/api")
    if preflight_check is None:
        preflight_check = preflight.readiness if pipeline is run_pipeline else (lambda: [])
    jobs: Dict[str, Dict[str, Any]] = {}
    running: Dict[str, str] = {}  # file SHA-256 → the job working in its folder
    lock = threading.Lock()

    def enabled() -> None:
        if not upload_enabled():
            raise HTTPException(404, "The flow-map upload is switched off (FLOWMAP_UPLOAD)")

    def new_job(user: dict, sha: str, file_name: str) -> Dict[str, Any]:
        job = {"id": uuid.uuid4().hex, "user_id": user["id"], "sha": sha, "file_name": file_name, "status": "running",
               "started": time.time(), "warnings": [],
               "stages": [{"id": i, "label": label, "status": "wait", "detail": ""} for i, label in STAGES]}
        jobs[job["id"]] = job
        return job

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
                          log=lambda message: None, on_stage=on_stage)
        map_path = folder / "step1" / "flowmap" / "map.json"
        review = next((s for s in result.get("stages", []) if s["stage"] == "review"), None)
        if review and map_path.is_file():
            job["result"] = {**review_payload(json.loads(map_path.read_text(encoding="utf-8"))),
                             "fileSha256": job["sha"], "fileName": job["file_name"], "warnings": job["warnings"]}
            job["status"] = "done"
            return
        stuck = next((s for s in result.get("stages", []) if s["status"] not in FINISHED), None)
        label = dict(STAGES).get(stuck["stage"], "The pipeline") if stuck else "The pipeline"
        job["status"] = "failed"
        job["error"] = {"code": f"{stuck['stage']}_{stuck['status']}" if stuck else "internal",
                        "message": f"{label} did not finish ({stuck['status'].replace('_', ' ')}): {_short(stuck['detail'], 600)}"
                        if stuck else "The pipeline stopped without a result."}

    async def execute(job: Dict[str, Any]) -> None:
        try:
            await run_in_threadpool(work, job)
        except Exception as error:  # noqa: BLE001 - recorded on the job, never raised into the request
            job["status"], job["error"] = "failed", {"code": "internal", "message": f"The flow map could not be built: {error}"}
        finally:
            with lock:
                running.pop(job["sha"], None)
            for s in job["stages"]:
                if s["status"] == "run":
                    s["status"] = "wait"
            _persist(job)

    async def start(user: dict, sha: str, file_name: str) -> Dict[str, Any]:
        with lock:
            if sha in running and running[sha] in jobs:  # the same file is already being read: share that job
                return jobs[running[sha]]
            job = new_job(user, sha, file_name)
            running[sha] = job["id"]
        _persist(job)
        if background:
            asyncio.create_task(execute(job))
        else:
            await execute(job)
        return job

    @router.get("/flowmap/upload-mode", dependencies=[Depends(roles(*READ_ROLES))])
    async def upload_mode():
        return {"flowmap": upload_enabled()}

    @router.get("/flowmap/readiness", dependencies=[Depends(roles(*EDIT_ROLES, "admin"))])
    async def readiness():
        checks = await run_in_threadpool(preflight_check)
        return {"ready": preflight.ready(checks), "checks": checks, "model": preflight.model_name(os.environ)}

    @router.post("/flowmap/analyze", dependencies=[Depends(roles(*EDIT_ROLES))])
    async def analyze(file: UploadFile = File(...), expected_protocol_id: Optional[str] = Form(None),
                      user=Depends(current_user)):
        enabled()
        missing = [c for c in preflight_check() if c["blocking"] and c["id"] != "upload_switch"]
        if missing:
            # Refused before the file is kept or anything is paid: the run could not finish.
            raise HTTPException(503, {"message": "This server cannot draw a flow map yet: "
                                      + " ".join(c["detail"] for c in missing), "checks": missing})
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
        await audit(user, "trial.flowmap_analyze", f"Started flow-map analysis of {name}")
        return {"job_id": job["id"], "stages": job["stages"], "fileSha256": sha}

    @router.get("/flowmap/jobs/{job_id}", dependencies=[Depends(roles(*EDIT_ROLES))])
    async def get_job(job_id: str, user=Depends(current_user)):
        job = jobs.get(job_id)
        if job is None and re.fullmatch(r"[0-9a-f]{32}", job_id or "") and _job_path(job_id).is_file():
            job = json.loads(_job_path(job_id).read_text(encoding="utf-8"))
            if job.get("status") == "running":  # the process that ran it is gone
                job["status"] = "failed"
                job["error"] = {"code": "interrupted", "message": "The server restarted while this protocol was being "
                                "read. Upload the same file again: everything already read is reused, nothing is paid "
                                "twice."}
            elif job.get("status") == "done":
                map_path = work_root() / job["sha"] / "step1" / "flowmap" / "map.json"
                if not map_path.is_file():
                    raise HTTPException(404, "Analysis not found")
                job["result"] = {**review_payload(json.loads(map_path.read_text(encoding="utf-8"))),
                                 "fileSha256": job["sha"], "fileName": job.get("file_name"),
                                 "warnings": job.get("warnings") or []}
        if not job or user["id"] not in _uploaders(work_root() / job["sha"]):
            raise HTTPException(404, "Analysis not found")
        out = {"job_id": job["id"], "status": job["status"], "stages": job["stages"], "file_name": job["file_name"]}
        if job["status"] == "failed":
            out["error"] = job["error"]
        if job["status"] == "done":
            out["result"] = job["result"]
        return out

    @router.post("/flowmap/files/{sha}/answers", dependencies=[Depends(roles(*EDIT_ROLES))])
    async def apply_answers(sha: str, body: AnswersIn, user=Depends(current_user)):
        enabled()
        folder = _own_folder(sha, user)
        map_path = folder / "step1" / "flowmap" / "map.json"
        if not map_path.is_file():
            raise HTTPException(409, "This protocol has no drawn map yet")
        fmap = json.loads(map_path.read_text(encoding="utf-8"))
        answers = clean_answers(body.answers, {q.get("id") for q in fmap.get("questions", [])})
        (folder / "step1" / "flowmap" / "answers.json").write_text(json.dumps(answers, ensure_ascii=False, indent=1),
                                                                    encoding="utf-8")
        job = await start(user, sha, "protocol.pdf")
        await audit(user, "trial.flowmap_answers", f"Redrew a flow map with {len(answers)} reviewer answers")
        return {"job_id": job["id"], "stages": job["stages"], "fileSha256": sha}

    @router.put("/trials/{trial_id}/flowmap", dependencies=[Depends(roles(*EDIT_ROLES))])
    async def save(trial_id: str, body: SaveIn, user=Depends(current_user)):
        await trial_for(user, trial_id)
        if await db.trial_kit_models.find_one({"trial_id": trial_id}, {"_id": 0, "trial_id": 1}):
            raise HTTPException(409, "This trial already has a kit schedule; a trial uses one or the other")
        folder = _own_folder(body.fileSha256, user)
        map_path = folder / "step1" / "flowmap" / "map.json"
        if not map_path.is_file():
            raise HTTPException(409, "This protocol has no drawn map yet")
        fmap = json.loads(map_path.read_text(encoding="utf-8"))
        fmap["questions"] = list(fmap.get("questions", [])) + clean_raised(body.raisedQuestions, fmap, user)
        answers = clean_answers(body.answers, {q.get("id") for q in fmap["questions"]})
        for q in fmap["questions"]:
            if q.get("id") in answers:
                q["answer"] = answers[q["id"]]
        payload = review_payload(fmap)
        if body.action == "approve" and payload["check"]["blocking"]:
            raise HTTPException(409, {"message": "Problems block approval; save a draft instead",
                                      "problems": [p for p in payload["check"]["problems"] if p["blocking"]]})
        previous = await db.trial_flowmaps.find_one({"trial_id": trial_id}, {"_id": 0})
        version = int((previous or {}).get("version") or 0)
        if body.expectedVersion != version:
            raise HTTPException(409, "This trial has a newer flow map. Reopen it before saving.")
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        doc = {"trial_id": trial_id, "version": version + 1, "status": "approved" if body.action == "approve" else "draft",
               "map": fmap, "answers": answers, "file_sha256": body.fileSha256, "saved_by": user["id"], "saved_at": stamp,
               "approved_by": user["id"] if body.action == "approve" else None,
               "approved_at": stamp if body.action == "approve" else None,
               "blocking": payload["check"]["blocking"]}
        if previous:
            await db.trial_flowmap_history.update_one({"_id": f"{trial_id}:{version}"}, {"$setOnInsert": previous},
                                                      upsert=True)
        await db.trial_flowmaps.replace_one({"trial_id": trial_id}, doc, upsert=True)
        await audit(user, "trial.flowmap_save", f"Saved flow map version {version + 1} ({doc['status']}) for trial {trial_id}")
        return {"version": doc["version"], "status": doc["status"], "check": payload["check"]}

    @router.post("/trials/{trial_id}/flowmap/redraw", dependencies=[Depends(roles(*EDIT_ROLES))])
    async def redraw_saved(trial_id: str, body: AnswersIn, user=Depends(current_user)):
        """Redraw a saved trial's map with reviewer answers. Anyone who may edit the trial may do it, not only the
        person who uploaded the file; the new map is saved with ``PUT /trials/{id}/flowmap`` as usual."""
        enabled()
        await trial_for(user, trial_id)
        doc = await db.trial_flowmaps.find_one({"trial_id": trial_id}, {"_id": 0})
        if not doc:
            raise HTTPException(404, "This trial has no flow map")
        folder = _folder(doc.get("file_sha256") or "")
        map_path = folder / "step1" / "flowmap" / "map.json"
        if not map_path.is_file():
            raise HTTPException(409, "This protocol's work folder is gone from the server. Upload the PDF again "
                                     "in Add Trial to redraw it.")
        fmap = json.loads(map_path.read_text(encoding="utf-8"))
        answers = clean_answers(body.answers, {q.get("id") for q in fmap.get("questions", [])})
        (folder / "step1" / "flowmap" / "answers.json").write_text(json.dumps(answers, ensure_ascii=False, indent=1),
                                                                    encoding="utf-8")
        _add_uploader(folder, user["id"])
        job = await start(user, doc["file_sha256"], "protocol.pdf")
        await audit(user, "trial.flowmap_answers", f"Redrew the flow map of trial {trial_id} with {len(answers)} answers")
        return {"job_id": job["id"], "stages": job["stages"], "fileSha256": doc["file_sha256"]}

    @router.post("/trials/{trial_id}/flowmap/approve", dependencies=[Depends(roles(*EDIT_ROLES))])
    async def approve_saved(trial_id: str, body: ApproveIn, user=Depends(current_user)):
        """Approve the saved draft as it is, once the checker finds nothing blocking. A new version is written."""
        await trial_for(user, trial_id)
        previous = await db.trial_flowmaps.find_one({"trial_id": trial_id}, {"_id": 0})
        if not previous:
            raise HTTPException(404, "This trial has no flow map")
        version = int(previous.get("version") or 0)
        if body.expectedVersion != version:
            raise HTTPException(409, "This trial has a newer flow map. Reopen it before approving.")
        if previous.get("status") == "approved":
            raise HTTPException(409, "This flow map is already approved")
        payload = review_payload(previous["map"])
        if payload["check"]["blocking"]:
            raise HTTPException(409, {"message": "Problems block approval",
                                      "problems": [p for p in payload["check"]["problems"] if p["blocking"]]})
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        doc = {**previous, "version": version + 1, "status": "approved", "saved_by": user["id"], "saved_at": stamp,
               "approved_by": user["id"], "approved_at": stamp, "blocking": 0}
        await db.trial_flowmap_history.update_one({"_id": f"{trial_id}:{version}"}, {"$setOnInsert": previous},
                                                  upsert=True)
        await db.trial_flowmaps.replace_one({"trial_id": trial_id}, doc, upsert=True)
        await audit(user, "trial.flowmap_approve", f"Approved flow map version {version + 1} for trial {trial_id}")
        return {"version": doc["version"], "status": "approved", "check": payload["check"]}

    @router.get("/trials/{trial_id}/flowmap", dependencies=[Depends(roles(*READ_ROLES))])
    async def get_saved(trial_id: str, user=Depends(current_user)):
        await trial_for(user, trial_id)
        doc = await db.trial_flowmaps.find_one({"trial_id": trial_id}, {"_id": 0})
        if not doc:
            raise HTTPException(404, "This trial has no flow map")
        return {**review_payload(doc["map"]), "version": doc["version"], "status": doc["status"],
                "answers": doc.get("answers") or {}, "fileSha256": doc.get("file_sha256"), "savedAt": doc.get("saved_at"),
                "approvedAt": doc.get("approved_at")}

    return router
