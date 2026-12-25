"""The brief engine in the app (2026-12-07): Add Trial reads the protocol PDF into a Protocol Brief (backend/brief_engine,
the brief_extractor v7 pipeline), the reviewer answers its multiple-choice questions, the AI writes the trial's
schedule TEMPLATE (schedule.py) from the brief, the trial is saved with both, and every patient's
dates are worked out by the saved template from what the site has entered, on each read.

This is the only protocol engine: the older kit, flow-map and schedule-program pipelines were removed. A trial saved
with one of those before keeps its stored data but cannot also get a brief.

Routes (all under ``/api``):
- ``GET  /brief/readiness``                 whether this server can read a protocol
- ``POST /brief/analyze``                   a PDF -> a job (paid calls start here): parse, extract, questions, template
- ``GET  /brief/jobs/{job_id}``             stages, open questions, and the finished brief with writer notes
- ``POST /brief/jobs/{job_id}/answers``     answer questions; once none are open the job finishes by itself
- ``POST /brief/jobs/{job_id}/template``    write a new template from the same brief
- ``PUT  /trials/{id}/brief``               save the analysed brief + template with the trial
- ``GET  /trials/{id}/brief``               the saved brief, report, and writer notes
- ``GET  /trials/{id}/brief/enrolment``     what Add Patient asks; ``POST .../preview`` the schedule a record would give
- ``GET/PUT /patients/{id}/brief``          a patient's record and schedule; ``GET /me/brief`` the patient's own
- ``POST /brief/patients/summary``          status and next visit for list screens

Storage, new collections only: ``trial_briefs``, ``trial_brief_history``, ``patient_brief_revisions``. Patients and
pending invitations carry ``brief`` ``{record}``, ``brief_version`` (pinned) and ``brief_revision`` (409 on a stale save).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import threading
import time
import uuid
from datetime import date
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

import brief_service as bs
import local_day

MAX_BYTES = 25 * 1024 * 1024
EDIT_ROLES = ("sponsor", "cro", "pi")
ORG_ROLES = ("smo", "site")        # their administrator, once MTB allowed the organization to add trials
READ_ROLES = ("sponsor", "cro", "pi", "crc", "smo", "site")
STAFF_READ = ("sponsor", "cro", "pi", "crc", "smo", "site")
SHA = re.compile(r"^[0-9a-f]{64}$")


def work_root() -> Path:
    """Where each uploaded protocol keeps its PDF and saved replies, one folder per SHA-256. The default folder name
    is kept from the retired flow-map engine so briefs read before its removal are still found."""
    configured = os.environ.get("BRIEF_WORK_DIR") or os.environ.get("FLOWMAP_WORK_DIR")
    return Path(configured) if configured else Path(__file__).resolve().parents[1] / ".tmp" / "flowmap-uploads"


def _job_path(job_id: str) -> Path:
    return work_root() / "jobs" / f"{job_id}.json"


def _persist(job: Dict[str, Any]) -> None:
    """The job as the screen polls it, on disk: it outlives the server process."""
    try:
        path = _job_path(job["id"])
        path.parent.mkdir(parents=True, exist_ok=True)
        keep = {k: v for k, v in job.items() if k != "result"}
        path.write_text(json.dumps(keep, ensure_ascii=False, default=str), encoding="utf-8")
    except OSError:
        pass  # the in-memory job still works; only a restart would lose it


def _uploaders(folder: Path) -> List[str]:
    path = folder / "uploaders.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []


def _add_uploader(folder: Path, user_id: str) -> None:
    ids = _uploaders(folder)
    if user_id not in ids:
        (folder / "uploaders.json").write_text(json.dumps(ids + [user_id]), encoding="utf-8")


def _own_folder(sha: str, user: dict) -> Path:
    if not SHA.match(sha or ""):
        raise HTTPException(400, "Unknown protocol file")
    folder = work_root() / sha
    if not folder.is_dir() or user["id"] not in _uploaders(folder):
        raise HTTPException(404, "This protocol file was not uploaded by you")
    return folder


def _short(text: str, n: int = 240) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"
RECORD_ROLES = ("pi", "crc")
ISO_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# The screen's stages <- the pipeline's progress.json stages
STAGES = (("parse", "Reading every page", ("parse",)),
          ("read", "Finding visits, tables and every rule", ("render", "skeleton", "skeleton_details", "tables", "sweep")),
          ("merge", "Building and checking the brief", ("merge", "fix")),
          ("review", "Your answers to the open questions", ("review",)),
          ("brief", "Writing the brief with your answers", ("apply", "narrative", "handoff")),
          ("template", "Writing the schedule template", ("template",)))
# Pipeline stages only some runs have: a skeleton saved whole (BRIEF_SKELETON=one, runs before 2026-12-19) has no
# separate details call, so its absence never holds the "read" stage back.
OPTIONAL_PARTS = {"skeleton_details"}
EXTRACT_TIMEOUT_S = 3 * 3600
TEMPLATE_TIMEOUT_S = 2 * 3600


def readiness_checks(env=os.environ) -> List[Dict[str, Any]]:
    provider = (env.get("BRIEF_LLM_PROVIDER") or "openai").strip().lower()
    names = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN") if provider == "anthropic" else ("OPENAI_API_KEY",)
    key = next((n for n in names if (env.get(n) or "").strip()), None)
    llama = (env.get("LLAMA_CLOUD_API_KEY") or "").strip()
    out = [{"id": "ai_key", "ok": bool(key), "blocking": True,
            "detail": f"{key} is set ({provider})" if key
            else f"{names[0]} is not set (BRIEF_LLM_PROVIDER={provider}): the brief and template are written by the model."},
           {"id": "llamaparse", "ok": bool(llama), "blocking": False,
            "detail": "LLAMA_CLOUD_API_KEY is set: schedule tables keep their layout" if llama else
            "LLAMA_CLOUD_API_KEY is not set: pages are read from the PDF's own text, so schedule tables lose their layout."}]
    try:
        root = work_root()
        root.mkdir(parents=True, exist_ok=True)
        out.append({"id": "work_dir", "ok": True, "blocking": False, "detail": f"Work folder {root}"})
    except OSError as error:
        out.append({"id": "work_dir", "ok": False, "blocking": True, "detail": f"Work folder not writable: {error}"})
    return out


RESUME = " Everything already read is kept: upload the same file again to continue without paying for it twice."
KNOWN_FAILURES = (
    ("insufficient_quota", "no_credits", "The OpenAI account has no credits left. Add credits at "
     "platform.openai.com (Settings > Billing), then upload the same file again."),
    ("invalid_api_key", "bad_key", "The OpenAI API key is not valid. Fix OPENAI_API_KEY in backend/.env and restart the API."),
    ("model_not_found", "bad_model", "The OpenAI model is not available to this account (MODEL_STRONG / MODEL_CHEAP)."),
    ("credit balance is too low", "no_credits", "The Anthropic account has no credits left. Add credits at "
     "platform.claude.com (Settings > Billing), then upload the same file again."),
    ("authentication_error", "bad_key", "The Anthropic API key is not valid. Fix ANTHROPIC_API_KEY in backend/.env and restart the API."),
    ("not_found_error", "bad_model", "The Claude model is not available to this account (MODEL_STRONG / MODEL_CHEAP)."),
    ("overloaded_error", "rate_limited", "Claude is overloaded right now. Wait a few minutes, then upload the same file again."),
    ("RateLimitError", "rate_limited", "The AI service is limiting requests right now. Wait a few minutes, then upload the same file again."),
    ("Timeout", "timeout", "An AI call took too long. Upload the same file again to continue."),
    ("LLAMA", "parse_failed", "Reading the PDF with LlamaParse failed. Check LLAMA_CLOUD_API_KEY and its credits."),
)


def failure(text: str) -> dict:
    """A failed run as the screen shows it: a plain message for the known causes, the last error line otherwise."""
    for marker, code, message in KNOWN_FAILURES:
        if marker in text:
            return {"code": code, "message": message + ("" if code in ("bad_key", "bad_model") else RESUME)}
    last = next((line.strip() for line in reversed(text.replace(" File ", "\n File ").splitlines())
                 if line.strip() and not line.strip().startswith(("File ", "^", "raise ", "return "))), text)
    return {"code": "internal", "message": f"The protocol brief could not be built: {_short(last, 400)}." + RESUME}


def template_exists(run: Path) -> bool:
    path = run / "template" / "schedule.py"
    return path.is_file() and path.stat().st_size > 0


def _stamp() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _as_of(value: Optional[str]) -> str:
    if value in (None, ""):
        return local_day.today().isoformat()
    if not ISO_DAY.match(value):
        raise HTTPException(400, "asOf must be YYYY-MM-DD")
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as error:
        raise HTTPException(400, "asOf is not a real date") from error


def run_dir(sha: str) -> Path:
    return work_root() / sha / "brief"


async def brief_doc(db: Any, trial_id: str, version: Optional[int] = None) -> Optional[dict]:
    current = await db.trial_briefs.find_one({"trial_id": trial_id}, {"_id": 0})
    if current is None or version is None or int(current.get("version") or 0) == int(version):
        return current
    return await db.trial_brief_history.find_one({"_id": f"{trial_id}:{int(version)}"}, {"_id": 0})


def enrol_problem(doc: dict) -> Optional[str]:
    if not (doc.get("template") or {}).get("code"):
        return "Generate the schedule template on the trial's protocol brief screen before enrolling patients."
    return None


async def enrolment_fields(db: Any, trial_id: str, payload: Optional[dict], version: Optional[int],
                           user: dict) -> Optional[dict]:
    """For ``POST /patients/invite``: the fields a brief trial's invitation stores, or None for any other trial."""
    doc = await brief_doc(db, trial_id)
    if doc is None:
        if payload is not None:
            raise HTTPException(409, "This trial has no protocol brief")
        return None
    problem = enrol_problem(doc)
    if problem:
        raise HTTPException(409, problem)
    if payload is None:
        raise HTTPException(409, "This trial's schedule comes from its protocol brief: reopen Add Patient to enrol on it")
    if version != doc.get("version"):
        raise HTTPException(409, "The trial's protocol brief has changed. Reopen Add Patient.")
    if not isinstance(payload, dict):
        raise HTTPException(422, "brief must be an object")
    raw = payload.get("record") or {}
    if user.get("role") not in RECORD_ROLES and any((raw or {}).get(k) for k in ("inputs", "visits")):
        raise HTTPException(422, "Only the PI or CRC records what happened; enrol without entries and they add them")
    try:
        record = bs.clean_record(doc["brief"], raw)
    except bs.RecordError as error:
        raise HTTPException(422, str(error)) from error
    return {"brief": {"record": record}, "brief_version": int(doc["version"]), "brief_revision": 0}


