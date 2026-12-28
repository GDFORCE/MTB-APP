"""The time zone of each hospital (2026-12-28, owner, no. 275).

"Today", "late", a visit's window and the visit reminders of a patient follow the hospital that treats them, whoever looks:
PI, CRC, administrator, sponsor or the patient. A hospital keeps it as ``organizations.timezone``; an SMO keeps one for each
of its hospitals (``org_sites.timezone``). Until a hospital has chosen one, everything stays as before: the day of the
phone (``local_day``). Nothing is ever set by itself, and no saved date changes. Quiet hours and other notices stay with the
zone of the person who gets them, and so do times printed for a reader (``local_day.now``)."""
from __future__ import annotations

import importlib.resources
import time
from datetime import date, datetime, timezone
from functools import lru_cache
from typing import Any, Callable, Dict, List, Optional
from zoneinfo import ZoneInfo, available_timezones

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

import local_day
import trial_access

KEEP_SEC = 30                                   # every request asks; an administrator changes it once in years
_kept: Dict[str, Any] = {"until": 0.0, "table": {}}


def forget() -> None:
    _kept["until"] = 0.0


async def _table(db: Any) -> dict:
    """{("", hospital) | (SMO, hospital): zone} of the hospitals that have chosen one."""
    if _kept["until"] > time.monotonic():
        return _kept["table"]
    chosen = {"timezone": {"$nin": [None, ""]}}
    out = {("", o["name"]): local_day.zone(o["timezone"]) for o in await db.organizations.find(
        {**chosen, "type": "site"}, {"_id": 0, "name": 1, "timezone": 1}).to_list(None)}
    rows = await db.org_sites.find(chosen, {"_id": 0, "org_id": 1, "name": 1, "timezone": 1}).to_list(None)
    if rows:
        smos = {o["id"]: o["name"] for o in await db.organizations.find(
            {"id": {"$in": list({r["org_id"] for r in rows})}, "type": "smo"}, {"_id": 0, "id": 1, "name": 1}).to_list(None)}
        out |= {(smos[r["org_id"]], r["name"]): local_day.zone(r["timezone"]) for r in rows if r["org_id"] in smos}
    _kept.update(until=time.monotonic() + KEEP_SEC, table={k: z for k, z in out.items() if z})
    return _kept["table"]


async def zones(db: Any, patients: List[dict]) -> Dict[str, ZoneInfo]:
    """{patient id: the zone of the hospital that treats them}. Left out: no zone chosen, or not one clear hospital."""
    table = await _table(db)
    if not table or not patients:
        return {}
    ids = list({p.get(k) for p in patients for k in ("pi_id", "crc_id")} - {None, ""})
    staff = {u["id"]: u for u in await db.users.find(
        {"id": {"$in": ids}}, {"_id": 0, "id": 1, "organization": 1, "site": 1, "sites": 1}).to_list(None)}
    smos = await trial_access.smo_names(db, list(staff.values()))
    out = {}
    for p in patients:
        pi, crc = staff.get(p.get("pi_id")) or {}, staff.get(p.get("crc_id")) or {}
        org, hospital = trial_access.org_name(pi) or trial_access.org_name(crc), trial_access.hospital_of(pi, crc, smos)
        found = table.get((org if org in smos else "", hospital))
        if found:
            out[p["id"]] = found
    return out


def in_zone(zone: Optional[ZoneInfo]) -> date:
    """Today at a hospital; the caller's own day without a zone, and always on a tester's moved day."""
    return local_day.today_in(zone) if zone else local_day.today()


async def day_of(db: Any, patient: dict) -> date:
    return in_zone((await zones(db, [patient])).get(patient["id"]))


async def load(db: Any, patients: List[dict]) -> None:
    """Before reading stored visits (older trials) of several hospitals: from here on ``local_day.start_for`` knows their zones."""
    local_day.know(await zones(db, patients))


async def of_person(db: Any, user: dict) -> Optional[ZoneInfo]:
    """The one zone a person's visits are in: a member of a hospital, or a patient. None for people who look at several."""
    table = await _table(db)
    if not table:
        return None
    if user.get("role") == "patient":
        mine = await db.patients.find({"user_id": user["id"]}, {"_id": 0, "id": 1, "pi_id": 1, "crc_id": 1}).to_list(None)
        found = await zones(db, mine)
        every = [found.get(p["id"]) for p in mine]
    elif user.get("role") in trial_access.HOSPITAL_ROLES:
        smos, org = await trial_access.smo_names(db, [user]), trial_access.org_name(user)
        names = trial_access.hospitals_of(user, smos)
        if org in smos and not names:                   # the SMO's office looks at all of them
            smo = await db.organizations.find_one({"name": org, "type": "smo"}, {"_id": 0, "id": 1}) or {}
            names = [s["name"] for s in await db.org_sites.find({"org_id": smo.get("id")}, {"_id": 0, "name": 1}).to_list(None)]
        every = [table.get((org if org in smos else "", name)) for name in names]
    else:
        return None
    return every[0] if every and every[0] and all(z == every[0] for z in every) else None


