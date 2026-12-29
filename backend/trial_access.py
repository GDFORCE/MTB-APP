"""Who may view a trial they do not run themselves, and what tells them about it.

An administrator (PI/CRC) opens every trial in which people of their organization have patients, without asking: view
only, and only their own organization's patients (``where_own_people_work``). Everything else needs a share.

Each hospital works with its own patients and staff only, also when several hospitals run the same trial (owner,
2026-12-24): every list, count and default that goes through a trial's patients uses ``patients_seen``. A sponsor/CRO
sees all hospitals; an organization the trial's owner gave access to sees what was shared.

Two kinds of share, both view only - they never let anyone edit the trial, add patients, upload files or open a
patient's record:

* ``org_trial_access`` ({org_id, trial_id, granted}): another organization. It covers that organization's sponsor, CRO,
  SMO and site users and its administrators; its other PIs and CRCs need a share or an invitation of their own. Its
  administrator picks them on Trial Access (owner, 2026-12-25); taking the trial back ends those shares too.
* ``trial_shares`` ({trial_id, user_id, organization}): one PI or CRC of the sharer's own organization (its own trial, or
  one another organization gave it). It lapses when
  that person moves to another organization.

The trial team (``trial_team``, 2026-12-28, owner): one row {trial_id, user_id, organization} for each PI or CRC that a
colleague put on a trial. They work on it (``trial_team.py``). It counts only while they are in that organization and the
organization still has the trial (``has_trial``), so nobody has to clean up when a sponsor takes a hospital off a trial.
A member of a sponsor who is not its administrator has rows here too: they open only those trials and the ones they added
(``limited``, ``member_trials.py``; owner, 2026-12-28).

``server._can_work_on_trial`` holds the full-access rules; ``server._can_access_trial`` is either of the two.
"""
from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Any, List, Optional

import notify_service

INACTIVE = ("Suspended", "Deactivated", "Removed", "Inactive", "rejected")
ORG_ROLES = ("sponsor", "cro", "smo", "site")
HOSPITAL_ROLES = ("pi", "crc", "smo", "site")
SMO_OFFICE = "SMO office"
#: Of these, who is not the administrator opens only their own trials (owner, 2026-12-28).
OWN_TRIALS_ONLY = ("sponsor",)


def org_name(user: dict) -> str:
    return (user.get("organization") or "").strip()


def limited(user: dict) -> bool:
    """A member of a sponsor who sees only the trials they added or were given (``member_trials.py``)."""
    return user.get("role") in OWN_TRIALS_ONLY and not user.get("org_admin")


async def given_to(db: Any, user: dict, trial_id: Optional[str] = None) -> List[str]:
    """The trials the administrator gave this person, while they are in that organization (or just this one)."""
    return await db.trial_team.distinct("trial_id", {
        "user_id": user["id"], "organization": org_name(user), **({"trial_id": trial_id} if trial_id else {})}) if org_name(user) else []


async def trials_of_sponsor(db: Any, user: dict) -> List[dict]:
    """Queries, any of which may match: the trials a sponsor's or CRO's person works on."""
    org = org_name(user)
    return [{"created_by": user["id"]}, *([{**sponsored_by(org), **({"id": {"$in": await given_to(db, user)}} if limited(user) else {})}] if org else [])]


def patients_of(member_ids: List[str]) -> dict:
    """Query: the patients these people treat or enrolled."""
    return {"$or": [{key: {"$in": list(member_ids)}} for key in ("pi_id", "crc_id", "created_by")]}


def workplaces(person: dict) -> List[str]:
    """The hospitals a person of an SMO works at; accounts from before several could be chosen carry one name."""
    names = person.get("sites") or [(person.get("site") or "").strip()]
    return [x for x in names if x and x != SMO_OFFICE]


async def smo_names(db: Any, people: List[dict]) -> set:
    """Which of these people's organizations are SMOs: companies that run hospitals, never a hospital themselves."""
    names = list({org_name(p) for p in people} - {""})
    return set(await db.organizations.distinct("name", {"name": {"$in": names}, "type": "smo"})) if names else set()


def hospitals_of(person: dict, smos: set) -> List[str]:
    """Where a person works: their hospitals at an SMO, else their organization. Empty for an SMO's office."""
    name = org_name(person)
    return workplaces(person) if name in smos else [name] if name else []


#: Patients of an SMO without one clear hospital, wherever its hospitals are listed.
UNCLEAR_HOSPITAL = "Hospital not clear"


def hospital_of(pi: dict, crc: dict, smos: set) -> str:
    """The hospital that treats a patient: where their PI and CRC both work. Empty when that is not one hospital."""
    at = hospitals_of(pi, smos) or hospitals_of(crc, smos)
    both = [name for name in at if name in hospitals_of(crc, smos)]
    at = at if len(at) == 1 else both
    return at[0] if len(at) == 1 else ""


# Archiving counts for one organization only (owner, 2026-12-28). ``trial_archives``: {trial_id, org_id, archived_at,
# archived_by}, one row per trial and organization. Staff follow their own organization (an SMO is one organization); a
# patient, with visits, invitation and notices, the hospital that treats them; an MTB administrator none. No hospital is
# ever told that another one archived a trial. ``trials.archived`` is the mark from before: until it is turned into a row
# (``settle_old_archives``, after the owner's yes) it still counts for everybody. Only this part reads either of them.
EVERY_ORG = "*"


async def _archive_rows(db: Any, trial_ids: Optional[List[str]] = None) -> dict:
    """{trial id: {organization id: when}}; ``EVERY_ORG`` for the old mark."""
    some = {"$in": list(trial_ids)} if trial_ids is not None else None
    out: dict = {}
    for t in await db.trials.find({"archived": True, **({"id": some} if some else {})}, {"_id": 0, "id": 1, "archived_at": 1}).to_list(None):
        out.setdefault(t["id"], {})[EVERY_ORG] = t.get("archived_at")
    for r in await db.trial_archives.find({"trial_id": some} if some else {}, {"_id": 0}).to_list(None):
        out.setdefault(r["trial_id"], {})[r["org_id"]] = r.get("archived_at")
    return out


async def org_id(db: Any, name: str) -> Optional[str]:
    return ((await db.organizations.find_one({"name": name}, {"_id": 0, "id": 1})) or {}).get("id") if name else None


