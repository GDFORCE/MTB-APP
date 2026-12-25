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

``server._can_work_on_trial`` holds the full-access rules; ``server._can_access_trial`` is either of the two.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, List, Optional

import notify_service

INACTIVE = ("Suspended", "Deactivated", "Removed", "Inactive", "rejected")
ORG_ROLES = ("sponsor", "cro", "smo", "site")
HOSPITAL_ROLES = ("pi", "crc", "smo", "site")
SMO_OFFICE = "SMO office"


def org_name(user: dict) -> str:
    return (user.get("organization") or "").strip()


def patients_of(member_ids: List[str]) -> dict:
    """Query: the patients these people treat or enrolled."""
    return {"$or": [{key: {"$in": list(member_ids)}} for key in ("pi_id", "crc_id", "created_by")]}


def workplaces(person: dict) -> List[str]:
    """The hospitals a person of an SMO works at; accounts from before several could be chosen carry one name."""
    names = person.get("sites") or [(person.get("site") or "").strip()]
    return [x for x in names if x and x != SMO_OFFICE]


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


async def own_patients(db: Any, user: dict) -> dict:
    """Query: the patients of the people in ``user``'s organization; for a PI/CRC of an SMO, those of their hospitals."""
    own = patients_of(await db.users.distinct("id", {"organization": org_name(user), "role": {"$ne": "patient"}})
                      if org_name(user) else [user["id"]])
    if user.get("role") in ("pi", "crc") and not user.get("org_admin"):
        here, elsewhere = await smo_colleagues(db, user)
        if elsewhere:
            own = {"$and": [own, {"$or": [
                {"pi_id": {"$in": list(here)}}, {"crc_id": {"$in": list(here)}},
                {"pi_id": {"$nin": list(elsewhere)}, "crc_id": {"$nin": list(elsewhere)}}]}]}
    return own


async def at_another_hospital(db: Any, user: dict, patient: dict) -> bool:
    """A patient of ``user``'s SMO, but of a hospital the PI/CRC does not work at (the same rule as ``own_patients``)."""
    if user.get("role") not in ("pi", "crc") or user.get("org_admin"):
        return False
    here, elsewhere = await smo_colleagues(db, user)
    staff = {patient.get("pi_id"), patient.get("crc_id")}
    return not staff & here and bool(staff & elsewhere)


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


async def _accounts(db: Any, pi: dict, more: Optional[List[str]] = None) -> set:
    ids = {pi.get("user_id"), *(more or [])} - {None, ""}
    return ids | set(await db.users.distinct("id", {"email": pi["pi_email"], "role": "pi"}) if pi.get("pi_email") else [])


async def end_pi_access(db: Any, site: dict, trial_id: str, pi: dict, more: Optional[List[str]] = None) -> dict:
    """What a sponsor gave ``pi`` by naming them at ``site`` in this trial ends (2026-12-25). An invitation nobody has
    used is cancelled; the trial closes for a PI who already opened it, with the colleagues they shared it with. A PI
    with patients in the trial still opens it, for as long as they have them (``server._pi_owns_trial``); one with a
    patient who has not joined yet, or who is there through another of the sponsor's sites, keeps it."""
    done = {"cancelled": 0, "closed": 0, "kept": 0}
    people, now = await _accounts(db, pi, more), datetime.now(timezone.utc)
    others = [site_pi(row, trial_id) for row in await db.org_sites.find(
        {"org_id": site["org_id"], "id": {"$ne": site["id"]}, "trial_ids": trial_id}, {"_id": 0}).to_list(500)]
    elsewhere = set().union(*[await _accounts(db, row) for row in others])
    named = [{"accepted_user_id": {"$in": list(people)}}] + ([{"email": pi["pi_email"]}] if pi.get("pi_email") else [])
    for row in await db.invitations.find({"trial_id": trial_id, "role": "pi", "status": {"$in": ["pending", "accepted"]},
                                          "$or": named}, {"_id": 0}).to_list(500):
        pending = row["status"] == "pending"
        who = row.get("accepted_user_id") or next(iter(await _accounts(db, {"pi_email": row.get("email")})), "")
        treats = not pending and await db.patients.find_one({"trial_id": trial_id, "pi_id": who}, {"_id": 1})
        if pending:      # the hospital's own invitation of a colleague is not the sponsor's to cancel
            keep = not row.get("creates_organization") or row.get("email") in {o.get("pi_email") for o in others}
        else:
            keep = who in elsewhere or await db.invitations.find_one(
                {"trial_id": trial_id, "role": "patient", "status": {"$in": ["pending", "accepting"]},
                 "patient_data.pi_id": who}, {"_id": 1})
        if keep:
            done["kept"] += not pending
            continue
        changed = await db.invitations.update_one({"id": row["id"], "status": row["status"]}, {"$set": {
            "status": "cancelled", "cancelled_at": now, "cancel_reason": "no longer the PI of this site"}})
        if changed.modified_count and not pending and not treats:
            await db.trial_shares.delete_many({"trial_id": trial_id, "shared_by": who})
        done["cancelled" if pending else "kept" if treats else "closed"] += changed.modified_count
    return done


async def end_site_access(db: Any, site: dict) -> dict:
    """A sponsor's whole site is removed: its PI's access ends in each of its trials (``end_pi_access``)."""
    done = {"cancelled": 0, "closed": 0, "kept": 0}
    for trial_id in site.get("trial_ids") or []:
        for key, n in (await end_pi_access(db, site, trial_id, site_pi(site, trial_id), site.get("pi_ids"))).items():
            done[key] += n
    return done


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


