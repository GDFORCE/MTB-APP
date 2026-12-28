"""Who takes over from a PI or CRC (2026-12-25; per hospital, per patient and with the PI's trials since 2026-12-28, owner).

One sheet of the app (``src/features/org-admin/HandoverSheet.tsx``) and this module do all of it: somebody is deactivated or
removed, some of their patients move, patients without a coordinator get one, an administrator leaves after handing over
their work. ``plan`` groups the patients and the waiting patient invitations by the hospital that treats them
(``trial_access.hospital_of``; outside an SMO there is one group) and names who works there; the app sends one choice for
each group. ``settle`` checks every choice again and refuses all of them when one does not fit; ``carry_out`` then saves."""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, List, Optional

from fastapi import HTTPException
from pydantic import BaseModel, Field

import audit_trail
import notify_service
import trial_access
import trial_team

FIELD = {"pi": "pi_id", "crc": "crc_id"}
WORD = {"pi": "PI", "crc": "CRC"}
ONE = {"pi": "PI", "crc": "coordinator"}
CLOSED = ("Suspended", "Deactivated", "Removed", "Inactive", "suspended", "deactivated", "removed", "inactive")
UNCLEAR = "?"                      # the group of patients whose PI and CRC share no one hospital
CHANGED = "Something changed here meanwhile. Close this and look again."


class Choice(BaseModel):
    """What the administrator chose for one group. The ids are those the sheet showed or ticked."""
    group: str = ""
    to: Optional[str] = None
    patients: Optional[List[str]] = Field(default=None, max_length=5000)
    waiting: Optional[List[str]] = Field(default=None, max_length=5000)


class HandoverIn(BaseModel):
    choices: Optional[List[Choice]] = Field(default=None, max_length=200)
    successor_id: Optional[str] = None      # app versions before 2026-12-28: one person for everything
    reason: Optional[str] = Field(default=None, max_length=1000)        # why somebody is deactivated or removed (access_review.why)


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


def nobody(org: dict) -> dict:
    """Stands for the coordinator that some patients of this organization do not have."""
    return {"id": None, "role": "crc", "organization": org["name"]}


async def _held(db: Any, member: dict) -> tuple:
    """(patients, waiting invitations) of this person; for ``nobody`` those of the organization's PIs without a CRC, still
    in the study, in trials the organization has not archived."""
    if member.get("role") not in FIELD:
        return [], []
    _, patients, waiting = _of(member)
    if not member["id"]:
        pis = await db.users.distinct("id", {"organization": trial_access.org_name(member), "role": "pi"})
        archived = await trial_access.archived_trials(db, member)
        patients = {"crc_id": {"$in": [None, ""]}, "pi_id": {"$in": pis}, "trial_id": {"$nin": archived}, "brief.record.left": None,
                    "status": {"$nin": ["completed", "withdrawn", "dropout", "screen_fail", "terminated", "ended"]}}
        waiting = {"role": "patient", "status": "pending", "patient_data.crc_id": {"$in": [None, ""]}, "patient_data.pi_id": {"$in": pis},
                   "trial_id": {"$nin": archived}, "expires_at": {"$gt": datetime.now(timezone.utc)}}
    shown = {"_id": 0, "id": 1, "user_id": 1, "email": 1, "pi_id": 1, "crc_id": 1, "trial_id": 1, "subject_id": 1}
    return (await db.patients.find(patients, shown).sort("subject_id", 1).to_list(None),
            await db.invitations.find(waiting, {"_id": 0}).to_list(None))


