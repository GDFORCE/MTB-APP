"""The whole trial as one zip file (2026-12-28, owner; screen 314): the protocol and every version of the visit schedule, all
visits, every change and who approved what. Only for people of the sponsor organization that added the trial, also when the
trial is archived or finished. It holds patient numbers only: no names, phones, emails, chats, patient files or answers, and
of a typed reason only that one was given.

It is made in the background, one at a time, and a notice says when it is ready. Only who asked for it can open it, for 7
days; then the file is deleted. ``trial_downloads``: one row for each."""
from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import tempfile
import uuid
import zipfile
from datetime import datetime, timedelta, timezone
from typing import Any, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

import audit_trail
import downloads
import hospital_numbers
import local_day
import notify_service
import pdf_pages
import role_report_files
import schedule_approval
import schedule_pdf
import storage as file_storage
import system_alerts
import trial_access
import trial_files
import visit_reasons
from server import _can_access_trial, _visit_report_rows, current_user, db, write_audit

router = APIRouter(prefix="/api")
log = logging.getLogger(__name__)

LASTS, GONE_QUIET = timedelta(days=7), timedelta(minutes=10)
PAGE = 2000                             # audit rows read at a time
PDF_ROWS = 3000                         # a longer list of changes is in the Excel file only: its PDF would fill the memory
PARTS = ("protocol", "visits", "changes", "approvals")
NOT_OF_THE_TRIAL = re.compile(r"^(auth|login|account|contact|support|notifications|conversation|remote_audit|emergency)\.|^patient\.view$")
HOW = ("To check that a file was not changed: work out its SHA-256 (on Windows: certutil -hashfile \"name of the file\" SHA256) "
       "and compare it with the one in this list. The same letters and numbers mean the same file.")
_one_at_a_time = asyncio.Semaphore(1)
_running: set = set()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(at: datetime) -> datetime:
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


def _name(trial: dict) -> str:
    return trial.get("protocol_id") or trial.get("title") or "Trial"


async def allowed(database: Any, user: dict, trial: dict) -> bool:
    """A sponsor's own trial. One that a hospital or a CRO added has no such file, also when it names a sponsor."""
    mine = trial_access.org_name(user)
    if user.get("role") != "sponsor" or not mine or (await trial_access.added_by(database, trial)).casefold() != mine.casefold():
        return False
    org = await database.organizations.find_one({"name": mine}, {"_id": 0, "type": 1})
    return (org or {}).get("type") == "sponsor"


async def _trial(user: dict, trial_id: str) -> dict:
    trial = await db.trials.find_one({"id": trial_id}, {"_id": 0})
    if not trial or not await _can_access_trial(user, trial):
        raise HTTPException(404, "Trial not found")
    if not await allowed(db, user, trial):
        raise HTTPException(403, "Only the sponsor that added this trial can download all of it")
    return trial


def _state(row: Optional[dict]) -> Optional[dict]:
    if not row:
        return None
    status = row["status"]
    if status == "preparing" and _aware(row["seen_at"]) < _now() - GONE_QUIET:
        status = "failed"                # the server was started again in the middle
    if status == "ready" and _aware(row["until"]) <= _now():
        return None
    return {"id": row["_id"], "status": status, "name": row["name"], "size": row.get("size"),
            "until": _aware(row["until"]).isoformat() if row.get("until") else None}


@router.get("/trials/{trial_id}/whole-trial")
async def current(trial_id: str, user=Depends(current_user)):
    """The last file this person asked for, while it can be opened."""
    await _trial(user, trial_id)
    row = await db.trial_downloads.find_one({"trial_id": trial_id, "by": user["id"]}, sort=[("at", -1)])
    return {"file": _state(row)}


class WholeTrialIn(BaseModel):
    parts: List[Literal["protocol", "visits", "changes", "approvals"]] = Field(min_length=1, max_length=4)
    why: Optional[downloads.Why] = None