async def archived_for(db: Any, organization_id: Optional[str], trial_ids: Optional[List[str]] = None) -> dict:
    """{trial id: when} of the trials that this organization archived: it can only read them."""
    return {t: orgs.get(organization_id) or orgs.get(EVERY_ORG) for t, orgs in (await _archive_rows(db, trial_ids)).items()
            if EVERY_ORG in orgs or (organization_id and organization_id in orgs)}


async def archived_trials(db: Any, user: dict) -> List[str]:
    """The trials this person can only read. Nothing can be recorded in them, so nothing in them is asked for: no tasks, no
    overdue visits, no notices (2026-12-27)."""
    return [] if user.get("role") in ("admin", "patient") else list(await archived_for(db, await org_id(db, org_name(user))))


async def is_archived(db: Any, trial_id: str, organization: str) -> bool:
    return bool(await archived_for(db, await org_id(db, organization), [trial_id]))


async def with_archive(db: Any, user: dict, trials: List[dict]) -> List[dict]:
    """The trials as this person reads them: ``archived`` (and ``archived_at``) for their own organization only."""
    staff = trials and user.get("role") not in ("admin", "patient")
    held = await archived_for(db, await org_id(db, org_name(user)), [t["id"] for t in trials]) if staff else {}
    return [{**{k: v for k, v in t.items() if k not in ("archived", "archived_at", "archived_by")}, "archived": t["id"] in held,
             **({"archived_at": held[t["id"]]} if t["id"] in held else {})} for t in trials]


async def treating_orgs(db: Any, patients: List[dict]) -> dict:
    """{patient id: the organization that treats them}: their PI's, else their CRC's, else that of who added them."""
    keys = ("pi_id", "crc_id", "created_by")
    names = {u["id"]: org_name(u) for u in await db.users.find({"id": {"$in": list(
        {p.get(k) for p in patients for k in keys} - {None, ""})}}, {"_id": 0, "id": 1, "organization": 1}).to_list(None)}
    return {p["id"]: next((names[p[k]] for k in keys if p.get(k) and names.get(p[k])), "") for p in patients}


async def paused_patients(db: Any, patients: List[dict]) -> set:
    """The patients whose hospital archived the trial: nothing can be recorded for them until it is brought back."""
    rows = await _archive_rows(db, list({p["trial_id"] for p in patients if p.get("trial_id")}))
    asked = [p for p in patients if rows.get(p.get("trial_id"))]
    if not asked:
        return set()
    at = await treating_orgs(db, [p for p in asked if EVERY_ORG not in rows[p["trial_id"]]])
    ids = {o["name"]: o["id"] for o in await db.organizations.find(
        {"name": {"$in": list(set(at.values()) - {""})}}, {"_id": 0, "id": 1, "name": 1}).to_list(None)}
    return {p["id"] for p in asked if EVERY_ORG in rows[p["trial_id"]] or ids.get(at.get(p["id"], "")) in rows[p["trial_id"]]}


def invited_patient(invitation: dict) -> dict:
    """A waiting patient invitation, read as the patient it will be."""
    data = invitation.get("patient_data") or {}
    return {"id": invitation.get("id"), "trial_id": invitation.get("trial_id"), "pi_id": data.get("pi_id"),
            "crc_id": data.get("crc_id"), "created_by": invitation.get("invited_by")}


async def archive(db: Any, trial_id: str, organization_id: str, user_id: str) -> bool:
    """False when it was archived already."""
    result = await db.trial_archives.update_one({"trial_id": trial_id, "org_id": organization_id}, {"$setOnInsert": {
        "archived_at": datetime.now(timezone.utc), "archived_by": user_id}}, upsert=True)
    return result.upserted_id is not None


def old_mark(trial: dict) -> bool:
    """Archived before 28 December 2026: for everybody, and only the organization that owns the trial brings it back."""
    return bool(trial.get("archived"))


async def bring_back(db: Any, trial: dict, organization_id: str) -> None:
    await db.trial_archives.delete_one({"trial_id": trial["id"], "org_id": organization_id})
    if old_mark(trial):
        await db.trials.update_one({"id": trial["id"]}, {"$set": {"archived": False}, "$unset": {"archived_at": "", "archived_by": ""}})


async def archive_dates(db: Any, trial_ids: List[str]) -> dict:
    """{(trial id, organization name): when} of the archives by one organization, for the sponsor's Sites page."""
    rows = await _archive_rows(db, trial_ids)
    names = {o["id"]: o["name"] for o in await db.organizations.find(
        {"id": {"$in": list({x for orgs in rows.values() for x in orgs})}}, {"_id": 0, "id": 1, "name": 1}).to_list(None)}
    return {(t, names[x]): at for t, orgs in rows.items() for x, at in orgs.items() if x in names}


async def archiving_orgs(db: Any, trial_ids: List[str]) -> dict:
    """{trial id: [organization names]}, for the MTB administrator's list of trials."""
    rows = await _archive_rows(db, trial_ids)
    names = {o["id"]: o["name"] for o in await db.organizations.find(
        {"id": {"$in": list({x for orgs in rows.values() for x in orgs})}}, {"_id": 0, "id": 1, "name": 1}).to_list(None)}
    return {t: sorted(names[x] for x in orgs if x in names) or ["every organization (before 28 December 2026)"] for t, orgs in rows.items()}


async def old_archives(db: Any) -> List[dict]:
    """The trials that still carry the old mark, for the owner to decide: who archived each, for which organization, and
    which other organizations have patients in it. Reads only."""
    out = []
    for t in await db.trials.find({"archived": True}, {"_id": 0}).to_list(None):
        by = await db.users.find_one({"id": t.get("archived_by")}, {"_id": 0, "full_name": 1, "organization": 1, "role": 1}) or {}
        patients = await db.patients.find({"trial_id": t["id"]}, {"_id": 0, "id": 1, "pi_id": 1, "crc_id": 1, "created_by": 1}).to_list(None)
        counts: dict = {}
        for name in (await treating_orgs(db, patients)).values():
            counts[name or "(unknown)"] = counts.get(name or "(unknown)", 0) + 1
        out.append({"trial_id": t["id"], "trial": label(t), "archived_at": t.get("archived_at"), "by": by.get("full_name") or "(unknown)",
                    "organization": org_name(by), "others": {n: c for n, c in counts.items() if n != org_name(by)}})
    return out