async def _given_trials(db: Any, member: dict) -> List[dict]:
    """The trials another organization gave this PI: {trial, from, sites}. Not those that have ended."""
    sites = await db.org_sites.find({"$or": [{"user_id": member["id"]}, {"trial_pis.user_id": member["id"]}]}, {"_id": 0}).to_list(None)
    at: dict = {}
    for site in sites:
        for t in site.get("trial_ids") or []:
            if trial_access.site_pi(site, t).get("user_id") == member["id"]:
                at.setdefault(t, []).append(site)
    invited = await db.invitations.distinct("trial_id", {"role": "pi", "status": "accepted", "accepted_user_id": member["id"]})
    trials = [t for t in await db.trials.find({"id": {"$in": list(set(at) | set(invited) - {None, ""})}}, {"_id": 0}).to_list(None)
              if not trial_access.closed(t)]
    owners = await trial_access.owner_orgs(db, trials)
    return [{"trial": t, "from": (owners[t["id"]] or {}).get("name") or "", "sites": at.get(t["id"], [])} for t in trials
            if (owners[t["id"]] or {}).get("name") not in (None, trial_access.org_name(member))]


async def _groups(db: Any, member: dict, leaving: bool, at: Optional[List[str]] = None) -> List[dict]:
    """[{key, patients, waiting, trials, people}]: one for each hospital, the unclear ones last. ``at``: the person stays, but
    stops working at these hospitals of the SMO; only those with patients or waiting invitations are asked about."""
    org = trial_access.org_name(member)
    patients, waiting = await _held(db, member)
    given = await _given_trials(db, member) if leaving and member.get("role") == "pi" and member["id"] else []
    if leaving and member.get("id") and at is None:            # their places on trial teams, for CRCs too (2026-12-28, owner)
        have = {row["trial"]["id"] for row in given}
        given += [{"trial": t, "from": "", "sites": [], "team": True} for t in await trial_team.places(db, member) if t["id"] not in have]
    if not (patients or waiting or given):
        return []
    smos = await trial_access.smo_names(db, [member])
    asked = [*patients, *(trial_access.invited_patient(i) for i in waiting)]
    staff = {u["id"]: u for u in await db.users.find(
        {"id": {"$in": list({p.get(k) for p in asked for k in ("pi_id", "crc_id")} - {None, ""})}},
        {"_id": 0, "id": 1, "organization": 1, "site": 1, "sites": 1}).to_list(None)}

    def place(p: dict) -> str:
        return (trial_access.hospital_of(staff.get(p.get("pi_id")) or {}, staff.get(p.get("crc_id")) or {}, smos) or UNCLEAR) if smos else ""
    out: dict = {}

    def group(key: str) -> dict:
        return out.setdefault(key, {"key": key, "patients": [], "waiting": [], "trials": []})
    for p in patients:
        group(place(p))["patients"].append(p)
    for i in waiting:
        group(place(trial_access.invited_patient(i)))["waiting"].append(i)
    mine = trial_access.workplaces(member)
    for row in given:
        here = {place(p) for p in asked if p.get("trial_id") == row["trial"]["id"]}
        names = {n for n in mine for site in row["sites"] if n.casefold() == (site.get("name") or "").strip().casefold()}
        # With patients the trial follows them; without, it belongs to the hospital the sponsor named.
        key = "" if not smos else next(iter(here)) if len(here) == 1 else next(iter(names)) if len(names) == 1 \
            else mine[0] if len(mine) == 1 else UNCLEAR
        group(key)["trials"].append({**row, "empty": not here})
    able = [r for r in await db.users.find(
        {"role": member["role"], "organization": org, "id": {"$ne": member["id"]}, "status": {"$nin": list(CLOSED)}},
        {"_id": 0, "id": 1, "full_name": 1, "email": 1, "phone": 1, "site": 1, "sites": 1, "profile.department": 1, "created_at": 1}
        ).sort("created_at", 1).to_list(5000)] if org else []
    for key, g in out.items():
        works = {key} if key not in ("", UNCLEAR) else set(mine)
        g["able"] = able
        g["people"] = [r for r in able if not smos or not works or works & set(trial_access.workplaces(r))]
    return sorted((g for g in out.values() if at is None or g["key"] in at and (g["patients"] or g["waiting"])),
                  key=lambda g: (g["key"] == UNCLEAR, g["key"]))