# ── the list to choose from ──────────────────────────────────────────────────

@lru_cache(maxsize=1)
def _known() -> tuple:
    """({zone: its country, with the city where a country has several}, {another name of a zone: the zone})."""
    base = importlib.resources.files("tzdata") / "zoneinfo"
    try:
        lines = lambda name: [x.split("\t") for x in (base / name).read_text(encoding="utf-8").splitlines() if x and x[0] != "#"]  # noqa: E731
        countries = {code: name for code, name in lines("iso3166.tab")}
        rows = [(row[2], countries.get(row[0], "")) for row in lines("zone.tab")]
        links = [x.split() for x in (base / "tzdata.zi").read_text(encoding="utf-8").splitlines() if x.startswith("L ")]
    except (OSError, ValueError, IndexError):
        rows, links = [(z, "") for z in available_timezones() if "/" in z and not z.startswith("Etc/")], []
    several = [c for _, c in rows]
    city = lambda z: z.rpartition("/")[2].replace("_", " ")                                                      # noqa: E731
    names = {z: c if c and several.count(c) == 1 else f"{c}, {city(z)}" if c else city(z) for z, c in rows}
    return names, {other: z for _, z, other in links if z in names and other not in names}


def the_zone(name: Any) -> str:
    """The zone's own name for one a phone uses ("Asia/Calcutta" -> "Asia/Kolkata"); "" when it is not in the list."""
    names, others = _known()
    return str(name) if name in names else others.get(str(name), "")


def offset(name: str, at: Optional[datetime] = None) -> str:
    minutes = int((at or datetime.now(timezone.utc)).astimezone(ZoneInfo(name)).utcoffset().total_seconds() // 60)
    hours, rest = divmod(abs(minutes), 60)
    return "UTC" if not minutes else f"UTC {'+' if minutes > 0 else '-'}{hours}{f':{rest:02d}' if rest else ''}"


def words(name: Any) -> str:
    return f"{_known()[0].get(name, name)} ({offset(name)})" if name and local_day.zone(name) else ""


class ZoneIn(BaseModel):
    zone: str = Field(max_length=64)
    site_id: Optional[str] = None               # which hospital of an SMO


def create_router(org_admin_ctx: Callable, db: Any, write_audit: Callable) -> APIRouter:
    router = APIRouter(prefix="/api/org")

    async def its_hospitals(org: dict) -> List[dict]:
        if org.get("type") == "smo":
            return await db.org_sites.find({"org_id": org["id"]}, {"_id": 0, "id": 1, "name": 1, "timezone": 1}).sort("name", 1).to_list(None)
        return [{"id": "", "name": org["name"], "timezone": org.get("timezone")}] if org.get("type") == "site" else []

    @router.get("/{org_id}/time-zone")
    async def read(request: Request, ctx=Depends(org_admin_ctx)):
        names = _known()[0]
        return {"hospitals": [{"id": h["id"], "name": h["name"], "zone": h.get("timezone") or "", "words": words(h.get("timezone"))}
                              for h in await its_hospitals(ctx["org"])],
                "suggested": the_zone(request.headers.get(local_day.HEADER)),       # shown in the box, saved only by the person
                "zones": sorted(({"id": z, "words": words(z)} for z in names), key=lambda z: z["words"])}

    @router.put("/{org_id}/time-zone")
    async def write(body: ZoneIn, ctx=Depends(org_admin_ctx)):
        org, user = ctx["org"], ctx["user"]
        zone = the_zone(body.zone)
        if not zone:
            raise HTTPException(422, "Choose a time zone from the list")
        hospital = next((h for h in await its_hospitals(org) if h["id"] == (body.site_id or "")), None)
        if hospital is None:
            raise HTTPException(404, "Hospital not found in this organization")
        if hospital.get("timezone") != zone:
            where = (db.org_sites, {"id": hospital["id"], "org_id": org["id"]}) if hospital["id"] else (db.organizations, {"id": org["id"]})
            await where[0].update_one(where[1], {"$set": {"timezone": zone}})
            forget()
            await write_audit(user, "org.time_zone", f"Time zone of {hospital['name']}", target_id=hospital["id"] or org["id"], org_id=org["id"],
                              diff=[{"what": "Time zone", "from": words(hospital.get("timezone")), "to": words(zone)}])
        return {"zone": zone, "words": words(zone)}

    return router
