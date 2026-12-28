"""A sponsor or CRO takes a hospital out of a trial, also with patients in it, and can add it again (2026-12-28, owner).

No patient, visit, answer, document or chat is touched. The PI and the CRCs go on with the patients they have there and
open the trial for those only; nobody else of the hospital opens it any more, and no patient is added
(``trial_access.removed_trials``). The hospital's row keeps who its PI was and its target in ``ended_trials``, and is
deleted only when nobody was ever treated or invited there."""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, List

import trial_access
import trial_team

_log = logging.getLogger(__name__)


def many(n: int, one: str = "patient") -> str:
    return f"{n} {one}" + ("" if n == 1 else "s")


async def _hospital(db: Any, organization: dict, trial: dict, site: dict) -> tuple:
    """(patients, every patient invitation) of this hospital in this trial, counted as the trial page counts them."""
    patients = await db.patients.find({"trial_id": trial["id"]}, {
        "_id": 0, "id": 1, "trial_id": 1, "pi_id": 1, "crc_id": 1, "created_by": 1}).to_list(None)
    asked = {i["id"]: i for i in await db.invitations.find({"trial_id": trial["id"], "role": "patient"}, {"_id": 0}).to_list(None)}
    guests = [trial_access.invited_patient(i) for i in asked.values()]
    ids = {p.get(k) for p in [*patients, *guests] for k in ("pi_id", "crc_id")} - {None, ""}
    staff = {u["id"]: u for u in await db.users.find({"id": {"$in": list(ids)}}, {
        "_id": 0, "id": 1, "organization": 1, "site": 1, "sites": 1}).to_list(None)}
    sites = [s for s in await trial_access.network_sites(db, organization, [trial])
             if trial["id"] in (s.get("trial_ids") or []) or trial_access.ended_in(s, trial["id"])]
    at = await trial_access.sites_of_patients(db, sites, [*patients, *guests], staff)
    return [p for p in patients if at.get(p["id"]) == site["name"]], [asked[g["id"]] for g in guests if at.get(g["id"]) == site["name"]]


def _waiting(invitations: List[dict]) -> List[dict]:
    now = datetime.now(timezone.utc)

    def later(at: Any) -> bool:
        return bool(at) and (at if at.tzinfo else at.replace(tzinfo=timezone.utc)) > now
    return [i for i in invitations if i.get("status") == "accepting" or i.get("status") == "pending" and later(i.get("expires_at"))]


async def numbers(db: Any, organization: dict, trial: dict, site: dict) -> dict:
    """What the question before the removal says."""
    patients, invitations = await _hospital(db, organization, trial, site)
    pi = trial_access.site_pi(site, trial["id"])
    return {"patients": len(patients), "invited": len(_waiting(invitations)), "pi_name": pi.get("pi_name") or "",
            "pi_joined": bool(await trial_access.accounts_of(db, pi))}


async def remove(db: Any, organization: dict, trial: dict, site: dict, user: dict, write_audit: Any) -> dict:
    """Ends this trial at the hospital. {} when somebody else did it a moment before."""
    trial_id, now = trial["id"], datetime.now(timezone.utc)
    pi, name = trial_access.site_pi(site, trial_id), site["name"]
    patients, invitations = await _hospital(db, organization, trial, site)
    left = trial_access.without_trial(site, trial_id)
    if left["trial_ids"] or patients or invitations or site.get("ended_trials"):
        ended = {"trial_id": trial_id, "at": now, "by": user["id"], "by_name": user.get("full_name") or "", **pi,
                 "target": (site.get("trial_targets") or {}).get(trial_id), "places": await trial_access.places_of(db, site, pi)}
        done = await db.org_sites.update_one({"id": site["id"], "trial_ids": trial_id}, {
            "$set": {**left, "ended_trials": [*(e for e in site.get("ended_trials") or [] if e["trial_id"] != trial_id), ended],
                     "updated_at": now, "updated_by": user["id"]}, "$unset": {f"trial_targets.{trial_id}": ""}})
        if not done.modified_count:
            return {}
        site_removed = not left["trial_ids"]
    else:
        if not (await db.org_sites.delete_one({"id": site["id"], "trial_ids": trial_id})).deleted_count:
            return {}
        site_removed = True
    waiting = [i["id"] for i in _waiting(invitations) if i.get("status") == "pending"]       # a sign-up that is finishing wins
    cancelled = (await db.invitations.update_many({"id": {"$in": waiting}, "status": "pending"}, {"$set": {
        "status": "cancelled", "cancelled_at": now, "cancel_reason": trial_access.HOSPITAL_REMOVED, "removed_site": site["id"]}})).modified_count \
        if waiting else 0
    access = await trial_access.end_pi_access(db, site, trial_id, pi, site.get("pi_ids"), removed=True)
    said = [t for t in (f"{many(len(patients))} {'stays' if len(patients) == 1 else 'stay'} with their doctors" if patients else "",
                        f"{many(cancelled, 'patient invitation')} cancelled" if cancelled else "") if t]
    await write_audit(user, "trial.site_remove", f"Removed {name} from {trial_access.label(trial)}" + (f": {', '.join(said)}" if said else ""),
                      target_id=site["id"], trial_id=trial_id, org_id=site["org_id"])
    try:
        await _tell(db, organization, trial, name, pi, patients, cancelled, now)
    except Exception:  # noqa: BLE001 - the hospital has left the trial; a notice that fails must not undo it
        _log.exception("The notices about a removed hospital failed")
    return {"patients": len(patients), "cancelled": cancelled, "site_removed": site_removed, "access": access}