async def settle_old_archives(db: Any) -> dict:
    """The old mark becomes a row for the organization of the person who archived the trial, so the other hospitals can work
    again. Run only after the owner said yes to the list of ``old_archives``; one whose organization is unknown is left."""
    done = {"settled": 0, "left": 0}
    for row in await old_archives(db):
        organization = await org_id(db, row["organization"])
        if not organization:
            done["left"] += 1
            continue
        t = await db.trials.find_one({"id": row["trial_id"]}, {"_id": 0, "archived_at": 1, "archived_by": 1}) or {}
        await db.trial_archives.update_one({"trial_id": row["trial_id"], "org_id": organization}, {"$setOnInsert": {
            "archived_at": t.get("archived_at"), "archived_by": t.get("archived_by")}}, upsert=True)
        await db.trials.update_one({"id": row["trial_id"]}, {"$set": {"archived": False}, "$unset": {"archived_at": "", "archived_by": ""}})
        done["settled"] += 1
    return done


#: A trial with one of these statuses takes no new patients (2026-12-27, owner); its patients go on as before.
CLOSED = ("completed", "terminated")


def closed(trial: dict) -> str:
    """"completed" or "terminated" when the trial has ended, else ""."""
    said = [str(trial.get(key) or "").strip().lower() for key in ("status", "recruitment_status")]
    return next((word for word in said if word in CLOSED), "")


async def smo_colleagues(db: Any, person: dict) -> tuple:
    """(here, elsewhere): the people of the same SMO who work at one of ``person``'s hospitals, and those who work only
    at others. Both empty when hospitals do not matter: not an SMO, or no hospital of their own."""
    mine = set(workplaces(person))
    if not (mine and org_name(person)) or not await db.organizations.find_one(
            {"name": org_name(person), "type": "smo"}, {"_id": 1}):
        return set(), set()
    rows = await db.users.find({"organization": org_name(person), "role": {"$ne": "patient"}},
                               {"_id": 0, "id": 1, "site": 1, "sites": 1}).to_list(5000)
    placed = {r["id"]: set(workplaces(r)) for r in rows}
    return {i for i, at in placed.items() if at & mine}, {i for i, at in placed.items() if at and not at & mine}


async def _only_here(db: Any, person: dict, here: set) -> set:
    """Those of ``here`` who work at no other hospital than ``person``'s own."""
    mine = set(workplaces(person))
    rows = await db.users.find({"id": {"$in": list(here)}}, {"_id": 0, "id": 1, "site": 1, "sites": 1}).to_list(None)
    return {r["id"] for r in rows if set(workplaces(r)) <= mine}


async def own_patients(db: Any, user: dict) -> dict:
    """Query: the patients of the people in ``user``'s organization; for a PI/CRC of an SMO, those of their hospitals: the
    PI's hospital decides, and for a PI of several the coordinator's (``hospital_of``). A coordinator who works at two
    hospitals does not bring the patients of the one to the PIs of the other (2026-12-29). Their own stay theirs."""
    own = patients_of(await db.users.distinct("id", {"organization": org_name(user), "role": {"$ne": "patient"}})
                      if org_name(user) else [user["id"]])
    if user.get("role") in ("pi", "crc") and not user.get("org_admin"):
        here, elsewhere = await smo_colleagues(db, user)
        if elsewhere:
            own = {"$and": [own, {"$or": [
                {"pi_id": user["id"]}, {"crc_id": user["id"]}, {"pi_id": {"$in": list(await _only_here(db, user, here))}},
                {"pi_id": {"$nin": list(elsewhere)}, "crc_id": {"$nin": list(elsewhere)}}]}]}
    return own


async def at_another_hospital(db: Any, user: dict, patient: dict) -> bool:
    """A patient of ``user``'s SMO, but of a hospital the PI/CRC does not work at (the same rule as ``own_patients``)."""
    if user.get("role") not in ("pi", "crc") or user.get("org_admin"):
        return False
    here, elsewhere = await smo_colleagues(db, user)
    staff = {patient.get("pi_id"), patient.get("crc_id")}
    if user["id"] in staff or not staff & elsewhere:
        return False
    return patient.get("pi_id") not in await _only_here(db, user, here)


PI_FIELDS = ("user_id", "pi_name", "pi_email", "pi_phone", "department")


def site_pi(site: dict, trial_id: Optional[str]) -> dict:
    """The PI of a sponsor's site in one trial: its own (``trial_pis``), else the site's PI."""
    own = next((row for row in site.get("trial_pis") or [] if row.get("trial_id") == trial_id), None)
    return {key: (own or site).get(key) for key in PI_FIELDS}


def with_trial_pi(site: dict, trial_id: str, pi: dict) -> dict:
    """The site's fields after ``pi`` became its PI in this trial; its other trials keep theirs. The site's own PI is
    always one who still runs a trial there."""
    trials = list(dict.fromkeys([*(site.get("trial_ids") or []), trial_id]))
    return _settled({t: pi if t == trial_id else site_pi(site, t) for t in trials}, site)


def without_trial(site: dict, trial_id: str) -> dict:
    """The site's fields after this trial left it."""
    return _settled({t: site_pi(site, t) for t in site.get("trial_ids") or [] if t != trial_id}, site)


def _settled(pis: dict, site: dict) -> dict:
    def key(pi: dict) -> str:
        return pi.get("pi_email") or pi.get("user_id") or ""
    main = next((pi for pi in pis.values() if key(pi) == key(site)), next(iter(pis.values()), {}))
    return {**{k: main.get(k) for k in PI_FIELDS}, "trial_ids": list(pis),
            "trial_pis": [{"trial_id": t, **pi} for t, pi in pis.items() if key(pi) != key(main)]}


# A sponsor or CRO took a hospital out of a trial (owner, 2026-12-28): the hospital's row keeps ``ended_trials``: [{trial_id,
# at, by, by_name, PI_FIELDS, target, places, patients}], so its patients still belong to it by name and it can be added
# again. Its PI and CRCs go on with the patients they have, and only with those; everybody else there is out.
HOSPITAL_REMOVED = "the hospital was removed from the trial"


