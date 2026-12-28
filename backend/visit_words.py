"""Simple visit names for patients (2026-12-28, owner; no. 247): "Last treatment visit. Blood test, questions and your diary.
About 1 hour." Typed by who may change the schedule. Only words: no date changes and no version is made. A name counts for
the visit it was typed for: when a version gives the id to another visit, that one keeps the protocol's name."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, List

from pydantic import BaseModel, Field


class VisitWordsIn(BaseModel):
    visit: str = Field(max_length=80)
    name: str = Field("", max_length=80)
    what: str = Field("", max_length=300)


def _same(a: Any, b: Any) -> bool:
    def plain(x: Any) -> str:
        return re.sub(r"[^a-z0-9]+", " ", re.sub(r"\(.*?\)", "", str(x or "").lower())).strip()
    return plain(a) == plain(b)


def fitting(saved: List[dict], brief: dict) -> dict[str, dict]:
    """{visit id: {name, what}} for the visits of this version."""
    names = {v["id"]: v.get("name") for v in brief.get("visits") or []}
    return {w["visit"]: {"name": w.get("name") or "", "what": w.get("what") or ""} for w in saved
            if w["visit"] in names and _same(w.get("of"), names[w["visit"]])}


async def of_trial(db: Any, trial_id: str, brief: dict) -> dict[str, dict]:
    return fitting(await db.visit_words.find({"trial_id": trial_id}, {"_id": 0}).to_list(None), brief)


async def attach(db: Any, trial_id: str, brief: dict, result: dict) -> dict:
    """Puts ``plain`` and ``what`` on the visits of one patient's schedule."""
    words = await of_trial(db, trial_id, brief) if result.get("visits") else {}
    for v in result.get("visits") or []:
        w = words.get(str(v.get("visit")))
        if w:
            v.update({"plain": w["name"], "what": w["what"]})
    return result


async def save(db: Any, trial_id: str, brief: dict, body: VisitWordsIn, user: dict) -> tuple[dict, dict]:
    """(before, after) of this visit."""
    visit = next((v for v in brief.get("visits") or [] if v["id"] == body.visit), None)
    if visit is None:
        raise KeyError(body.visit)
    before = (await of_trial(db, trial_id, brief)).get(body.visit) or {"name": "", "what": ""}
    after = {"name": " ".join(body.name.split()), "what": " ".join(body.what.split())}
    row = {**after, "trial_id": trial_id, "visit": body.visit, "of": visit.get("name"), "by": user["id"], "at": datetime.now(timezone.utc)}
    await db.visit_words.update_one({"_id": f"{trial_id}:{body.visit}"}, {"$set": row}, upsert=True)
    return before, after
