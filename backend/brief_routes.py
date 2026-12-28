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
- ``POST /brief/jobs/{job_id}/protocol``    the hospital says which protocol, version and date its file is
- ``POST /brief/jobs/{job_id}/choice``      use the saved schedule of this protocol, or read the file (brief_reuse.py)
- ``POST /brief/jobs/{job_id}/answers``     answer questions; once none are open the job finishes by itself
- ``POST /brief/jobs/{job_id}/template``    finish a schedule that was never written (409 when there is one)
- ``PUT  /trials/{id}/brief``               save the analysed brief + template with the trial
- ``GET  /trials/{id}/brief``               the saved schedule (never the report, checks, cost or brief.md: 2026-12-28)
- ``GET  /trials/{id}/brief/enrolment``     what Add Patient asks; ``POST .../preview`` the schedule a record would give
- ``GET/PUT /patients/{id}/brief``          a patient's record and schedule; ``GET /me/brief`` the patient's own
- ``POST /brief/patients/summary``          status and next visit for list screens

Every organization reads a file into its own folder (2026-12-27); ``fileSha256`` names that folder. The work folder's
``originals`` and ``protocol_originals`` hold each protocol as first read, for hospitals that upload it later.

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
import shutil
import threading
import time
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel, Field

import brief_reuse as reuse
import brief_service as bs
import hospital_days
import local_day
import blinding
import earlier_days
import brief_changes
import patient_details
import pi_work
import protocol_check
import protocol_pages
import visit_words
import pdf_pages
import schedule_approval
import schedule_pdf
import storage as file_storage
import system_alerts
import trial_access
import trial_files
import visit_reasons

MAX_BYTES = 25 * 1024 * 1024
EDIT_ROLES = ("sponsor", "cro", "pi")
ORG_ROLES = ("smo", "site", "crc")        # only when they are their organization's administrator (may_add_trials)
READ_ROLES = ("sponsor", "cro", "pi", "crc", "smo", "site")
STAFF_READ = ("sponsor", "cro", "pi", "crc", "smo", "site")
SHA = re.compile(r"^[0-9a-f]{64}$")


def work_root() -> Path:
    """Where each uploaded protocol keeps its PDF and saved replies, one folder per file and organization (per file before
    2026-12-27: those folders keep working, see ``folder_key``). The default folder name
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
IDENTITY_TIMEOUT_S = 3600             # reads every page once (LlamaParse), then asks about the first ones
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


CANNOT_READ = "Reading protocols is not possible right now. Please try again later or write to support."
FOR_PEOPLE = {
    "rate_limited": "The reading service is very busy right now. Wait a few minutes, then read again.",
    "timeout": "The reading took too long. Read again to go on from there.",
    "interrupted": "The server restarted while this protocol was being read.",
    "internal": "This protocol could not be read to the end. Read it again, or write to support.",
}


#: The same for MTB's System alerts: what to do, without the technical text (that stays in the server log).
FOR_MTB = {
    "no_credits": "The account of the AI service has no credits left.",
    "bad_key": "The AI service does not accept the server's key.",
    "bad_model": "The AI model is not available to this account.",
    "rate_limited": "The AI service was too busy.",
    "timeout": "The AI service did not answer in time.",
    "parse_failed": "The service that turns the PDF into text failed.",
    "interrupted": "The server restarted during the reading.",
    "internal": "The reading stopped with an error. The server log has the details.",
}


def for_people(error: Optional[dict]) -> dict:
    """Why a reading stopped, in the app: never the name of a server setting, a key or a company (owner, 2026-12-28, no. 147).
    The full text stays with the job and in the log, for MTB."""
    code = (error or {}).get("code") or "internal"
    return {"code": code, "message": FOR_PEOPLE.get(code, CANNOT_READ)}


def unfinished(run: Path) -> bool:
    """The protocol was read to its end, but its schedule was never written."""
    return (run / "handoff" / "brief.json").is_file() and not template_exists(run)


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


def run_dir(key: str) -> Path:
    return work_root() / key / "brief"


def run_of(job: Dict[str, Any]) -> Path:
    """Where this job reads and writes: its folder, or for jobs from before 2026-12-27 the file's own."""
    return run_dir(job.get("folder") or job["sha"])


async def brief_doc(db: Any, trial_id: str, version: Optional[int] = None) -> Optional[dict]:
    current = await db.trial_briefs.find_one({"trial_id": trial_id}, {"_id": 0})
    if current is None or version is None or int(current.get("version") or 0) == int(version):
        return current
    return await db.trial_brief_history.find_one({"_id": f"{trial_id}:{int(version)}"}, {"_id": 0})


NOT_READY = "This schedule is not ready yet. No patients can be added."


def for_app(view: dict) -> dict:
    """The review payload as the app gets it (2026-12-28, owner): never the report, the open problems, the cost or the
    check of the schedule. They stay stored for MTB. ``template`` only says whether the schedule was written."""
    return {k: v for k, v in view.items() if k not in ("report", "openErrors", "cost", "warnings", "template")} | {
        "template": {"written": True} if view.get("template") else None}


def differences(brief: dict) -> List[dict]:
    """Where the protocol says two things and the reading chose one (no. 240), as it was stored: both sides with their pages
    and what the schedule uses. What a person answered is under the answers."""
    def side(s: Optional[dict]) -> dict:
        return {"text": str((s or {}).get("text") or ""), "pages": sorted(set(((s or {}).get("src") or {}).get("pages") or []))}
    return [{"id": c.get("id"), "title": c.get("issue") or c.get("question") or "", "sides": [side(c["side_a"]), side(c["side_b"])],
             "used": c.get("answer") or c.get("assumption") or ""}
            for c in brief.get("conflicts") or [] if not c.get("needs_human") and c.get("side_a") and c.get("side_b")]


def enrol_problem(doc: dict) -> Optional[str]:
    if not (doc.get("template") or {}).get("code"):
        return NOT_READY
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
        record = bs.clean_record(doc["brief"], raw, {})
    except bs.RecordError as error:
        raise HTTPException(422, str(error)) from error
    how = await blinding.marked(db, trial_id)
    if how:                                             # only an unblinded person enters the group, after the patient joined
        record = blinding.without(record, blinding.questions_of(how, doc["brief"]))
    ahead = bs.newly_recorded_ahead({}, record, _as_of(None))
    if ahead:
        raise HTTPException(422, f"{ahead} is still to come. Enter the day the visit really took place.")
    ask = await reason_needed(doc, {}, record, _as_of(None), enrolling=True)
    said = visit_reasons.check(payload.get("reason"), ask)
    return {"brief": {"record": record}, "brief_version": int(doc["version"]), "brief_revision": 0,
            "reason": (ask, said) if ask else None}


async def reason_needed(doc: dict, old: dict, new: dict, today: str, enrolling: bool = False, group: Optional[dict] = None) -> Optional[dict]:
    """Whether this save needs a typed reason (visit_reasons). A visit's days are worked out here, on the schedule as it
    is without that visit's own entry; at enrolment from the start dates typed with it. ``group``: blinding.of_patient."""
    base = blinding.full(new if enrolling else old, group)

    def row_of(visit: str, n: int) -> Optional[dict]:
        rest = {v: [o for o in rows if v != visit or int(o.get("n") or 1) != n] for v, rows in (base.get("visits") or {}).items()}
        result = bs.dates(doc, {**base, "visits": {v: rows for v, rows in rest.items() if rows}}, today, work_root())
        return next((r for r in result.get("visits") or [] if r.get("visit") == visit and int(r.get("n") or 1) == n), None)

    return await run_in_threadpool(visit_reasons.of_record, bs.specs(doc["brief"]), old, new, bs.LEFT_WORDS, row_of)


#: What an MTB administrator may start from System alerts: {"read_again": async (job id) -> file name}, set by create_router.
FOR_ADMIN: Dict[str, Any] = {}
NOTICE_READING = "Your protocol was not read to the end. What was read and your answers are kept. Open the unsaved trial from Home and press Read again."