def _key(name: Any) -> str:
    return " ".join(str(name or "").split()).casefold()


def ended_in(site: dict, trial_id: str) -> Optional[dict]:
    return next((row for row in site.get("ended_trials") or [] if row.get("trial_id") == trial_id), None)


def only_ended(site: dict) -> bool:
    """A hospital without any running trial that is kept for its patients: not in the list of sites."""
    return bool(site.get("ended_trials")) and not site.get("trial_ids")


async def places_of(db: Any, site: dict, pi: dict) -> List[str]:
    """The names this hospital goes by: its own and, when its PI's account carries another one, that of the PI."""
    named = [{"id": pi["user_id"]}] if pi.get("user_id") else [{"email": pi["pi_email"], "role": "pi"}] if pi.get("pi_email") else []
    account = await db.users.find_one(named[0], {"_id": 0, "organization": 1, "site": 1, "sites": 1}) if named else None
    at = hospitals_of(account, await smo_names(db, [account])) if account else []
    return [site["name"]] if _key(site["name"]) in map(_key, at) else [site["name"], *at]


async def removed_trials(db: Any, person: dict, trial_ids: Optional[List[str]] = None) -> set:
    """The trials (of these) from which every hospital this person works at was removed. Never a trial of their own
    organization, nor one in which they are the PI of another hospital. The administrator and the office of an SMO work at
    all its hospitals."""
    if person.get("role") not in HOSPITAL_ROLES or not org_name(person):
        return set()
    rows = await db.org_sites.find({"ended_trials.trial_id": {"$in": list(trial_ids)} if trial_ids is not None else {"$exists": True}},
                                   {"_id": 0, "ended_trials": 1}).to_list(None)
    if not rows:
        return set()
    names = [org_name(person)]
    if await smo_names(db, [person]):
        names = [] if person.get("org_admin") or person["role"] == "smo" else workplaces(person)
        if not names:
            smo = await org_id(db, org_name(person))
            names = [org_name(person), *await db.org_sites.distinct("name", {"org_id": smo})]
    mine = set(map(_key, names))
    out = {e["trial_id"] for row in rows for e in row["ended_trials"]
           if (trial_ids is None or e["trial_id"] in trial_ids) and mine & set(map(_key, e.get("places") or []))}
    for site in await db.org_sites.find({"trial_ids": {"$in": list(out)}}, {"_id": 0}).to_list(None) if out else []:
        for t in out & set(site["trial_ids"]):
            pi = site_pi(site, t)
            if (person.get("id") and pi["user_id"] == person["id"]) or mine & set(map(_key, await places_of(db, site, pi))):
                out.discard(t)
    for trial in await db.trials.find({"id": {"$in": list(out)}}, {"_id": 0}).to_list(None) if out else []:
        if _key(await added_by(db, trial)) == _key(org_name(person)) or is_sponsor(org_name(person), trial):
            out.discard(trial["id"])
    return out


async def removed_people(db: Any, trial_id: str, people: List[dict]) -> set:
    """Those of ``people`` whose hospital was removed from this trial."""
    if not await db.org_sites.find_one({"ended_trials.trial_id": trial_id}, {"_id": 1}):
        return set()
    return {p["id"] for p in people if await removed_trials(db, p, [trial_id])}


async def network_sites(db: Any, organization: Optional[dict], trials: List[dict]) -> List[dict]:
    """The hospitals a sponsor or CRO sees, by name: its own list (``own``), after the ones another organization put in a
    trial that it owns and these people may open. Of those only that trial is told, with its PI there; they are never
    changed from here. Only for sponsors and CROs: hospitals do not see each other. A hospital that was removed from all
    its trials is in it too (``only_ended``), for the names of its patients' hospitals."""
    own_id = (organization or {}).get("id")
    others = {t: o["id"] for t, o in (await owner_orgs(db, trials)).items() if o and o["id"] != own_id}
    out = []
    for site in await db.org_sites.find({"org_id": {"$in": list(set(others.values()))}, "$or": [
            {"trial_ids": {"$in": list(others)}}, {"ended_trials.trial_id": {"$in": list(others)}}]},
                                        {"_id": 0}).sort("name", 1).to_list(None) if others else []:
        here = [t for t in site.get("trial_ids") or [] if others.get(t) == site["org_id"]]
        gone = [row for row in site.get("ended_trials") or [] if others.get(row["trial_id"]) == site["org_id"]]
        if here or gone:
            shown = ("id", "name", "address", "city", "state", "hospital_type", "access_type", "status")
            out.append({**{k: site.get(k) for k in shown}, **_settled({t: site_pi(site, t) for t in here}, site), "own": False, "ended_trials": gone,
                        "trial_targets": {t: n for t, n in (site.get("trial_targets") or {}).items() if t in here}})
    own = await db.org_sites.find({"org_id": own_id}, {"_id": 0}).sort("name", 1).to_list(None) if own_id else []
    return [*out, *({**site, "own": True} for site in own)]


async def sites_of_patients(db: Any, sites: List[dict], patients: List[dict], staff: dict) -> dict:
    """{patient id: the name of the listed hospital that treats them}. First the hospital whose named PI is theirs, then
    the one written like their PI's or CRC's hospital, then the only one whose named PI works where theirs does. The
    names of a hospital are typed by several people, so they alone put patients at a second "hospital" and left the real
    one with 0 enrolled. A patient who fits none, or more than one, is left out."""
    named = [(site["name"], t, site_pi(site, t)) for site in sites if site.get("name") for t in site.get("trial_ids") or []]
    named += [(site["name"], e["trial_id"], {k: e.get(k) for k in PI_FIELDS}) for site in sites if site.get("name")
              for e in site.get("ended_trials") or [] if e["trial_id"] not in (site.get("trial_ids") or [])]
    ids = list({pi["user_id"] for *_, pi in named if pi["user_id"]})
    emails = list({pi["pi_email"].strip().lower() for *_, pi in named if pi["pi_email"]})
    rows = await db.users.find({"$or": [{"id": {"$in": ids}}, {"email": {"$in": emails}}]}, {
        "_id": 0, "id": 1, "email": 1, "organization": 1, "site": 1, "sites": 1}).to_list(None) if ids or emails else []
    by_id, by_email = {r["id"]: r for r in rows}, {(r.get("email") or "").lower(): r for r in rows}
    smos = await smo_names(db, [*rows, *staff.values()])
    listed: dict = {}                       # trial -> [(site name, its PI's account)]
    for name, t, pi in named:
        account = by_id.get(pi["user_id"]) or by_email.get((pi["pi_email"] or "").strip().lower()) or {}
        listed.setdefault(t, []).append((name, account))
    out = {}
    for p in patients:
        here = listed.get(p.get("trial_id")) or []
        pi, crc = staff.get(p.get("pi_id")) or {}, staff.get(p.get("crc_id")) or {}
        at = {n.casefold() for n in hospitals_of(pi, smos) or hospitals_of(crc, smos)}
        for fits in (lambda name, account: account.get("id") and account["id"] == p.get("pi_id"),
                     lambda name, account: name.strip().casefold() in at,
                     lambda name, account: at & {n.casefold() for n in hospitals_of(account, smos)}):
            found = {name for name, account in here if fits(name, account)}
            if len(found) == 1:
                out[p["id"]] = found.pop()
                break
    return out