async def where_own_people_work(db: Any, user: dict, trial_id: Optional[str] = None) -> List[str]:
    """The trials in which people of this administrator's organization have patients. Administrative site and SMO
    users already work on theirs (``server._can_work_on_trial``)."""
    if not (org_name(user) and user.get("org_admin") and user.get("role") in ("pi", "crc")):
        return []
    one = {"trial_id": trial_id} if trial_id else {}
    return [t for t in await db.patients.distinct("trial_id", {**await own_patients(db, user), **one}) if t]


async def shared_with(db: Any, user: dict, trial_id: Optional[str] = None) -> dict:
    """{trial id: the name for "Shared by ..."} of the trials ``user`` may view without working on them (or of just
    one). The name is empty when nobody shared it: the administrator's own people have patients there."""
    org, one = org_name(user), {"trial_id": trial_id} if trial_id else {}
    staff = user.get("role") in ("pi", "crc")
    if not org or not (staff or user.get("role") in ORG_ROLES):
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


async def owned_trials(db: Any, org: dict) -> List[dict]:
    """The trials whose access this organization decides."""
    members = await db.users.distinct("id", {"organization": org["name"]})
    trials = await db.trials.find(
        {"$or": [{"owning_organization_id": org["id"]}, sponsored_by(org["name"]), {"created_by": {"$in": members}}]},
        {"_id": 0, "id": 1, "title": 1, "protocol_id": 1, "sponsor_name": 1, "sponsor_unconfirmed": 1, "created_by": 1, "created_at": 1,
         "owning_organization_id": 1, "archived": 1}).sort("created_at", -1).to_list(2000)
    owners = await owner_orgs(db, trials)
    return [t for t in trials if (owners[t["id"]] or {}).get("id") == org["id"]]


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


async def tell_request(db: Any, trial: dict, request: dict, user_ids: List[str]) -> None:
    for uid in user_ids:
        await notify_service.deliver(
            db, uid, code="S20", title=f"Trial access request · {label(trial)}",
            body=f"{request['org_name']} wants to open this trial.", kind="trial_access_request",
            key=f"trial-access:{request['id']}", route="/(app)/org-admin/trial-access-requests", params={"tab": "others"},
            extra={"trial_id": trial["id"], "request_id": request["id"]})


async def tell_shared(db: Any, trial: dict, sharer: str, user_ids: List[str], request_id: Optional[str] = None) -> None:
    """``attention`` keeps it in the person's Needs attention list until they open the trial."""
    for uid in user_ids:
        await db.notifications.update_many({"user_id": uid, "trial_id": trial["id"], "attention": True},
                                           {"$set": {"attention": False}})
        await notify_service.deliver(
            db, uid, code="S20", title="Trial access allowed", body=f"{sharer} allowed you to open {label(trial)}.",
            kind="trial_access_decision", route="/(app)/clinical/trial-summary", params={"id": trial["id"]},
            extra={"trial_id": trial["id"], "request_id": request_id, "shared_by": sharer, "attention": True})


async def tell_ended(db: Any, trial: dict, title: str, body: str, user_ids: List[str],
                     request_id: Optional[str] = None, personal: bool = False) -> None:
    """Declined or removed. An earlier "allowed" notice must no longer lead to a trial they cannot open."""
    target = {"route": "/(app)/clinical/my-trials", "params": {}} if personal else \
        {"route": "/(app)/org-admin/trial-access-requests", "params": {"tab": "others"}}
    for uid in user_ids:
        await db.notifications.update_many(
            {"user_id": uid, "trial_id": trial["id"], "kind": "trial_access_decision"},
            {"$set": {"attention": False, **target}})
        await notify_service.deliver(
            db, uid, code="S20", title=title, body=body, kind="trial_access_decision", **target,
            extra={"trial_id": trial["id"], "request_id": request_id})


async def opened(db: Any, user: dict, trial_id: str) -> None:
    """The person opened a trial shared with them: it no longer needs their attention."""
    await db.notifications.update_many({"user_id": user["id"], "trial_id": trial_id, "attention": True},
                                       {"$set": {"attention": False, "read": True}})


async def attention(db: Any, user: dict) -> List[dict]:
    """Trial-access rows for Needs attention: requests this administrator must answer, and trials newly shared."""
    rows: List[dict] = []
    if user.get("org_admin"):
        org = await db.organizations.find_one({"name": org_name(user)}, {"_id": 0}) if org_name(user) else None
        waiting = await db.trial_access_requests.find(
            {"status": "pending", "org_id": {"$ne": org["id"]}}, {"_id": 0}).sort("created_at", 1).to_list(1000) if org else []
        if waiting:
            trials = {t["id"]: t for t in await owned_trials(db, org)}
            rows += [{"id": r["id"], "type": "trial_access_request", "subtitle": r.get("org_name") or "An organization",
                      "title": f"Wants to open {label(trials[r['trial_id']])}", "trial_id": r["trial_id"]}
                     for r in waiting if r["trial_id"] in trials]
    notices = await db.notifications.find({"user_id": user["id"], "attention": True}, {"_id": 0}).sort(
        "created_at", -1).to_list(100)
    names = {t["id"]: label(t) for t in await db.trials.find(
        {"id": {"$in": [n["trial_id"] for n in notices]}}, {"_id": 0, "id": 1, "protocol_id": 1, "title": 1}).to_list(100)}
    rows += [{"id": n["id"], "type": "trial_access_allowed", "subtitle": n.get("shared_by") or "Trial access",
              "title": f"Allowed you to open {names[n['trial_id']]}", "trial_id": n["trial_id"]}
             for n in notices if n["trial_id"] in names]
    return rows
