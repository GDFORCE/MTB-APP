"""The trial team: which PIs and CRCs of an organization work on a trial (2026-12-28, owner).

A colleague on the team opens the trial, adds patients and records the visits of their own patients. It gives nobody the
right to change the protocol or schedule, or to open another person's patients.

Whoever works on a trial anyway is on its team without a row: the person who added it, the PI named for the hospital and
the PIs and CRCs of its patients (``at_work``). Everyone else has a row in ``trial_team`` (one per trial and person).
Somebody who has not joined yet has the trial on their invitation (``invitations.team_trials``) and gets the row on joining
(``joined``). A PI or CRC who wants a new person asks the administrator (``team_requests``); nobody else may let people into
the organization.

A hospital never sees the team of another hospital in the same trial. Inside an SMO, PIs and CRCs see only the people of
the hospitals they work at. Routes: ``trial_team_routes.py``."""
from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, List, Optional

from pymongo.errors import DuplicateKeyError

import notify_service
import trial_access

ROLES = ("pi", "crc")
WORD = {"pi": "Principal Investigator", "crc": "Study Coordinator"}
OFFICE = {"site": "Office staff", "smo": "Office staff"}        # reads the trials and patients of everybody, treats nobody
SHOWN = {"_id": 0, "id": 1, "full_name": 1, "email": 1, "phone": 1, "role": 1, "organization": 1, "site": 1, "sites": 1,
         "profile.designation": 1, "status": 1}
_log = logging.getLogger(__name__)


def name_of(person: dict) -> str:
    return person.get("full_name") or person.get("email") or "This person"


def joined_words(words: List[str]) -> str:
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}" if words else ""


async def staff(db: Any, organization: str) -> List[dict]:
    """The PIs and CRCs who work in this organization now."""
    return await db.users.find({"organization": organization, "role": {"$in": list(ROLES)}, "status": {"$nin": list(trial_access.INACTIVE)}},
                               SHOWN).sort("full_name", 1).to_list(None) if organization else []


async def hidden(db: Any, user: dict) -> set:
    """The people of an SMO's other hospitals, whom a PI or CRC neither sees nor picks. The administrator sees all."""
    if user.get("org_admin") or user.get("role") not in ROLES:
        return set()
    return (await trial_access.smo_colleagues(db, user))[1]


def at_my_hospitals(user: dict, sites: List[str]) -> bool:
    """The same for somebody who has no account yet: an invitation or a request names their hospitals."""
    mine = set(trial_access.workplaces(user))
    return bool(user.get("org_admin") or not mine or not sites or mine & set(sites))


async def at_work(db: Any, trial: dict, people: List[dict]) -> dict:
    """{person id: how} for those of ``people`` who work on the trial: added (they added it), pi (named for the hospital),
    patients (they have patients there, joined or still invited), invited (an older invitation to this one trial), team."""
    ids, how = [p["id"] for p in people], {}
    gone = await trial_access.removed_people(db, trial["id"], people)
    for row in await db.trial_team.find({"trial_id": trial["id"], "user_id": {"$in": ids}}, {"_id": 0}).to_list(None):
        if any(p["id"] == row["user_id"] and trial_access.org_name(p) == row["organization"] for p in people):
            how[row["user_id"]] = "team"
    sites = await db.org_sites.find({"trial_ids": trial["id"]}, {"_id": 0}).to_list(None)
    pis = {trial_access.site_pi(site, trial["id"]).get("user_id") for site in sites}
    for who in gone:                    # their hospital was removed: only the ones with patients still work on it
        how.pop(who, None)
    for who in (await trial_access.named_trials(db, ids, trial["id"])).get(trial["id"], set()) - gone:
        how[who] = "pi" if who in pis else "invited"
    # A PI whose hospital a sponsor added before they had an account is named by email only.
    emails = {(trial_access.site_pi(site, trial["id"]).get("pi_email") or "").lower() for site in sites} - {""}
    for p in people:
        if p["role"] == "pi" and p["id"] in how and (p.get("email") or "").lower() in emails:
            how[p["id"]] = "pi"
    for field in ("pi_id", "crc_id"):
        for who in await db.patients.distinct(field, {"trial_id": trial["id"], field: {"$in": ids}}):
            how[who] = how[who] if how.get(who) == "pi" else "patients"
        for who in await db.invitations.distinct(f"patient_data.{field}", {
                "trial_id": trial["id"], "role": "patient", "status": {"$in": ["pending", "accepting"]},
                "expires_at": {"$gt": datetime.now(timezone.utc)}, f"patient_data.{field}": {"$in": ids}}):
            how[who] = how[who] if how.get(who) == "pi" else "patients"
    if trial.get("created_by") in ids:
        how[trial["created_by"]] = "added"
    return how


