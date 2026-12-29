"""Who sees a file of a trial (owner, 2026-12-28). Hospitals in one trial never see each other's files.

* the protocol and the files of the trial's sponsor or CRO: everyone who may open the trial;
* a hospital's or SMO's file: that organization and the trial's sponsor and CRO. Inside an SMO, PIs and CRCs see the files
  of the hospitals they work at and of the SMO's office; its administrator and office see all of them. The same in a trial a hospital added itself;
* an organization or person who may only look at the trial: the protocol and the sponsor's files;
* an MTB administrator: every file.

``visible`` is the one place with this rule; every list, count and download of a trial's files asks it. The uploader's
organization is kept on the file (``uploader``), so it does not change when that person moves or leaves. Files from before
that carry none: it is worked out from the uploader's account, and nothing is stored for them.
"""
from __future__ import annotations

import re
from typing import Any, List, Optional

import trial_access

EVERYONE, OWN, OTHER = "everyone", "own", "hospital"
INTERNAL = ("key", "owner_id", "uploader", "sha256")


async def uploader(db: Any, person: dict) -> dict:
    """Whose file this is, kept on the file when it is uploaded."""
    name = trial_access.org_name(person)
    org = await db.organizations.find_one({"name": name}, {"_id": 0, "id": 1, "type": 1}) if name else None
    office = person.get("role") == "admin" or person.get("role") in ("sponsor", "cro") or (org or {}).get("type") in ("sponsor", "cro")
    return {"org": name, "org_id": (org or {}).get("id"), "side": "sponsor" if office else "hospital",
            "sites": trial_access.workplaces(person) if (org or {}).get("type") == "smo" else []}


async def _uploaders(db: Any, rows: List[dict]) -> dict:
    """{file id: whose it is}; None when the uploader of an older file, or their organization, is not known any more."""
    old = [r for r in rows if not r.get("uploader")]
    people = {p["id"]: p for p in await db.users.find({"id": {"$in": list({r.get("owner_id") for r in old})}}, {
        "_id": 0, "id": 1, "role": 1, "organization": 1, "site": 1, "sites": 1}).to_list(None)} if old else {}
    known = {uid: await uploader(db, p) for uid, p in people.items() if p.get("role") == "admin" or trial_access.org_name(p)}
    return {r["id"]: r.get("uploader") or known.get(r.get("owner_id")) for r in rows}


async def _old_protocol(db: Any, trial: dict) -> Optional[str]:
    """The protocol of a trial from before protocols were marked: the file "Download Protocol" always took, when the
    organization that added the trial uploaded it. Another hospital's file may only be called like one."""
    if await db.files.find_one({"scope.type": "trial", "scope.id": trial["id"], "kind": "protocol"}, {"_id": 1}):
        return None
    rows = await db.files.find({"scope.type": "trial", "scope.id": trial["id"], "uploader": None, "content_type": "application/pdf",
                                "name": re.compile("protocol", re.I)}, {"_id": 0}).sort("created_at", -1).to_list(None)
    added = (await trial_access.added_by(db, trial)).casefold() if rows else ""
    whose = await _uploaders(db, rows)
    return next((r["id"] for r in rows if added and ((whose[r["id"]] or {}).get("org") or "").casefold() == added), None)