async def _tell(db: Any, organization: dict, trial: dict, name: str, pi: dict, patients: List[dict], cancelled: int, now: datetime) -> None:
    """The hospital's administrators, its PI and the CRCs with patients there. Nothing to the patients."""
    named = await trial_access.accounts_of(db, pi)
    treating = {p.get(k) for p in patients for k in ("pi_id", "crc_id")} - {None, ""}
    people = {u["id"]: u for u in await db.users.find({"id": {"$in": list(named | treating)}, "status": {"$nin": list(trial_access.INACTIVE)}},
                                                     {"_id": 0, "id": 1, "organization": 1, "role": 1}).to_list(None)}
    hospitals = {trial_access.org_name(u) for u in people.values()} | ({name} if not people else set())
    admins = {a["id"] for h in hospitals - {""} for a in await trial_access.org_admins(db, h)}
    for who in {*people, *admins}:
        own = sum(who in (p.get("pi_id"), p.get("crc_id")) for p in patients)
        if own:
            keeps = f" You keep your {many(own) if own > 1 else 'patient'}. No new patients can be added."
        elif who in admins and patients:
            keeps = f" Your hospital keeps its {many(len(patients)) if len(patients) > 1 else 'patient'}. No new patients can be added."
        else:
            person = await db.users.find_one({"id": who}, {"_id": 0}) or {}
            keeps = " You can no longer open this trial." if await trial_access.removed_trials(db, person, [trial["id"]]) or not patients and not (
                await trial_access.named_trials(db, [who], trial["id"])) else ""
        more = f" {many(cancelled, 'patient invitation')} {'was' if cancelled == 1 else 'were'} cancelled." if cancelled and (own or who in admins) else ""
        opens = own or who in admins and patients
        await trial_team.tell(db, who, f"S17:removed:{trial['id']}:{name}:{who}:{now.isoformat()[:19]}", "Hospital removed from a trial",
                              f"{organization['name']} removed {name} from {trial_access.label(trial)}.{keeps}{more}",
                              push_body="A hospital was removed from a trial.", trial_id=trial["id"],
                              **({} if opens else {"route": "/(app)/clinical/my-trials", "params": {}}))


async def back(db: Any, site_id: str, trial_id: str) -> None:
    """The hospital is in the trial again. Its cancelled patient invitations stay unusable, but can be sent again."""
    await db.org_sites.update_one({"id": site_id}, {"$pull": {"ended_trials": {"trial_id": trial_id}}})
    for i in await db.invitations.find({"trial_id": trial_id, "role": "patient", "status": "cancelled", "removed_site": site_id,
                                        "cancel_reason": trial_access.HOSPITAL_REMOVED}, {"_id": 0, "id": 1, "cancelled_at": 1}).to_list(None):
        await db.invitations.update_one({"id": i["id"], "status": "cancelled"}, {
            "$set": {"status": "pending", "expires_at": i["cancelled_at"]}, "$unset": {"cancelled_at": "", "cancel_reason": "", "removed_site": ""}})


async def shown(db: Any, sites: List[dict], trial_id: str, counts: dict, may_add: bool) -> List[dict]:
    """The trial page's "Removed" hospitals: name, when and how many patients go on there. ``counts``: {name: patients}."""
    out = []
    for site in sites:
        ended = trial_access.ended_in(site, trial_id)
        if ended and trial_id not in (site.get("trial_ids") or []):
            out.append({"id": site["id"], "name": site["name"], "removed_at": ended["at"], "patients": counts.get(site["name"], 0),
                        "can_add_again": bool(may_add and site.get("own"))})
    return sorted(out, key=lambda s: s["removed_at"], reverse=True)