async def pis_of(db: Any, crc: dict, trials: List[dict]) -> dict:
    """The PIs a coordinator works with, {PI id: trial ids}: the PIs of the coordinator's patients, and the PIs of the own
    hospital who work on the same running trials. ``trials``: those the coordinator may open. Home's number and the page
    behind it both come from here (owner, 2026-12-28)."""
    out: dict = {}
    async for p in db.patients.find({"crc_id": crc["id"], "pi_id": {"$nin": [None, ""]}}, {"_id": 0, "pi_id": 1, "trial_id": 1}):
        out.setdefault(p["pi_id"], set()).add(p.get("trial_id"))
    away = await hidden(db, crc)
    pis = [p for p in await staff(db, trial_access.org_name(crc)) if p["role"] == "pi" and p["id"] not in away]
    if crc.get("supervising_pi_id") in {p["id"] for p in pis}:
        out.setdefault(crc["supervising_pi_id"], set())
    gate = asyncio.Semaphore(8)

    async def on(trial: dict) -> dict:
        async with gate:
            return await at_work(db, trial, [*pis, crc])
    running = [t for t in trials if not t.get("archived") and not trial_access.closed(t)] if pis else []
    for trial, how in zip(running, await asyncio.gather(*map(on, running))):
        if crc["id"] in how:
            for who in how.keys() - {crc["id"]}:
                out.setdefault(who, set()).add(trial["id"])
    return out


async def pis_at(db: Any, organization: str) -> List[dict]:
    """The PIs who work at a hospital now: the number on its Home and the page behind it (owner, 2026-12-29)."""
    return [p for p in await staff(db, organization) if p["role"] == "pi"]


async def held(db: Any, trial_id: str, person: dict) -> tuple:
    """(patients, waiting patient invitations) of this person in this trial."""
    field = {"pi": "pi_id", "crc": "crc_id"}[person["role"]]
    return (await db.patients.count_documents({"trial_id": trial_id, field: person["id"]}),
            await db.invitations.count_documents({"trial_id": trial_id, "role": "patient", "status": {"$in": ["pending", "accepting"]},
                                                  "expires_at": {"$gt": datetime.now(timezone.utc)}, f"patient_data.{field}": person["id"]}))


async def add(db: Any, trial: dict, person: dict, by: dict) -> bool:
    """One row per trial and person; False when they had one. A share to look at the trial is replaced by it."""
    organization = trial_access.org_name(person)
    row = {"organization": organization, "added_by": by.get("id"), "added_by_name": by.get("full_name") or "", "added_at": datetime.now(timezone.utc)}
    await db.trial_shares.delete_many({"trial_id": trial["id"], "user_id": person["id"], "organization": organization})
    try:
        await db.trial_team.insert_one({"id": str(uuid.uuid4()), "trial_id": trial["id"], "user_id": person["id"], **row})
        return True
    except DuplicateKeyError:       # theirs from another organization, or added at the same moment
        changed = await db.trial_team.update_one(
            {"trial_id": trial["id"], "user_id": person["id"], "organization": {"$ne": organization}}, {"$set": row})
        return bool(changed.modified_count)


