"""The number a hospital has inside one trial (2026-12-28, owner; screen 313). Two hospitals can both have a patient 1001,
so in files, and only there, the hospital's number stands before the patient's: "01-1001". The stored patient number never
changes.

``trial_hospital_numbers``: one row for each trial and hospital, {trial_id, number, keys, name, auto, used_at}. A number is
given once, in the order the hospitals were added (01, 02, ...), and is never changed or given again; the sponsor or CRO may
type their own site number until the first file with that hospital's patients is made. A hospital is known by its ids, not by
its name (``keys``: "site:<row of a site list>", "org:<organization>"), so a renamed hospital keeps its number. In a trial
that a hospital added for itself it is 01."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, List, Optional

from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError

import trial_access

TYPED = re.compile(r"[A-Za-z0-9][A-Za-z0-9/-]{0,11}")
USED = "A file with patients of this hospital was already made, so its number can no longer change."


async def ensure_indexes(db: Any) -> None:
    await db.trial_hospital_numbers.create_index([("trial_id", 1), ("number", 1)], unique=True, name="one_hospital_per_number")
    await db.trial_hospital_numbers.create_index([("trial_id", 1), ("keys", 1)], name="hospital_keys")


async def _rows(db: Any, trial_id: str) -> List[dict]:
    return await db.trial_hospital_numbers.find({"trial_id": trial_id}).to_list(None)


async def _row(db: Any, trial_id: str, keys: List[str], name: str) -> dict:
    """The hospital's row, made with the next number when it has none. ``keys``: the site's first, when it is on a list."""
    for _ in range(50):
        rows = await _rows(db, trial_id)
        site = next((k for k in keys if k.startswith("site:")), None)
        found = next((r for r in rows if site in r["keys"]), None) if site else None
        # A hospital first known by its people and put on the list later is the same one. Two places of one hospital on
        # the list are two: their organization alone tells nothing.
        found = found or next((r for r in rows if set(keys) & set(r["keys"])
                               and not (site and any(k.startswith("site:") for k in r["keys"]))), None)
        if found:
            taken = {k for r in rows if r["_id"] != found["_id"] for k in r["keys"]}
            more = [k for k in keys if k not in found["keys"] and k not in taken]
            if more:
                await db.trial_hospital_numbers.update_one({"_id": found["_id"]}, {"$set": {"keys": [*found["keys"], *more]}})
            return {**found, "keys": [*found["keys"], *more]}
        n = max((int(r.get("auto") or 0) for r in rows), default=0) + 1
        while f"{n:02d}" in {r["number"] for r in rows}:
            n += 1
        row = {"_id": f"{trial_id}:{keys[0]}", "trial_id": trial_id, "number": f"{n:02d}", "auto": n, "keys": keys, "name": name,
               "given_at": datetime.now(timezone.utc)}
        try:
            await db.trial_hospital_numbers.insert_one(dict(row))
            return row
        except DuplicateKeyError:          # somebody gave one at the same moment: look again
            continue
    raise RuntimeError("No number could be given to a hospital")


async def _listed(db: Any, trial: dict) -> List[dict]:
    """The hospitals on the site list of the organization that has the trial, in the order they were added."""
    owner = (await trial_access.owner_orgs(db, [trial])).get(trial["id"]) or {}
    rows = await db.org_sites.find({"org_id": owner.get("id"), "$or": [
        {"trial_ids": trial["id"]}, {"ended_trials.trial_id": trial["id"]}]}, {"_id": 0}).to_list(None) if owner else []
    return sorted(rows, key=lambda r: str(r.get("created_at") or ""))


async def _organization_of(db: Any, site: dict, trial_id: str) -> Optional[str]:
    pi = trial_access.site_pi(site, trial_id)
    who = {"id": pi["user_id"]} if pi.get("user_id") else {"email": pi["pi_email"], "role": "pi"} if pi.get("pi_email") else None
    person = await db.users.find_one(who, {"_id": 0, "organization": 1}) if who else None
    name = trial_access.org_name(person or {})
    org = await db.organizations.find_one({"name": name, "type": {"$ne": "smo"}}, {"_id": 0, "id": 1}) if name else None
    return f"org:{org['id']}" if org else None


async def give(db: Any, trial: dict) -> List[dict]:
    """Every hospital on the trial's list has its number. Called when one is added and before a file is made."""
    sites = await _listed(db, trial)
    for site in sites:
        org = await _organization_of(db, site, trial["id"])
        await _row(db, trial["id"], [f"site:{site['id']}", *([org] if org else [])], site.get("name") or "")
    return sites


