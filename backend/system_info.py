"""What this server is (2026-12-28, owner): its version and AI for "About and security" (no. 297), and whether it is a test
system (no. 296).

``TEST_SYSTEM=true`` puts the band "TEST SYSTEM" on every page of every app that talks to this server, and lets a tester move
their own "today" (``users.test_day``). It is off by default and must never be set on the live server. Only the visits'
"today" moves (``local_day.today``, the app's ``today.ts``): the audit trail, codes, sessions, invitations and reminders
keep the real time."""
from __future__ import annotations

import json
import os
from datetime import date
from pathlib import Path
from typing import Callable, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

import ai_name
import hospital_days
import local_day

VERSION = "1.0.0"
NEWS = Path(__file__).parent / "whats_new.json"      # [{"version": "1.1.0", "date": "2027-01-10", "lines": ["..."]}]; without it, no link


def is_test() -> bool:
    return (os.getenv("TEST_SYSTEM") or "").strip().lower() == "true"


def move_day(user: dict) -> None:
    """``server.current_user``: this tester's own day, for this request."""
    day = user.get("test_day")
    if day and is_test():
        local_day.move(date.fromisoformat(day))


def news() -> list:
    try:
        rows = json.loads(NEWS.read_text(encoding="utf-8"))
        return [r for r in rows if isinstance(r, dict) and r.get("lines")] if isinstance(rows, list) else []
    except (OSError, ValueError):
        return []


class DayIn(BaseModel):
    day: Optional[date] = None      # None: back to the real day


def create_router(current_user: Callable, oauth2: Callable, db) -> APIRouter:
    router = APIRouter(prefix="/api/system")

    async def maybe_user(token: Optional[str] = Depends(oauth2)) -> Optional[dict]:
        try:
            return await current_user(token) if token else None
        except HTTPException:      # an ended sign-in: the band is shown all the same
            return None

    @router.get("")
    async def system(user=Depends(maybe_user)):
        """Asked at every start of the app, before the sign-in too."""
        zone = await hospital_days.of_person(db, user) if user else None
        return {"test": is_test(), "day": (user or {}).get("test_day") if is_test() else None,
                "zone": str(zone or "")}        # "today" of visits is this hospital's day (no. 275)

    @router.get("/about")
    async def about(user=Depends(current_user)):
        # Render names the change that is running; elsewhere only the version is known.
        change = (os.getenv("RENDER_GIT_COMMIT") or "")[:7]
        return {"server": VERSION, "change": change, "ai": ai_name.reads_protocols(), "news": news()}

    @router.put("/day")
    async def set_day(body: DayIn, user=Depends(current_user)):
        if not is_test():
            raise HTTPException(403, "The day can be changed only on a test system.")
        await db.users.update_one({"id": user["id"]}, {"$set": {"test_day": body.day.isoformat()}} if body.day else {"$unset": {"test_day": ""}})
        return {"test": True, "day": body.day.isoformat() if body.day else None}

    return router