async def tell(db: Any, user_id: str, key: str, title: str, body: str, *, push_body: str, trial_id: Optional[str] = None,
               route: str = "/(app)/clinical/trial-summary", params: Optional[dict] = None, code: str = "S17", **extra: Any) -> None:
    try:
        await notify_service.deliver(db, user_id, code=code, title=title, body=body, push_body=push_body, key=key, route=route,
                                     params=params if params is not None else {"id": trial_id} if trial_id else {},
                                     extra={**({"trial_id": trial_id} if trial_id else {}), **extra})
    except Exception:  # noqa: BLE001 - the team has changed; a notice that fails must not undo it
        _log.exception("A notice about a trial team failed")


def stamp() -> str:
    return datetime.now(timezone.utc).isoformat()[:19]


async def tell_added(db: Any, trial: dict, person: dict, by: dict) -> None:
    label = trial_access.label(trial)
    await tell(db, person["id"], f"S17:team:{trial['id']}:{person['id']}:{stamp()}", f"You are on the team of {label}",
               f"{name_of(by)} added you. " + ("You can add patients now." if person.get("role") in ROLES else "You can open it now."), push_body="You were added to a trial.", trial_id=trial["id"])


async def tell_removed(db: Any, trial: dict, person: dict, by: dict) -> None:
    mine = "/(app)/clinical/my-trials" if person.get("role") in ROLES else "/(app)/sponsor/trials"
    await db.notifications.update_many({"user_id": person["id"], "trial_id": trial["id"], "code": {"$in": ["S17", "S20"]}},
                                       {"$set": {"route": mine, "params": {}, "attention": False}})
    await tell(db, person["id"], f"S17:left-team:{trial['id']}:{person['id']}:{stamp()}",
               f"You are no longer on the team of {trial_access.label(trial)}", f"{name_of(by)} removed you. You can no longer open the trial.",
               push_body="You are no longer on the team of a trial.", route=mine, params={})


async def joined(db: Any, person: dict, invitation: dict) -> List[dict]:
    """A person invited onto trials has their account now: they get each trial their organization still has, and its PIs and
    the administrators hear that they joined. The trials."""
    out, organization = [], trial_access.org_name(person)
    treats = person.get("role") in ROLES
    if not (treats or person.get("role") in trial_access.OWN_TRIALS_ONLY) or not invitation.get("team_trials"):
        return out
    inviter = await db.users.find_one({"id": invitation.get("team_by") or invitation.get("invited_by")}, {"_id": 0, "id": 1, "full_name": 1}) or {}
    colleagues = await staff(db, organization) if treats else []       # a sponsor's new member: only the administrators hear it
    admins = [a["id"] for a in await trial_access.org_admins(db, organization)]
    away = {p["id"] for p in colleagues if p["role"] == "pi" and not at_my_hospitals({**p, "org_admin": False}, trial_access.workplaces(person))}
    for trial in await db.trials.find({"id": {"$in": invitation["team_trials"]}}, {"_id": 0}).to_list(None):
        if trial_access.closed(trial) or await trial_access.is_archived(db, trial["id"], organization) \
                or not await trial_access.has_trial(db, organization, trial):
            continue
        await add(db, trial, person, inviter)
        out.append(trial)
        label = trial_access.label(trial)
        await tell(db, person["id"], f"S17:{invitation['id']}:{trial['id']}", f"You are on the team of {label}",
                   f"You work on it as {WORD[person['role']]}. You can add patients now." if treats else "You can open it now.", push_body="You were added to a trial.", trial_id=trial["id"])
        how = await at_work(db, trial, colleagues)
        pis = [p["id"] for p in colleagues if p["role"] == "pi" and p["id"] in how and p["id"] not in away]
        for who in dict.fromkeys([*pis, *admins, *([invitation["asked_by"]] if invitation.get("asked_by") else [])]):
            if who != person["id"]:
                await tell(db, who, f"S17:joined:{invitation['id']}:{trial['id']}:{who}", "New person on a trial",
                           f"{name_of(person)} joined {label}.", push_body="A new person joined a trial.", trial_id=trial["id"])
    return out