@router.post("/trials/{trial_id}/whole-trial")
async def prepare(trial_id: str, body: WholeTrialIn, user=Depends(current_user)):
    trial = await _trial(user, trial_id)
    why = downloads.check(body.why)
    last = _state(await db.trial_downloads.find_one({"trial_id": trial_id, "by": user["id"]}, sort=[("at", -1)]))
    if last and last["status"] == "preparing":
        return {"file": last}            # a second tap
    parts = [p for p in PARTS if p in body.parts]
    row = {"_id": str(uuid.uuid4()), "trial_id": trial_id, "by": user["id"], "at": _now(), "seen_at": _now(), "status": "preparing",
           "parts": parts, "why": why, "name": f"{re.sub(r'[^A-Za-z0-9 ._-]+', '-', _name(trial)).strip(' .') or 'Trial'} whole trial {local_day.now():%Y-%m-%d}.zip"}
    await db.trial_downloads.insert_one(row)
    await write_audit(user, "trial.whole_prepare", f"Asked for the whole trial {_name(trial)} as one file ({downloads.shown(why)})",
                      target_id=trial_id, trial_id=trial_id)
    task = asyncio.create_task(_work(dict(row), dict(user), trial))
    _running.add(task)
    task.add_done_callback(_running.discard)
    return {"file": _state(row)}


@router.get("/whole-trial/{download_id}/file")
async def take(download_id: str, user=Depends(current_user)):
    from fastapi.responses import FileResponse, RedirectResponse
    row = await db.trial_downloads.find_one({"_id": download_id, "by": user["id"]})
    state = _state(row)
    if not row or not state or state["status"] != "ready":
        raise HTTPException(404, "This file is no longer here. Prepare it again.")
    trial = await _trial(user, row["trial_id"])
    store = file_storage.get_storage()
    link, path = store.url(row["key"]), store.path(row["key"])
    if not link and (not path or not await store.exists(row["key"])):
        raise HTTPException(404, "This file is no longer on the server. Prepare it again.")
    await downloads.keep(db, user, row["why"], file="Whole trial", form="PDF and Excel", patients=row.get("patients") or [], trials=[trial["id"]])
    await write_audit(user, "trial.whole_download", f"Downloaded the whole trial {_name(trial)}", target_id=trial["id"], trial_id=trial["id"])
    return RedirectResponse(link, status_code=307) if link else FileResponse(path, media_type="application/zip", filename=row["name"])


# ── Making it ────────────────────────────────────────────────────────────────
class _Zip:
    """The zip on this server's disk, with the SHA-256 of every file that went in."""

    def __init__(self, place: Any):
        self.zip, self.sums = zipfile.ZipFile(place, "w", zipfile.ZIP_DEFLATED, allowZip64=True), []

    def add(self, name: str, data: bytes) -> None:
        self.zip.writestr(name, data)
        self.sums.append((name, hashlib.sha256(data).hexdigest()))

    def add_file(self, name: str, path: Any) -> None:
        """In pieces: a protocol may have 100 MB."""
        total = hashlib.sha256()
        with open(path, "rb") as source, self.zip.open(name, "w", force_zip64=True) as target:
            while piece := source.read(1024 * 1024):
                total.update(piece)
                target.write(piece)
        self.sums.append((name, total.hexdigest()))


def _safe(name: str) -> str:
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "-", name).strip(" .")[:120] or "file"


async def _table(zipped: _Zip, name: str, title: str, details: List[str], headers: List[str], rows: List[list], widths: List[float], foot: str) -> None:
    for form in ("pdf", "xlsx"):
        data, _, ending = await asyncio.to_thread(role_report_files.build, form, title, details, headers, rows, widths, foot)
        await asyncio.to_thread(zipped.add, f"{name}.{ending}", data)


async def _protocol(zipped: _Zip, trial: dict, versions: List[dict], foot: str) -> List[str]:
    missing, store, used = [], file_storage.get_storage(), set()
    files = await db.files.find({"scope.type": "trial", "scope.id": trial["id"]}, {"_id": 0}).sort("created_at", 1).to_list(None)
    files = [f for f in files if await trial_files.is_protocol(db, trial, f)]
    for i, f in enumerate(files, 1):
        name = _safe(f.get("name") or f"protocol {i}.pdf")
        name = name if name.casefold() not in used else f"{i} {name}"
        used.add(name.casefold())
        try:
            path = store.path(f["key"])
            if path:
                await asyncio.to_thread(zipped.add_file, f"Protocol/{name}", path)
            else:
                await asyncio.to_thread(zipped.add, f"Protocol/{name}", (await store.open(f["key"]))[0])
        except FileNotFoundError:
            missing.append(f"The protocol file “{name}” is no longer on the server.")
    if not files:
        missing.append("No protocol file is saved with this trial.")
    for doc in versions:
        data = await asyncio.to_thread(schedule_pdf.build, trial, doc, await schedule_approval.shown(db, doc), foot)
        await asyncio.to_thread(zipped.add, f"Visit schedule/Version {doc['version']}.pdf", data)
    if not versions:
        missing.append("The visit schedule of this trial was not made from a protocol in the app, so it is not in this file.")
    return missing


