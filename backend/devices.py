"""Where a person is signed in: one row for each phone or computer, not for each sign-in (2026-12-28, owner, no. 289).

The app keeps a random number on the device and sends it with every request (``X-MTB-Device-Id``); the address alone never
says which device it is. A row holds the sessions (refresh-token families) begun on the device, so the automatic sign-out
after 15 quiet minutes makes no new row and no "new device" notice. The phone's push tokens carry the same number: a phone
that was signed out by itself goes on getting the notices, and is listed for that reason."""
from __future__ import annotations

import contextlib
import uuid
from datetime import datetime, timedelta, timezone
from typing import Awaitable, Callable, Optional

from fastapi import APIRouter, Depends, HTTPException

import local_day
import notify_service
from audit_trail import client_info

FAMILIES = 60


async def ensure_indexes(db) -> None:
    await db.user_devices.create_index([("user_id", 1), ("device", 1)], unique=True, name="one_row_per_device")


def _here() -> tuple[str, dict]:
    info = client_info()
    # An older app sends no number: its device is known by its name only, and gives no notice.
    return info.get("device_id") or f"old:{info.get('device') or ''}", info


async def used(db, user: dict, family: str, *, signed_in: bool) -> None:
    """Called at each sign-in and each time a session goes on (about every 15 minutes while the app is used)."""
    key, info = _here()
    at = datetime.now(timezone.utc)
    await db.users.update_one({"id": user["id"]}, {"$set": {"last_used_at": at}})
    seen = {"last_at": at, "name": info.get("device") or "", **({"place": info["place"]} if info.get("place") else {})}
    if not signed_in and not key.startswith("old:"):
        # The app was updated: the row it had by its name gets the number.
        old = await db.user_devices.find_one({"user_id": user["id"], "families": family, "device": {"$regex": "^old:"}}, {"_id": 0, "id": 1})
        if old and not await db.user_devices.find_one({"user_id": user["id"], "device": key}, {"_id": 1}):
            await db.user_devices.update_one({"id": old["id"]}, {"$set": {"device": key}})
    known = await db.user_devices.find_one({"user_id": user["id"], "device": key}, {"_id": 0, "families": 1})
    if known:
        change = {"$set": seen}
        if family not in (known.get("families") or []):
            change["$push"] = {"families": {"$each": [family], "$slice": -FAMILIES}}
        await db.user_devices.update_one({"user_id": user["id"], "device": key}, change)
        return
    others = await db.user_devices.find_one({"user_id": user["id"]}, {"_id": 1})
    row = {"id": str(uuid.uuid4()), "user_id": user["id"], "device": key, "first_at": at, "families": [family], **seen}
    # New to this account, not merely the first one this list knows of.
    row["new"] = bool(signed_in and others and not key.startswith("old:"))
    try:
        await db.user_devices.insert_one(dict(row))
    except Exception as error:  # noqa: BLE001 - the same device at the same moment
        if "E11000" in str(error) or "duplicate" in str(error).lower():
            return
        raise
    if row["new"]:
        when = local_day.now()
        # Nobody is kept out because this notice could not be sent.
        with contextlib.suppress(Exception):
            await notify_service.deliver(
                db, user["id"], code="S28", title="New device signed in",
                body=f"Your account was opened on {row['name'] or 'another device'}{' in ' + row['place'] if row.get('place') else ''} "
                     f"on {when.day} {when:%b %Y}, {when:%I:%M %p}. If this was not you, change your password.",
                key=f"S28:{row['id']}", respect_quiet=False, route=_password_page(user.get("role")),
                params={"section": "change-password"} if user.get("role") == "patient" else None)


def _password_page(role: Optional[str]) -> str:
    return {"patient": "/(app)/patient/profile", "admin": "/(app)/admin/profile"}.get(role or "", "/(app)/clinical/profile/change-password")