async def listing(db: Any, user: dict, trial: dict, team: List[dict]) -> dict:
    """The team as the caller sees it: ``team`` (whom the trial page lists already) with everyone else of the caller's own
    organization who works on the trial, may only look at it, is invited or was asked for. Each has ``state``: working,
    looking, invited or waiting. For hospital and SMO people only."""
    organization = trial_access.org_name(user)
    if not organization:
        return {"team": team}
    everyone, away = await staff(db, organization), await hidden(db, user)
    how, people = await at_work(db, trial, everyone), {p["id"]: p for p in everyone if p["id"] not in away}
    smo = bool(await trial_access.smo_names(db, [user]))
    manages = bool(user.get("org_admin"))
    added_by = {row["user_id"]: row.get("added_by") for row in await db.trial_team.find({"trial_id": trial["id"]}, {"_id": 0}).to_list(None)}
    own = (await trial_access.added_by(db, trial)).casefold() == organization.casefold()
    archived = await trial_access.is_archived(db, trial["id"], organization)

    def place(sites: List[str]) -> str:
        return ", ".join(sites) if smo else ""

    def row(p: dict, state: str) -> dict:
        return {"id": p["id"], "name": p.get("full_name") or "", "role": p["role"], "organization": organization, "state": state,
                "designation": (p.get("profile") or {}).get("designation") or "", "email": p.get("email") or "", "phone": p.get("phone") or "",
                "hospital": place(trial_access.workplaces(p))}
    out = []
    for person in team:
        if person["id"] in away:
            continue
        p = people.get(person["id"])
        out.append({**person, "state": "working", **({"hospital": place(trial_access.workplaces(p))} if p else {})})
    listed = {p["id"] for p in out}
    out += [row(p, "working") for i, p in people.items() if i in how and i not in listed]
    for p in out:
        kind = how.get(p["id"])
        # Who has patients is refused with the reason, and the administrator can move them from there.
        p["can_remove"] = not archived and p["id"] != user["id"] and (
            manages and kind in ("team", "invited", "patients") or kind == "team" and added_by.get(p["id"]) == user["id"]) \
            and not (own and len(how) == 1)
    looking = {s["user_id"]: s for s in await db.trial_shares.find({"trial_id": trial["id"], "organization": organization}, {"_id": 0}).to_list(None)}
    for i, share in looking.items():
        if i in people and i not in how and i not in {p["id"] for p in out}:
            out.append({**row(people[i], "looking"), "can_remove": not archived and (manages or share.get("shared_by") == user["id"])})
    for inv in await invited(db, organization, {"team_trials": trial["id"]}):
        if at_my_hospitals(user, trial_access.workplaces(inv)):
            out.append({**_guest(inv, "invited", organization), "invitation_id": inv["id"], "hospital": place(trial_access.workplaces(inv)),
                        "can_manage": manages or inv.get("invited_by") == user["id"]})
    for ask in await db.team_requests.find({"org_name": organization, "trial_ids": trial["id"], "status": {"$in": ["waiting", "sending"]}},
                                           {"_id": 0}).sort("created_at", 1).to_list(None):
        if at_my_hospitals(user, trial_access.workplaces(ask)):
            out.append({**_guest(ask, "waiting", organization), "request_id": ask["id"], "hospital": place(trial_access.workplaces(ask)),
                        "can_manage": ask["asked_by"] == user["id"], "can_answer": manages, "problem": ask.get("problem") or ""})
    return {"team": out, **await rights(db, user, trial, how)}