async def accounts_of(db: Any, pi: dict, more: Optional[List[str]] = None) -> set:
    ids = {pi.get("user_id"), *(more or [])} - {None, ""}
    return ids | set(await db.users.distinct("id", {"email": pi["pi_email"], "role": "pi"}) if pi.get("pi_email") else [])


def waiting_patients(pi_id: Any) -> dict:
    """Query: this PI's patient invitations that can still be used. A trial stays open for the PI while there is one."""
    return {"role": "patient", "patient_data.pi_id": pi_id, "$or": [
        {"status": "accepting"}, {"status": "pending", "expires_at": {"$gt": datetime.now(timezone.utc)}}]}


async def end_pi_access(db: Any, site: dict, trial_id: str, pi: dict, more: Optional[List[str]] = None, removed: bool = False) -> dict:
    """What a sponsor gave ``pi`` by naming them at ``site`` in this trial ends (2026-12-25). An invitation nobody has
    used is cancelled; the trial closes for a PI who already opened it, with the colleagues they shared it with. A PI
    with patients in the trial, joined or still invited, opens it for as long as they have them
    (``server._can_work_on_trial``); one who is there through another of the sponsor's sites keeps it. ``removed``: the whole
    hospital leaves the trial, which has its own notice, and its colleagues get the trial back when it is added again."""
    done = {"cancelled": 0, "closed": 0, "kept": 0}
    people, now = await accounts_of(db, pi, more), datetime.now(timezone.utc)
    others = [site_pi(row, trial_id) for row in await db.org_sites.find(
        {"org_id": site["org_id"], "id": {"$ne": site["id"]}, "trial_ids": trial_id}, {"_id": 0}).to_list(500)]
    elsewhere = set().union(*[await accounts_of(db, row) for row in others])
    told: set = set()
    named = [{"accepted_user_id": {"$in": list(people)}}] + ([{"email": pi["pi_email"]}] if pi.get("pi_email") else [])
    for row in await db.invitations.find({"trial_id": trial_id, "role": "pi", "status": {"$in": ["pending", "accepted"]},
                                          "$or": named}, {"_id": 0}).to_list(500):
        pending = row["status"] == "pending"
        who = row.get("accepted_user_id") or next(iter(await accounts_of(db, {"pi_email": row.get("email")})), "")
        treats = not pending and (
            await db.patients.find_one({"trial_id": trial_id, "pi_id": who}, {"_id": 1})
            or await db.invitations.find_one({"trial_id": trial_id, **waiting_patients(who)}, {"_id": 1}))
        if pending:      # the hospital's own invitation of a colleague is not the sponsor's to cancel
            keep = not row.get("creates_organization") or row.get("email") in {o.get("pi_email") for o in others}
        else:
            keep = who in elsewhere
        if keep:
            done["kept"] += not pending
            continue
        changed = await db.invitations.update_one({"id": row["id"], "status": row["status"]}, {"$set": {
            "status": "cancelled", "cancelled_at": now, "cancel_reason": "no longer the PI of this site"}})
        if changed.modified_count and not pending and not treats and not removed:
            await db.trial_shares.delete_many({"trial_id": trial_id, "shared_by": who})
        if changed.modified_count and not pending and who and who not in told:
            told.add(who)
            await _tell_pi_ended(db, site, trial_id, who, row["id"], bool(treats), quiet=removed)
        done["cancelled" if pending else "kept" if treats else "closed"] += changed.modified_count
    return done


async def _tell_pi_ended(db: Any, site: dict, trial_id: str, who: str, invitation_id: str, treats: bool, quiet: bool = False) -> None:
    """The PI hears it, as they heard that they were added; until 2026-12-27 the trial just disappeared."""
    trial = await db.trials.find_one({"id": trial_id}, {"_id": 0}) or {}
    # The old "Added to trial" no longer leads anywhere, and must not hide a new one when they are added again.
    await db.notifications.update_many({"user_id": who, "dedupe_key": f"S17:{trial_id}:{who}:{site['id']}"},
                                       {"$set": {"withdrawn": True, "read": True, "push_pending": False}, "$unset": {"dedupe_key": ""}})
    if quiet:
        return
    try:
        await notify_service.deliver(
            db, who, code="S17", title="No longer PI of a trial",
            body=f"You are no longer the PI of {label(trial)} at {site.get('name') or 'your hospital'}."
                 + (" You can still open it for your own patients." if treats else ""),
            push_body="You are no longer the PI of a trial.", key=f"S17:ended:{invitation_id}", route="/(app)/clinical/my-trials")
    except Exception:  # noqa: BLE001 - the access has ended; a notice that fails must not undo it
        logging.getLogger(__name__).exception("The notice to a removed PI failed")


async def end_site_access(db: Any, site: dict) -> dict:
    """A sponsor's whole site is removed: its PI's access ends in each of its trials (``end_pi_access``)."""
    done = {"cancelled": 0, "closed": 0, "kept": 0}
    for trial_id in site.get("trial_ids") or []:
        for key, n in (await end_pi_access(db, site, trial_id, site_pi(site, trial_id), site.get("pi_ids"))).items():
            done[key] += n
    return done


