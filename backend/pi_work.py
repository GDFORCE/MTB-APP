"""What a PI works on now: the running trials they are on, in any hospital, and the new schedules they have to look at
(2026-12-28, owner; nos. 251 and 255)."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, List

import trial_access

WORK = {"_id": 0, "id": 1, "status": 1, "recruitment_status": 1, "protocol_id": 1, "title": 1, "created_by": 1, "archived": 1}


async def running_trials(db: Any, pi: dict) -> List[dict]:
    """The trials this PI treats patients in, is on the team of, is named for or added; not the finished and archived ones."""
    ids = {*await db.patients.distinct("trial_id", {"pi_id": pi["id"]}), *await db.trial_team.distinct("trial_id", {"user_id": pi["id"]}),
           *await trial_access.named_trials(db, [pi["id"]])}
    found = await db.trials.find({"$or": [{"id": {"$in": list(ids - {None})}}, {"created_by": pi["id"]}]}, WORK).to_list(None)
    away = set(await trial_access.archived_trials(db, pi))
    return [t for t in found if not trial_access.closed(t) and t["id"] not in away]


async def to_confirm(db: Any, pi: dict) -> List[dict]:
    """New versions of schedules that this PI has not confirmed yet. Only a note: the new schedule counts at once. A version from
    before approvals were kept is not asked about, and nobody confirms their own."""
    trials = {t["id"]: t for t in await running_trials(db, pi)}
    saved = await db.trial_briefs.find({"trial_id": {"$in": list(trials)}, "version": {"$gt": 1}, "approval.by": {"$nin": [None, pi["id"]]}},
                                       {"_id": 0, "trial_id": 1, "version": 1, "approval": 1}).to_list(None) if trials else []
    done = {(c["trial_id"], c["version"]) for c in await db.schedule_confirmations.find(
        {"user_id": pi["id"], "trial_id": {"$in": [d["trial_id"] for d in saved]}}, {"_id": 0, "trial_id": 1, "version": 1}).to_list(None)} if saved else set()
    out = []
    for doc in saved:
        if (doc["trial_id"], doc["version"]) in done:
            continue
        n = await db.patients.count_documents({"trial_id": doc["trial_id"], "pi_id": pi["id"], "brief_version": {"$lt": doc["version"]}})
        said = doc["approval"]
        same = said.get("organization") and said["organization"] == trial_access.org_name(pi)
        out.append({"trial": trials[doc["trial_id"]], "version": doc["version"], "patients": n,
                    "who": (said.get("name") if same else said.get("organization") or said.get("name")) or "Somebody"})
    return out


async def tasks(db: Any, user: dict) -> List[dict]:
    """The same as rows of "Needs attention"."""
    if user.get("role") != "pi":
        return []
    rows = []
    for x in await to_confirm(db, user):
        n = x["patients"]
        stay = f"{n} of your patients {'stay' if n > 1 else 'stays'} on their version. " if n else ""
        rows.append({"id": f"schedule:{x['trial']['id']}:{x['version']}", "type": "schedule_confirm", "trial_id": x["trial"]["id"],
                     "title": f"{x['who']} replaced the schedule of {trial_access.label(x['trial'])}",
                     "subtitle": f"{stay}New patients follow version {x['version']}. Check it and confirm.", "due": None})
    return rows


async def confirm(db: Any, user: dict, trial_id: str, version: int) -> bool:
    """False when this version is not waiting for this person."""
    if not any(x["trial"]["id"] == trial_id and x["version"] == version for x in await to_confirm(db, user)):
        return False
    await db.schedule_confirmations.update_one({"_id": f"{trial_id}:{version}:{user['id']}"}, {"$setOnInsert": {
        "trial_id": trial_id, "version": version, "user_id": user["id"], "name": user.get("full_name") or "", "at": datetime.now(timezone.utc)}}, upsert=True)
    return True


async def pis_of(db: Any, trial_id: str) -> List[str]:
    """Every PI with patients or a place in the trial's team."""
    team = await db.trial_team.distinct("user_id", {"trial_id": trial_id})
    treat = await db.patients.distinct("pi_id", {"trial_id": trial_id})
    found = await db.users.find({"id": {"$in": [i for i in {*team, *treat} if i]}, "role": "pi", "status": {"$nin": list(trial_access.INACTIVE)}},
                                {"_id": 0, "id": 1}).to_list(None)
    return [u["id"] for u in found]