async def rights(db: Any, user: dict, trial: dict, how: Optional[dict] = None) -> dict:
    """May the caller put people on this trial, and can nobody of their organization open it yet. ``how``: at_work, when known."""
    organization = trial_access.org_name(user)
    if not organization or user.get("role") not in trial_access.HOSPITAL_ROLES:
        return {"can_add_people": False, "nobody_yet": False}
    how = await at_work(db, trial, await staff(db, organization)) if how is None else how
    may_add = (user.get("org_admin") or user["id"] in how) and not trial_access.closed(trial) \
        and not await trial_access.is_archived(db, trial["id"], organization) and await trial_access.has_trial(db, organization, trial)
    return {"can_add_people": bool(may_add), "nobody_yet": not how and bool(may_add)}


def _guest(row: dict, state: str, organization: str) -> dict:
    return {"id": f"{state}:{row['id']}", "name": row.get("full_name") or row.get("email") or "", "role": row.get("role") or "",
            "organization": organization, "state": state, "designation": row.get("designation") or "", "email": row.get("email") or "",
            "phone": "", "can_remove": False}


async def invited(db: Any, organization: str, more: Optional[dict] = None, roles: tuple = ROLES) -> List[dict]:
    """The PIs and CRCs (or people of other ``roles``) this organization invited who have not joined yet. An expired one stays: it can be sent again."""
    return await db.invitations.find({"org": organization, "role": {"$in": list(roles)}, "status": {"$in": ["pending", "accepting"]},
                                      "creates_organization": {"$ne": True}, **(more or {})}, {"_id": 0}).sort("created_at", 1).to_list(None)


async def move_place(db: Any, trial: dict, member: dict, to: Optional[dict], by: dict, write_audit: Any) -> None:
    """The hand-over sheet: ``to`` takes the place of somebody who leaves; nobody means that the place ends."""
    if to:
        if await add(db, trial, to, by):
            await tell_added(db, trial, to, by)
    await db.trial_team.delete_many({"trial_id": trial["id"], "user_id": member["id"]})
    await write_audit(by, "trial.team_remove", f"{name_of(member)} left the team of {trial_access.label(trial)}"
                      + (f", {name_of(to)} took the place" if to else ""), target_id=member["id"], trial_id=trial["id"])


async def places(db: Any, member: dict) -> List[dict]:
    """The running trials in which somebody who leaves holds a place that would be lost: a row of their own, or a trial they
    added on which nobody else of the organization works."""
    organization = trial_access.org_name(member)
    if not organization or member.get("role") not in ROLES or not member.get("id"):
        return []
    rows = await db.trial_team.distinct("trial_id", {"user_id": member["id"], "organization": organization})
    archived, out = await trial_access.archived_trials(db, member), []
    others = [p for p in await staff(db, organization) if p["id"] != member["id"]]
    for trial in await db.trials.find({"$or": [{"id": {"$in": rows}}, {"created_by": member["id"]}], "id": {"$nin": archived}}, {"_id": 0}).to_list(None):
        if trial_access.closed(trial):
            continue
        if trial["id"] in rows and await trial_access.has_trial(db, organization, trial) or \
                trial["id"] not in rows and not await at_work(db, trial, others):
            out.append(trial)
    return out


async def attention(db: Any, user: dict) -> List[dict]:
    """The requests an administrator has to answer, for Needs attention."""
    if not user.get("org_admin") or user.get("role") not in trial_access.HOSPITAL_ROLES:
        return []
    asks = await db.team_requests.find({"org_name": trial_access.org_name(user), "status": "waiting"}, {"_id": 0}).sort("created_at", 1).to_list(200)
    names = {t["id"]: trial_access.label(t) for t in await db.trials.find(
        {"id": {"$in": [i for a in asks for i in a["trial_ids"]]}}, {"_id": 0, "id": 1, "protocol_id": 1, "title": 1}).to_list(None)}
    return [{"id": a["id"], "type": "team_request", "title": f"{a['asked_by_name']} wants to invite {a['full_name'] or a['email']}",
             "subtitle": f"{WORD[a['role']]}, for {joined_words([names[i] for i in a['trial_ids'] if i in names])}",
             "email": a["email"], "problem": a.get("problem") or "", "request_id": a["id"],
             "name": a["full_name"] or a["email"], "asker": a["asked_by_name"]} for a in asks]
