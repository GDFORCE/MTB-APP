"""Two hospitals of one SMO with the same name (owner, 2026-12-28): the place tells them apart.

A hospital of an SMO is found by its name in many places: the workplaces of people and invitations, the numbers, the files,
the hand-over. So every hospital of an SMO has a name of its own in what is stored. When two are typed with the same name,
both carry the shortest part of the address in which they differ: "Sunrise Hospital, Jubilee Hills" and "Sunrise Hospital,
Pune". ``plain_name`` keeps the name as typed; with one hospital of that name left, the place goes again.

``settle`` works all of that out for one SMO and carries every changed name to its people, invitations, requests, files and
to the sponsors' lists; call it after a hospital was added, corrected or removed. Nobody is moved by a new address.
The app shows the same names on the sign-up form: ``frontend/src/features/auth/hospitalNames.ts`` (change both or neither;
the examples both must agree on are in ``tests/fixtures/hospital_names.json``)."""
from __future__ import annotations

import re
import unicodedata
from typing import Any, List, Optional

import trial_access

# Said only when the address has nothing better: a country or a state does not tell where a hospital is.
WIDE = {"india", "bharat", "andhra pradesh", "arunachal pradesh", "assam", "bihar", "chhattisgarh", "goa", "gujarat", "haryana",
        "himachal pradesh", "jharkhand", "karnataka", "kerala", "madhya pradesh", "maharashtra", "manipur", "meghalaya", "mizoram",
        "nagaland", "odisha", "orissa", "punjab", "rajasthan", "sikkim", "tamil nadu", "telangana", "tripura", "uttar pradesh",
        "uttarakhand", "west bengal"}


def _key(text: Optional[str]) -> str:
    shown = "".join(ch for ch in unicodedata.normalize("NFKC", text or "") if unicodedata.category(ch) not in ("Cf", "Cc") or ch.isspace())
    return " ".join(shown.split()).strip(" .,;:-_").casefold()


def plain(row: dict) -> str:
    """The name as typed, without the place."""
    return " ".join((row.get("plain_name") or row.get("name") or "").split())


def parts(address: Optional[str]) -> List[str]:
    """The parts of an address between commas, without a PIN code."""
    out = []
    for piece in re.split(r"[,;\n]+", address or ""):
        piece = " ".join(re.sub(r"\b\d{3}\s?\d{3}\b", " ", piece).split()).strip(" .-")
        if _key(piece):
            out.append(piece)
    return out


def same_place(one: dict, two: dict) -> bool:
    """The same address, or the same Google place."""
    if one.get("google_place_id") and one.get("google_place_id") == two.get("google_place_id"):
        return True
    return sorted(map(_key, parts(one.get("address")))) == sorted(map(_key, parts(two.get("address"))))


def same_hospital(one: dict, two: dict) -> bool:
    return bool(_key(plain(one))) and _key(plain(one)) == _key(plain(two)) and same_place(one, two)


def place_of(row: dict, others: List[dict]) -> str:
    """The shortest part of the address that none of the others has; the whole address when there is none."""
    known = {_key(p) for other in others for p in parts(other.get("address"))}
    own = [p for p in parts(row.get("address")) if _key(p) not in known]
    if not own:
        return ", ".join(parts(row.get("address")))
    # A town or an area before a house number, a state or an abbreviation.
    good = [p for p in own if not re.search(r"\d", p) and _key(p) not in WIDE and len(p) > 3]
    return min(good or own, key=len)


def shown_names(rows: List[dict], others: List[dict] = ()) -> List[str]:
    """The name of each of these hospitals of one SMO, in their order. ``others``: hospitals that will join them."""
    out, everyone = [], [*rows, *others]
    for i, row in enumerate(rows):
        twins = [r for j, r in enumerate(everyone) if j != i and _key(plain(r)) == _key(plain(row)) and not same_place(r, row)]
        place = place_of(row, twins) if twins else ""
        out.append(f"{plain(row)}, {place}" if place else plain(row))
    # Never one name for two, whatever was typed: then the whole address says it.
    for i, name in enumerate(out):
        if sum(_key(n) == _key(name) for n in out) > 1 and parts(rows[i].get("address")):
            out[i] = f"{plain(rows[i])}, {', '.join(parts(rows[i].get('address')))}"
    return out


async def before_merge(db: Any, source: dict, target: dict) -> None:
    """Two SMOs become one: their hospitals of the same name at two places get names of their own before anybody moves,
    so that only the same hospital is joined."""
    if source.get("type") == "smo":
        await settle(db, source, target)
        await settle(db, target, source)


async def settle(db: Any, org: dict, joining: Optional[dict] = None) -> dict:
    """{old name: new name} of the hospitals of this SMO whose name changed; everything that names them follows."""
    rows = await db.org_sites.find({"org_id": org["id"]}, {"_id": 0}).sort("created_at", 1).to_list(None)
    others = await db.org_sites.find({"org_id": joining["id"]}, {"_id": 0}).to_list(None) if joining else []
    changed = {}
    for row, name in zip(rows, shown_names(rows, others)):
        if name != row["name"] or (name != plain(row) and not row.get("plain_name")):
            await db.org_sites.update_one({"id": row["id"]}, {"$set": {"name": name, "plain_name": plain(row)}})
        if name != row["name"]:
            changed.setdefault(row["name"], name)          # one just added has the old one's name still: nobody works there yet
    if changed:
        await _carry(db, org, changed)
    return changed