async def schedule_for(db: Any, patient: dict, as_of: str, earlier: Optional[datetime] = None, exact: bool = False) -> tuple[Optional[dict], dict]:
    """``earlier``: worked out for the end of an earlier day; the treatment group counts only when it was known by then."""
    # ``as_of`` is the reader's today. A patient follows the day of the hospital that treats them (no. 275); ``exact``: that day itself.
    if not exact and not earlier:
        zone = (await hospital_days.zones(db, [patient])).get(patient.get("id"))
        as_of = hospital_days.in_zone(zone).isoformat() if zone else as_of
    doc = await brief_doc(db, patient["trial_id"], patient.get("brief_version"))
    if doc is None:
        return None, {"asOf": as_of, "error": "The trial's protocol brief is missing", "visits": [], "ended": None,
                      "notes": []}
    group = await blinding.of_patient(db, patient, doc["brief"], earlier)
    record = blinding.full((patient.get("brief") or {}).get("record"), group)
    try:
        result = await run_in_threadpool(bs.dates, doc, record, as_of, work_root())
        if group and not result.get("error"):
            result = blinding.clean(doc["brief"], result, group["questions"])
        result = await visit_words.attach(db, patient["trial_id"], doc["brief"], result)
    except Exception:  # noqa: BLE001 - one patient's record never closes a whole list (2026-12-27)
        logging.getLogger(__name__).exception("The schedule of patient %s could not be worked out", patient.get("id"))
        result = {"asOf": as_of, "error": bs.NOT_WORKED_OUT, "visits": [], "ended": None, "notes": []}
    else:
        if result.get("error"):
            logging.getLogger(__name__).warning("The schedule of patient %s could not be worked out: %s", patient.get("id"), result["error"])
    if earlier:
        return doc, result
    if result.get("error"):
        result = result | bs.known_state(patient)
        await system_alerts.failed(
            db, f"schedule:{patient.get('id')}", "Visit schedule", "The dates cannot be worked out. No reminders are sent.",
            quiet=system_alerts.QUIET, person=patient.get("pi_id"),        # the PI is not told: MTB puts it right (owner, 2026-12-28, no. 274)
            place={"route": "/(app)/admin/trials", "params": {"focus": patient["trial_id"]}},
            patient_id=patient.get("id"), subject=str(patient.get("subject_id") or ""), trial_id=patient["trial_id"],
            why="The schedule program of this trial stopped with an error." if doc else "The trial's schedule is missing.")
    else:
        await system_alerts.works_if_open(db, f"schedule:{patient.get('id')}")
    return doc, result


#: Each schedule calculation starts an isolated process: at most this many run at once per request.
SCHEDULE_BATCH = 4


async def schedules_for(db: Any, patients: List[dict], as_of: str,
                        memo: Optional[Dict[str, tuple]] = None, exact: bool = False) -> Dict[str, tuple]:
    """``{patient id: (brief doc, result)}`` for the brief patients among ``patients`` (others are skipped), worked
    out ``SCHEDULE_BATCH`` at a time. ``memo`` (keyed ``<patient id>|<as_of>``) lets one request that needs the same
    schedules twice (a dashboard reading its task list and its calendar) work each out once."""
    memo = {} if memo is None else memo
    todo = [p for p in patients if p.get("brief") is not None and f"{p['id']}|{as_of}" not in memo]
    zones = await hospital_days.zones(db, todo) if todo and not exact else {}
    its_day = lambda p: hospital_days.in_zone(zones[p["id"]]).isoformat() if p["id"] in zones else as_of     # noqa: E731
    for offset in range(0, len(todo), SCHEDULE_BATCH):
        batch = todo[offset:offset + SCHEDULE_BATCH]
        done = await asyncio.gather(*(schedule_for(db, p, its_day(p), **({"exact": True} if exact or p["id"] in zones else {})) for p in batch))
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
    """Fill ``status``, ``next_visit``, ``overdue_visit`` (the first late one), ``overdue_count`` and ``brief_schedule`` (the
    list screens' marker) on brief patients, in place."""
    day = as_of or local_day.today().isoformat()
    zones = await hospital_days.zones(db, [p for p in patients if p.get("brief")])
    for p in patients:
        if not p.get("brief"):
            continue
        zone = zones.get(p.get("id"))
        _, result = await (schedule_for(db, p, hospital_days.in_zone(zone).isoformat(), exact=True) if zone else schedule_for(db, p, day))
        s = bs.summary(result)
        p["status"], p["next_visit"], p["brief_schedule"] = s["status"], s["next_visit"], True
        p["overdue_visit"], p["overdue_count"] = bs.first_overdue(result), bs.visit_counts(result)["overdue"]
        p["left"] = (result.get("left") or {}).get("how")
    newest = {d["trial_id"]: int(d.get("version") or 0) for d in await db.trial_briefs.find(
        {"trial_id": {"$in": list({p["trial_id"] for p in patients if p.get("brief")})}}, {"_id": 0, "trial_id": 1, "version": 1}).to_list(None)}
    for p in patients:                                  # only a mark on the card (no. 244)
        on = int(p.get("brief_version") or 0) if p.get("brief") else 0
        if on and on < newest.get(p["trial_id"], 0):
            p["older_version"] = on


class ConfirmIn(BaseModel):
    version: int = Field(ge=1)


class SaveIn(BaseModel):
    fileSha256: str
    expectedVersion: int = 0
    approved: bool = False                  # the person pressed "Approve and save"; an older app does not send it


class DraftIn(BaseModel):
    """What Add Trial knows about an analysed protocol that is not saved yet (all optional)."""
    details: Optional[Dict[str, Any]] = None
    protocolId: Optional[str] = None
    source: Optional[str] = None
    # The trial already made from it whose schedule could not be attached: saving again uses that one, never a second.
    trialId: Optional[str] = None
    # The PIs and CRCs (or their invitations) chosen on the last page; checked when the trial is saved.
    team: Optional[List[str]] = Field(None, max_length=500)
    # What was picked or typed under the open questions and not sent yet.
    answers: Optional[Dict[str, Dict[str, Any]]] = Field(None, max_length=200)


class AnswersIn(BaseModel):
    answers: Dict[str, Dict[str, Any]] = Field(default_factory=dict)


class ProtocolIn(BaseModel):
    """What the hospital says its file is. ``none`` lists what the protocol does not state (version, versionDate)."""
    protocolId: str = Field(max_length=120)
    sponsor: str = Field(max_length=200)
    version: str = Field("", max_length=120)
    versionDate: str = ""
    none: List[str] = Field(default_factory=list)


class ChoiceIn(BaseModel):
    choice: str


class PreviewIn(BaseModel):
    record: Dict[str, Any] = Field(default_factory=dict)
    asOf: Optional[str] = None
    patientId: Optional[str] = None         # whose record it is: in a blinded trial the group is not in what the page sends


