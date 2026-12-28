"""The trial page of a sponsor's people, by hospital (2026-12-28, owner): which hospital every patient is at, who works
there, and one card for each. It names nobody the page did not show before; it only says where they belong.

An SMO is a company, never a hospital. When one hospital cannot be told, it is said (``NOT_KNOWN``): nobody is guessed
into a hospital and nobody is left out, so the cards together always hold every patient of the trial."""
from __future__ import annotations

from typing import Any, Dict, List

import trial_access

NOT_KNOWN = "Hospital not known"


async def shown(db: Any, patients: List[dict], staff: Dict[str, dict], treated_at: Dict[str, str], groups: Dict[str, dict],
                named: Dict[str, dict], removed: set) -> dict:
    """``patients`` {patient id: hospital}, ``people`` {person id: hospitals} and ``cards``. ``groups``: the sites of the
    page by name; ``named``: the PI of each site, as the page names them; ``removed``: sites taken out of the trial."""
    accounts = {row["id"]: row for row in await db.users.find(
        {"id": {"$in": [pi["id"] for pi in named.values() if pi.get("id")]}},
        {"_id": 0, "id": 1, "organization": 1, "site": 1, "sites": 1}).to_list(None)}
    # A sponsor types the name of a site; it may have typed the company's.
    smos = await trial_access.smo_names(db, [*staff.values(), *accounts.values(), *({"organization": name} for name in groups)])
    companies = {name.casefold() for name in smos}

    def hospital(listed: str, pi: dict, crc: dict) -> str:
        return listed if listed and listed.casefold() not in companies else trial_access.hospital_of(pi, crc, smos) or NOT_KNOWN
    at, people, cards = {}, {}, {}
    for name, group in groups.items():
        pi = named.get(name) or {}
        if name in treated_at.values() or group.get("trial_ids"):           # a site somebody listed, with or without patients
            where = hospital(name, accounts.get(pi.get("id"), {}), {})
            cards.setdefault(where, {"name": where, "city": "", "state": "", "removed": True, "patients": 0})
            if where == name:
                cards[where].update(city=group.get("city") or "", state=group.get("state") or "")
            cards[where]["removed"] &= name in removed
            if pi.get("id") and name not in removed:
                people.setdefault(pi["id"], set()).add(where)
    for patient in patients:
        pi, crc = staff.get(patient.get("pi_id")) or {}, staff.get(patient.get("crc_id")) or {}
        where = at[patient["id"]] = hospital(treated_at.get(patient["id"]) or "", pi, crc)
        card = cards.setdefault(where, {"name": where, "city": "", "state": "", "removed": False, "patients": 0})
        card["patients"] += 1
        for person in (pi, crc):
            if person.get("id"):
                people.setdefault(person["id"], set()).add(where)
    return {"patients": at, "people": {who: sorted(names) for who, names in people.items()},
            "cards": sorted(cards.values(), key=lambda c: (c["name"] == NOT_KNOWN, c["removed"], c["name"].casefold()))}
