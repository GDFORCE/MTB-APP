"""Why a file with patients in it was downloaded (2026-12-28, owner; screen 312). Every such file asks for a reason first:
the visit of the monitor, the ethics committee, the hospital's file, or another one that is typed. The server checks it too,
so an app from before this is asked to be updated.

``downloads``: one row for each file that was taken, with who, when, what for and the patient numbers in it, never a name.
The organization's administrator sees those of its own people, MTB all of them. Many files by one person in a day are told
to the administrator once that day; nobody is blocked.

A download that is a plain link (the audit trail) cannot carry the typed words in its address, where they would be kept in
logs. The app sends the reason first (``ask``) and gets an id that stands for it for a few minutes."""
from __future__ import annotations

import os
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, List, Literal, Optional

from fastapi import HTTPException
from pydantic import BaseModel, Field

import local_day
import notify_service
import trial_access

UPDATE_THE_APP = "Please update the app to download this file."
FOR = {"monitor": "for the visit of the monitor", "ethics": "for the ethics committee", "hospital": "for the hospital file"}
SHOWN = {"monitor": "Visit of the monitor", "ethics": "Ethics committee", "hospital": "Hospital file"}
MIN_LETTERS, ID_LASTS = 3, timedelta(minutes=15)


class Why(BaseModel):
    reason: Literal["monitor", "ethics", "hospital", "other"]
    words: Optional[str] = Field(default=None, max_length=200)


def many() -> int:
    """How many files a person may take in a day before the administrator is told."""
    try:
        return max(1, int(os.environ.get("DOWNLOADS_MANY_PER_DAY") or 10))
    except ValueError:
        return 10


def check(why: Optional[Why]) -> dict:
    if why is None:
        raise HTTPException(426, UPDATE_THE_APP)
    words = " ".join((why.words or "").split()) if why.reason == "other" else ""
    if why.reason == "other" and sum(c.isalpha() for c in words) < MIN_LETTERS:
        raise HTTPException(422, "Please write what the file is for.")
    return {"reason": why.reason, "words": words}


def purpose(why: dict) -> str:
    """As it stands in the foot of a page."""
    return FOR.get(why["reason"]) or f"for “{why['words'][:80]}”"


def shown(why: dict) -> str:
    return SHOWN.get(why["reason"]) or why.get("words") or "Other"


async def ensure_indexes(db: Any) -> None:
    await db.downloads.create_index([("at", -1)], name="downloads_newest")
    await db.downloads.create_index([("by", 1), ("at", -1)], name="downloads_of_a_person")
    await db.download_reasons.create_index("until", expireAfterSeconds=0, name="reason_ends")


async def ask(db: Any, user: dict, why: Why) -> str:
    rid = str(uuid.uuid4())
    await db.download_reasons.insert_one({"_id": rid, "by": user["id"], "why": check(why), "until": datetime.now(timezone.utc) + ID_LASTS})
    return rid


async def answered(db: Any, user: dict, rid: Optional[str]) -> dict:
    """The reason behind an id of ``ask``."""
    if not rid:
        raise HTTPException(426, UPDATE_THE_APP)
    row = await db.download_reasons.find_one({"_id": rid, "by": user["id"]})
    until = row and row["until"]
    if not row or (until if until.tzinfo else until.replace(tzinfo=timezone.utc)) < datetime.now(timezone.utc):
        raise HTTPException(409, "Please choose again what the file is for.")
    return row["why"]


def _number(text: str) -> tuple:
    """Sorts 01-9 before 01-10."""
    return tuple((0, int(x), "") if x.isdigit() else (1, 0, x) for x in re.findall(r"\d+|\D+", text))