async def of_patients(db: Any, patients: List[dict]) -> dict:
    """{patient id: {"number", "name", "row"}}: the hospital that treats each patient, the same for every reader."""
    out: dict = {}
    trials = {t["id"]: t for t in await db.trials.find({"id": {"$in": list({p.get("trial_id") for p in patients})}}, {"_id": 0}).to_list(None)}
    staff = {u["id"]: u for u in await db.users.find(
        {"id": {"$in": list({p.get(k) for p in patients for k in ("pi_id", "crc_id")} - {None, ""})}},
        {"_id": 0, "id": 1, "organization": 1, "site": 1, "sites": 1}).to_list(None)}
    smos = await trial_access.smo_names(db, list(staff.values()))
    orgs = {o["name"]: o for o in await db.organizations.find(
        {"name": {"$in": list({trial_access.org_name(u) for u in staff.values()} - {""})}}, {"_id": 0, "id": 1, "name": 1, "type": 1}).to_list(None)}
    clinics = {(r["org_id"], r["name"]): r["id"] for r in await db.org_sites.find(
        {"org_id": {"$in": [o["id"] for o in orgs.values() if o["name"] in smos]}}, {"_id": 0, "id": 1, "org_id": 1, "name": 1}).to_list(None)}
    known: dict = {}
    for tid, trial in trials.items():
        here = sorted((p for p in patients if p.get("trial_id") == tid), key=lambda p: (str(p.get("enrolled_date") or ""), str(p.get("created_at") or "")))
        sites = await give(db, trial)
        by_name = {s["name"]: s for s in sites if s.get("name")}
        at = await trial_access.sites_of_patients(db, sites, here, staff) if sites else {}
        for p in here:
            pi, crc = staff.get(p.get("pi_id")) or {}, staff.get(p.get("crc_id")) or {}
            org = orgs.get(trial_access.org_name(pi)) or orgs.get(trial_access.org_name(crc)) or {}
            site = by_name.get(at.get(p["id"]))
            if site:
                keys, name = [f"site:{site['id']}"], site["name"]
            elif org and org["name"] in smos:
                name = trial_access.hospital_of(pi, crc, smos)
                clinic = clinics.get((org["id"], name))
                keys, name = ([f"site:{clinic}"], name) if clinic else ([f"org:{org['id']}"], org["name"])
            elif org:
                keys, name = [f"org:{org['id']}"], org["name"]
            else:
                continue                                    # nobody at a hospital treats this patient: no number is made up
            if (tid, keys[0]) not in known:
                known[tid, keys[0]] = {"row": (row := await _row(db, tid, keys, name))["_id"], "number": row["number"], "name": name}
            out[p["id"]] = known[tid, keys[0]]
    return out


async def used(db: Any, at: dict) -> None:
    """A file with these patients is made now: their hospitals' numbers stay from here on."""
    rows = list({h["row"] for h in at.values()})
    if rows:
        await db.trial_hospital_numbers.update_many({"_id": {"$in": rows}, "used_at": {"$exists": False}},
                                                    {"$set": {"used_at": datetime.now(timezone.utc)}})


def written(at: dict, patient_id: Any, number: str) -> str:
    """"01-1001": a patient's number as it stands in a file."""
    hospital = at.get(patient_id)
    return f"{hospital['number']}-{number}" if hospital else number


async def of_sites(db: Any, trial: dict) -> dict:
    """{site id: {"number", "fixed"}} for the sponsor's own list."""
    sites = await give(db, trial)
    rows = await _rows(db, trial["id"])
    return {s["id"]: {"number": r["number"], "fixed": bool(r.get("used_at"))} for s in sites for r in rows if f"site:{s['id']}" in r["keys"]}


async def type_own(db: Any, trial: dict, site: dict, number: str) -> str:
    """The sponsor's or CRO's own site number, typed before the first file."""
    number = " ".join(number.split()).upper()
    if not TYPED.fullmatch(number):
        raise HTTPException(422, "Use letters and numbers only, at most 12.")
    await give(db, trial)
    rows = await _rows(db, trial["id"])
    row = next((r for r in rows if f"site:{site['id']}" in r["keys"]), None)
    if not row:
        raise HTTPException(404, "This hospital is not in this trial")
    if row["number"] == number:
        return number
    taken = HTTPException(409, f"Another hospital of this trial has the number {number}.")
    if number in {r["number"] for r in rows}:
        raise taken
    try:
        done = await db.trial_hospital_numbers.update_one({"_id": row["_id"], "used_at": {"$exists": False}}, {"$set": {"number": number}})
    except DuplicateKeyError:                               # typed for two hospitals at the same moment
        raise taken
    if not done.modified_count:
        raise HTTPException(409, USED)
    return number


async def moved(db: Any, old: str, new: str) -> None:
    """Two organizations or two rows of a site list became one: the number goes along, or the other one's stays."""
    for row in await db.trial_hospital_numbers.find({"keys": old}).to_list(None):
        other = await db.trial_hospital_numbers.find_one({"trial_id": row["trial_id"], "keys": new})
        if not other:
            await db.trial_hospital_numbers.update_one({"_id": row["_id"]}, {"$set": {"keys": [new if k == old else k for k in row["keys"]]}})
