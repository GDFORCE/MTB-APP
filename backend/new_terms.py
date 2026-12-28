"""Terms and privacy versions: who is still asked to accept the newest one, and who accepted what (owner, 2026-12-27).

Every version MTB publishes asks everyone once, patients too: ``asksEveryone`` on ``terms_versions``. Versions published
before that ask nobody. ``terms_acceptances`` keeps every acceptance for good: ``version_id`` names the version accepted
in the app; an acceptance from before (kept only on the user until it is replaced) has none.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List

TYPES = ("ToS", "Privacy")          # the order they are asked in


async def waiting(db: Any, user: dict) -> List[dict]:
    """The published versions this person has not accepted yet."""
    active = await db.terms_versions.find({"status": "active", "asksEveryone": True}, {"_id": 0}).to_list(10)
    if not active:
        return []
    done = set(await db.terms_acceptances.distinct(
        "version_id", {"user_id": user["id"], "version_id": {"$in": [row["id"] for row in active]}}))
    left = sorted((row for row in active if row["id"] not in done), key=lambda row: TYPES.index(row["type"]))
    return [{"id": row["id"], "type": row["type"], "version": row["version"], "what_is_new": row.get("changeSummary") or "",
             "content": row.get("content") or ""} for row in left]


async def keep_earlier(db: Any, user: dict) -> None:
    """The acceptance on the user, before a newer one takes its place there."""
    at = user.get("terms_accepted_at")
    if not at or await db.terms_acceptances.find_one({"user_id": user["id"], "type": "ToS"}, {"_id": 1}):
        return
    await db.terms_acceptances.update_one(
        {"_id": f"{user['id']}:earlier"},
        {"$setOnInsert": {"user_id": user["id"], "type": "ToS", "version": user.get("terms_version"),
                          "version_id": None, "accepted_at": at}}, upsert=True)


async def accepted_at_sign_up(db: Any, user_id: str, version_ids: List[str], at: datetime) -> None:
    """The versions shown and accepted on the sign-up form: they are not asked again in the app."""
    for row in await db.terms_versions.find({"id": {"$in": version_ids}, "asksEveryone": True}, {"_id": 0}).to_list(4):
        await db.terms_acceptances.update_one(
            {"_id": f"{user_id}:{row['id']}"},
            {"$setOnInsert": {"user_id": user_id, "type": row["type"], "version": row["version"],
                              "version_id": row["id"], "accepted_at": at}}, upsert=True)


async def accept(db: Any, user: dict, row: dict, at: datetime) -> bool:
    """True the first time; accepting again on another phone changes nothing."""
    if row["type"] == "ToS":
        await keep_earlier(db, await db.users.find_one(
            {"id": user["id"]}, {"_id": 0, "id": 1, "terms_accepted_at": 1, "terms_version": 1}) or user)
    done = await db.terms_acceptances.update_one(
        {"_id": f"{user['id']}:{row['id']}"},
        {"$setOnInsert": {"user_id": user["id"], "type": row["type"], "version": row["version"],
                          "version_id": row["id"], "accepted_at": at}}, upsert=True)
    if done.upserted_id is None:
        return False
    if row["type"] == "ToS":
        await db.users.update_one({"id": user["id"]}, {"$set": {"terms_accepted_at": at, "terms_version": row["version"]}})
    return True


async def _moved_on(db: Any) -> List[str]:
    """People whose user now holds an acceptance made in the app: their earlier one is in ``terms_acceptances``."""
    return await db.terms_acceptances.distinct("user_id", {"type": "ToS", "version_id": {"$ne": None}})


async def accepted_by(db: Any, row: dict) -> int:
    """How many people accepted this version. Before 2026-12-27 the privacy policy was accepted together with the
    terms, so there it is the policy that was in force at that moment."""
    if row.get("asksEveryone"):
        return await db.terms_acceptances.count_documents({"version_id": row["id"]})
    if row.get("type") == "ToS":
        on_user, kept = ({"terms_accepted_at": {"$exists": True}, "terms_version": row.get("version")},
                         {"type": "ToS", "version": row.get("version")})
    elif row.get("activatedAt"):
        when = {"$gte": row["activatedAt"], **({"$lt": row["supersededAt"]} if row.get("supersededAt") else {})}
        on_user, kept = {"terms_accepted_at": when}, {"accepted_at": when}
    else:
        return 0
    return await db.users.count_documents({**on_user, "id": {"$nin": await _moved_on(db)}}) \
        + await db.terms_acceptances.count_documents({**kept, "version_id": None})


async def history(db: Any) -> List[Dict[str, Any]]:
    """Every acceptance, the newest first: ``user_id``, ``type``, ``version``, ``accepted_at``."""
    rows = await db.terms_acceptances.find({}, {"_id": 0}).to_list(None)
    async for user in db.users.find({"terms_accepted_at": {"$exists": True}, "id": {"$nin": await _moved_on(db)}},
                                    {"_id": 0, "id": 1, "terms_version": 1, "terms_accepted_at": 1}):
        rows.append({"user_id": user["id"], "type": "ToS", "version": user.get("terms_version"),
                     "accepted_at": user["terms_accepted_at"]})
    return sorted((row for row in rows if row.get("accepted_at")), key=lambda row: row["accepted_at"].replace(tzinfo=None),
                  reverse=True)