async def visible(db: Any, user: dict, trial: dict, rows: List[dict], *, works: bool) -> List[dict]:
    """The files of ``rows`` this person sees, each with ``audience``: "everyone", "own" or, for a sponsor, CRO or MTB
    administrator, "hospital" with ``from_org``. ``works``: ``server._can_work_on_trial``. The caller has checked that the
    person may open the trial."""
    if not rows:
        return []
    whose, me = await _uploaders(db, rows), await uploader(db, user)
    sees_all = user.get("role") == "admin" or (me["side"] == "sponsor" and works)
    old_protocol = await _old_protocol(db, trial) if any(not r.get("uploader") and r.get("kind") != "protocol" for r in rows) else None
    # A PI or CRC a colleague only shared the trial with looks at it; people whose organization works on it see its files.
    of_org = works or bool(user.get("org_admin")) or user.get("role") in ("smo", "site")
    every_site = bool(user.get("org_admin")) or user.get("role") not in ("pi", "crc")
    out = []
    for row in rows:
        by = whose[row["id"]]
        same = bool(by and me["org"]) and (by["org_id"] == me["org_id"] if by["org_id"] and me["org_id"]
                                           else by["org"].casefold() == me["org"].casefold())
        if row.get("kind") == "protocol" or row["id"] == old_protocol or (by and by["side"] == "sponsor"):
            said = {"audience": EVERYONE}
        elif sees_all:
            said = {"audience": OTHER, "from_org": (by or {}).get("org") or ""}
        elif by is None:
            said = {"audience": OWN} if row.get("owner_id") == user["id"] else None
        else:
            # A file of the SMO's own office is for all its hospitals, as the page says when it is uploaded (2026-12-29).
            here = every_site or not by["sites"] or bool(set(by["sites"]) & set(me["sites"]))
            said = {"audience": OWN} if same and of_org and (here or row.get("owner_id") == user["id"]) else None
        if said:
            out.append({**{k: v for k, v in row.items() if k not in INTERNAL}, **said})
    return out


async def is_protocol(db: Any, trial: dict, row: dict) -> bool:
    """The protocol the schedule was made from: nobody can remove it."""
    return row.get("kind") == "protocol" or row["id"] == await _old_protocol(db, trial)


async def removable(db: Any, user: dict, trial: dict, rows: List[dict]) -> set:
    """The ids of ``rows`` this person may take out of the trial (owner, 2026-12-28): their own files, and for the
    organization that added the trial every file. Ask it only for files they can see, and who works on the trial."""
    if user.get("role") != "admin" and await trial_access.is_archived(db, trial["id"], trial_access.org_name(user)):
        return set()
    owner = await trial_access.may_change_protocol(db, user, trial)
    old = await _old_protocol(db, trial) if rows else None
    return {r["id"] for r in rows if (owner or r.get("owner_id") == user["id"]) and r.get("kind") != "protocol" and r["id"] != old}


async def rename(db: Any, source: dict, new_name: str, target_id: Optional[str] = None) -> None:
    """A renamed or merged organization keeps its files (``server.carry_organization_name``)."""
    await db.files.update_many({"$or": [{"uploader.org_id": source["id"]}, {"uploader.org_id": None, "uploader.org": source["name"]}]},
                               {"$set": {"uploader.org": new_name, "uploader.org_id": target_id or source["id"]}})


async def unclear(db: Any) -> dict:
    """What to look at before anything is stored on older files: trials with files of more than one organization, and
    files whose uploader is not known any more. Reads only."""
    rows = await db.files.find({"scope.type": "trial", "uploader": None}, {"_id": 0}).to_list(None)
    whose = await _uploaders(db, rows)
    trials = {t["id"]: t for t in await db.trials.find({"id": {"$in": list({r["scope"]["id"] for r in rows})}},
                                                       {"_id": 0, "id": 1, "protocol_id": 1, "title": 1}).to_list(None)}
    orgs: dict = {}
    for r in rows:
        if whose[r["id"]]:
            orgs.setdefault(r["scope"]["id"], set()).add(whose[r["id"]]["org"])
    named = lambda tid: trial_access.label(trials.get(tid) or {}) if tid in trials else f"(trial {tid} is gone)"  # noqa: E731
    return {"files": len(rows),
            "several": [{"trial": named(t), "organizations": sorted(o)} for t, o in orgs.items() if len(o) > 1],
            "unknown": [{"trial": named(r["scope"]["id"]), "file": r.get("name"), "created_at": r.get("created_at")}
                        for r in rows if not whose[r["id"]]]}


async def has_sponsor(db: Any, trial: dict) -> bool:
    """A sponsor or CRO runs this trial in the app, so it sees the hospitals' files."""
    creator = await db.users.find_one({"id": trial.get("created_by")}, {"_id": 0, "role": 1})
    name = trial_access.sponsor_of(trial)
    return (creator or {}).get("role") in ("sponsor", "cro") or bool(name) and await db.organizations.find_one(
        {"name": name, "type": {"$in": ["sponsor", "cro"]}}, {"_id": 1}) is not None