async def _carry(db: Any, org: dict, new: dict) -> None:
    def named(sites: List[str]) -> List[str]:
        return [new.get(s, s) for s in sites]

    async def workplaces(collection: Any, query: dict) -> None:
        olds = list(new)
        for doc in await collection.find({**query, "$or": [{"sites": {"$in": olds}}, {"site": {"$in": olds}}]},
                                         {"_id": 1, "site": 1, "sites": 1}).to_list(None):
            sites = named(doc.get("sites") or [])
            await collection.update_one({"_id": doc["_id"]}, {"$set": {"sites": sites, "site": ", ".join(sites)} if sites
                                                              else {"site": new.get(doc.get("site"), doc.get("site"))}})
    name = org["name"]
    people = await db.users.find({"organization": name, "role": "pi", "sites": {"$in": list(new)}},
                                 {"_id": 0, "id": 1, "email": 1, "sites": 1}).to_list(None)
    await workplaces(db.users, {"organization": name})
    await workplaces(db.pending_registrations, {"organization": name})
    await workplaces(db.invitations, {"org_id": org["id"]})
    await workplaces(db.team_requests, {"org_id": org["id"]})
    # Whole lists at once: a new name can be another one's old name.
    for doc in await db.files.find({"uploader.org_id": org["id"], "uploader.sites": {"$in": list(new)}}, {"_id": 1, "uploader": 1}).to_list(None):
        await db.files.update_one({"_id": doc["_id"]}, {"$set": {"uploader.sites": named(doc["uploader"]["sites"])}})
    for doc in await db.ownership_transfers.find({"org_id": org["id"], "status": "pending", "choices.group": {"$in": list(new)}},
                                                 {"_id": 1, "choices": 1}).to_list(None):
        await db.ownership_transfers.update_one({"_id": doc["_id"]}, {"$set": {
            "choices": [{**c, "group": new.get(c.get("group"), c.get("group"))} for c in doc["choices"]]}})
    for old, now in new.items():
        await db.broadcast_messages.update_many({"status": "scheduled", "target": f"site:{old}"}, {"$set": {"target": f"site:{now}"}})
        # A sponsor's list names the hospital by hand; it follows only when every PI it names works at this one.
        here = {p["id"] for p in people if old in p["sites"]}
        for site in await db.org_sites.find({"org_id": {"$ne": org["id"]}, "name": {
                "$regex": f"^\\s*{re.escape(old)}\\s*$", "$options": "i"}}, {"_id": 0}).to_list(None):
            pis = {trial_access.site_pi(site, t).get("user_id") for t in site.get("trial_ids") or [None]}
            if pis and pis <= here and not await db.org_sites.find_one({"org_id": site["org_id"], "name": now}, {"_id": 1}):
                await db.org_sites.update_one({"id": site["id"]}, {"$set": {"name": now}})


async def known_as(db: Any, pi: Optional[dict], typed: str) -> str:
    """The name of the hospital a sponsor typed, for a PI of an SMO that has two of that name: the one the PI works at."""
    if not pi or not typed.strip() or trial_access.org_name(pi) not in await trial_access.smo_names(db, [pi]):
        return typed
    org = await db.organizations.find_one({"name": trial_access.org_name(pi)}, {"_id": 0, "id": 1})
    mine = await db.org_sites.find({"org_id": org["id"], "name": {"$in": trial_access.workplaces(pi)}}, {"_id": 0}).to_list(None)
    fits = [r["name"] for r in mine if _key(typed) in (_key(plain(r)), _key(r["name"]))]
    return fits[0] if len(fits) == 1 else typed


async def lost(db: Any) -> List[dict]:
    """Hospitals typed at an SMO's sign-up that are not in its list: until 2026-12-28 the second one with the same name was
    left out. Reads only; nothing is added (1C6)."""
    out = []
    for org in await db.organizations.find({"type": "smo", "status": {"$ne": "merged"}}, {"_id": 0}).to_list(None):
        rows = await db.org_sites.find({"org_id": org["id"]}, {"_id": 0}).to_list(None)
        for owner in await db.users.find({"organization": org["name"], "profile.hospitals.0": {"$exists": True}}, {"_id": 0}).to_list(None):
            typed = owner["profile"]["hospitals"]
            for i, h in enumerate(typed):
                twins = [t for t in typed[:i] if _key(t.get("name")) == _key(h.get("name"))]
                if twins and not any(same_hospital(h, t) for t in [*twins, *rows]):
                    out.append({"smo": org["name"], "hospital": h.get("name"), "address": h.get("address"),
                                "kept": twins[0].get("address"), "typed_by_role": h.get("role") or ""})
    return out


if __name__ == "__main__":      # python -X utf8 hospital_names.py : the list of ``lost``, from the database of .env
    import asyncio
    import os
    from pathlib import Path

    from dotenv import load_dotenv
    from motor.motor_asyncio import AsyncIOMotorClient

    load_dotenv(Path(__file__).with_name(".env"))
    for found in asyncio.run(lost(AsyncIOMotorClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]])):
        print(f"{found['smo']}: {found['hospital']}, {found['address']} is not in the list (kept: {found['kept']})")