async def merge_organizations(db: Any, source: dict, target: dict) -> None:
    """``source`` was merged into ``target``: the trials it owns, the ones shared with it, its requests and its sites go
    along (2026-12-27). Its people and trials already carry the new name (``server.carry_organization_name``). Doing it
    again after a failure in the middle changes nothing that has moved."""
    old, new, name = source["id"], target["id"], target["name"]
    await db.trials.update_many({"owning_organization_id": old}, {"$set": {
        "owning_organization_id": new, "owning_organization_name": name}})
    await db.org_trial_access.update_many({"owner_org_name": source["name"]}, {"$set": {"owner_org_name": name}})

    # One row per organization and trial: open when either of the two could open it.
    for row in await db.org_trial_access.find({"org_id": old}, {"_id": 0}).to_list(None):
        has = await db.org_trial_access.find_one({"org_id": new, "trial_id": row["trial_id"]}, {"_id": 0})
        if not has:
            await db.org_trial_access.update_one({"org_id": old, "trial_id": row["trial_id"]}, {"$set": {"org_id": new}})
            continue
        if row.get("granted") and not has.get("granted"):
            await db.org_trial_access.update_one({"org_id": new, "trial_id": row["trial_id"]}, {
                "$set": {k: v for k, v in row.items() if k not in ("id", "org_id", "trial_id")}, "$unset": {"revoked_at": ""}})
        await db.org_trial_access.delete_one({"org_id": old, "trial_id": row["trial_id"]})
    for row in await db.trial_archives.find({"org_id": old}, {"_id": 0}).to_list(None):
        await db.trial_archives.update_one({"trial_id": row["trial_id"], "org_id": new}, {"$setOnInsert": {
            "archived_at": row.get("archived_at"), "archived_by": row.get("archived_by")}}, upsert=True)
    await db.trial_archives.delete_many({"org_id": old})
    await db.trial_access_requests.update_many({"org_id": old}, {"$set": {"org_id": new, "org_name": name}})
    await _settle_requests(db, target)

    import hospital_numbers                     # it reads this module too
    await hospital_numbers.moved(db, f"org:{old}", f"org:{new}")
    await db.downloads.update_many({"org_id": old}, {"$set": {"org_id": new}})
    await db.org_sites.update_many({"site_org_id": old}, {"$set": {"site_org_id": new}})
    for site in await db.org_sites.find({"org_id": old}, {"_id": 0}).to_list(None):
        same = await db.org_sites.find_one({"org_id": new, "name": site["name"]}, {"_id": 0})
        if not same or _both_in_a_trial(site, same):
            await db.org_sites.update_one({"id": site["id"]}, {"$set": {"org_id": new}})
        else:
            await _join_sites(db, site, same)


def _both_in_a_trial(site: dict, same: dict) -> bool:
    """One hospital twice in one trial, perhaps with two PIs: both rows stay."""
    return bool(set(site.get("trial_ids") or []) & set(same.get("trial_ids") or []))


async def _join_sites(db: Any, site: dict, same: dict) -> None:
    """``site`` becomes part of ``same``, the other row of the same hospital."""
    kept = {k: v for k, v in same.items() if v not in (None, "", [], {})}
    fields = same
    for trial_id in site.get("trial_ids") or []:
        fields = {**fields, **with_trial_pi(fields, trial_id, site_pi(site, trial_id))}
    await db.org_sites.update_one({"id": same["id"]}, {"$set": {
        **site, **kept,
        **({k: fields.get(k) for k in (*PI_FIELDS, "trial_ids", "trial_pis")} if fields.get("trial_ids") else {}),
        "status": "active" if "active" in (site.get("status"), same.get("status")) else kept.get("status") or site.get("status"),
        "trial_targets": {**(site.get("trial_targets") or {}), **(same.get("trial_targets") or {})},
        "ended_trials": [e for row, other in ((same, {}), (site, same)) for e in row.get("ended_trials") or []
                         if e["trial_id"] not in (fields.get("trial_ids") or []) and not ended_in(other, e["trial_id"])],
        "pi_ids": list(dict.fromkeys([*(same.get("pi_ids") or []), *(site.get("pi_ids") or [])]))}})
    await db.org_sites.delete_one({"id": site["id"]})
    import hospital_numbers                     # it reads this module too
    await hospital_numbers.moved(db, f"site:{site['id']}", f"site:{same['id']}")


async def rename_sites(db: Any, old: str, new: str) -> None:
    """A hospital was renamed (or merged): sponsors' site lists show its new name. An SMO's own list of its hospitals is
    left alone, because its people are tied to those names."""
    smos = await db.organizations.distinct("id", {"type": "smo"})
    rows = await db.org_sites.find({"org_id": {"$nin": smos}, "name": {
        "$regex": f"^\\s*{re.escape(old.strip())}\\s*$", "$options": "i"}}, {"_id": 0}).to_list(None)
    for site in rows:
        same = await db.org_sites.find_one({"org_id": site["org_id"], "name": new, "id": {"$ne": site["id"]}}, {"_id": 0})
        if not same:
            gone = [{**e, "places": [new if _key(p) == _key(old) else p for p in e.get("places") or []]} for e in site.get("ended_trials") or []]
            await db.org_sites.update_one({"id": site["id"]}, {"$set": {"name": new, **({"ended_trials": gone} if gone else {})}})
        elif not _both_in_a_trial(site, same):
            await _join_sites(db, site, same)


async def _settle_requests(db: Any, org: dict) -> None:
    """After a merge: no share of the organization's own trials with itself, and no request that is answered already or
    was sent by both."""
    rows = await db.trial_access_requests.find({"org_id": org["id"], "status": {"$in": ["pending", "granted"]}},
                                               {"_id": 0}).sort("created_at", 1).to_list(None)
    grants = await db.org_trial_access.distinct("trial_id", {"org_id": org["id"], "granted": True})
    trials = await db.trials.find({"id": {"$in": [*grants, *(r["trial_id"] for r in rows)]}}, {"_id": 0}).to_list(None)
    own = [t for t, owner in (await owner_orgs(db, trials)).items() if owner and owner["id"] == org["id"]]
    await db.org_trial_access.delete_many({"org_id": org["id"], "trial_id": {"$in": own}})
    now, waiting = datetime.now(timezone.utc), set()
    for row in rows:
        trial_id = row["trial_id"]
        if trial_id in own:
            closed = {"status": "revoked", "revoked_at": now}
        elif row["status"] == "pending" and trial_id in grants:
            closed = {"status": "granted", "granted_at": now}
        elif row["status"] == "pending" and trial_id in waiting:
            closed = {"status": "rejected", "rejected_at": now, "decision_reason": "Asked twice"}
        else:
            waiting |= {trial_id} if row["status"] == "pending" else set()
            continue
        await db.trial_access_requests.update_one({"id": row["id"], "status": row["status"]}, {"$set": closed})