async def plan(db: Any, member: dict, leaving: bool, at: Optional[List[str]] = None) -> dict:
    """What the sheet shows. Patients by subject number only: an administrator is not their study team."""
    trials = {}
    groups = await _groups(db, member, leaving, at)
    ids = list({i.get("trial_id") for g in groups for i in g["waiting"]})
    if ids:
        trials = {t["id"]: trial_access.label(t) for t in await db.trials.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "protocol_id": 1, "title": 1}).to_list(None)}
    return {
        "role": member.get("role"), "patients": sum(len(g["patients"]) for g in groups), "waiting": sum(len(g["waiting"]) for g in groups),
        "groups": [{
            "key": g["key"], "hospital": "" if g["key"] == UNCLEAR else g["key"], "unclear": g["key"] == UNCLEAR,
            "patients": [{"id": p["id"], "number": audit_trail.patient_number(p)} for p in g["patients"]],
            "waiting": [{"id": i["id"], "number": (i.get("patient_data") or {}).get("subject_id") or trials.get(i.get("trial_id")) or ""} for i in g["waiting"]],
            "trials": [{"id": r["trial"]["id"], "label": trial_access.label(r["trial"]), "from": r["from"], **({"team": True} if r.get("team") else {})} for r in g["trials"] if r["empty"]],
            "people": [{"id": r["id"], "name": _name(r), "site": r.get("site") or ""} for r in g["people"]],
            # Nobody else works there: colleagues of the SMO's other hospitals, who could be given this one too.
            "elsewhere": [{"id": r["id"], "name": _name(r), "site": r.get("site") or "", "sites": trial_access.workplaces(r)} for r in g["able"]]
            if not g["people"] and g["key"] not in ("", UNCLEAR) else []} for g in groups]}


def _name(person: dict) -> str:
    return person.get("full_name") or person.get("email") or "This person"


def _at(group: dict) -> str:
    return f" at {group['key']}" if group["key"] not in ("", UNCLEAR) else ""


async def settle(db: Any, member: dict, asked: HandoverIn, leaving: bool, at: Optional[List[str]] = None) -> List[dict]:
    """The groups with ``to`` and exactly what goes there. Refuses with plain words, before anything is saved: nobody
    chosen, somebody who does not work there, a patient of somebody else, or a sheet that is out of date."""
    groups, one = await _groups(db, member, leaving, at), ONE.get(member.get("role"), "")
    if asked.choices is None:
        chosen = {g["key"]: Choice(group=g["key"], to=asked.successor_id) for g in groups}
    else:
        chosen = {c.group: c for c in asked.choices}
    if set(chosen) - {g["key"] for g in groups}:
        raise HTTPException(409, CHANGED)
    out = []
    for g in groups:
        c = chosen.get(g["key"])
        held = {"patients": {p["id"] for p in g["patients"]}, "waiting": {i["id"] for i in g["waiting"]}}
        said = {k: set(getattr(c, k)) if c and getattr(c, k) is not None else None for k in held}
        if leaving:
            if any(said[k] is not None and said[k] != held[k] for k in held):
                raise HTTPException(409, CHANGED)
            picked = held
        else:
            picked = {k: (set() if not c or asked.choices is not None and said[k] is None else held[k] if said[k] is None else said[k]) for k in held}
            if any(picked[k] - held[k] for k in held):
                raise HTTPException(409, CHANGED)
            if not picked["patients"] and not picked["waiting"]:
                continue
        to = next((r for r in g["people"] if c and r["id"] == c.to), None)
        if not to:
            what = _what({k: len(picked[k]) for k in picked}) or _trials([r for r in g["trials"] if r["empty"]])
            if not g["people"]:
                if member["role"] == "crc" and leaving:         # the PI looks after them alone until one joins
                    out.append({**g, "to": None})
                    continue
                if leaving and not g["patients"] and not g["waiting"] and all(r.get("team") for r in g["trials"]):
                    out.append({**g, "to": None})               # only places on a team, and nobody to give them to
                    continue
                raise HTTPException(409, f"There is no other {one}{_at(g)} to take over {what}. Invite one first.")
            raise HTTPException(409, f"Choose the {one} who takes over {what}{_at(g)}.")
        out.append({**g, "to": to, "patients": [p for p in g["patients"] if p["id"] in picked["patients"]],
                    "waiting": [i for i in g["waiting"] if i["id"] in picked["waiting"]], "trials": g["trials"] if leaving else []})
    if not leaving and not out and groups:
        raise HTTPException(409, "Choose the patients to move.")
    return out