class RecordIn(BaseModel):
    record: Dict[str, Any] = Field(default_factory=dict)
    revision: int
    #: Why a saved visit is changed, outside its days or missed; "" until the app is told that one is needed.
    reason: Optional[str] = None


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
            timeout = {"identity": IDENTITY_TIMEOUT_S, "extract": EXTRACT_TIMEOUT_S, "template": TEMPLATE_TIMEOUT_S}.get(cmd, 120)
            return bs.cli(cmd, run, stdin, timeout)

    async def editor(user=Depends(current_user)) -> dict:
        if user["role"] in ORG_ROLES and may_add_trials is not None:
            await may_add_trials(user)
        elif user["role"] not in EDIT_ROLES:
            raise HTTPException(403, "Insufficient role")
        return user

    async def may_change(user: dict, trial: dict) -> bool:
        """May upload, replace or edit this trial's schedule and its protocol answers. Asked after ``trial_for``."""
        if user["role"] in ORG_ROLES:
            if may_add_trials is None:
                return False
            try:
                await may_add_trials(user)      # their organization's administrator only
            except HTTPException:
                return False
        elif user["role"] not in EDIT_ROLES:
            return False
        return await trial_access.may_change_protocol(db, user, trial)

    async def tell(event: str, **details: Any) -> None:
        if notify is None:
            return
        try:
            await notify(event, **details)
        except Exception:  # noqa: BLE001 - a notification never fails the request that caused it
            logging.getLogger(__name__).exception("Notification for %s failed", event)

    # ------------------------------------------------------------------------------------------------
    # Whose reading it is: one folder per organization, never shared (owner, 2026-12-27)

    async def org_key(user: dict) -> str:
        name = trial_access.org_name(user)
        if not name:
            return f"user:{user['id']}"
        org = await db.organizations.find_one({"name": name}, {"_id": 0, "id": 1})
        return f"org:{(org or {}).get('id') or name.casefold()}"

    async def orgs_of(ids: List[str]) -> set:
        return {await org_key(await db.users.find_one({"id": i}, {"_id": 0, "id": 1, "organization": 1}) or {"id": i})
                for i in ids}

    async def folder_key(sha: str, user: dict) -> str:
        """The folder behind ``fileSha256`` for this person. A folder from before 2026-12-27 that several organizations
        had uploaded into is copied for each the first time it is used, so what one changes never reaches another."""
        folder = work_root() / sha
        if (folder / reuse.ORGANIZATION).is_file():
            return sha
        mine = await org_key(user)
        if await orgs_of([i for i in _uploaders(folder) if i != user["id"]]) <= {mine}:
            return sha
        key = reuse.kept_key(sha, mine)
        if not run_dir(key).is_dir():
            made = reuse.new_folder(work_root(), key, mine, [user["id"]])
            await run_in_threadpool(shutil.copytree, folder / "brief", made / "brief", dirs_exist_ok=True)
        _add_uploader(work_root() / key, user["id"])
        return key

    async def own_folder(sha: str, user: dict) -> str:
        """``folder_key`` after checking that this person uploaded the file."""
        if not SHA.match(sha or ""):
            raise HTTPException(400, "Unknown protocol file")
        if user["id"] not in _uploaders(work_root() / sha):
            raise HTTPException(404, "This protocol file was not uploaded by you")
        return await folder_key(sha, user)

    async def upload_folder(digest: str, user: dict) -> tuple[str, str]:
        """(the file's first folder for this organization, the one to go on with) for an uploaded file."""
        mine = await org_key(user)
        old = work_root() / digest
        alone = old.is_dir() and _uploaders(old) and await orgs_of(_uploaders(old)) == {mine}
        base = digest if alone else reuse.own_key(digest, mine)
        return base, reuse.current(work_root(), base)

    # ------------------------------------------------------------------------------------------------
    # Is this protocol already in the app (case 2)

    async def find_original(info: dict) -> tuple[Optional[dict], bool]:
        """(the original of exactly this protocol, version and date; whether another version of it is known)."""
        if not reuse.known(info):
            return None, False
        docs = await db.protocol_originals.find({"family": reuse.family(info)}).to_list(200)
        docs = [d for d in docs if (reuse.original_dir(work_root(), d["folder"]) / "brief").is_dir()]
        same = next((d for d in docs if d["_id"] == reuse.original_id(info)), None)
        return same, bool(docs) and same is None

    async def keep_original(job: Dict[str, Any]) -> None:
        """After a protocol was read to its end for the first time, and before anybody can change the result."""
        run = run_of(job)
        info = reuse.read_json(run / reuse.PROTOCOL)
        if not reuse.known(info):
            return
        which = {"_id": reuse.original_id(info)}
        have = await db.protocol_originals.find_one(which)
        if have and (reuse.original_dir(work_root(), have["folder"]) / "brief").is_dir():
            return                                   # the first one stays
        user = await db.users.find_one({"id": job["user_id"]}, {"_id": 0, "id": 1, "organization": 1, "full_name": 1}) or {}
        organization = trial_access.org_name(user)
        people = await db.users.find({"organization": organization}, {"_id": 0, "full_name": 1}).to_list(None) if organization else [user]
        names = [organization, *(p.get("full_name") or "" for p in people)]
        answers = (await run_in_threadpool(engine, "answered", run, None)).get("questions") or []
        if any(reuse.names_in((q.get("answer") or {}).get("text"), names) for q in answers):
            return                                   # a typed answer names them: nobody else may read it
        folder = await run_in_threadpool(reuse.keep_original, work_root(), run)
        doc = {**reuse.original_fields(info), "folder": folder}
        await db.protocol_originals.update_one(which, {"$set" if have else "$setOnInsert": doc}, upsert=True)
        if (await db.protocol_originals.find_one(which) or {}).get("folder") != folder:      # somebody was a moment earlier
            shutil.rmtree(reuse.original_dir(work_root(), folder), ignore_errors=True)

    async def check(job: Dict[str, Any]) -> bool:
        """Before the long reading: which protocol this is and whether the app has it. False when the hospital has to say
        something first. Sponsors and CROs are never asked: their upload is only read, and kept for hospitals."""
        run = run_of(job)
        info = reuse.read_json(run / reuse.PROTOCOL)
        if info is None or not (reuse.known(info) or info.get("confirmed")):
            info = reuse.from_reading(await run_in_threadpool(engine, "identity", run, None))
            if job.get("hospital") and not reuse.known(info):
                job["status"], job["confirm"] = "confirm", reuse.to_confirm(info)
                return False
            reuse.write_json(run / reuse.PROTOCOL, info)
        if not job.get("hospital"):
            return True
        made = reuse.read_json(run / reuse.CHOICE) or {}
        finished = (run / "handoff" / "brief.json").is_file() and template_exists(run)
        if made and not (finished and made.get("copied", True)):
            return True                              # chosen earlier: go on with it
        same, other = await find_original(info)
        if same:
            job["status"], job["match"] = "match", {
                "original": same["folder"], "protocolId": info["protocolId"], "title": info.get("title") or "", "version": info["version"],
                "versionDate": info["versionDate"], "different": reuse.differences(info, same)}
            return False
        if other and not finished:
            job["status"], job["match"] = "different", {k: info[k] for k in ("protocolId", "version", "versionDate")}
            return False
        return True

    # ------------------------------------------------------------------------------------------------
    # Jobs

    def sync_stages(job: Dict[str, Any]) -> None:
        """The screen's stages from the pipeline's progress.json."""
        try:
            prog = json.loads((run_of(job) / "progress.json").read_text(encoding="utf-8"))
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
        if job["status"] == "done" and template_exists(run_of(job)):
            job["stages"][-1].update(label=STAGES[-1][1], status="done", detail="")

    def view(run: Path, sha: str) -> dict:
        warnings_file = run / "warnings.json"
        out = engine("view", run, None)
        out["warnings"] = json.loads(warnings_file.read_text(encoding="utf-8")) if warnings_file.exists() else []
        out["fileSha256"] = sha
        if out.get("ready"):
            out["differences"] = differences(json.loads((run / "handoff" / "brief.json").read_text(encoding="utf-8")))
        if out.get("protocol"):
            out["protocol"] = reuse.own_protocol(run, out["protocol"])
        return out

    def work(job: Dict[str, Any], mode: str) -> None:
        """mode "extract": extract (stops at questions) then the template; "template": the template only. A saved
        original is copied as it is, its answers included, and is ready at once (owner, 2026-12-27)."""
        run = run_of(job)
        choice = reuse.read_json(run / reuse.CHOICE) or {}
        job["first"] = False                          # set when this run writes the protocol's first template
        if choice.get("choice") == "saved" and not choice.get("copied"):
            reuse.copy_original(work_root(), choice["original"], run)
            reuse.write_json(run / reuse.CHOICE, {**choice, "copied": True})
            mode = "saved"
        job["quiet"] = mode == "saved"                # done at once, with the person still looking: no notice
        if mode == "extract":
            job["status"] = "running"
            status = engine("extract", run, None)
            sync_stages(job)
            if status.get("status") == "awaiting_review":
                q = engine("questions", run, None)
                job["status"], job["questions"] = "questions", q.get("questions") or []
                return
        job["status"], job["questions"] = "running", []
        if mode != "saved" and (mode == "template" or not template_exists(run)):   # re-uploading the same file reuses its template
            job["first"] = not template_exists(run) and choice.get("choice") != "saved"
            engine("template", run, None)
        sync_stages(job)
        job["result"], job["status"] = view(run, job["sha"]), "done"

    async def tell_mtb(job: Dict[str, Any]) -> None:
        await system_alerts.failed(
            db, f"protocol:{job.get('folder') or job['sha']}", "Protocol reading", f"Reading the protocol \"{job['file_name']}\" stopped.",
            person=job.get("user_id"), notice=NOTICE_READING, job_id=job["id"], why=FOR_MTB.get(job["error"]["code"], FOR_MTB["internal"]))

    async def execute(job: Dict[str, Any], mode: str) -> None:
        try:
            if mode != "check" or await check(job):
                await run_in_threadpool(work, job, "extract" if mode == "check" else mode)
            await system_alerts.works(db, f"protocol:{job.get('folder') or job['sha']}")
            if job.pop("first", False) and job["status"] == "done":
                try:
                    await keep_original(job)
                except Exception:  # noqa: BLE001 - the hospital's own schedule is ready all the same
                    logging.getLogger(__name__).exception("The original of a protocol could not be kept")
        except Exception as error:  # noqa: BLE001 - recorded on the job
            job["status"], job["error"] = "failed", failure(str(error))
            logging.getLogger(__name__).warning("The reading of job %s stopped: %s", job["id"], job["error"])
            await tell_mtb(job)
            if unfinished(run_of(job)):              # read to the end; only the schedule itself is missing (2026-12-28)
                logging.getLogger(__name__).warning("The schedule of job %s was not finished: %s", job["id"], job["error"])
                try:
                    job["result"], job["status"] = await run_in_threadpool(view, run_of(job), job["sha"]), "done"
                except Exception:  # noqa: BLE001 - then it stays a reading that stopped
                    logging.getLogger(__name__).exception("The reading of job %s could not be opened", job["id"])
        finally:
            with lock:
                running.pop(job.get("folder") or job["sha"], None)
            sync_stages(job)
            for s in job["stages"]:
                if s["status"] == "run":
                    s["status"] = "wait"
            _persist(job)
            try:
                await keep_draft(job)
            except Exception:  # noqa: BLE001 - a draft is a convenience; never fail the analysis over it
                pass
            if not job.pop("quiet", False):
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

    async def made_trial(user_id: str, trial_id: Optional[str]) -> Optional[str]:
        """The user's own trial that still waits for its schedule, else None."""
        if not trial_id or not await db.trials.find_one({"id": trial_id, "created_by": user_id}, {"_id": 0, "id": 1}):
            return None
        return None if await db.trial_briefs.find_one({"trial_id": trial_id}, {"_id": 0, "trial_id": 1}) else trial_id

    async def draft_out(doc: dict) -> dict:
        return {"trialId": await made_trial(doc["user_id"], doc.get("trial_id")),
                "fileSha256": doc["sha"], "jobId": doc.get("job_id"), "fileName": doc.get("file_name"),
                "title": doc.get("title") or "", "protocolId": doc.get("protocol_id") or doc.get("expected_protocol_id") or "",
                "status": doc.get("status"), "details": doc.get("details"), "source": doc.get("source"), "team": doc.get("team") or [],
                "answers": doc.get("answers") or {},
                "updatedAt": doc.get("updated_at")}

    async def start(job: Dict[str, Any], mode: str) -> None:
        with lock:
            running[job.get("folder") or job["sha"]] = job["id"]
        job["status"], job["error"] = "running", None
        _persist(job)
        if background:
            asyncio.create_task(execute(job, mode))
        else:
            await execute(job, mode)

    async def load_job(job_id: str, user: dict) -> Dict[str, Any]:
        job = jobs.get(job_id)
        if job is None and re.fullmatch(r"[0-9a-f]{32}", job_id or "") and _job_path(job_id).is_file():
            job = json.loads(_job_path(job_id).read_text(encoding="utf-8"))
            if job.get("engine") != "brief":
                raise HTTPException(404, "Analysis not found")
            if job.get("status") == "running" and unfinished(run_dir(job.get("folder") or job["sha"])):
                job["status"], job["result"] = "done", None
            elif job.get("status") == "running":
                job["status"] = "failed"
                job["error"] = {"code": "interrupted", "message": "The server restarted while this protocol was being "
                                "read. Upload the same file again: everything already read is reused, nothing is paid twice."}
                await tell_mtb(job)
            jobs[job_id] = job
        if not job or user["id"] not in _uploaders(work_root() / job["sha"]):
            raise HTTPException(404, "Analysis not found")
        if user["id"] != job.get("user_id") and await orgs_of([job.get("user_id")]) != {await org_key(user)}:
            raise HTTPException(404, "Analysis not found")      # an older folder two organizations had uploaded into
        if not job.get("folder"):
            job["folder"] = await folder_key(job["sha"], user)
        return job

    def free(job: Dict[str, Any]) -> None:
        if running.get(job.get("folder") or job["sha"]):
            raise HTTPException(409, "This protocol is being read right now. Wait until it is finished.")

    async def job_out(job: Dict[str, Any]) -> dict:
        await run_in_threadpool(sync_stages, job)
        out = {"job_id": job["id"], "status": job["status"], "stages": job["stages"], "file_name": job["file_name"],
               "fileSha256": job["sha"]}
        if job["status"] == "failed":
            out["error"] = for_people(job.get("error"))
        if job["status"] == "confirm":
            out["confirm"] = job["confirm"]
        if job["status"] in ("match", "different"):
            out["match"] = {k: v for k, v in job["match"].items() if k != "original"}
        if (reuse.read_json(run_of(job) / reuse.CHOICE) or {}).get("choice") == "saved":
            out["fromSaved"] = True
        if job["status"] == "questions":
            if not job.get("questions"):
                job["questions"] = (await run_in_threadpool(engine, "questions", run_of(job), None)).get("questions") or []
            out["questions"] = job["questions"]
        elif job.get("asked"):
            out["asked"] = job["asked"]             # answered already: Back shows them again
        if job["status"] == "done":
            if not job.get("result"):
                job["result"] = await run_in_threadpool(view, run_of(job), job["sha"])
            out["result"] = for_app(job["result"])
        return out

    @router.get("/brief/readiness", dependencies=[Depends(roles(*EDIT_ROLES, *ORG_ROLES, "admin"))])
    async def readiness(user=Depends(current_user)):
        checks = await run_in_threadpool(preflight_check)
        if user["role"] != "admin":      # settings of the server are for MTB only; everybody else reads whether it works
            checks = [{**c, "detail": "" if c["ok"] or not c["blocking"] else CANNOT_READ} for c in checks]
        return {"ready": not any(c["blocking"] and not c["ok"] for c in checks), "checks": checks, "engine": "brief"}

    @router.post("/brief/analyze", dependencies=[Depends(editor)])
    async def analyze(file: UploadFile = File(...), expected_protocol_id: Optional[str] = Form(None),
                      user=Depends(current_user)):
        if may_add_trials is not None:
            await may_add_trials(user)          # before the paid reading, not when the finished trial is saved
        missing = [c for c in await run_in_threadpool(preflight_check) if c["blocking"] and not c["ok"]]
        if missing:
            logging.getLogger(__name__).error("This server cannot read a protocol: %s", " ".join(c["detail"] for c in missing))
            raise HTTPException(503, {"message": CANNOT_READ, "checks": [{**c, "detail": CANNOT_READ} for c in missing]})
        name = file.filename or "protocol.pdf"
        data = await file.read(MAX_BYTES + 1)
        if not data:
            raise HTTPException(400, "The uploaded file is empty")
        if len(data) > MAX_BYTES:
            raise HTTPException(413, "Protocol is too large (maximum 25 MB)")
        if not data.startswith(b"%PDF"):
            raise HTTPException(400, "This file is not a PDF")
        wrong = await run_in_threadpool(protocol_check.problem, data)
        if wrong:                                       # nothing is kept and nothing leaves this server
            raise HTTPException(422, {"code": "not_a_protocol", "message": wrong, "pages": await run_in_threadpool(protocol_pages.count, data)})
        base, sha = await upload_folder(hashlib.sha256(data).hexdigest(), user)
        folder = work_root() / sha
        run = run_dir(sha)
        if sha == base and not folder.is_dir():
            reuse.new_folder(work_root(), sha, await org_key(user), [user["id"]])
        run.mkdir(parents=True, exist_ok=True)
        if not (run / "00_source.pdf").is_file():
            (run / "00_source.pdf").write_bytes(data)
        _add_uploader(folder, user["id"])
        with lock:
            if sha in running and running[sha] in jobs:
                job = jobs[running[sha]]
                return {"job_id": job["id"], "stages": job["stages"], "fileSha256": sha}
        job = {"id": uuid.uuid4().hex, "engine": "brief", "user_id": user["id"], "sha": sha, "folder": sha, "base": base, "file_name": name,
               "hospital": user["role"] not in ("sponsor", "cro"), "status": "running", "started": time.time(), "questions": [],
               "expected_protocol_id": (expected_protocol_id or "").strip() or None,
               "stages": [{"id": i, "label": label, "status": "wait", "detail": ""} for i, label, _ in STAGES]}
        jobs[job["id"]] = job
        await start(job, "check")
        await audit(user, "trial.brief_analyze", f"Started protocol-brief analysis of {name}")
        return {"job_id": job["id"], "stages": job["stages"], "fileSha256": sha}

    @router.get("/brief/jobs/{job_id}", dependencies=[Depends(editor)])
    async def get_job(job_id: str, user=Depends(current_user)):
        return await job_out(await load_job(job_id, user))

    @router.post("/brief/jobs/{job_id}/protocol", dependencies=[Depends(editor)])
    async def confirm_protocol(job_id: str, body: ProtocolIn, user=Depends(current_user)):
        """The hospital says which protocol, version and date its file is, where the file was not clear."""
        job = await load_job(job_id, user)
        if job["status"] != "confirm":
            raise HTTPException(409, "This file does not wait for its version")
        free(job)
        info = {k: " ".join(str(getattr(body, k)).split()) for k in reuse.FIELDS}
        names = {"protocolId": "the protocol ID", "sponsor": "the sponsor", "version": "the version", "versionDate": "the version date"}
        absent = {k for k in body.none if k in ("version", "versionDate")}
        for key, name in names.items():
            if not info[key] and key not in absent:
                raise HTTPException(422, f"Enter {name}")
        if info["versionDate"]:
            try:
                info["versionDate"] = date.fromisoformat(info["versionDate"]).isoformat()
            except ValueError as error:
                raise HTTPException(422, "Enter the version date with its day, month and year") from error
        read = reuse.read_json(run_of(job) / "identity.json") or {}
        reuse.write_json(run_of(job) / reuse.PROTOCOL, {**{k: v or None for k, v in info.items()}, "title": read.get("title"),
                                                        "phase": read.get("phase"), "confirmed": True})
        job["confirm"] = None
        await start(job, "check")
        await audit(user, "trial.brief_protocol", "Confirmed the version of an uploaded protocol")
        return await job_out(job)

    @router.post("/brief/jobs/{job_id}/choice", dependencies=[Depends(editor)])
    async def choose(job_id: str, body: ChoiceIn, user=Depends(current_user)):
        """"saved": this organization gets its own copy of the original. "again" and "read": its own file is read."""
        job = await load_job(job_id, user)
        if body.choice not in {"match": ("saved", "again"), "different": ("read",)}.get(job["status"], ()):
            raise HTTPException(409, "There is nothing to choose for this file")
        free(job)
        original = job["match"].get("original")
        if body.choice == "saved" and not (reuse.original_dir(work_root(), original) / "brief").is_dir():
            raise HTTPException(409, "The saved schedule is no longer there. Press Read it again.")
        run = run_of(job)
        if body.choice != "read" and (reuse.read_before(run) or (run / reuse.CHOICE).is_file()):
            # Never over an earlier reading: a colleague's unsaved trial, or a saved one, may still use it.
            job["sha"] = job["folder"] = reuse.another_reading(
                work_root(), job.get("base") or job["sha"], job["folder"], await org_key(user), _uploaders(work_root() / job["folder"]))
        reuse.write_json(run_of(job) / reuse.CHOICE, {"choice": body.choice} | (
            {"original": original, "copied": False} if body.choice == "saved" else {}))
        job["match"], job["result"] = None, None
        await start(job, "extract")
        await audit(user, "trial.brief_choice", "Used the saved schedule of a protocol" if body.choice == "saved"
                    else "Asked for an uploaded protocol to be read")
        return await job_out(job)

    @router.post("/brief/jobs/{job_id}/answers", dependencies=[Depends(editor)])
    async def answer(job_id: str, body: AnswersIn, user=Depends(current_user)):
        job = await load_job(job_id, user)
        if job["status"] != "questions":
            raise HTTPException(409, "This analysis has no open questions")
        free(job)
        given = {k: {kk: vv for kk, vv in v.items() if vv not in (None, "")} for k, v in body.answers.items()}
        got = await run_in_threadpool(engine, "answer", run_of(job), given)
        if got.get("error"):
            raise HTTPException(422, got["error"])
        job["asked"], job["questions"] = [*(job.get("asked") or []), *(
            {**q, "answer": given[q["id"]]} for q in job.get("questions") or [] if given.get(q["id"]))], []
        await audit(user, "trial.brief_answers", f"Answered {len(body.answers)} protocol-brief question(s)")
        if not got.get("pending"):
            await start(job, "extract")         # finished stages are reused: narrative + handoff + template
        else:
            job["questions"] = (await run_in_threadpool(engine, "questions", run_of(job), None)).get("questions") or []
        return await job_out(job)

    @router.post("/brief/jobs/{job_id}/again", dependencies=[Depends(editor)])
    async def read_again(job_id: str, user=Depends(current_user)):
        """A reading that stopped goes on where it stopped: the finished parts and the answers are kept (owner, 2026-12-28,
        no. 145). It is paid, so it starts on a press only."""
        job = await go_on(job_id, user)
        await audit(user, "trial.brief_analyze", f"Went on with the analysis of {job['file_name']}")
        return await job_out(job)

    async def go_on(job_id: str, user: dict) -> Dict[str, Any]:
        job = await load_job(job_id, user)
        if job["status"] != "failed" or not (run_of(job) / "00_source.pdf").is_file():
            raise HTTPException(409, "This protocol cannot be read again from here. Upload the file again.")
        free(job)
        if any(c["blocking"] and not c["ok"] for c in await run_in_threadpool(preflight_check)):
            raise HTTPException(503, CANNOT_READ)
        await start(job, "check")
        return job

    async def for_admin(job_id: str, uploader: str) -> str:
        owner = await db.users.find_one({"id": uploader}, {"_id": 0})
        if not owner:
            raise HTTPException(404, "The person who uploaded this protocol is no longer here")
        return (await go_on(job_id, owner))["file_name"]
    FOR_ADMIN["read_again"] = for_admin

    @router.post("/brief/jobs/{job_id}/template", dependencies=[Depends(editor)])
    async def rewrite_template(job_id: str, user=Depends(current_user)):
        job = await load_job(job_id, user)
        if job["status"] not in ("done", "failed"):
            raise HTTPException(409, "Finish the analysis first")
        free(job)
        if template_exists(run_of(job)):
            raise HTTPException(409, "This schedule is written already")
        if not unfinished(run_of(job)):
            raise HTTPException(409, "This protocol was not read to the end yet")
        job["result"] = None
        await start(job, "template")
        await audit(user, "trial.brief_template", "Asked for the visit schedule to be finished")
        return await job_out(job)

    @router.post("/brief/analyses/{sha}/template", dependencies=[Depends(editor)])
    async def rewrite_for_file(sha: str, user=Depends(current_user)):
        """Finish the schedule of an analysed file (the saved-trial screen, which has no job id)."""
        folder = await own_folder(sha, user)
        job = next((j for j in jobs.values() if j["sha"] == sha and j.get("folder") == folder), None)
        if job is None:
            job = {"id": uuid.uuid4().hex, "engine": "brief", "user_id": user["id"], "sha": sha, "folder": folder, "file_name": "protocol.pdf",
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
            out.append(await draft_out(doc))
        return {"drafts": sorted(out, key=lambda d: d.get("updatedAt") or "", reverse=True)}

    @router.put("/brief/drafts/{sha}", dependencies=[Depends(editor)])
    async def update_draft(sha: str, body: DraftIn, user=Depends(current_user)):
        await own_folder(sha, user)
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
        if body.team is not None:
            fields["team"] = body.team
        if body.answers is not None:
            fields["answers"] = {str(k)[:80]: a for k, v in body.answers.items() if (a := (
                {"option": v["option"]} if isinstance(v.get("option"), int) else
                {"text": str(v["text"])[:4000]} if str(v.get("text") or "").strip() else None))}
        if body.trialId is not None:
            if not await made_trial(user["id"], body.trialId):
                raise HTTPException(404, "This trial does not wait for a schedule")
            fields["trial_id"] = body.trialId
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
        written = bool((doc.get("template") or {}).get("code"))
        return {"version": doc["version"], "status": "ready" if written else "template_missing",
                "fileSha256": doc.get("file_sha256"), "savedAt": doc.get("saved_at"),
                "view": for_app({"dropped": [], "conflicts": [], **(doc.get("view") or {}), "template": written, "differences": differences(doc.get("brief") or {})})}

    async def words_of(doc: dict) -> dict:
        """The protocol's words of a schedule saved before they were kept: read once from its own folder, if that is still
        there and still holds this version."""
        view = doc.get("view") or {}
        if "words" in view:
            return view["words"]
        run = run_dir(doc.get("file_sha256") or "-")
        try:
            kept = json.loads((run / "handoff" / "brief.json").read_text(encoding="utf-8"))
            words = (await run_in_threadpool(engine, "view", run, None)).get("words") or {} if kept.get("visits") == doc["brief"].get("visits") else {}
        except (OSError, ValueError, RuntimeError):
            return {}
        await db.trial_briefs.update_one({"trial_id": doc["trial_id"], "version": doc["version"]}, {"$set": {"view.words": words}})
        return words

    async def page_of(pdf: Optional[bytes], number: int) -> dict:
        if not pdf:
            raise HTTPException(404, "The protocol file is not here any more.")
        image = await run_in_threadpool(protocol_pages.picture, pdf, number)
        if image is None:
            raise HTTPException(404, "The protocol has no such page.")
        return image

    @router.get("/brief/jobs/{job_id}/pages/{number}", dependencies=[Depends(editor)])
    async def page_of_reading(job_id: str, number: int, user=Depends(current_user)):
        source = run_of(await load_job(job_id, user)) / "00_source.pdf"
        return await page_of(await run_in_threadpool(source.read_bytes) if source.is_file() else None, number)

    @router.get("/trials/{trial_id}/brief/pages/{number}", dependencies=[Depends(roles(*READ_ROLES))])
    async def page_of_trial(trial_id: str, number: int, user=Depends(current_user)):
        """One page of the protocol the schedule was read from, for everybody who may open the schedule (no. 239)."""
        await trial_for(user, trial_id, work=False)
        doc = await db.trial_briefs.find_one({"trial_id": trial_id}, {"_id": 0, "file_sha256": 1, "pdf_sha256": 1})
        if not doc:
            raise HTTPException(404, "This trial has no visit schedule")
        return await page_of(await protocol_pages.of_trial(db, trial_id, doc, run_dir(doc.get("file_sha256") or "-")), number)

    @router.get("/trials/{trial_id}/brief/changes", dependencies=[Depends(roles(*READ_ROLES))])
    async def what_changed(trial_id: str, file: Optional[str] = Query(None, max_length=80), user=Depends(current_user)):
        """What is new in the saved version, or in ``file``, a finished reading that is not saved yet (no. 242)."""
        trial = await trial_for(user, trial_id, work=False)
        now = await db.trial_briefs.find_one({"trial_id": trial_id}, {"_id": 0, "version": 1, "brief": 1})
        if not now:
            raise HTTPException(404, "This trial has no visit schedule")
        if file:
            if not await may_change(user, trial):
                raise HTTPException(403, "Only the organization that added this trial can change its protocol")
            handoff = run_dir(await own_folder(file, user)) / "handoff" / "brief.json"
            if not handoff.is_file():
                raise HTTPException(409, "This protocol has no finished brief yet")
            old, new = now, {"version": int(now["version"]) + 1, "brief": json.loads(await run_in_threadpool(handoff.read_text, encoding="utf-8"))}
        else:
            old, new = await db.trial_brief_history.find_one({"_id": f"{trial_id}:{int(now['version']) - 1}"}, {"_id": 0, "version": 1, "brief": 1}), now
            if not old:
                raise HTTPException(404, "There is no earlier version to compare with.")
        on: Dict[int, int] = {}
        for p in await db.patients.find(await trial_access.patients_seen(db, user, [trial_id]), {"_id": 0, "brief_version": 1}).to_list(None):
            on[int(p.get("brief_version") or 0)] = on.get(int(p.get("brief_version") or 0), 0) + 1
        on.pop(0, None)
        return {"trial": trial.get("protocol_id") or trial.get("title") or "", "version": new["version"], "before": old["version"], "saved": not file,
                "rows": brief_changes.compare(old["brief"], new["brief"]), "patients": brief_changes.stay_line(on, new["version"]),
                "confirm": not file and user.get("role") == "pi" and any(x["trial"]["id"] == trial_id for x in await pi_work.to_confirm(db, user))}

    @router.post("/trials/{trial_id}/brief/confirm", dependencies=[Depends(roles("pi"))])
    async def confirm_version(trial_id: str, body: ConfirmIn, user=Depends(current_user)):
        """The PI has looked at a new version (no. 251). Nothing waits for it."""
        trial = await trial_for(user, trial_id, work=False)
        if await pi_work.confirm(db, user, trial_id, body.version):
            await audit(user, "trial.schedule_confirm", f"Confirmed schedule version {body.version} of {trial.get('protocol_id') or 'the trial'}",
                        target_id=trial_id, trial_id=trial_id)
        return {"ok": True}

    @router.put("/trials/{trial_id}/visit-words", dependencies=[Depends(editor)])
    async def name_for_patients(trial_id: str, body: visit_words.VisitWordsIn, user=Depends(current_user)):
        trial = await trial_for(user, trial_id)
        if not await may_change(user, trial):
            raise HTTPException(403, "Only the organization that added this trial can change its visit names")
        doc = await db.trial_briefs.find_one({"trial_id": trial_id}, {"_id": 0, "brief": 1})
        if not doc:
            raise HTTPException(404, "This trial has no visit schedule")
        try:
            before, after = await visit_words.save(db, trial_id, doc["brief"], body, user)
        except KeyError:
            raise HTTPException(404, "This visit is not in the schedule") from None
        diff = [{"what": what, "from": before[k], "to": after[k]} for what, k in (("Name for patients", "name"), ("What happens", "what")) if before[k] != after[k]]
        if diff:
            await audit(user, "trial.visit_words", f"Changed the simple name of {next(v.get('name') for v in doc['brief']['visits'] if v['id'] == body.visit)}",
                        target_id=trial_id, trial_id=trial_id, diff=diff)
        return {"visitWords": await visit_words.of_trial(db, trial_id, doc["brief"])}

    async def attach_protocol(trial: dict, run: Path, user: dict) -> None:
        """The protocol the schedule was read from is kept with the trial, for "Open the whole page"
        (``protocol_pages.py``); nobody can download it. The schedule is saved already, so a failure here is only logged."""
        source = run / "00_source.pdf"
        if not source.is_file():
            return
        try:
            data = await run_in_threadpool(source.read_bytes)
            sha = hashlib.sha256(data).hexdigest()
            if await db.files.find_one({"scope.id": trial["id"], "sha256": sha}, {"_id": 0, "id": 1}):
                return
            key = str(uuid.uuid4())
            await file_storage.get_storage().save(key, data, "application/pdf")
            await db.files.insert_one({
                "id": str(uuid.uuid4()), "key": key, "owner_id": user["id"], "scope": {"type": "trial", "id": trial["id"]},
                "name": f"Protocol {str(trial.get('protocol_id') or '').strip()}".strip() + ".pdf", "size": len(data),
                "content_type": "application/pdf", "kind": "protocol", "sha256": sha,
                "uploader": await trial_files.uploader(db, user), "created_at": datetime.now(timezone.utc)})
        except Exception:  # noqa: BLE001
            logging.getLogger(__name__).exception("The protocol PDF could not be added to the trial's documents")

    @router.put("/trials/{trial_id}/brief", dependencies=[Depends(editor)])
    async def save(trial_id: str, body: SaveIn, user=Depends(current_user)):
        trial = await trial_for(user, trial_id)
        if not await may_change(user, trial):
            raise HTTPException(403, "Only the organization that added this trial can change its protocol")
        if not body.approved:
            raise HTTPException(426, schedule_approval.UPDATE_THE_APP)
        for coll, what in (("trial_kit_models", "a kit schedule"), ("trial_flowmaps", "a flow map"),
                           ("trial_programs", "a schedule program")):
            if await db[coll].find_one({"trial_id": trial_id}, {"_id": 0, "trial_id": 1}):
                raise HTTPException(409, f"This trial already has {what}; a trial uses one schedule only")
        run = run_dir(await own_folder(body.fileSha256, user))
        handoff = run / "handoff"
        choice = reuse.read_json(run / reuse.CHOICE) or {}
        if not choice.get("copied", True) or not (handoff / "brief.json").is_file():
            raise HTTPException(409, "This protocol has no finished brief yet")
        source = run / "00_source.pdf"
        code_file = run / "template" / "schedule.py"
        code = code_file.read_text(encoding="utf-8") if template_exists(run) else None
        if not code:
            raise HTTPException(409, "The schedule is not finished yet.")
        brief_view = await run_in_threadpool(view, run, body.fileSha256)
        previous = await db.trial_briefs.find_one({"trial_id": trial_id}, {"_id": 0})
        if body.expectedVersion != int((previous or {}).get("version") or 0):
            raise HTTPException(409, "This trial has a newer protocol brief. Reopen it before saving.")
        version = int((previous or {}).get("version") or 0) + 1
        verdict = (brief_view.get("template") or {}).get("check") or {}
        if verdict.get("passed") is False or brief_view.get("openErrors"):
            logging.getLogger(__name__).warning(
                "The schedule saved for trial %s (version %s) has problems: %s open in the reading; check passed: %s; %s", trial_id, version,
                brief_view.get("openErrors") or 0, verdict.get("passed"), [x for x in verdict.get("report") or [] if "OK" not in str(x)][:20])
            await system_alerts.failed(
                db, f"check:{trial_id}", "Schedule check", "A visit schedule was saved although its check found problems.",
                severity="medium", trial_id=trial_id, place={"route": "/(app)/admin/trials", "params": {"focus": trial_id}},
                why=f"Version {version}: {brief_view.get('openErrors') or 0} open points in the reading"
                    f"{', and the check of the schedule did not pass' if verdict.get('passed') is False else ''}.")
        else:
            await system_alerts.works(db, f"check:{trial_id}")
        doc = {"trial_id": trial_id, "version": version, "status": "ready",
               "file_sha256": body.fileSha256, "pdf_sha256": await run_in_threadpool(protocol_pages.sha_of, source),
               "brief": json.loads((handoff / "brief.json").read_text(encoding="utf-8")),
               "brief_md": (handoff / "brief.md").read_text(encoding="utf-8"),
               "view": brief_view,
               "template": {"code": code, "notes": (brief_view.get("template") or {}).get("notes"),
                            "rule_check": (brief_view.get("template") or {}).get("check")},
               "saved_by": user["id"], "saved_at": _stamp()}
        info = reuse.read_json(run / reuse.PROTOCOL)
        doc["brief"]["protocol"] = reuse.own_protocol(run, doc["brief"].get("protocol") or {})
        if info:                                     # the version and its date apart, as the file or the hospital said
            doc["protocol_info"] = {k: info.get(k) for k in (*reuse.FIELDS, "phase")}
        doc["approval"] = schedule_approval.approval(user, doc)
        if previous:
            await db.trial_brief_history.update_one({"_id": f"{trial_id}:{previous['version']}"},
                                                    {"$setOnInsert": previous}, upsert=True)
        await db.trial_briefs.replace_one({"trial_id": trial_id}, doc, upsert=True)
        await db.trial_drafts.delete_one({"_id": draft_id(user["id"], body.fileSha256)})   # saved: no longer a draft
        await audit(user, "trial.schedule_approve", f"Approved and saved schedule version {version} of {str(trial.get('protocol_id') or '').strip() or 'the trial'}",
                    target_id=trial_id, trial_id=trial_id,
                    diff=[{"what": "Version", "from": str(previous["version"]) if previous else "", "to": str(version)}])
        await attach_protocol(trial, run, user)
        if previous:
            await tell("brief_saved", trial_id=trial_id, version=version, user=user)
        return {**saved_view(doc), **await schedule_approval.shown(db, doc)}

    @router.get("/trials/{trial_id}/brief", dependencies=[Depends(roles(*READ_ROLES))])
    async def get_saved(trial_id: str, user=Depends(current_user)):
        trial = await trial_for(user, trial_id, work=False)
        doc = await db.trial_briefs.find_one({"trial_id": trial_id}, {"_id": 0})
        if not doc:
            raise HTTPException(404, "This trial has no protocol brief")
        try:
            can_edit = not await trial_access.is_archived(db, trial_id, trial_access.org_name(user)) and await may_change(user, await trial_for(user, trial_id))
        except HTTPException:      # the trial is only shared with them
            can_edit = False
        # Finishing a schedule works on the uploaded file, which only the person who uploaded it can use.
        doc["view"] = {**(doc.get("view") or {}), "words": await words_of(doc)}
        out = {**saved_view(doc), **await schedule_approval.shown(db, doc), "canEdit": can_edit, "visitWords": await visit_words.of_trial(db, trial_id, doc["brief"]),
               "canFinish": can_edit and not (doc.get("template") or {}).get("code") and user["id"] in _uploaders(work_root() / (doc.get("file_sha256") or "-"))}
        if not can_edit:
            owner = await trial_access.sponsor_that_added(db, trial)
            if owner and owner.casefold() != trial_access.org_name(user).casefold():
                out["onlyChangedBy"] = owner
        return out

    @router.get("/trials/{trial_id}/brief/pdf", dependencies=[Depends(roles(*READ_ROLES))])
    async def schedule_as_pdf(trial_id: str, user=Depends(current_user)):
        """The schedule on paper, for everybody who may open it (2026-12-28, no. 245)."""
        trial = await trial_for(user, trial_id, work=False)
        doc = await db.trial_briefs.find_one({"trial_id": trial_id}, {"_id": 0})
        if not doc:
            raise HTTPException(404, "This trial has no visit schedule")
        name = trial.get("protocol_id") or trial.get("title") or "trial"
        data = await run_in_threadpool(schedule_pdf.build, trial, doc, await schedule_approval.shown(db, doc), pdf_pages.foot(user, [name]))
        await audit(user, "schedule.download", f"Downloaded the visit schedule, version {doc['version']}", target_id=trial_id, trial_id=trial_id)
        return Response(data, media_type="application/pdf", headers={
            "Content-Disposition": f'attachment; filename="visit-schedule-v{doc["version"]}.pdf"', "Cache-Control": "no-store"})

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

    async def staff_payload(patient: dict, doc: Optional[dict], result: dict, latest: Optional[dict], user: dict) -> dict:
        # A sponsor or CRO gets the visits and dates; never the name, nor anything the site typed about the patient.
        treats = user.get("role") in ("pi", "crc")
        group = await blinding.of_patient(db, patient, doc["brief"]) if doc else None
        brief = blinding.shown_brief(doc["brief"], group["questions"] if group else []) if doc else None
        # A coordinator works with several PIs: the visit pop-up says which one sees this patient.
        pi = await db.users.find_one({"id": patient["pi_id"]}, {"_id": 0, "full_name": 1}) \
            if user.get("role") == "crc" and patient.get("pi_id") else None
        shown = ("id", "full_name", "subject_id", "trial_id", "avatar_initials", "guardian", "consent") if treats \
            else ("id", "subject_id", "trial_id", "avatar_initials")
        return {"patient": {k: patient.get(k) for k in shown}, "version": patient.get("brief_version"),
                "pi": (pi or {}).get("full_name") or "",
                "revision": int(patient.get("brief_revision") or 0),
                "latest": {"version": latest.get("version"),
                           "status": "template_missing" if enrol_problem(latest) else "ready"} if latest else None,
                "enrolment": bs.enrolment(brief) if doc else None,
                "brief": bs.outline(brief) if doc else None,
                "record": (treats and blinding.without((patient.get("brief") or {}).get("record"), group["questions"] if group else [])) or {"inputs": {}, "visits": {}},
                "blinded": await blinding.for_page(db, patient) if group and treats else None,
                "reasons": await visit_reasons.of_patient(db, patient["id"]) if treats else [],
                "schedule": result if treats else bs.for_sponsor(result)}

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
        how = await blinding.marked(db, trial_id)
        brief = blinding.shown_brief(doc["brief"], blinding.questions_of(how, doc["brief"])) if how else doc["brief"]
        return {"version": doc["version"], "status": "template_missing" if problem else "ready", "problem": problem,
                **bs.enrolment(brief), "brief": bs.outline(brief), "blinded": bool(how)}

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
        how = await blinding.marked(db, trial_id)
        if how:
            patient = await require_patient(user, body.patientId) if body.patientId else {"id": None, "trial_id": trial_id}
            if patient["trial_id"] != trial_id:
                raise HTTPException(404, "Patient not found")
            doc = await brief_doc(db, trial_id, patient.get("brief_version")) or doc
            group = await blinding.of_patient(db, patient, doc["brief"])
            record = blinding.full(blinding.without(record, group["questions"]), group)
        result = await run_in_threadpool(bs.dates, doc, record, _as_of(body.asOf), work_root())
        if how and not result.get("error"):
            result = blinding.clean(doc["brief"], result, group["questions"])
        return {"version": doc["version"], "schedule": result}

    @router.get("/patients/{patient_id}/brief")
    async def read_patient(patient_id: str, asOf: Optional[str] = Query(None), user=Depends(current_user)):
        patient = await load_patient(user, patient_id)
        day = _as_of(asOf)
        if user["role"] == "patient":
            return await patient_view(patient, day)
        doc, result = await schedule_for(db, patient, day)
        if doc and not result.get("error"):               # a record saved before 2026-12-27 still holds both screenings
            group = await blinding.of_patient(db, patient, doc["brief"])
            record = await run_in_threadpool(bs.settle, doc, blinding.full((patient.get("brief") or {}).get("record"), group), day, work_root())
            patient = {**patient, "brief": {"record": record}}
        latest = await db.trial_briefs.find_one({"trial_id": patient["trial_id"]}, {"_id": 0, "version": 1, "template.code": 1})
        try:
            await audit(user, "patient.view", "Opened the patient's record", target_id=patient_id, patient_id=patient_id,
                        trial_id=patient["trial_id"], once="day")
        except Exception:  # noqa: BLE001 - the record still opens
            logging.getLogger(__name__).exception("Audit row for an opened patient record failed")
        return await staff_payload(patient, doc, result, latest, user)

    @router.get("/patients/{patient_id}/brief/on", dependencies=[Depends(roles(*STAFF_READ))])
    async def on_a_day(patient_id: str, day: date, user=Depends(current_user)):
        """The schedule as it looked at the end of an earlier day (no. 273). It cannot be changed."""
        patient = await load_patient(user, patient_id)
        zone = (await hospital_days.zones(db, [patient])).get(patient_id)
        today = hospital_days.in_zone(zone)
        if day > today:
            raise HTTPException(422, "This day is still to come")
        zone = zone or local_day.now().tzinfo
        now = (patient.get("brief") or {}).get("record") or {}
        record, why = await earlier_days.record_on(db, patient, day, zone) if day < today else (now, "")
        changed = await earlier_days.days_with_changes(db, patient, zone)
        out = {"day": day.isoformat(), "subject": patient.get("subject_id") or "", "version": patient.get("brief_version"), "problem": why, "schedule": None, "brief": None,
               "before": max((d for d in changed if d < day.isoformat()), default=None),
               "after": min((d for d in changed if day.isoformat() < d < today.isoformat()), default=None)}
        if record is None:
            return out
        if await blinding.was_blinded(db, patient["trial_id"], earlier_days.end_of(day, zone)):
            return out | {"problem": earlier_days.NOT_KEPT}
        doc, result = await schedule_for(db, {**patient, "brief": {"record": record}}, day.isoformat(), earlier=earlier_days.end_of(day, zone) if day < today else None, exact=True)
        if doc is None or result.get("error"):
            return out | {"problem": earlier_days.NOT_KEPT if day < today else bs.NOT_WORKED_OUT}
        group = await blinding.of_patient(db, patient, doc["brief"])
        treats = user["role"] in ("pi", "crc")
        return out | {"schedule": result if treats else bs.for_sponsor(result),
                      "brief": bs.outline(blinding.shown_brief(doc["brief"], group["questions"] if group else []))}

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
            record = bs.clean_record(doc["brief"], body.record, (patient.get("brief") or {}).get("record"))
        except bs.RecordError as error:
            raise HTTPException(422, str(error)) from error
        group = await blinding.of_patient(db, patient, doc["brief"])        # None: not a blinded trial
        hidden = group["questions"] if group else []
        record = blinding.without(record, hidden) if group else record
        old = (patient.get("brief") or {}).get("record") or {"inputs": {}, "visits": {}}
        today = (await hospital_days.day_of(db, patient)).isoformat()
        problem = bs.screening_again.undo_problem(doc["brief"], record)
        if problem:
            raise HTTPException(422, problem)
        ahead = bs.newly_recorded_ahead(old, record, today)
        if ahead:
            raise HTTPException(422, f"{ahead} is still to come. Enter the day the visit really took place.")
        patient_details.refuse_new_visits_before(patient.get("consent"), old, record)
        known = blinding.without(await run_in_threadpool(bs.settle, doc, blinding.full(old, group), today, work_root()), hidden)
        ask = await reason_needed(doc, known, record, today, group=group)
        said = visit_reasons.check(body.reason, ask)
        before = (await schedule_for(db, patient, today))[1] if notify is not None else None
        # What the person changed goes to the history and the notices; what is stored has the earlier screening put aside.
        stored = blinding.without(await run_in_threadpool(bs.settle, doc, blinding.full(record, group), today, work_root()), hidden)
        await db.patient_brief_revisions.update_one(
            {"_id": f"{patient_id}:{revision}"},
            {"$setOnInsert": {"patient_id": patient_id, "revision": revision, "record": old, "replaced_at": _stamp(),
                              "replaced_by": user["id"]}}, upsert=True)
        why = await visit_reasons.keep(db, ask, said, user, patient_id=patient_id, trial_id=patient["trial_id"], revision=revision + 1)
        done = await db.patients.update_one({"id": patient_id, "brief_revision": patient.get("brief_revision", 0)},
                                            {"$set": {"brief": {"record": stored}, "brief_revision": revision + 1}})
        if getattr(done, "matched_count", 1) != 1:
            await visit_reasons.drop(db, why)
            raise HTTPException(409, "Someone else saved this patient's record. Reload it before saving.")
        await audit(user, "patient.brief_record", f"Saved the protocol-brief record of patient {patient_id} "
                                                  f"(revision {revision + 1})", target_id=patient_id, patient_id=patient_id, trial_id=patient["trial_id"],
                    **({"reason": said} if said else {}),
                    **bs.record_changes(doc["brief"], old, record,
                                        {(v.get("visit"), v.get("n") or 1): v.get("date") for v in (before or {}).get("visits") or []}))
        patient = {**patient, "brief": {"record": stored}, "brief_revision": revision + 1}
        if notify is not None:
            after = (await schedule_for(db, patient, today))[1]
            done = bs.done_today(patient.get("done_today"), bs.open_items(doc["brief"], before), bs.open_items(doc["brief"], after), today)
            await db.patients.update_one({"id": patient_id}, {"$set": {
                "done_today": done, "brief_state": bs.state_to_keep(old, record, before, after, revision + 1)}})
            await tell("record_saved", patient=patient, user=user, brief=doc["brief"], old=old, new=record,
                       before=before or {}, after=after, today=today)
        doc, result = await schedule_for(db, patient, _as_of(asOf))
        latest = await db.trial_briefs.find_one({"trial_id": patient["trial_id"]}, {"_id": 0, "version": 1, "template.code": 1})
        return await staff_payload(patient, doc, result, latest, user)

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
        patients = await db.patients.find({owner: user["id"], "brief": {"$exists": True}, "trial_id": {
            "$nin": await trial_access.archived_trials(db, user)}}, {"_id": 0}).to_list(None)
        titles: Dict[str, str] = {}
        for trial_id in dict.fromkeys(p["trial_id"] for p in patients if p.get("trial_id")):
            t = await db.trials.find_one({"id": trial_id}, {"_id": 0, "title": 1, "name": 1, "protocol_id": 1}) or {}
            titles[trial_id] = t.get("title") or t.get("name") or t.get("protocol_id") or ""
        pis = {u["id"]: u.get("full_name") or "" for u in await db.users.find(
            {"id": {"$in": [p["pi_id"] for p in patients if p.get("pi_id")]}}, {"_id": 0, "id": 1, "full_name": 1}).to_list(None)} \
            if user["role"] == "crc" else {}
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
                         "trial": titles.get(p.get("trial_id") or "", ""), "pi": pis.get(p.get("pi_id"), ""), **found})
        counts = {k: sum(len(r[k]) for r in rows) for k in ("overdue", "today", "decisions")}
        return {"asOf": day, "patients": rows, "counts": counts, "checked": len(patients)}

    return router