async def _visits(zipped: _Zip, user: dict, trial: dict, patients: List[dict], at: dict, foot: str) -> None:
    places = {p["id"]: at[p["id"]]["name"] if p["id"] in at else trial_access.UNCLEAR_HOSPITAL for p in patients}
    headers, rows = await _visit_report_rows(user, "visit-list", [trial], patients, places, None, None, {})
    await _table(zipped, "Visits", f"All visits · {_name(trial)}", ["Every visit, planned and real. Patients stand with their number only."],
                 headers, rows, [1.6, 1.8, 2.5, 2.8, 1.6, 2, 1.6, 1.5, 1.4, 2.4], foot)


async def _none(*_: Any) -> bool:
    return False


async def _changes(zipped: _Zip, user: dict, trial: dict, patients: List[dict], at: dict, foot: str, alive: Any) -> List[str]:
    zone = local_day.now().tzinfo
    book, last, paper = audit_trail.Book(zone, str(zone)), None, []
    numbers = {p["id"]: hospital_numbers.written(at, p["id"], audit_trail.patient_number(p)) for p in patients}
    scope = {"trial_id": trial["id"], "role": {"$ne": "patient"}, "action": {"$not": NOT_OF_THE_TRIAL}}
    while True:
        more = [{"$or": [{"created_at": {"$lt": last["created_at"]}}, {"created_at": last["created_at"], "id": {"$lt": last["id"]}}]}] if last else []
        rows = await db.audit_logs.find({"$and": [scope, *more]}, {"_id": 0}).sort([("created_at", -1), ("id", -1)]).to_list(PAGE)
        shown = await audit_trail.present_rows(db, _none, user, "network", rows) if rows else []
        for r in shown:
            r["patient"] = f"Patient {numbers[r['patient_id']]}" if r["patient_id"] in numbers else r["patient"]
            r["device"] = r["ip"] = ""
            r["reason"] = "Reason given" if r["reason"] == audit_trail.GIVEN else r["reason"]
        await asyncio.to_thread(book.add, shown)
        if len(paper) <= PDF_ROWS:
            paper += [audit_trail.row_words(r, zone) for r in shown]
        await alive()
        if len(rows) < PAGE:
            break
        last = rows[-1]
    await asyncio.to_thread(zipped.add, "Changes.xlsx", await asyncio.to_thread(book.bytes))
    if len(paper) > PDF_ROWS:
        return [f"The list of changes has {book.rows} rows. It is in Changes.xlsx only: a PDF of it would be too long."]
    data, _, _ = await asyncio.to_thread(role_report_files.build, "pdf", f"Every change · {_name(trial)}",
                                         ["Who changed what and when, the newest first."], ["When", "Who", "Action", "Patient", "What changed", "Reason"],
                                         [[r[0], f"{r[1]} ({', '.join(x for x in (r[2], r[3]) if x)})", r[4], r[7], r[8], r[9]] for r in paper],
                                         [1.8, 2.6, 2.4, 1.5, 4.6, 1.5], foot)
    await asyncio.to_thread(zipped.add, "Changes.pdf", data)
    return []


async def _approvals(zipped: _Zip, trial: dict, versions: List[dict], foot: str) -> None:
    rows = []
    for doc in versions:
        done, who = doc.get("approval") or {}, await schedule_approval.shown(db, doc)
        named = who.get("approved") or who.get("saved") or {}
        at = named.get("at")
        at = datetime.fromisoformat(at.replace("Z", "+00:00")) if isinstance(at, str) else at
        rows.append([f"Visit schedule, version {doc['version']}", "Approved" if done else "Saved, before approvals were kept", named.get("name") or "Not known",
                     audit_trail.ROLE_WORDS.get(done.get("role"), done.get("role") or ""), done.get("organization") or "",
                     audit_trail._when(_aware(at), local_day.now().tzinfo) if at else "", done.get("sha256") or ""])
    await _table(zipped, "Approvals", f"Signatures and approvals · {_name(trial)}", ["Who approved each version of the visit schedule, by name and time."],
                 ["What", "State", "By", "Role", "Organization", "When", "SHA-256 of what was approved"], rows, [2.2, 1.6, 2, 1.4, 2, 1.8, 3.4], foot)