async def still_fits(db: Any, member: dict, choices: List[dict]) -> tuple:
    """(settled, what is left in words) on the day an ownership transfer is accepted: only where the person chosen then
    still works at that hospital. Whoever came to that hospital since goes along."""
    chosen = {c["group"]: c.get("to") for c in choices}
    out, left = [], {"patients": 0, "waiting": 0}
    for g in await _groups(db, member, True):
        to = next((r for r in g["people"] if r["id"] == chosen.get(g["key"])), None)
        if to or (member["role"] == "crc" and not g["people"] and not chosen.get(g["key"])):
            out.append({**g, "to": to})
        else:
            left = {k: left[k] + len(g[k]) for k in left}
    return out, _what(left)


async def move(db: Any, member: dict, asked: HandoverIn, actor: dict, write_audit: Any, *, leaving: bool) -> dict:
    return await carry_out(db, member, await settle(db, member, asked, leaving), actor, write_audit)


async def carry_out(db: Any, member: dict, settled: List[dict], actor: dict, write_audit: Any) -> dict:
    """{moved, to, given}: ``given`` is one entry for each person who took something over."""
    if not settled:
        return {"moved": 0, "to": "", "given": []}
    word, name = WORD[member["role"]], _name(member) if member["id"] else "nobody"
    field, whose, _ = _of(member) if member["id"] else ("crc_id", {"crc_id": {"$in": [None, ""]}}, None)
    moved, new, shares = [], {}, {}
    for g in settled:
        to = g["to"]
        await db.patients.update_many({"id": {"$in": [p["id"] for p in g["patients"]]}, **whose}, {"$set": {field: to and to["id"]}})
        await db.invitations.update_many({"id": {"$in": [i["id"] for i in g["waiting"]]}, "status": "pending"},
                                         {"$set": {f"patient_data.{field}": to and to["id"]}})
        moved += g["patients"]
        new.update({p["id"]: to for p in g["patients"]})
        for p in g["patients"]:
            await write_audit(actor, "patient.staff_change", f"{word} changed from {name} to {_name(to) if to else 'nobody yet'}",
                              target_id=p["id"], patient_id=p["id"], trial_id=p.get("trial_id"),
                              diff=[{"what": word, "from": name if member["id"] else "Nobody", "to": _name(to) if to else "Nobody yet"}])
        if to:
            share = shares.setdefault(to["id"], {"person": to, "patients": [], "waiting": 0, "trials": []})
            share["patients"] += g["patients"]
            share["waiting"] += len(g["waiting"])
            for row in g["trials"]:
                if row.get("team"):
                    await trial_team.move_place(db, row["trial"], member, to, actor, write_audit)
                else:
                    await _give_trial(db, member, to, row, actor, write_audit)
                share["trials"] += [trial_access.label(row["trial"])] if row["empty"] else []
        else:
            for row in g["trials"]:
                await trial_team.move_place(db, row["trial"], member, None, actor, write_audit)
    if member["id"]:
        await _move_chats(db, member, new, moved)
    for share in shares.values():
        await _tell(db, member, share, word)
    given = [{"to": _name(s["person"]), "patients": len(s["patients"]), "waiting": s["waiting"], "trials": s["trials"]} for s in shares.values()]
    return {"moved": len(moved), "to": ", ".join(g["to"] for g in given), "given": given}