async def schedule_for(db: Any, patient: dict, as_of: str) -> tuple[Optional[dict], dict]:
    doc = await brief_doc(db, patient["trial_id"], patient.get("brief_version"))
    if doc is None:
        return None, {"asOf": as_of, "error": "The trial's protocol brief is missing", "visits": [], "ended": None,
                      "notes": []}
    record = (patient.get("brief") or {}).get("record") or {}
    return doc, await run_in_threadpool(bs.dates, doc, record, as_of, work_root())


#: Each schedule calculation starts an isolated process: at most this many run at once per request.
SCHEDULE_BATCH = 4


async def schedules_for(db: Any, patients: List[dict], as_of: str,
                        memo: Optional[Dict[str, tuple]] = None) -> Dict[str, tuple]:
    """``{patient id: (brief doc, result)}`` for the brief patients among ``patients`` (others are skipped), worked
    out ``SCHEDULE_BATCH`` at a time. ``memo`` (keyed ``<patient id>|<as_of>``) lets one request that needs the same
    schedules twice (a dashboard reading its task list and its calendar) work each out once."""
    memo = {} if memo is None else memo
    todo = [p for p in patients if p.get("brief") is not None and f"{p['id']}|{as_of}" not in memo]
    for offset in range(0, len(todo), SCHEDULE_BATCH):
        batch = todo[offset:offset + SCHEDULE_BATCH]
        done = await asyncio.gather(*(schedule_for(db, p, as_of) for p in batch))
        for p, pair in zip(batch, done):
            memo[f"{p['id']}|{as_of}"] = pair
    return {p["id"]: memo[f"{p['id']}|{as_of}"] for p in patients
            if p.get("brief") is not None and f"{p['id']}|{as_of}" in memo}


