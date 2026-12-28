"""Short guides a person sees once (2026-12-28, owner): a new patient's first steps (no. 283) and "Before your first patient"
for a PI or CRC (no. 254). ``users.guides`` keeps which one was read or skipped, and when; it counts for the person, not the phone.

``installed`` is the day this version first ran here: patients who used the app before it are never shown the first steps, and
an organization's first "Who may still get in?" (no. 300) is counted from it."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Callable, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

FOR = {"first_steps": ("patient",), "before_patient": ("pi", "crc")}


def _aware(at: datetime) -> datetime:
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


async def installed(db) -> datetime:
    await db.app_facts.update_one({"_id": "installed"}, {"$setOnInsert": {"at": datetime.now(timezone.utc)}}, upsert=True)
    return _aware((await db.app_facts.find_one({"_id": "installed"}))["at"])


class DoneIn(BaseModel):
    how: Literal["read", "skipped"] = "read"


def create_router(current_user: Callable, db, write_audit: Callable) -> APIRouter:
    router = APIRouter(prefix="/api/account/guides")

    @router.get("")
    async def guides(user=Depends(current_user)):
        """What this person has still to see."""
        done, role = user.get("guides") or {}, user.get("role")
        made = user.get("created_at")
        new = isinstance(made, datetime) and _aware(made) >= await installed(db)
        out = {"first_steps": role in FOR["first_steps"] and "first_steps" not in done and new,
               "before_patient": role in FOR["before_patient"] and "before_patient" not in done, "has_patients": False}
        if out["before_patient"]:
            out["has_patients"] = bool(await db.patients.find_one({f"{role}_id": user["id"]}, {"_id": 1}))
        return out

    @router.post("/{guide}")
    async def done(guide: str, body: DoneIn, user=Depends(current_user)):
        if user.get("role") not in FOR.get(guide, ()):
            raise HTTPException(404, "There is no such guide")
        first = await db.users.update_one(
            {"id": user["id"], f"guides.{guide}": {"$exists": False}},
            {"$set": {f"guides.{guide}": {"how": body.how, "at": datetime.now(timezone.utc)}}})
        if first.modified_count and guide == "before_patient":
            await write_audit(user, "account.guide_read", "Read the short guide before adding a patient", target_id=user["id"])
        return {"ok": True}

    return router
