"""What waits for the administrator of a hospital or SMO: "Needs your action" on their Home and the page behind it (owner,
2026-12-29). Patients are subject numbers only. What already waits for somebody else is not listed: once a PI is invited,
the patients and trials without one come back only when that invitation ends unused; then the invitation is listed itself."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any, List

import audit_trail
import handover
import trial_access
import trial_team

LEFT = ("completed", "withdrawn", "dropout", "screen_fail", "terminated", "ended")
ENDS_SOON = timedelta(days=1)


def _utc(at: Any) -> datetime:
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


async def rows(db: Any, user: dict, trials: List[dict]) -> List[dict]:
    """One row for each thing to do, the most urgent kind first. ``trials``: those the organization works on."""
    name = trial_access.org_name(user)
    if not name or not user.get("org_admin") or user.get("role") not in ("smo", "site"):
        return []
    now, running = datetime.now(timezone.utc), [t for t in trials if not t.get("archived")]
    smos = await trial_access.smo_names(db, [user])
    people = await db.users.find({"organization": name, "role": {"$ne": "patient"}},
                                 {"_id": 0, "id": 1, "role": 1, "organization": 1, "site": 1, "sites": 1, "email": 1, "status": 1}).to_list(None)
    here = {p["id"]: p for p in people}
    at_work_now = {p.get("email") for p in people if p.get("status") not in trial_access.INACTIVE}
    invitations = [i for i in await db.invitations.find(
        {"org": name, "status": "pending", "role": {"$ne": "patient"}}, {"_id": 0}).sort("expires_at", 1).to_list(None)
        if i.get("email") not in at_work_now and i.get("expires_at")]
    coming = [i for i in invitations if _utc(i["expires_at"]) > now]

    def invited(role: str, hospital: str) -> bool:
        return any(i["role"] == role and (not smos or not hospital or hospital in trial_access.workplaces(i)) for i in coming)

    # ── Patients without a PI: the first PI who joins their hospital gets them (server._take_patients_without_pi).
    without: dict = {}
    for p in await db.patients.find(
            {"pi_id": {"$in": [None, ""]}, "trial_id": {"$in": [t["id"] for t in running]}, "status": {"$nin": list(LEFT)}, "brief.record.left": None,
             "$or": [{"crc_id": {"$in": list(here)}}, {"created_by": {"$in": list(here)}}]},
            {"_id": 0, "id": 1, "subject_id": 1, "crc_id": 1, "created_by": 1}).sort("subject_id", 1).to_list(None):
        adder = here.get(p.get("created_by")) or {}
        if adder.get("role") == "pi" and adder.get("status") not in trial_access.INACTIVE:
            continue                        # the PI who added the patient looks after them
        hospital = trial_access.hospital_of({}, here.get(p.get("crc_id")) or adder, smos) if smos else ""
        without.setdefault(hospital, []).append(audit_trail.patient_number(p))
    out = [{"kind": "no_pi", "id": f"no_pi:{hospital}", "hospital": hospital, "numbers": numbers}
           for hospital, numbers in sorted(without.items()) if not invited("pi", hospital)]

    # ── A PI or coordinator asks for a new person.
    out += [{**ask, "kind": "request"} for ask in await trial_team.attention(db, user)]

    # ── Patients without a coordinator; those still invited count too, as on Members.
    for g in (await handover.plan(db, handover.nobody({"name": name}), False))["groups"]:
        if g["people"] or not invited("crc", g["hospital"]):
            out.append({"kind": "no_crc", "id": f"no_crc:{g['key']}", "hospital": g["hospital"], "can_choose": bool(g["people"]),
                        "numbers": [p["number"] for p in [*g["patients"], *g["waiting"]] if p["number"]]})

    # ── Running trials on which none of the own PIs works.
    pis = [p for p in await trial_team.staff(db, name) if p["role"] == "pi"]
    gate, open_ = asyncio.Semaphore(8), [t for t in running if not trial_access.closed(t)]

    async def has_pi(trial: dict) -> bool:
        async with gate:
            return bool(pis and await trial_team.at_work(db, trial, pis))
    for trial, has in zip(open_, await asyncio.gather(*map(has_pi, open_))):
        if not has and not any(i["role"] == "pi" and trial["id"] in [i.get("trial_id"), *(i.get("team_trials") or [])] for i in coming):
            out.append({"kind": "trial_no_pi", "id": f"trial_no_pi:{trial['id']}", "trial_id": trial["id"], "label": trial_access.label(trial),
                        "title": trial.get("title") or ""})

    # ── Invitations nobody used: ended, or ending within a day.
    out += [{"kind": "invitation", "id": f"invitation:{i['id']}", "invitation_id": i["id"], "name": i.get("full_name") or i.get("email") or "",
             "email": i.get("email") or "", "role": i["role"], "site": ", ".join(trial_access.workplaces(i)) if smos else "",
             "expires_at": _utc(i["expires_at"]).isoformat()} for i in invitations if _utc(i["expires_at"]) <= now + ENDS_SOON]
    return out