async def brief_trial_ids(db: Any, trial_ids: List[str]) -> set:
    """The trials among ``trial_ids`` that have a saved protocol brief (their schedule is the brief's, so the legacy
    schedule review and versions do not apply to them)."""
    if not trial_ids:
        return set()
    return {d["trial_id"] async for d in db.trial_briefs.find({"trial_id": {"$in": list(trial_ids)}},
                                                               {"_id": 0, "trial_id": 1})}


async def summarize_patients(db: Any, patients: List[dict], as_of: Optional[str] = None) -> None:
    """Fill ``status``, ``next_visit`` and ``brief_schedule`` (the list screens' marker) on brief patients, in place."""
    day = as_of or local_day.today().isoformat()
    for p in patients:
        if not p.get("brief"):
            continue
        _, result = await schedule_for(db, p, day)
        s = bs.summary(result)
        p["status"], p["next_visit"], p["brief_schedule"] = s["status"], s["next_visit"], True


class SaveIn(BaseModel):
    fileSha256: str
    expectedVersion: int = 0


class DraftIn(BaseModel):
    """What Add Trial knows about an analysed protocol that is not saved yet (all optional)."""
    details: Optional[Dict[str, Any]] = None
    protocolId: Optional[str] = None
    source: Optional[str] = None


class AnswersIn(BaseModel):
    answers: Dict[str, Dict[str, Any]] = Field(default_factory=dict)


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
                  audit: Callable[..., Any], engine: Optional[Callable[[str, Path, Optional[dict]], dict]] = None,
                  background: bool = True, preflight_check: Optional[Callable[[], List[Dict[str, Any]]]] = None,
                  notify: Optional[Callable[..., Any]] = None,
                  may_add_trials: Optional[Callable[[dict], Any]] = None) -> APIRouter:
    """``engine(cmd, run_dir, stdin)`` runs one pipeline command (tests pass a scripted one); ``background=False`` runs
    jobs inside the request. ``notify(event, **details)`` (async, optional) is told when an analysis finishes
    ("job_finished"), a trial's brief is saved ("brief_saved") and a patient's record is saved ("record_saved"); a
    failure there never fails the request. ``may_add_trials(user)`` (async) refuses who may not add a trial; without it a
    hospital's or SMO's administrator cannot use Add Trial here."""
    router = APIRouter(prefix="/api")
    jobs: Dict[str, Dict[str, Any]] = {}
    running: Dict[str, str] = {}
    lock = threading.Lock()
    preflight_check = preflight_check or readiness_checks
    if engine is None:
        def engine(cmd: str, run: Path, stdin: Optional[dict] = None) -> dict:
            timeout = {"extract": EXTRACT_TIMEOUT_S, "template": TEMPLATE_TIMEOUT_S}.get(cmd, 120)
            return bs.cli(cmd, run, stdin, timeout)

    async def editor(user=Depends(current_user)) -> dict:
        if user["role"] in ORG_ROLES and may_add_trials is not None:
            await may_add_trials(user)
        elif user["role"] not in EDIT_ROLES:
            raise HTTPException(403, "Insufficient role")
        return user

    async def tell(event: str, **details: Any) -> None:
        if notify is None:
            return
        try:
            await notify(event, **details)
        except Exception:  # noqa: BLE001 - a notification never fails the request that caused it
            logging.getLogger(__name__).exception("Notification for %s failed", event)

    # ------------------------------------------------------------------------------------------------
    # Jobs

    def sync_stages(job: Dict[str, Any]) -> None:
        """The screen's stages from the pipeline's progress.json."""
        try:
            prog = json.loads((run_dir(job["sha"]) / "progress.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        states = prog.get("stages") or {}
        for stage in job["stages"]:
            parts = [states.get(p) for p in next(x[2] for x in STAGES if x[0] == stage["id"])
                     if p not in OPTIONAL_PARTS or p in states]
            if any(p == "error" for p in parts):
                stage["status"], stage["detail"] = "wait", "stopped"
            elif parts and all(p == "done" for p in parts):
                stage["status"], stage["detail"] = "done", ""
            elif any(p in ("running", "waiting", "done") for p in parts):
                stage["status"] = "wait" if any(p == "waiting" for p in parts) else "run"
                stage["detail"] = "Waiting for your answers" if any(p == "waiting" for p in parts) else ""
        if job["status"] == "done" and template_exists(run_dir(job["sha"])):
            job["stages"][-1].update(label=STAGES[-1][1], status="done", detail="")

    def view(sha: str) -> dict:
        warnings_file = run_dir(sha) / "warnings.json"
        out = engine("view", run_dir(sha), None)
        out["warnings"] = json.loads(warnings_file.read_text(encoding="utf-8")) if warnings_file.exists() else []
        out["fileSha256"] = sha
        return out

    def work(job: Dict[str, Any], mode: str) -> None:
        """mode "extract": extract (stops at questions) then the template; "template": the template only."""
        run = run_dir(job["sha"])
        if mode == "extract":
            job["status"] = "running"
            status = engine("extract", run, None)
            sync_stages(job)
            if status.get("status") == "awaiting_review":
                q = engine("questions", run, None)
                job["status"], job["questions"] = "questions", q.get("questions") or []
                return
        job["status"], job["questions"] = "running", []
        if mode == "template" or not template_exists(run):   # re-uploading the same file reuses its template
            if mode == "template":                        # the explicit rewrite action starts a fresh draft
                (run / "template" / "first_draft.json").unlink(missing_ok=True)
            engine("template", run, None)
        sync_stages(job)
        job["result"], job["status"] = view(job["sha"]), "done"

    async def execute(job: Dict[str, Any], mode: str) -> None:
        try:
            await run_in_threadpool(work, job, mode)
        except Exception as error:  # noqa: BLE001 - recorded on the job
            job["status"], job["error"] = "failed", failure(str(error))
        finally:
            with lock:
                running.pop(job["sha"], None)
            sync_stages(job)
            for s in job["stages"]:
                if s["status"] == "run":
                    s["status"] = "wait"
            _persist(job)
            try:
                await keep_draft(job)
            except Exception:  # noqa: BLE001 - a draft is a convenience; never fail the analysis over it
                pass
            await tell("job_finished", job=job)

    # ------------------------------------------------------------------------------------------------
    # Drafts: a protocol read for Add Trial but not saved as a trial yet, kept per user (`trial_drafts`,
    # _id "<user>:<sha>") so the home dashboard can offer to finish saving it. Removed when the trial is saved
    # or the user discards it. Nothing here touches a saved trial.

    def draft_id(user_id: str, sha: str) -> str:
        return f"{user_id}:{sha}"

    async def keep_draft(job: Dict[str, Any]) -> None:
        uid, sha = job.get("user_id"), job.get("sha")
        if not uid or not sha or job.get("status") not in ("questions", "done"):
            return
        if await db.trial_briefs.find_one({"file_sha256": sha, "saved_by": uid}, {"_id": 0, "trial_id": 1}):
            return                                  # already saved as a trial (e.g. a template rewrite later)
        title = (((job.get("result") or {}).get("protocol") or {}).get("title"))
        fields = {"user_id": uid, "sha": sha, "job_id": job["id"], "file_name": job.get("file_name") or "protocol.pdf",
                  "status": job["status"], "updated_at": _stamp()}
        if title:
            fields["title"] = title
        if job.get("expected_protocol_id"):
            fields["expected_protocol_id"] = job["expected_protocol_id"]
        await db.trial_drafts.update_one({"_id": draft_id(uid, sha)}, {"$set": fields, "$setOnInsert": {"created_at": _stamp()}},
                                         upsert=True)

    def draft_out(doc: dict) -> dict:
        return {"fileSha256": doc["sha"], "jobId": doc.get("job_id"), "fileName": doc.get("file_name"),
                "title": doc.get("title") or "", "protocolId": doc.get("protocol_id") or doc.get("expected_protocol_id") or "",
                "status": doc.get("status"), "details": doc.get("details"), "source": doc.get("source"),
                "updatedAt": doc.get("updated_at")}

    async def start(job: Dict[str, Any], mode: str) -> None:
        with lock:
            running[job["sha"]] = job["id"]
        job["status"], job["error"] = "running", None
        _persist(job)
        if background:
            asyncio.create_task(execute(job, mode))
        else:
            await execute(job, mode)

    def load_job(job_id: str, user: dict) -> Dict[str, Any]:
        job = jobs.get(job_id)
        if job is None and re.fullmatch(r"[0-9a-f]{32}", job_id or "") and _job_path(job_id).is_file():
            job = json.loads(_job_path(job_id).read_text(encoding="utf-8"))
            if job.get("engine") != "brief":
                raise HTTPException(404, "Analysis not found")
            if job.get("status") == "running":
                job["status"] = "failed"
                job["error"] = {"code": "interrupted", "message": "The server restarted while this protocol was being "
                                "read. Upload the same file again: everything already read is reused, nothing is paid twice."}
            jobs[job_id] = job
        if not job or user["id"] not in _uploaders(work_root() / job["sha"]):
            raise HTTPException(404, "Analysis not found")
        return job

    async def job_out(job: Dict[str, Any]) -> dict:
        await run_in_threadpool(sync_stages, job)
        out = {"job_id": job["id"], "status": job["status"], "stages": job["stages"], "file_name": job["file_name"],
               "fileSha256": job["sha"]}
        if job["status"] == "failed":
            out["error"] = job.get("error")
        if job["status"] == "questions":
            if not job.get("questions"):
                job["questions"] = (await run_in_threadpool(engine, "questions", run_dir(job["sha"]), None)).get("questions") or []
            out["questions"] = job["questions"]
        if job["status"] == "done":
            if not job.get("result"):
                job["result"] = await run_in_threadpool(view, job["sha"])
            out["result"] = job["result"]
        return out

    @router.get("/brief/readiness", dependencies=[Depends(roles(*EDIT_ROLES, *ORG_ROLES, "admin"))])
    async def readiness():
        checks = await run_in_threadpool(preflight_check)
        return {"ready": not any(c["blocking"] and not c["ok"] for c in checks), "checks": checks, "engine": "brief"}

    @router.post("/brief/analyze", dependencies=[Depends(editor)])
    async def analyze(file: UploadFile = File(...), expected_protocol_id: Optional[str] = Form(None),
                      user=Depends(current_user)):
        if may_add_trials is not None:
            await may_add_trials(user)          # before the paid reading, not when the finished trial is saved
        missing = [c for c in await run_in_threadpool(preflight_check) if c["blocking"] and not c["ok"]]
        if missing:
            raise HTTPException(503, {"message": "This server cannot read a protocol yet: " + " ".join(c["detail"] for c in missing),
                                      "checks": missing})
        name = file.filename or "protocol.pdf"
        data = await file.read(MAX_BYTES + 1)
        if not data:
            raise HTTPException(400, "The uploaded file is empty")
        if len(data) > MAX_BYTES:
            raise HTTPException(413, "Protocol is too large (maximum 25 MB)")
        if not data.startswith(b"%PDF"):
            raise HTTPException(400, "This file is not a PDF")
        sha = hashlib.sha256(data).hexdigest()
        folder = work_root() / sha
        run = run_dir(sha)
        run.mkdir(parents=True, exist_ok=True)
        if not (run / "00_source.pdf").is_file():
            (run / "00_source.pdf").write_bytes(data)
        _add_uploader(folder, user["id"])
        with lock:
            if sha in running and running[sha] in jobs:
                job = jobs[running[sha]]
                return {"job_id": job["id"], "stages": job["stages"], "fileSha256": sha}
        job = {"id": uuid.uuid4().hex, "engine": "brief", "user_id": user["id"], "sha": sha, "file_name": name,
               "status": "running", "started": time.time(), "questions": [],
               "expected_protocol_id": (expected_protocol_id or "").strip() or None,
               "stages": [{"id": i, "label": label, "status": "wait", "detail": ""} for i, label, _ in STAGES]}
        jobs[job["id"]] = job
        await start(job, "extract")
        await audit(user, "trial.brief_analyze", f"Started protocol-brief analysis of {name}")
        return {"job_id": job["id"], "stages": job["stages"], "fileSha256": sha}

    @router.get("/brief/jobs/{job_id}", dependencies=[Depends(editor)])
    async def get_job(job_id: str, user=Depends(current_user)):
        return await job_out(load_job(job_id, user))

    @router.post("/brief/jobs/{job_id}/answers", dependencies=[Depends(editor)])
    async def answer(job_id: str, body: AnswersIn, user=Depends(current_user)):
        job = load_job(job_id, user)
        if job["status"] != "questions":
            raise HTTPException(409, "This analysis has no open questions")
        got = await run_in_threadpool(engine, "answer", run_dir(job["sha"]),
                                      {k: {kk: vv for kk, vv in v.items() if vv not in (None, "")} for k, v in body.answers.items()})
        if got.get("error"):
            raise HTTPException(422, got["error"])
        job["questions"] = []
        await audit(user, "trial.brief_answers", f"Answered {len(body.answers)} protocol-brief question(s)")
        if not got.get("pending"):
            await start(job, "extract")         # finished stages are reused: narrative + handoff + template
        else:
            job["questions"] = (await run_in_threadpool(engine, "questions", run_dir(job["sha"]), None)).get("questions") or []
        return await job_out(job)

    @router.post("/brief/jobs/{job_id}/template", dependencies=[Depends(editor)])
    async def rewrite_template(job_id: str, user=Depends(current_user)):
        job = load_job(job_id, user)
        if job["status"] in ("running", "questions"):
            raise HTTPException(409, "Finish the analysis first")
        if not (run_dir(job["sha"]) / "handoff" / "brief.md").is_file():
            raise HTTPException(409, "This protocol has no finished brief yet")
        job["result"] = None
        await start(job, "template")
        await audit(user, "trial.brief_template", "Asked for the schedule template to be written again")
        return await job_out(job)

    @router.post("/brief/analyses/{sha}/template", dependencies=[Depends(editor)])
    async def rewrite_for_file(sha: str, user=Depends(current_user)):
        """Write the template again for an analysed file (the saved-trial screen, which has no job id)."""
        _own_folder(sha, user)
        job = next((j for j in jobs.values() if j["sha"] == sha), None)
        if job is None:
            job = {"id": uuid.uuid4().hex, "engine": "brief", "user_id": user["id"], "sha": sha, "file_name": "protocol.pdf",
                   "status": "done", "started": time.time(), "questions": [],
                   "stages": [{"id": i, "label": label, "status": "done", "detail": ""} for i, label, _ in STAGES]}
            jobs[job["id"]] = job
        return await rewrite_template(job["id"], user)

    @router.get("/brief/drafts", dependencies=[Depends(editor)])
    async def list_drafts(user=Depends(current_user)):
        docs = await db.trial_drafts.find({"user_id": user["id"]}, {"_id": 0}).to_list(50)
        out = []
        for doc in docs:
            if await db.trial_briefs.find_one({"file_sha256": doc["sha"], "saved_by": user["id"]}, {"_id": 0, "trial_id": 1}):
                await db.trial_drafts.delete_one({"_id": draft_id(user["id"], doc["sha"])})
                continue
            out.append(draft_out(doc))
        return {"drafts": sorted(out, key=lambda d: d.get("updatedAt") or "", reverse=True)}

    @router.put("/brief/drafts/{sha}", dependencies=[Depends(editor)])
    async def update_draft(sha: str, body: DraftIn, user=Depends(current_user)):
        _own_folder(sha, user)
        if not await db.trial_drafts.find_one({"_id": draft_id(user["id"], sha)}, {"_id": 0, "sha": 1}):
            raise HTTPException(404, "No unsaved trial for this protocol")
        fields: Dict[str, Any] = {"updated_at": _stamp()}
        if body.details is not None:
            fields["details"] = body.details
            if str(body.details.get("title") or "").strip():
                fields["title"] = str(body.details["title"]).strip()
        if body.protocolId is not None:
            fields["protocol_id"] = body.protocolId.strip()
        if body.source is not None:
            fields["source"] = body.source
        await db.trial_drafts.update_one({"_id": draft_id(user["id"], sha)}, {"$set": fields})
        return {"ok": True}

    @router.delete("/brief/drafts/{sha}", dependencies=[Depends(editor)])
    async def discard_draft(sha: str, user=Depends(current_user)):
        await db.trial_drafts.delete_one({"_id": draft_id(user["id"], sha)})
        await audit(user, "trial.brief_draft_discard", "Discarded an unsaved trial")
        return {"ok": True}

    # ------------------------------------------------------------------------------------------------
    # The trial's saved brief

    def saved_view(doc: dict) -> dict:
        template = (doc.get("template") or {})
        metadata = ({"notes": template.get("notes")} | ({"check": template["rule_check"]} if template.get("rule_check") else {})
                    if template.get("code") else None)
        return {"version": doc["version"], "status": "ready" if metadata else "template_missing",
                "fileSha256": doc.get("file_sha256"), "savedAt": doc.get("saved_at"),
                "view": {"warnings": [], "dropped": [], "conflicts": [], **(doc.get("view") or {}), "template": metadata}, "briefMd": doc.get("brief_md") or "",
                "template": metadata}

    @router.put("/trials/{trial_id}/brief", dependencies=[Depends(editor)])
    async def save(trial_id: str, body: SaveIn, user=Depends(current_user)):
        trial = await trial_for(user, trial_id)
        if user["role"] in ORG_ROLES and trial.get("created_by") != user["id"] \
                and trial.get("owning_organization_id") != (await may_add_trials(user) or {}).get("id"):
            raise HTTPException(403, "Only the organization that added this trial can change its protocol")
        for coll, what in (("trial_kit_models", "a kit schedule"), ("trial_flowmaps", "a flow map"),
                           ("trial_programs", "a schedule program")):
            if await db[coll].find_one({"trial_id": trial_id}, {"_id": 0, "trial_id": 1}):
                raise HTTPException(409, f"This trial already has {what}; a trial uses one schedule only")
        folder = _own_folder(body.fileSha256, user)
        run = folder / "brief"
        handoff = run / "handoff"
        if not (handoff / "brief.json").is_file():
            raise HTTPException(409, "This protocol has no finished brief yet")
        code_file = run / "template" / "schedule.py"
        code = code_file.read_text(encoding="utf-8") if template_exists(run) else None
        brief_view = await run_in_threadpool(view, body.fileSha256)
        previous = await db.trial_briefs.find_one({"trial_id": trial_id}, {"_id": 0})
        if body.expectedVersion != int((previous or {}).get("version") or 0):
            raise HTTPException(409, "This trial has a newer protocol brief. Reopen it before saving.")
        version = int((previous or {}).get("version") or 0) + 1
        doc = {"trial_id": trial_id, "version": version, "status": "ready" if code else "template_missing",
               "file_sha256": body.fileSha256,
               "brief": json.loads((handoff / "brief.json").read_text(encoding="utf-8")),
               "brief_md": (handoff / "brief.md").read_text(encoding="utf-8"),
               "view": brief_view,
               "template": {"code": code, "notes": (brief_view.get("template") or {}).get("notes"),
                            "rule_check": (brief_view.get("template") or {}).get("check")},
               "saved_by": user["id"], "saved_at": _stamp()}
        if previous:
            await db.trial_brief_history.update_one({"_id": f"{trial_id}:{previous['version']}"},
                                                    {"$setOnInsert": previous}, upsert=True)
        await db.trial_briefs.replace_one({"trial_id": trial_id}, doc, upsert=True)
        await db.trial_drafts.delete_one({"_id": draft_id(user["id"], body.fileSha256)})   # saved: no longer a draft
        await audit(user, "trial.brief_save", f"Saved protocol brief version {version} ({doc['status']}) for trial {trial_id}",
                    target_id=trial_id, trial_id=trial_id,
                    diff=[{"what": "Version", "from": str(previous["version"]) if previous else "", "to": str(version)}])
        if previous:
            await tell("brief_saved", trial_id=trial_id, version=version, user=user)
        return saved_view(doc)

    @router.get("/trials/{trial_id}/brief", dependencies=[Depends(roles(*READ_ROLES))])
    async def get_saved(trial_id: str, user=Depends(current_user)):
        await trial_for(user, trial_id, work=False)
        doc = await db.trial_briefs.find_one({"trial_id": trial_id}, {"_id": 0})
        if not doc:
            raise HTTPException(404, "This trial has no protocol brief")
        try:
            await trial_for(user, trial_id)
            can_edit = True
        except HTTPException:      # the trial is only shared with them
            can_edit = False
        return {**saved_view(doc), "canEdit": can_edit}

    # ------------------------------------------------------------------------------------------------
    # Patients

    async def load_patient(user: dict, patient_id: str) -> dict:
        if user["role"] == "patient":
            patient = await db.patients.find_one({"id": patient_id, "user_id": user["id"]}, {"_id": 0})
            if not patient:
                raise HTTPException(404, "Patient not found")
        else:
            patient = await require_patient(user, patient_id)
        if not patient.get("brief"):
            raise HTTPException(404, "This patient's schedule does not come from a protocol brief")
        return patient

    def staff_payload(patient: dict, doc: Optional[dict], result: dict, latest: Optional[dict], user: dict) -> dict:
        shown = ("id", "subject_id", "trial_id", "avatar_initials") if user.get("role") in ("sponsor", "cro") \
            else ("id", "full_name", "subject_id", "trial_id", "avatar_initials")
        return {"patient": {k: patient.get(k) for k in shown}, "version": patient.get("brief_version"),
                "revision": int(patient.get("brief_revision") or 0),
                "latest": {"version": latest.get("version"),
                           "status": "template_missing" if enrol_problem(latest) else "ready"} if latest else None,
                "enrolment": bs.enrolment(doc["brief"]) if doc else None,
                "brief": bs.outline(doc["brief"]) if doc else None,
                "record": (patient.get("brief") or {}).get("record") or {"inputs": {}, "visits": {}},
                "schedule": result}

    async def patient_view(patient: dict, as_of: str) -> dict:
        doc, result = await schedule_for(db, patient, as_of)
        trial = await db.trials.find_one({"id": patient["trial_id"]}, {"_id": 0, "protocol_id": 1, "title": 1}) or {}
        return {"patient": {k: patient.get(k) for k in ("id", "full_name", "subject_id", "trial_id")},
                "protocol": {"id": trial.get("protocol_id"), "title": trial.get("title")},
                "version": patient.get("brief_version"), "schedule": bs.for_patient(result)}

    @router.get("/trials/{trial_id}/brief/enrolment", dependencies=[Depends(roles(*STAFF_READ))])
    async def enrolment(trial_id: str, user=Depends(current_user)):
        await trial_for(user, trial_id)
        doc = await brief_doc(db, trial_id)
        if doc is None:
            raise HTTPException(404, "This trial has no protocol brief")
        problem = enrol_problem(doc)
        return {"version": doc["version"], "status": "template_missing" if problem else "ready", "problem": problem,
                **bs.enrolment(doc["brief"]), "brief": bs.outline(doc["brief"])}

    @router.post("/trials/{trial_id}/brief/preview", dependencies=[Depends(roles(*STAFF_READ))])
    async def preview(trial_id: str, body: PreviewIn, user=Depends(current_user)):
        await trial_for(user, trial_id)
        doc = await brief_doc(db, trial_id)
        if doc is None:
            raise HTTPException(404, "This trial has no protocol brief")
        try:
            record = bs.clean_record(doc["brief"], body.record)
        except bs.RecordError as error:
            raise HTTPException(422, str(error)) from error
        result = await run_in_threadpool(bs.dates, doc, record, _as_of(body.asOf), work_root())
        return {"version": doc["version"], "schedule": result}

    @router.get("/patients/{patient_id}/brief")
    async def read_patient(patient_id: str, asOf: Optional[str] = Query(None), user=Depends(current_user)):
        patient = await load_patient(user, patient_id)
        day = _as_of(asOf)
        if user["role"] == "patient":
            return await patient_view(patient, day)
        doc, result = await schedule_for(db, patient, day)
        latest = await db.trial_briefs.find_one({"trial_id": patient["trial_id"]}, {"_id": 0, "version": 1, "status": 1})
        try:
            await audit(user, "patient.view", "Opened the patient's record", target_id=patient_id, patient_id=patient_id,
                        trial_id=patient["trial_id"], once="day")
        except Exception:  # noqa: BLE001 - the record still opens
            logging.getLogger(__name__).exception("Audit row for an opened patient record failed")
        return staff_payload(patient, doc, result, latest, user)

    @router.get("/me/brief", dependencies=[Depends(roles("patient"))])
    async def read_mine(asOf: Optional[str] = Query(None), user=Depends(current_user)):
        picked = await db.patients.find_one({"user_id": user["id"], "id": user.get("active_patient_id")}, {"_id": 0})
        mine = picked or await db.patients.find_one({"user_id": user["id"]}, {"_id": 0}, sort=[("created_at", -1)])
        if not mine or "brief" not in mine:
            raise HTTPException(404, "Your schedule does not come from a protocol brief")
        return await patient_view(mine, _as_of(asOf))

    @router.put("/patients/{patient_id}/brief", dependencies=[Depends(roles(*RECORD_ROLES))])
    async def save_patient(patient_id: str, body: RecordIn, asOf: Optional[str] = Query(None), user=Depends(current_user)):
        patient = await load_patient(user, patient_id)
        revision = int(patient.get("brief_revision") or 0)
        if body.revision != revision:
            raise HTTPException(409, "Someone else saved this patient's record. Reload it before saving.")
        doc = await brief_doc(db, patient["trial_id"], patient.get("brief_version"))
        if doc is None:
            raise HTTPException(409, "The trial's protocol brief is missing")
        try:
            record = bs.clean_record(doc["brief"], body.record)
        except bs.RecordError as error:
            raise HTTPException(422, str(error)) from error
        old = (patient.get("brief") or {}).get("record") or {"inputs": {}, "visits": {}}
        today = _as_of(None)
        before = (await schedule_for(db, patient, today))[1] if notify is not None else None
        await db.patient_brief_revisions.update_one(
            {"_id": f"{patient_id}:{revision}"},
            {"$setOnInsert": {"patient_id": patient_id, "revision": revision, "record": old, "replaced_at": _stamp(),
                              "replaced_by": user["id"]}}, upsert=True)
        done = await db.patients.update_one({"id": patient_id, "brief_revision": patient.get("brief_revision", 0)},
                                            {"$set": {"brief": {"record": record}, "brief_revision": revision + 1}})
        if getattr(done, "matched_count", 1) != 1:
            raise HTTPException(409, "Someone else saved this patient's record. Reload it before saving.")
        await audit(user, "patient.brief_record", f"Saved the protocol-brief record of patient {patient_id} "
                                                  f"(revision {revision + 1})", target_id=patient_id, patient_id=patient_id, trial_id=patient["trial_id"],
                    **bs.record_changes(doc["brief"], old, record,
                                        {(v.get("visit"), v.get("n") or 1): v.get("date") for v in (before or {}).get("visits") or []}))
        patient = {**patient, "brief": {"record": record}, "brief_revision": revision + 1}
        if notify is not None:
            after = (await schedule_for(db, patient, today))[1]
            await tell("record_saved", patient=patient, user=user, brief=doc["brief"], old=old, new=record,
                       before=before or {}, after=after, today=today)
        doc, result = await schedule_for(db, patient, _as_of(asOf))
        latest = await db.trial_briefs.find_one({"trial_id": patient["trial_id"]}, {"_id": 0, "version": 1, "status": 1})
        return staff_payload(patient, doc, result, latest, user)

    @router.post("/brief/patients/summary", dependencies=[Depends(roles(*STAFF_READ))])
    async def summaries(body: SummaryIn, user=Depends(current_user)):
        out: Dict[str, Any] = {}
        day = _as_of(body.asOf)
        for pid in dict.fromkeys(body.ids):
            try:
                patient = await require_patient(user, pid)
            except HTTPException:
                continue
            if patient.get("brief"):
                _, result = await schedule_for(db, patient, day)
                out[pid] = bs.summary(result)
        return out

    @router.get("/brief/attention", dependencies=[Depends(roles("pi", "crc", "smo", "site"))])
    async def attention(asOf: Optional[str] = None, user=Depends(current_user)):
        """The "Needs attention" list: the caller's own brief patients (a PI's by ``pi_id``, a CRC's by ``crc_id``,
        as ``GET /patients``) with overdue visits, visits due today and questions waiting for an answer."""
        day = _as_of(asOf)
        if user["role"] not in ("pi", "crc"):
            # SMO and Site share the PI dashboard but see no named patients: nothing to list for them.
            return {"asOf": day, "patients": [], "counts": {"overdue": 0, "today": 0, "decisions": 0}, "checked": 0}
        owner = "pi_id" if user["role"] == "pi" else "crc_id"
        patients = await db.patients.find({owner: user["id"], "brief": {"$exists": True}}, {"_id": 0}).to_list(500)
        titles: Dict[str, str] = {}
        for trial_id in dict.fromkeys(p["trial_id"] for p in patients if p.get("trial_id")):
            t = await db.trials.find_one({"id": trial_id}, {"_id": 0, "title": 1, "name": 1, "protocol_id": 1}) or {}
            titles[trial_id] = t.get("title") or t.get("name") or t.get("protocol_id") or ""
        rows = []
        worked = await schedules_for(db, patients, day)
        for p in patients:
            doc, result = worked.get(p["id"], (None, {}))
            if doc is None:
                continue
            found = bs.attention(doc["brief"], result)
            if not any(found.values()):
                continue
            rows.append({"patientId": p["id"], "patient": p.get("full_name") or p.get("name") or p.get("subject_id")
                         or "Patient", "subjectId": p.get("subject_id"), "trialId": p.get("trial_id"),
                         "trial": titles.get(p.get("trial_id") or "", ""), **found})
        counts = {k: sum(len(r[k]) for r in rows) for k in ("overdue", "today", "decisions")}
        return {"asOf": day, "patients": rows, "counts": counts, "checked": len(patients)}

    return router