async def _families(db, user_id: str) -> dict:
    """The sessions that are open now -> when each was last renewed."""
    out: dict = {}
    async for t in db.refresh_tokens.find({"user_id": user_id, "status": "active", "expires_at": {"$gt": datetime.now(timezone.utc)}},
                                          {"_id": 0, "family_id": 1, "created_at": 1}):
        out[t["family_id"]] = max(t["created_at"], out.get(t["family_id"], t["created_at"]))
    return out


async def listed(db, user: dict) -> list:
    here, _ = _here()
    open_now = await _families(db, user["id"])
    rings = {t.get("device") async for t in db.push_tokens.find({"user_id": user["id"]}, {"_id": 0, "device": 1})} - {None, ""}
    rows, named = [], set()
    now = datetime.now(timezone.utc)
    async for d in db.user_devices.find({"user_id": user["id"]}, {"_id": 0}):
        mine = [f for f in d.get("families") or [] if f in open_now]
        named.update(mine)
        if not mine and d["device"] not in rings and d["device"] != here:
            continue
        rows.append({"id": d["id"], "name": d.get("name") or "Phone or computer", "place": d.get("place") or "", "first_at": d["first_at"], "last_at": d["last_at"],
                     "here": d["device"] == here, "signed_in": bool(mine) or d["device"] == here, "notices": d["device"] in rings,
                     "new": bool(d.get("new")) and d["first_at"] > now - timedelta(days=7)})
    for family, at in open_now.items():      # signed in before this list existed, and not used since
        if family not in named:
            rows.append({"id": f"session:{family}", "name": "Phone or computer", "place": "", "first_at": None, "last_at": at,
                         "here": False, "signed_in": True, "notices": False, "new": False})
    return sorted(rows, key=lambda r: (not r["here"], -r["last_at"].timestamp()))


def create_router(current_user: Callable, db, revoke: Callable[..., Awaitable], session_of: Callable) -> APIRouter:

    async def _named(user=Depends(current_user), session: Optional[str] = Depends(session_of)) -> None:
        """A session from before this list, or not renewed since: it belongs to the device that asks now. Else the phone in
        the hand would stand there as an unknown one, with "Sign out"."""
        if session and session in await _families(db, user["id"]) and not await db.user_devices.find_one(
                {"user_id": user["id"], "device": _here()[0], "families": session}, {"_id": 1}):
            await used(db, user, session, signed_in=False)

    router = APIRouter(prefix="/api/account/devices", dependencies=[Depends(_named)])

    async def _end(user: dict, families: list) -> None:
        for family in families:
            token = await db.refresh_tokens.find_one({"user_id": user["id"], "family_id": family, "status": "active"}, {"_id": 0})
            if token:
                await revoke(token, "signed out from another device")

    @router.get("")
    async def my_devices(user=Depends(current_user)):
        return await listed(db, user)

    @router.post("/others/sign-out")
    async def sign_out_others(user=Depends(current_user)):
        here, _ = _here()
        mine = (await db.user_devices.find_one({"user_id": user["id"], "device": here}, {"_id": 0, "families": 1}) or {}).get("families") or []
        if not mine:
            raise HTTPException(409, "Please close the app, open it again and try once more.")
        await _end(user, [f for f in await _families(db, user["id"]) if f not in mine])
        await db.push_tokens.delete_many({"user_id": user["id"], "device": {"$ne": here}})
        return await listed(db, user)

    @router.post("/{device_id}/sign-out")
    async def sign_out_device(device_id: str, user=Depends(current_user)):
        if device_id.startswith("session:"):
            await _end(user, [device_id.split(":", 1)[1]])
            return await listed(db, user)
        row = await db.user_devices.find_one({"id": device_id, "user_id": user["id"]}, {"_id": 0})
        if not row:
            raise HTTPException(404, "This device is not on your list any more.")
        if row["device"] == _here()[0]:
            raise HTTPException(400, "This is the device you are using. Use Sign Out on Me.")
        await _end(user, row.get("families") or [])
        await db.push_tokens.delete_many({"user_id": user["id"], "device": row["device"]})
        return await listed(db, user)

    return router