async def _make(row: dict, user: dict, trial: dict, place: Any, alive: Any) -> List[str]:
    """Fills the zip; the patient numbers that stand in it."""
    parts, patients, at = row["parts"], [], {}
    if "visits" in parts or "changes" in parts:
        patients = await db.patients.find(await trial_access.patients_seen(db, user, [trial["id"]]), {"_id": 0}).to_list(None)
        at = await hospital_numbers.of_patients(db, patients)
    foot = pdf_pages.foot(user, [_name(trial)], at.values(), downloads.purpose(row["why"]))
    latest = await db.trial_briefs.find_one({"trial_id": trial["id"]}, {"_id": 0})
    older = await db.trial_brief_history.find({"trial_id": trial["id"]}, {"_id": 0}).to_list(None) if latest else []
    versions = sorted([d for d in [*older, *([latest] if latest else [])] if d.get("version")], key=lambda d: d["version"])
    zipped, notes = _Zip(place), []
    with zipped.zip:
        if "protocol" in parts:
            notes += await _protocol(zipped, trial, versions, foot)
            await alive()
        if "visits" in parts:
            await _visits(zipped, user, trial, patients, at, foot)
            await alive()
        if "changes" in parts:
            notes += await _changes(zipped, user, trial, patients, at, foot, alive)
        if "approvals" in parts:
            await _approvals(zipped, trial, versions, foot)
        said = [f"Whole trial · {_name(trial)}", foot, "", "Patients stand in these files with their number only.", *notes, "", HOW, "",
                *[f"{total}  {name}" for name, total in zipped.sums], ""]
        zipped.zip.writestr("List of files.txt", "\r\n".join(said).encode("utf-8-sig"))
    if at:
        await hospital_numbers.used(db, at)
    return [hospital_numbers.written(at, p["id"], audit_trail.patient_number(p)) for p in patients]


async def _work(row: dict, user: dict, trial: dict) -> None:
    which, key = {"_id": row["_id"]}, f"whole-trials/{row['_id']}.zip"

    async def alive() -> None:
        await db.trial_downloads.update_one(which, {"$set": {"seen_at": _now()}})

    async def beat() -> None:
        while True:
            await asyncio.sleep(60)
            await alive()
    beating = asyncio.create_task(beat())
    try:
        async with _one_at_a_time:
            with tempfile.TemporaryFile() as place:
                patients = await _make(row, user, trial, place, alive)
                size = place.seek(0, 2)
                place.seek(0)
                await file_storage.get_storage().save_file(key, place, "application/zip")
        until = _now() + LASTS
        await db.trial_downloads.update_one(which, {"$set": {"status": "ready", "key": key, "size": size, "patients": patients, "until": until}})
        await system_alerts.works(db, f"whole-trial:{trial['id']}")
        at = until.astimezone(local_day.now().tzinfo)
        title, body = "Your file is ready", f"The whole trial {_name(trial)} can be downloaded until {visit_reasons.words(at.date().isoformat())}."
    except Exception as error:  # noqa: BLE001 - whoever asked must hear of it, whatever went wrong
        log.exception("a whole trial could not be made into a file")
        await db.trial_downloads.update_one(which, {"$set": {"status": "failed", "seen_at": _now()}})
        await system_alerts.failed(db, f"whole-trial:{trial['id']}", "Download of a whole trial", "The file could not be made.",
                                   person=user["id"], trial=_name(trial), trial_id=trial["id"], why=type(error).__name__)
        title, body = "Your file was not made", f"The whole trial {_name(trial)} could not be made into a file. Please try again."
    finally:
        beating.cancel()
    await notify_service.deliver(db, user["id"], code="S27", title=title, body=body, push_title=title, push_body="Open the app to see it.",
                                 key=f"S27:{row['_id']}", route="/(app)/clinical/trial-summary", params={"id": trial["id"], "download": "1"})


async def tidy(database: Any) -> None:
    """Deletes the files whose 7 days are over (run by the reminder worker)."""
    for row in await database.trial_downloads.find({"status": "ready", "until": {"$lte": _now()}}).to_list(None):
        await file_storage.get_storage().delete(row["key"])
        await database.trial_downloads.update_one({"_id": row["_id"]}, {"$set": {"status": "ended"}})