async def _give_trial(db: Any, member: dict, to: dict, row: dict, actor: dict, write_audit: Any) -> None:
    """``to`` becomes the PI of the hospital in a trial another organization gave ``member``, the way Change PI does it:
    named on the site, may open the trial, and the sponsor's or CRO's administrators are told."""
    trial, now = row["trial"], datetime.now(timezone.utc)
    pi = {"user_id": to["id"], "pi_name": _name(to), "pi_email": to.get("email") or "", "pi_phone": to.get("phone") or "",
          "department": (to.get("profile") or {}).get("department") or ""}
    was = {"trial_id": trial["id"], "role": "pi", "status": "accepted", "accepted_user_id": member["id"]}
    old = await db.invitations.find_one(was, {"_id": 0}) or {}
    hospital = (row["sites"][0].get("name") if row["sites"] else "") or old.get("org") or trial_access.org_name(member)
    if not await db.invitations.find_one({**was, "accepted_user_id": to["id"]}, {"_id": 1}):
        await db.invitations.insert_one({
            "id": str(uuid.uuid4()), "token": uuid.uuid4().hex, "email": pi["pi_email"], "phone": pi["pi_phone"], "full_name": pi["pi_name"],
            "role": "pi", "trial_id": trial["id"], "invited_by": old.get("invited_by") or actor["id"], "org": hospital, "organization": hospital,
            "inviter_name": old.get("inviter_name") or "", "inviter_organization": old.get("inviter_organization") or row["from"],
            "status": "accepted", "accepted_user_id": to["id"], "accepted_at": now, "created_at": now, "expires_at": now + timedelta(days=7),
            "resend_count": 0})
    await db.invitations.update_many(was, {"$set": {"status": "cancelled", "cancelled_at": now, "cancel_reason": "handed over to a colleague"}})
    for site in row["sites"]:
        await db.org_sites.update_one({"id": site["id"]}, {"$set": {
            **trial_access.with_trial_pi(await db.org_sites.find_one({"id": site["id"]}, {"_id": 0}) or site, trial["id"], pi), "updated_at": now}})
        await write_audit(actor, "trial.site_pi_change", f"PI of {site.get('name')} in {trial_access.label(trial)} changed",
                          target_id=site["id"], trial_id=trial["id"], org_id=site.get("org_id"),
                          diff=[{"what": "PI", "from": _name(member), "to": pi["pi_name"]}])
    organizations = await db.organizations.distinct("name", {"id": {"$in": [s.get("org_id") for s in row["sites"]]}}) \
        or [old.get("inviter_organization") or row["from"]]
    try:
        await notify_service.deliver(
            db, to["id"], code="S17", title="Added to trial", body=f"You are now the PI of {trial_access.label(trial)} at {hospital}.",
            push_body="You were added to a trial.", key=f"S17:handover:{trial['id']}:{to['id']}:{now.isoformat()[:16]}", route="/(app)/clinical/my-trials")
        for admin in await db.users.find({"organization": {"$in": organizations}, "org_admin": True, "role": {"$in": ["sponsor", "cro"]},
                                          "status": {"$nin": list(CLOSED)}}, {"_id": 0, "id": 1}).to_list(None):
            await notify_service.deliver(
                db, admin["id"], code="S25", title="New PI at a hospital",
                body=f"{pi['pi_name']} is now the PI of {trial_access.label(trial)} at {hospital}. {_name(member)} no longer works there.",
                push_body="A hospital has a new PI.", key=f"S25:handover:{trial['id']}:{to['id']}:{now.isoformat()[:16]}",
                route="/(app)/sponsor/sites", params={"siteId": row["sites"][0]["id"]} if row["sites"] else {})
    except Exception:  # noqa: BLE001 - the trial is handed over; a notice that fails must not undo it
        logging.getLogger(__name__).exception("Notices about a trial handed over failed")