async def patients_seen(db: Any, user: dict, trial_ids: List[str]) -> dict:
    """Query: which patients of these trials ``user`` may see or count."""
    everyone = {"trial_id": {"$in": list(trial_ids)}}
    if user.get("role") not in HOSPITAL_ROLES:
        return everyone
    own = {**everyone, **await own_patients(db, user)}
    if user["role"] in ("pi", "crc") and not user.get("org_admin"):
        return own
    organization = await db.organizations.find_one({"name": org_name(user)}, {"_id": 0, "id": 1}) if org_name(user) else None
    given = await db.org_trial_access.distinct("trial_id", {
        "org_id": organization["id"], "granted": True, "trial_id": {"$in": list(trial_ids)}}) if organization else []
    return {"$or": [{"trial_id": {"$in": given}}, own]} if given else own


async def named_trials(db: Any, member_ids: List[str], trial_id: Optional[str] = None) -> dict:
    """{trial id: who}: the trials another organization gave these people as the PI of their hospital (Add Site), or an
    older invitation to one trial."""
    one, out = {"trial_id": trial_id} if trial_id else {"trial_id": {"$nin": [None, ""]}}, {}
    if not member_ids:
        return out
    async for row in db.invitations.find({**one, "status": "accepted", "role": {"$in": ["pi", "crc"]},
                                          "accepted_user_id": {"$in": list(member_ids)}}, {"_id": 0, "trial_id": 1, "accepted_user_id": 1}):
        out.setdefault(row["trial_id"], set()).add(row["accepted_user_id"])
    for site in await db.org_sites.find({"$or": [{"user_id": {"$in": list(member_ids)}}, {"trial_pis.user_id": {"$in": list(member_ids)}}],
                                         **({"trial_ids": trial_id} if trial_id else {})}, {"_id": 0}).to_list(None):
        for t in site.get("trial_ids") or []:
            who = site_pi(site, t).get("user_id")
            if who in member_ids and trial_id in (None, t):
                out.setdefault(t, set()).add(who)
    return out


async def members_of(db: Any, organization: str) -> List[str]:
    return await db.users.distinct("id", {"organization": organization, "role": {"$ne": "patient"}}) if organization else []


async def has_trial(db: Any, organization: str, trial: dict) -> bool:
    """This organization really has the trial: it is its own, its PI was named for it, or its people have patients there,
    joined or still invited. A trial it may only look at does not count."""
    members = await members_of(db, organization)
    if not members:
        return False
    if trial.get("created_by") in members or is_sponsor(organization, trial) or (
            trial.get("owning_organization_id") and trial["owning_organization_id"] == await org_id(db, organization)):
        return True
    if await removed_trials(db, {"organization": organization, "role": "site", "org_admin": True}, [trial["id"]]):
        return False            # its people go on with the patients they have, and nobody is added
    return bool(await db.patients.find_one({"trial_id": trial["id"], **patients_of(members)}, {"_id": 1})
                or await named_trials(db, members, trial["id"])
                or await db.invitations.find_one({"trial_id": trial["id"], **waiting_patients({"$in": members})}, {"_id": 1}))


async def on_team(db: Any, user: dict, trial: dict) -> bool:
    """A colleague put this PI or CRC on the trial's team, and their organization still has the trial."""
    return bool(user.get("role") in ("pi", "crc") and org_name(user) and await db.trial_team.find_one(
        {"trial_id": trial.get("id"), "user_id": user["id"], "organization": org_name(user)}, {"_id": 1})
        and await has_trial(db, org_name(user), trial) and not await removed_trials(db, user, [trial["id"]]))


async def where_own_people_work(db: Any, user: dict, trial_id: Optional[str] = None) -> List[str]:
    """The trials in which people of this administrator's organization have patients, or in which one of them is the PI
    of the hospital (2026-12-28: before the first patient the administrator could not add anybody to it). Administrative
    site and SMO users already work on theirs (``server._can_work_on_trial``)."""
    if not (org_name(user) and user.get("org_admin") and user.get("role") in ("pi", "crc")):
        return []
    one = {"trial_id": trial_id} if trial_id else {}
    treated = await db.patients.distinct("trial_id", {**await own_patients(db, user), **one})
    named = set(await named_trials(db, await members_of(db, org_name(user)), trial_id))
    return [t for t in {*treated, *(named - await removed_trials(db, user, list(named)))} if t]


async def shared_with(db: Any, user: dict, trial_id: Optional[str] = None) -> dict:
    """{trial id: the name for "Shared by ..."} of the trials ``user`` may view without working on them (or of just
    one). The name is empty when nobody shared it: the administrator's own people have patients there."""
    org, one = org_name(user), {"trial_id": trial_id} if trial_id else {}
    staff = user.get("role") in ("pi", "crc")
    if not org or limited(user) or not (staff or user.get("role") in ORG_ROLES):
        return {}
    shared: dict = {}
    if not staff or user.get("org_admin"):
        organization = await db.organizations.find_one({"name": org}, {"_id": 0, "id": 1})
        grants = await db.org_trial_access.find({"org_id": organization["id"], "granted": True, **one},
                                                {"_id": 0}).to_list(2000) if organization else []
        shared = {t: "" for t in await where_own_people_work(db, user, trial_id)}
        shared.update({g["trial_id"]: g.get("owner_org_name") or "another organization" for g in grants})
    if staff:
        rows = await db.trial_shares.find({"user_id": user["id"], "organization": org, **one}, {"_id": 0}).to_list(2000)
        shared.update({r["trial_id"]: r.get("shared_by_name") or org for r in rows})
    gone = await removed_trials(db, user, list(shared)) if shared else set()
    if gone:                    # the administrator still looks at the hospital's own patients
        treated = set(await where_own_people_work(db, user, trial_id))
        shared = {t: "" if t in gone else by for t, by in shared.items() if t not in gone or t in treated}
    return shared


