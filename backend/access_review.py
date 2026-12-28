"""Every 3 months: who may still get in? (2026-12-28, owner, no. 300), and why somebody was changed (no. 301).

Each organization gets a list of the people who can open it: the first one 3 months after this was installed, or after the
organization was made, whichever is later. Its administrators see it on Home, get one notice (S33) and one more on the day
before the last day. Any of them answers, all see the same list, nobody answers for themselves. "Remove" is the removal that
exists, with its reason and the handover of the patients (``org_routes.org_remove_member``); there is no other way out here.
The app keeps or removes nobody by itself: a list that was not finished stays open, and no second one is started beside it.

``access_reviews``: {_id, org_id, started_at, due, people: [ids], kept: {user id: {by, by_name, at}}, reminded, done_at}."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

import guides
import local_day
import notify_service
import trial_access
import trial_team

DAYS = 14                                       # how long the administrators have
MIN_LETTERS, MAX_LENGTH = 3, 1000
ROUTE = "/(app)/org-admin/who-may-get-in"
OLDER_APP = "Not asked: an older version of the app was used"


def why(given: Optional[str]) -> str:
    """The reason for Deactivate, Remove and Make admin. Only administrators and MTB read it, in the audit trail."""
    if given is None:                           # an older app cannot ask; closing an unsafe account must still work there
        return OLDER_APP
    text = given.strip()
    if sum(c.isalpha() for c in text) < MIN_LETTERS:
        raise HTTPException(422, "Please say why. A few words are enough.")
    return text


class WhyIn(BaseModel):
    reason: Optional[str] = Field(default=None, max_length=MAX_LENGTH)


def _aware(at: Any) -> Optional[datetime]:
    if isinstance(at, str):
        try:
            at = datetime.fromisoformat(at.replace("Z", "+00:00"))
        except ValueError:
            return None
    return at if not isinstance(at, datetime) or at.tzinfo else at.replace(tzinfo=timezone.utc)


def in_three_months(at: datetime) -> datetime:
    month = at.month + 2
    year, month = at.year + month // 12, month % 12 + 1
    for day in range(at.day, 27, -1):
        try:
            return at.replace(year=year, month=month, day=day)
        except ValueError:
            continue
    return at.replace(year=year, month=month, day=min(at.day, 28))


async def _people(db: Any, organization: str) -> List[dict]:
    """Everybody who can open this organization today."""
    return await db.users.find({"organization": organization, "role": {"$nin": ["patient", "admin"]}, "status": {"$nin": list(trial_access.INACTIVE)}},
                               {"_id": 0, "id": 1, "full_name": 1, "email": 1, "role": 1, "org_admin": 1, "organization": 1, "site": 1, "sites": 1,
                                "status": 1, "created_at": 1, "last_used_at": 1, "last_login_at": 1}).sort("full_name", 1).to_list(None)


async def _open(db: Any, org_id: str) -> Optional[dict]:
    return await db.access_reviews.find_one({"org_id": org_id, "done_at": None})


async def _standing(db: Any, review: dict, organization: str) -> List[dict]:
    """The people of the list with ``answer`` keep | removed | None. Who was removed meanwhile, here or on Members, is answered;
    the only administrator cannot be: there is nobody else to say it."""
    now = {p["id"]: p for p in await _people(db, organization)}
    admins = [p for p in now.values() if p.get("org_admin")]
    alone = admins[0]["id"] if len(admins) == 1 else None
    gone = {u["id"]: u for u in await db.users.find({"id": {"$in": [i for i in review["people"] if i not in now]}},
                                                    {"_id": 0, "id": 1, "full_name": 1, "email": 1, "role": 1}).to_list(None)}
    rows = []
    for i in review["people"]:
        if i == alone or not (i in now or i in gone):
            continue
        rows.append({**(now.get(i) or gone[i]), "answer": "removed" if i not in now else "keep" if i in (review.get("kept") or {}) else None})
    return sorted(rows, key=lambda p: (p.get("full_name") or p.get("email") or "").casefold())


async def _finish(db: Any, review: dict, rows: List[dict], at: datetime) -> bool:
    if any(p["answer"] is None for p in rows):
        return False
    await db.access_reviews.update_one({"_id": review["_id"], "done_at": None}, {"$set": {"done_at": at}})
    # Nothing is left to do: the notices about it no longer ask.
    await db.notifications.update_many({"code": "S33", "org_id": review["org_id"], "read": False}, {"$set": {"read": True}})
    return True


async def _tell(db: Any, org: dict, review: dict, left: int, last: bool, at: datetime) -> None:
    day = _aware(review["due"])
    until = f"{day.day} {day.strftime('%b %Y')}"
    for admin in await trial_access.org_admins(db, org["name"]):
        await notify_service.deliver(
            db, admin["id"], code="S33", title="Who may still get in?",
            body=f"{'Tomorrow is the last day' if last else f'Please finish by {until}'}: go through the people of {org['name']} and choose Keep or Remove. "
                 f"{left} still to answer.",
            push_body="Open the app: go through the people of your organization.", route=ROUTE, extra={"org_id": org["id"]},
            key=f"S33:{admin['id']}:{review['_id']}:{'last' if last else 'first'}", at=at)


async def run(db: Any, at: Optional[datetime] = None) -> int:
    """The reminder worker: starts the lists whose time has come, reminds once, closes the finished ones."""
    at = at or datetime.now(timezone.utc)
    installed, started = await guides.installed(db), 0
    async for org in db.organizations.find({"type": {"$in": list(trial_access.ORG_ROLES)}, "status": {"$ne": "suspended"}},
                                           {"_id": 0, "id": 1, "name": 1, "created_at": 1}):
        try:
            review = await _open(db, org["id"])
            if review:
                rows = await _standing(db, review, org["name"])
                if not await _finish(db, review, rows, at) and not review.get("reminded") and timedelta() < _aware(review["due"]) - at <= timedelta(days=1):
                    await db.access_reviews.update_one({"_id": review["_id"]}, {"$set": {"reminded": True}})
                    await _tell(db, org, review, sum(p["answer"] is None for p in rows), True, at)
                continue
            last = (await db.access_reviews.find({"org_id": org["id"]}, {"started_at": 1, "due": 1, "done_at": 1}).sort("started_at", -1).to_list(1) or [None])[0]
            if last:
                begin, done = _aware(last["started_at"]), _aware(last["done_at"])
                begin = done if done > in_three_months(begin) else begin        # finished very late: not a new one at once
            else:
                begin = max(installed, _aware(org.get("created_at")) or installed)
            if in_three_months(begin) > at:
                continue
            # The _id is the same for two workers at the same moment: only one list is started.
            review = {"_id": f"{org['id']}:{in_three_months(begin):%Y-%m-%d}", "org_id": org["id"], "started_at": at, "due": at + timedelta(days=DAYS), "kept": {},
                      "people": [p["id"] for p in await _people(db, org["name"])], "reminded": False, "done_at": None}
            made = await db.access_reviews.update_one({"_id": review["_id"]}, {"$setOnInsert": {k: v for k, v in review.items() if k != "_id"}}, upsert=True)
            rows = await _standing(db, review, org["name"])
            if made.upserted_id is not None and not await _finish(db, review, rows, at):     # one person alone has nobody to go through
                started += 1
                await _tell(db, org, review, len(rows), False, at)
        except Exception:  # noqa: BLE001 - one organization never stops the others
            logging.exception("The list of who may get in failed for organization %s", org.get("id"))
    return started


async def _trials(db: Any, organization: dict, people: List[dict]) -> Dict[str, int]:
    """{PI or CRC: how many running trials they work on}, as on each trial's team."""
    staff = [p for p in people if p.get("role") in trial_team.ROLES]
    ids = [p["id"] for p in staff]
    if not ids:
        return {}
    found = set(await trial_access.named_trials(db, ids)) | set(await db.trial_team.distinct("trial_id", {"user_id": {"$in": ids}}))
    for field in ("pi_id", "crc_id"):
        found |= set(await db.patients.distinct("trial_id", {field: {"$in": ids}}))
    away = set(await trial_access.archived_for(db, organization["id"]))
    out = {i: 0 for i in ids}
    for trial in await db.trials.find({"$or": [{"id": {"$in": [t for t in found if t]}}, {"created_by": {"$in": ids}}]}, {"_id": 0}).to_list(None):
        if trial["id"] not in away and not trial_access.closed(trial):
            for who in await trial_team.at_work(db, trial, staff):
                out[who] = out.get(who, 0) + 1
    return out