async def keep(db: Any, user: dict, why: dict, *, file: str, form: str, patients: Iterable[str], trials: Iterable[str]) -> None:
    """One file was taken. ``patients``: their numbers as they stand in the file; ``trials``: ids."""
    org = await db.organizations.find_one({"name": trial_access.org_name(user)}, {"_id": 0, "id": 1}) if trial_access.org_name(user) else None
    now = datetime.now(timezone.utc)
    await db.downloads.insert_one({
        "_id": str(uuid.uuid4()), "at": now, "by": user["id"], "by_name": user.get("full_name") or "", "role": user.get("role") or "",
        "org_id": (org or {}).get("id"), "file": file, "form": form, **why, "patients": sorted(set(patients), key=_number), "trials": sorted(set(trials))})
    await _tell_if_many(db, user)


async def _tell_if_many(db: Any, user: dict) -> None:
    start = local_day.start_of_today()
    count = await db.downloads.count_documents({"by": user["id"], "at": {"$gte": start}})
    if count <= many():
        return
    name, mtb = trial_access.org_name(user), user.get("role") == "admin"
    admins = await db.users.distinct("id", {"role": "admin", "status": {"$nin": list(trial_access.INACTIVE)}}) if mtb \
        else [a["id"] for a in await trial_access.org_admins(db, name)] if name else []
    for person in admins:
        if person != user["id"]:
            await notify_service.deliver(
                db, person, code="S26", title="Many files downloaded today",
                body=f"{user.get('full_name') or 'A colleague'} downloaded more than {many()} files with patients today. See which ones and why.",
                push_title="Many files downloaded today", push_body="Somebody of your team downloaded many files today.",
                key=f"S26:{user['id']}:{local_day.today().isoformat()}", route="/(app)/admin/downloads" if mtb else "/(app)/org-admin/downloads")


async def listed(db: Any, user: dict, before: Optional[str], limit: int) -> dict:
    """The list of downloads, the newest first: for MTB all, for an administrator those of its own people."""
    if user.get("role") == "admin":
        query: dict = {}
    elif user.get("org_admin") and user.get("role") != "patient" and trial_access.org_name(user):
        org = await db.organizations.find_one({"name": trial_access.org_name(user)}, {"_id": 0, "id": 1})
        query = {"org_id": (org or {}).get("id") or "-"}
    else:
        raise HTTPException(403, "Only your organization's administrator can open this list")
    if before:
        at, _, last = before.partition("|")
        try:
            moment = datetime.fromisoformat(at)
        except ValueError:
            raise HTTPException(422, "This page of the list does not exist")
        query = {"$and": [query, {"$or": [{"at": {"$lt": moment}}, {"at": moment, "_id": {"$lt": last}}]}]}
    rows: List[dict] = await db.downloads.find(query).sort([("at", -1), ("_id", -1)]).to_list(limit + 1)
    more, rows = len(rows) > limit, rows[:limit]
    trials = {t["id"]: t.get("protocol_id") or t.get("title") or "" for t in await db.trials.find(
        {"id": {"$in": list({t for r in rows for t in r.get("trials") or []})}}, {"_id": 0, "id": 1, "protocol_id": 1, "title": 1}).to_list(None)}
    orgs = {o["id"]: o["name"] for o in await db.organizations.find(
        {"id": {"$in": list({r.get("org_id") for r in rows} - {None})}}, {"_id": 0, "id": 1, "name": 1}).to_list(None)} if user.get("role") == "admin" else {}
    iso = lambda at: (at if at.tzinfo else at.replace(tzinfo=timezone.utc)).isoformat()  # noqa: E731
    return {"items": [{"id": r["_id"], "at": iso(r["at"]), "who": r.get("by_name") or "", "role": r.get("role") or "", "org": orgs.get(r.get("org_id"), ""),
                       "file": r["file"], "form": r["form"], "why": shown(r), "patients": r.get("patients") or [],
                       "trials": [trials[t] for t in r.get("trials") or [] if trials.get(t)]} for r in rows],
            "next": f"{iso(rows[-1]['at'])}|{rows[-1]['_id']}" if more else None}