async def shared_by(db: Any, user: dict, trial_id: Optional[str]) -> Optional[str]:
    """Who shared this trial with ``user``; empty when their own people have patients there; None when it is closed."""
    return (await shared_with(db, user, trial_id)).get(trial_id) if trial_id else None


async def owner_orgs(db: Any, trials: List[dict]) -> dict:
    """{trial id: the organization that decides who may open it}: the recorded owner, else the sponsor when it is an
    organization in the app, else the organization of the person who added the trial."""
    names = {sponsor_of(t) for t in trials} - {""}
    creators = {row["id"]: org_name(row) for row in await db.users.find(
        {"id": {"$in": [t.get("created_by") for t in trials]}}, {"_id": 0, "id": 1, "organization": 1}).to_list(5000)}
    organizations = await db.organizations.find(
        {"$or": [{"id": {"$in": [t.get("owning_organization_id") for t in trials if t.get("owning_organization_id")]}},
                 {"name": {"$in": list(names | set(creators.values()) - {""})}}]}, {"_id": 0}).to_list(5000)
    by_id, by_name = {o["id"]: o for o in organizations}, {o["name"]: o for o in organizations}
    return {t["id"]: by_id.get(t.get("owning_organization_id")) or by_name.get(sponsor_of(t))
            or by_name.get(creators.get(t.get("created_by"), "")) for t in trials}


async def added_by(db: Any, trial: dict) -> str:
    """The organization that added this trial; empty when nobody knows. A hospital that names a sponsor stays the one
    that added it, also when that sponsor uses the app (owner, 2026-12-27; ``owner_orgs`` decides who may open it)."""
    if trial.get("owning_organization_id"):
        recorded = await db.organizations.find_one({"id": trial["owning_organization_id"]}, {"_id": 0, "name": 1})
        if recorded:
            return recorded["name"]
    creator = await db.users.find_one({"id": trial.get("created_by")}, {"_id": 0, "role": 1, "organization": 1})
    if creator and creator.get("role") not in ("sponsor", "cro"):
        return org_name(creator)
    return sponsor_of(trial) or org_name(creator or {})


async def sponsor_that_added(db: Any, trial: dict) -> str:
    """The sponsor or CRO that added this trial; empty when a hospital did, or nobody knows."""
    name = await added_by(db, trial)
    org = await db.organizations.find_one({"name": name}, {"_id": 0, "type": 1}) if name else None
    return name if (org or {}).get("type") in ("sponsor", "cro") else ""


async def may_change_protocol(db: Any, user: dict, trial: dict) -> bool:
    """One schedule for every hospital in the trial, and only the organization that added the trial changes it: its
    protocol, schedule and protocol answers (owner, 2026-12-27; before this any PI taking part could replace it). Ask it
    beside ``server._can_work_on_trial``, never instead. A patient's own visits and answers are not the protocol."""
    name = await added_by(db, trial)
    return name.casefold() == org_name(user).casefold() if name else trial.get("created_by") == user["id"]


async def owned_trials(db: Any, org: dict) -> List[dict]:
    """The trials whose access this organization decides."""
    members = await db.users.distinct("id", {"organization": org["name"]})
    trials = await db.trials.find(
        {"$or": [{"owning_organization_id": org["id"]}, sponsored_by(org["name"]), {"created_by": {"$in": members}}]},
        {"_id": 0, "id": 1, "title": 1, "protocol_id": 1, "sponsor_name": 1, "sponsor_unconfirmed": 1, "created_by": 1, "created_at": 1,
         "owning_organization_id": 1}).sort("created_at", -1).to_list(2000)
    owners, archived = await owner_orgs(db, trials), await archived_for(db, org["id"], [t["id"] for t in trials])
    return [{**t, "archived": t["id"] in archived} for t in trials if (owners[t["id"]] or {}).get("id") == org["id"]]


async def org_admins(db: Any, name: str) -> List[dict]:
    return await db.users.find({"organization": name, "org_admin": True, "status": {"$nin": list(INACTIVE)}},
                               {"_id": 0, "id": 1}).to_list(100)


def sponsored_by(name: str) -> dict:
    """Query: the trials of this sponsor. A sponsor's name that somebody else typed, before an organization of that
    name signed up, proves nothing: the hospital that added the trial decides (``unconfirm_sponsor``)."""
    return {"sponsor_name": name, "sponsor_unconfirmed": {"$ne": True}}


def is_sponsor(name: str, trial: dict) -> bool:
    return bool(name) and sponsor_of(trial) == name


def sponsor_of(trial: dict) -> str:
    return "" if trial.get("sponsor_unconfirmed") else (trial.get("sponsor_name") or "").strip()


async def unconfirm_sponsor(db: Any, organization: dict, same_name: Any) -> None:
    """An organization just signed itself up: trials that already named it stay with whoever added them. It can ask to
    see them like any other organization."""
    names = [n for n in await db.trials.distinct("sponsor_name") if n and same_name(n) == same_name(organization["name"])]
    members = await db.users.distinct("id", {"organization": {"$in": names + [organization["name"]]}})
    await db.trials.update_many({"sponsor_name": {"$in": names}, "created_by": {"$nin": members}},
                                {"$set": {"sponsor_unconfirmed": True}})


def label(trial: dict) -> str:
    return trial.get("protocol_id") or trial.get("title") or "a trial"


async def tell_ended(db: Any, trial: dict, title: str, body: str, user_ids: List[str],
                     request_id: Optional[str] = None, personal: bool = False) -> None:
    """Declined or removed. An earlier "allowed" notice must no longer lead to a trial they cannot open."""
    target = {"route": "/(app)/clinical/my-trials", "params": {}} if personal else \
        {"route": "/(app)/org-admin", "params": {}}
    for uid in user_ids:
        await db.notifications.update_many(
            {"user_id": uid, "trial_id": trial["id"], "kind": "trial_access_decision"},
            {"$set": {"attention": False, **target}})
        await notify_service.deliver(
            db, uid, code="S20", title=title, body=body, kind="trial_access_decision", **target,
            extra={"trial_id": trial["id"], "request_id": request_id})