def _seen(person: dict) -> Optional[str]:
    known = [x for x in (_aware(person.get("last_used_at")), _aware(person.get("last_login_at"))) if x]
    return max(known).isoformat() if known else None


async def ensure_indexes(db: Any) -> None:
    await db.access_reviews.create_index([("org_id", 1), ("done_at", 1)])


def create_router(current_user: Callable, org_admin_ctx: Callable, db: Any, write_audit: Callable) -> APIRouter:
    router = APIRouter(prefix="/api")

    async def page(org: dict, user: dict, short: bool = False) -> dict:
        review = await _open(db, org["id"])
        last = None if review else (await db.access_reviews.find({"org_id": org["id"]}).sort("started_at", -1).to_list(1) or [None])[0]
        if not review:
            return {"open": False, "org": org["name"], "org_id": org["id"], "finished": last["done_at"] if last else None}
        rows = await _standing(db, review, org["name"])
        if await _finish(db, review, rows, datetime.now(timezone.utc)):
            return {"open": False, "org": org["name"], "org_id": org["id"], "finished": datetime.now(timezone.utc)}
        out = {"open": True, "org": org["name"], "org_id": org["id"], "due": _aware(review["due"]).astimezone(local_day.now().tzinfo).date().isoformat(),
               "done": sum(p["answer"] is not None for p in rows), "all": len(rows)}
        if short:
            return out
        trials = await _trials(db, org, [p for p in rows if p["answer"] != "removed"])
        kept = review.get("kept") or {}
        return out | {"people": [{
            "id": p["id"], "name": p.get("full_name") or p.get("email") or "", "role": p.get("role") or "", "admin": bool(p.get("org_admin")),
            "you": p["id"] == user["id"], "answer": p["answer"], "by": (kept.get(p["id"]) or {}).get("by_name") or "" if p["answer"] == "keep" else "",
            "trials": trials.get(p["id"]) if p["id"] in trials else None, "last_seen": _seen(p)} for p in rows]}

    @router.get("/access-review")
    async def mine(user=Depends(current_user)):
        """For the card on an administrator's Home."""
        org = await db.organizations.find_one({"name": trial_access.org_name(user), "type": {"$in": list(trial_access.ORG_ROLES)}}, {"_id": 0}) \
            if user.get("org_admin") and user.get("role") not in ("patient", "admin") else None
        return await page(org, user, True) if org else {"open": False}

    @router.get("/org/{org_id}/access-review")
    async def the_list(ctx=Depends(org_admin_ctx)):
        return await page(ctx["org"], ctx["user"])

    @router.post("/org/{org_id}/access-review/{member_id}/keep")
    async def keep(member_id: str, ctx=Depends(org_admin_ctx)):
        org, user = ctx["org"], ctx["user"]
        if member_id == user["id"]:
            raise HTTPException(403, "Another administrator answers for you")
        review = await _open(db, org["id"])
        person = next((p for p in await _standing(db, review, org["name"]) if p["id"] == member_id), None) if review else None
        if person is None:
            raise HTTPException(409, "This list is finished, or this person is not on it. Load the page again.")
        if person["answer"] == "removed":
            raise HTTPException(409, f"{person.get('full_name') or 'This person'} was removed meanwhile")
        if person["answer"] is None:
            # Two administrators at the same moment: the first answer stands, and only it is written down.
            done = await db.access_reviews.update_one({"_id": review["_id"], f"kept.{member_id}": {"$exists": False}}, {"$set": {
                f"kept.{member_id}": {"by": user["id"], "by_name": user.get("full_name") or "", "at": datetime.now(timezone.utc)}}})
            if done.modified_count:
                await write_audit(user, "org.access_keep", f"{person.get('full_name') or person.get('email')} may still get in", target_id=member_id, org_id=org["id"])
        return await page(org, user)

    return router
