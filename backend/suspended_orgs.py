"""An organization that MTB suspended (owner, 2026-12-28, no. 202): what the question before it says, and the sponsors and
CROs that hear of it. Only those that have the hospital in a running trial are told, each about its own trials only."""
from __future__ import annotations

from typing import Any, Dict, List

import notify_service
import trial_access

PEOPLE = {"role": {"$nin": ["patient", "admin"]}}


async def names(db: Any) -> set:
    """The suspended organizations, by name."""
    return set(await db.organizations.distinct("name", {"status": "suspended"}))


async def _hospital_rows(db: Any, org: dict, members: List[dict]) -> List[dict]:
    """The rows of the sponsors' and CROs' lists of hospitals that stand for this organization."""
    emails = [m["email"].lower() for m in members if m.get("email")]
    ids = [m["id"] for m in members]
    # The name counts only where no PI of another organization stands behind the row.
    return await db.org_sites.find({"org_id": {"$ne": org["id"]}, "$or": [
        {"site_org_id": org["id"]}, {"name": org["name"]}, {"user_id": {"$in": ids}}, {"trial_pis.user_id": {"$in": ids}},
        {"pi_email": {"$in": emails}}, {"trial_pis.pi_email": {"$in": emails}}]}, {"_id": 0}).to_list(None)


async def takes_part(db: Any, org: dict) -> dict:
    """{people, trials, patients, companies: [{org, trials, patients}]}: the running trials this hospital or SMO treats
    patients in or was named for, and the sponsors and CROs of them. Numbers and trials only, never a patient."""
    members = await db.users.find({"organization": org["name"], **PEOPLE}, {"_id": 0, "id": 1, "email": 1, "status": 1}).to_list(None)
    people = sum(m.get("status") not in trial_access.INACTIVE for m in members)
    if org.get("type") not in ("site", "smo"):
        return {"people": people, "trials": [], "patients": 0, "companies": []}
    ids, emails = {m["id"] for m in members}, {(m.get("email") or "").lower() for m in members} - {""}
    listed: Dict[str, set] = {}                                   # trial -> the organizations that listed the hospital there
    for row in await _hospital_rows(db, org, members):
        for t in row.get("trial_ids") or []:
            pi = trial_access.site_pi(row, t)
            here = pi["user_id"] in ids or (pi["pi_email"] or "").lower() in emails
            if here or not pi["user_id"] and (row.get("site_org_id") == org["id"] or row.get("name") == org["name"]):
                listed.setdefault(t, set()).add(row["org_id"])
    counted: Dict[str, int] = {}
    async for p in db.patients.find({"$or": [{"pi_id": {"$in": list(ids)}}, {"crc_id": {"$in": list(ids)}}]}, {"_id": 0, "trial_id": 1}):
        counted[p.get("trial_id")] = counted.get(p.get("trial_id"), 0) + 1
    trials = await db.trials.find({"$or": [{"id": {"$in": list({*listed, *counted} - {None})}}, {"owning_organization_id": org["id"]},
                                           {"created_by": {"$in": list(ids)}}]}, {"_id": 0}).to_list(None)
    archived = set(await trial_access.archived_trials(db, {"organization": org["name"], "role": "site"}))
    trials = [t for t in trials if not trial_access.closed(t) and t["id"] not in archived]
    owners = await trial_access.owner_orgs(db, trials)
    grants: Dict[str, set] = {}
    async for g in db.org_trial_access.find({"trial_id": {"$in": [t["id"] for t in trials]}, "granted": True}, {"_id": 0}):
        grants.setdefault(g["trial_id"], set()).add(g.get("org_id"))
    companies: Dict[str, dict] = {}
    has = {t["id"]: {(owners.get(t["id"]) or {}).get("id")} | listed.get(t["id"], set()) | grants.get(t["id"], set()) for t in trials}
    known = await db.organizations.find({
        "$or": [{"id": {"$in": list(set().union(*has.values()) - {None})}}, {"name": {"$in": [trial_access.sponsor_of(t) for t in trials]}}],
        "type": {"$in": ["sponsor", "cro"]}, "status": {"$nin": ["merged", "suspended"]}}, {"_id": 0}).to_list(None)
    for t in trials:
        for o in (o for o in known if o["id"] in has[t["id"]] or trial_access.is_sponsor(o["name"], t)):
            if t["id"] in await trial_access.archived_trials(db, {"organization": o["name"], "role": "sponsor"}):
                continue
            row = companies.setdefault(o["id"], {"org": o, "trials": [], "patients": 0})
            row["trials"].append(t)
            row["patients"] += counted.get(t["id"], 0)
    return {"people": people, "trials": trials, "patients": sum(counted.get(t["id"], 0) for t in trials),
            "companies": sorted(companies.values(), key=lambda c: c["org"]["name"].casefold())}


def _many(n: int, one: str) -> str:
    return f"{n} {one if n == 1 else one + 's'}"


async def tell(db: Any, org: dict, part: dict, suspended: bool) -> None:
    """S34 to the administrators of each sponsor and CRO, about its own trials."""
    for company in part["companies"]:
        labels = [trial_access.label(t) for t in company["trials"]]
        more = f" and {_many(len(labels) - 3, 'trial')} more" if labels[3:] else ""
        where = f"It takes part in {', '.join(labels[:3])}{more}"
        body = (f"MyTrialBoard suspended this hospital, so its people cannot sign in now. {where}, with {_many(company['patients'], 'patient')}."
                if suspended else f"Its people can sign in again. {where}.")
        for boss in await trial_access.org_admins(db, company["org"]["name"]):
            await notify_service.deliver(db, boss["id"], code="S34", urgent=suspended, extra={"org_id": company["org"]["id"]},
                                         title=f"{org['name']} {'is suspended' if suspended else 'is active again'}", body=body, route="/(app)/sponsor/sites")