async def _move_chats(db: Any, member: dict, new: dict, moved: List[dict]) -> None:
    """In the groups with these patients whoever now looks after each takes the member's place (2026-12-27); the member
    stays while another of the group's patients is still theirs. A CRC nobody takes over from leaves their place to the
    patient's PI when the group would have no study staff. The private chats close by themselves:
    ``server._moved_patient_chat``."""
    unlinked = [p["email"] for p in moved if p.get("email") and not p.get("user_id")]
    of = {p["user_id"]: p for p in moved if p.get("user_id")}
    for row in await db.users.find({"role": "patient", "email": {"$in": unlinked}}, {"_id": 0, "id": 1, "email": 1}).to_list(None):
        of[row["id"]] = next(p for p in moved if p.get("email") == row["email"])
    for conv in await db.conversations.find({"is_group": True, "$and": [
            {"participant_ids": member["id"]}, {"participant_ids": {"$in": list(of)}}]}, {"_id": 0}).to_list(None):
        others = [i for i in conv["participant_ids"] if i != member["id"]]
        here = [of[i] for i in others if i in of]
        staff = await db.users.distinct("id", {"id": {"$in": others}, "role": {"$ne": "patient"}})
        come = list(dict.fromkeys(new[p["id"]]["id"] for p in here if new.get(p["id"])))
        if not come and not staff:
            come = [next((p.get("pi_id") for p in here if p.get("pi_id")), None)]
        come = [i for i in come if i]
        if come:
            await db.conversations.update_one({"id": conv["id"]}, {
                "$addToSet": {"participant_ids": {"$each": come}}, "$pull": {"removed_ids": {"$in": come}}})
        rest = await db.users.distinct("email", {"id": {"$in": [i for i in others if i not in of]}, "role": "patient"})
        if await db.patients.find_one({FIELD[member["role"]]: member["id"], "$or": [
                {"user_id": {"$in": [i for i in others if i not in of]}}, {"email": {"$in": [e for e in rest if e]}}]}, {"_id": 1}):
            continue
        change: dict = {"updated_at": datetime.now(timezone.utc)}
        if conv.get("created_by") == member["id"]:
            change["created_by"] = next(iter(come), None) or next(iter(staff), None)
        # The old link stops working too, or it would let the member back in.
        await db.conversations.update_one({"id": conv["id"]}, {
            "$pull": {"participant_ids": member["id"]}, "$addToSet": {"removed_ids": member["id"]},
            "$set": change, "$unset": {"invite_token": ""}})
        await db.conversation_links.delete_many({"conversation_id": conv["id"]})


def _what(n: dict) -> str:
    parts = [f"{n[key]} {one if n[key] == 1 else many}" for key, one, many in (
        ("patients", "patient", "patients"), ("waiting", "waiting invitation", "waiting invitations")) if n[key]]
    return " and ".join(parts)


def _trials(rows: List[dict]) -> str:
    return f"{len(rows)} trial{'' if len(rows) == 1 else 's'}"


async def _tell(db: Any, member: dict, share: dict, word: str) -> None:
    """Each new person hears of their own patients, each patient of their own new contact."""
    to, moved = share["person"], share["patients"]
    what = _what({"patients": len(moved), "waiting": share["waiting"]})
    if not what:
        return                              # only trials: told by ``_give_trial``
    stamp = f"{member['id'] or 'nobody'}:{to['id']}:{datetime.now(timezone.utc).isoformat()[:16]}"
    try:
        await notify_service.deliver(
            db, to["id"], code="S8", title="Patients given to you",
            body=f"You now look after {what}{' of ' + _name(member) if member['id'] else ''}.",
            push_body=f"You now look after {what}.", key=f"S8:handover:{stamp}", route="/(app)/clinical/patients")
        for p in moved:
            await notify_service.deliver(
                db, p.get("user_id"), code="P1", title="Your study contact has changed",
                body=f"{_name(to)} is now your {'study doctor' if word == 'PI' else 'study coordinator'}. "
                     "You can write to them in Messages.",
                push_body="Your study contact has changed.", key=f"P1:contact:{p['id']}:{stamp}",
                route="/(app)/chat", params={"patient": p["id"]})
    except Exception:  # noqa: BLE001 - the patients are moved; a notice that fails must not undo it
        logging.getLogger(__name__).exception("Notices about moved patients failed")
