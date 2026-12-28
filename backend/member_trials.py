"""Which trials a member of a sponsor works on (owner, 2026-12-28: "member only sees his trials, admin sees all").

The administrator of a sponsor opens every trial of the company. Everybody else opens only the trials they added
themselves and those the administrator gave them, and every number they see is of those trials. A given trial is a row in
``trial_team``, as for a hospital's people; somebody who has not joined yet has it on the invitation (``team_trials``).
Only the administrator gives and takes. ``trial_access.limited`` says whom this is about: people of a CRO still see
everything of the CRO. The routes are those of the trial team (``trial_team_routes.py``), which ask here for a sponsor."""
from __future__ import annotations

from typing import Any, List

from fastapi import HTTPException

import trial_access
import trial_team

ROLES = trial_access.OWN_TRIALS_ONLY


async def members(db: Any, organization: str) -> List[dict]:
    """The people of the sponsor to whom a trial has to be given: its administrators see every trial anyway."""
    return await db.users.find({"organization": organization, "role": {"$in": list(ROLES)}, "org_admin": {"$ne": True},
                                "status": {"$nin": list(trial_access.INACTIVE)}}, trial_team.SHOWN).sort("full_name", 1).to_list(None) if organization else []


async def at_work(db: Any, trial: dict, people: List[dict], organization: str) -> dict:
    """{person id: added or team}: who added the trial, and to whom it was given."""
    rows = await db.trial_team.distinct("user_id", {"trial_id": trial["id"], "organization": organization})
    return {p["id"]: "added" if p["id"] == trial.get("created_by") else "team" for p in people if p["id"] in rows or p["id"] == trial.get("created_by")}


async def may_give(db: Any, user: dict, trial: dict) -> bool:
    """The administrator, on a running trial of the own company."""
    organization = trial_access.org_name(user)
    own = trial_access.is_sponsor(organization, trial) or (await trial_access.added_by(db, trial)).casefold() == organization.casefold()
    return bool(user.get("role") in ROLES and user.get("org_admin") and organization and own and not trial_access.closed(trial)
                and not await trial_access.is_archived(db, trial["id"], organization))


async def listing(db: Any, user: dict, trial: dict, team: List[dict]) -> List[dict]:
    """``team`` with every member who works on the trial and everyone invited onto it, as the page draws them."""
    organization, gives = trial_access.org_name(user), await may_give(db, user, trial)
    people = await members(db, organization)
    how, listed = await at_work(db, trial, people, organization), {person["id"]: person for person in team}
    out = list(team)
    for p in people:
        if p["id"] not in how:
            continue
        row = listed.get(p["id"]) or {
            "id": p["id"], "name": trial_team.name_of(p), "role": p["role"], "organization": organization,
            "designation": (p.get("profile") or {}).get("designation") or "", "email": p.get("email") or "", "phone": p.get("phone") or ""}
        row.update(state="working", can_remove=gives and how[p["id"]] == "team")
        if p["id"] not in listed:
            out.append(row)
    for inv in await trial_team.invited(db, organization, {"team_trials": trial["id"]}, ROLES):
        out.append({**trial_team._guest(inv, "invited", organization), "invitation_id": inv["id"], "can_manage": bool(user.get("org_admin"))})
    return out


async def allowed(db: Any, user: dict, trial: dict) -> None:
    """Refuses who may not give or take this trial, and says why."""
    if not user.get("org_admin"):
        raise HTTPException(403, "Only your administrator chooses who works on a trial")
    if trial_access.closed(trial):
        raise HTTPException(409, f"This trial is {trial_access.closed(trial)}. Nobody can be added to it.")
    if await trial_access.is_archived(db, trial["id"], trial_access.org_name(user)):
        raise HTTPException(409, "Your organization archived this trial. Bring it back to change its team.")
    if not await may_give(db, user, trial):
        raise HTTPException(403, "Your organization does not work on this trial")


async def candidates(db: Any, user: dict, trial: dict, pending: Any) -> dict:
    """Who can still be given this trial, in the shape of ``trial_team_routes._candidates``. ``pending``: whether an
    invitation can still be used."""
    organization = trial_access.org_name(user)
    everyone = await members(db, organization)
    how = await at_work(db, trial, everyone, organization)
    row = lambda p, invited: {"id": p["id"], "name": trial_team.name_of(p), "role": p["role"], "hospitals": [], "invited": invited}
    people = [row(p, False) for p in everyone if p["id"] not in how]
    people += [row(i, True) for i in await trial_team.invited(db, organization, None, ROLES)
               if pending(i) and not i.get("grants_org_admin") and trial["id"] not in (i.get("team_trials") or [])]
    return {"organization": organization, "smo": False, "people": people, "nobody_works_here": not everyone and not people, "hospitals": [],
            "invite": "send", "administrator": user.get("full_name") or ""}


async def pick(db: Any, user: dict, trial: dict, people: List[str], invitations: List[str], pending: Any) -> tuple:
    """(people, invitations) that were ticked, each checked again. Whoever has the trial by now is left out."""
    organization = trial_access.org_name(user)
    everyone = {p["id"]: p for p in await members(db, organization)}
    waiting = {i["id"]: i for i in await trial_team.invited(db, organization, None, ROLES) if pending(i)}
    if any(i not in everyone for i in people):
        raise HTTPException(403, "Choose members of your own organization")
    if any(i not in waiting for i in invitations):
        raise HTTPException(409, "One of the invitations was used or cancelled meanwhile. Look again.")
    how = await at_work(db, trial, list(everyone.values()), organization)
    return [everyone[i] for i in dict.fromkeys(people) if i not in how], [waiting[i] for i in dict.fromkeys(invitations)]


async def take(db: Any, user: dict, trial: dict, person_id: str, write_audit: Any) -> None:
    organization, label = trial_access.org_name(user), trial_access.label(trial)
    person = next((p for p in await members(db, organization) if p["id"] == person_id), None)
    how = (await at_work(db, trial, [person], organization)).get(person_id) if person else None
    if not how:
        raise HTTPException(404, "This person is not on the team")
    if how == "added":
        raise HTTPException(409, f"{trial_team.name_of(person)} added this trial and stays on its team.")
    await db.trial_team.delete_many({"trial_id": trial["id"], "user_id": person_id})
    await write_audit(user, "trial.team_remove", f"{trial_team.name_of(person)} was taken off the team of {label}", target_id=person_id, trial_id=trial["id"])
    await trial_team.tell_removed(db, trial, person, user)
