"""Who saves a trial's schedule approves it, by name (owner, 2026-12-28, no. 232). There is no approval step of its own.

The approval is a part of the saved schedule and is written in the same save, so there is never one without the other. The
person comes from the sign-in, with their name, role and organization as they were then. It is never changed or deleted: a new
version gets its own, and the older one goes to the history with its version. A schedule saved before this has no approval, and
none is made up for it."""
from __future__ import annotations

import hashlib
import json
from typing import Any, Optional

import trial_access

UPDATE_THE_APP = "Please update the app to save this trial."


def schedule_hash(doc: dict) -> str:
    """Of exactly what was approved: what was read from the protocol and the program that works the dates out."""
    code = (doc.get("template") or {}).get("code")
    return hashlib.sha256(json.dumps({"brief": doc.get("brief"), "code": code}, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def approval(user: dict, doc: dict) -> dict:
    return {"by": user["id"], "name": user.get("full_name") or "", "role": user.get("role") or "",
            "organization": trial_access.org_name(user), "at": doc["saved_at"], "version": doc["version"], "sha256": schedule_hash(doc)}


async def shown(db: Any, doc: dict) -> dict:
    """``approved`` {name, at} for the pages, or ``saved`` {name, at} for a schedule from before approvals."""
    done: Optional[dict] = doc.get("approval")
    if done:
        return {"approved": {"name": done.get("name"), "at": done.get("at")}}
    who = await db.users.find_one({"id": doc.get("saved_by")}, {"_id": 0, "full_name": 1}) if doc.get("saved_by") else None
    return {"saved": {"name": (who or {}).get("full_name") or "", "at": doc.get("saved_at")}} if doc.get("saved_at") else {}
