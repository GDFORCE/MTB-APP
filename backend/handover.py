"""The patients of a PI or CRC who leaves (2026-12-25, whole-app check nos. 4 and 19): they go to a colleague with the
same role, together with the invitations still waiting for patients. Before this they stayed with the person who left:
messages were accepted and nobody read them, and the new coordinator saw no patients."""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, List, Optional

from fastapi import HTTPException

import notify_service
import trial_access

FIELD = {"pi": "pi_id", "crc": "crc_id"}
WORD = {"pi": "PI", "crc": "CRC"}


def _of(member: dict) -> tuple:
    field = FIELD[member["role"]]
    return field, {field: member["id"]}, {"role": "patient", "status": "pending", f"patient_data.{field}": member["id"]}


async def counts(db: Any, member: dict) -> dict:
    """{patients, waiting}: patients of this person, and patient invitations not used yet."""
    if member.get("role") not in FIELD:
        return {"patients": 0, "waiting": 0}
    _, patients, waiting = _of(member)
    return {"patients": await db.patients.count_documents(patients), "waiting": await db.invitations.count_documents(waiting)}


async def patients_by_person(db: Any, people: List[dict]) -> dict:
    """{person id: patients} for a list of members, in two queries."""
    out: dict = {}
    for role, field in FIELD.items():
        ids = [p["id"] for p in people if p.get("role") == role]
        if ids:
            async for row in db.patients.aggregate([{"$match": {field: {"$in": ids}}}, {"$group": {"_id": f"${field}", "n": {"$sum": 1}}}]):
                out[row["_id"]] = row["n"]
    return out


async def colleagues(db: Any, member: dict) -> List[dict]:
    """Who can take over: the same role in the same organization, still working; inside an SMO, those of the same
    hospital first. Never someone of another hospital of the SMO when hospitals matter."""
    org = trial_access.org_name(member)
    if member.get("role") not in FIELD or not org:
        return []
    here, elsewhere = await trial_access.smo_colleagues(db, member)
    rows = await db.users.find(
        {"role": member["role"], "organization": org, "id": {"$nin": [member["id"], *elsewhere]},
         "status": {"$nin": ["Suspended", "Deactivated", "Removed", "Inactive", "suspended", "deactivated", "removed", "inactive"]}},
        {"_id": 0, "id": 1, "full_name": 1, "email": 1, "site": 1, "created_at": 1}).sort("created_at", 1).to_list(5000)
    return [{"id": r["id"], "name": r.get("full_name") or r.get("email") or "", "site": r.get("site") or ""}
            for r in sorted(rows, key=lambda r: r["id"] not in here)]


async def move(db: Any, member: dict, successor_id: Optional[str], actor: dict, write_audit: Any) -> dict:
    """Give everything of ``member`` to the colleague. 409 with plain words when a choice is needed first."""
    n = await counts(db, member)
    if not n["patients"] and not n["waiting"]:
        return {"moved": 0, "to": ""}
    word, name = WORD[member["role"]], member.get("full_name") or member.get("email") or "This person"
    what = _what(n)
    able = await colleagues(db, member)
    if not successor_id and not able and member["role"] == "crc":
        to = None                                 # no other CRC: the PI looks after them alone until one joins
    else:
        if not able:
            raise HTTPException(409, f"{name} looks after {what} and there is no other PI to take over. Invite another PI first.")
        to = next((c for c in able if c["id"] == successor_id), None)
        if not to:
            raise HTTPException(409, f"Choose the {word} who takes over {what} of {name}.")
    field, patients, waiting = _of(member)
    moved = await db.patients.find(patients, {"_id": 0, "id": 1, "user_id": 1, "trial_id": 1, "subject_id": 1}).to_list(None)
    await db.patients.update_many({"id": {"$in": [p["id"] for p in moved]}, **patients}, {"$set": {field: to and to["id"]}})
    await db.invitations.update_many(waiting, {"$set": {f"patient_data.{field}": to and to["id"]}})
    for p in moved:
        await write_audit(actor, "patient.staff_change", f"{word} changed from {name} to {to['name'] if to else 'nobody yet'}",
                          target_id=p["id"], patient_id=p["id"], trial_id=p.get("trial_id"),
                          diff=[{"what": word, "from": name, "to": to["name"] if to else "Nobody yet"}])
    if to:
        await _tell(db, member, to, moved, what, name, word)
    return {"moved": len(moved), "to": to["name"] if to else ""}


def _what(n: dict) -> str:
    parts = [f"{n[key]} {one if n[key] == 1 else many}" for key, one, many in (
        ("patients", "patient", "patients"), ("waiting", "waiting patient invitation", "waiting patient invitations")) if n[key]]
    return " and ".join(parts)


async def _tell(db: Any, member: dict, to: dict, moved: List[dict], what: str, name: str, word: str) -> None:
    stamp = f"{member['id']}:{to['id']}:{datetime.now(timezone.utc).isoformat()[:16]}"
    try:
        await notify_service.deliver(
            db, to["id"], code="S8", title="Patients given to you", body=f"You now look after {what} of {name}.",
            push_body=f"You now look after {what}.", key=f"S8:handover:{stamp}", route="/(app)/clinical/patients")
        for p in moved:
            await notify_service.deliver(
                db, p.get("user_id"), code="P1", title="Your study contact has changed",
                body=f"{to['name']} is now your {'study doctor' if word == 'PI' else 'study coordinator'}. "
                     "You can write to them in Messages.",
                push_body="Your study contact has changed.", key=f"P1:contact:{p['id']}:{stamp}",
                route="/(app)/chat", params={"patient": p["id"]})
    except Exception:  # noqa: BLE001 - the patients are moved; a notice that fails must not undo it
        logging.getLogger(__name__).exception("Notices about moved patients failed")
