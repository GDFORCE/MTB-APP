"""People and waiting invitations with the role "CRO" in a sponsor's organization, or "Sponsor" in a CRO's. Since
28 December 2026 nobody new gets such a role (``server.ORG_TEAM_ROLES``); who has it keeps it. This only makes the list
and changes nothing. Nothing in the app calls it.

    python -X utf8 crossed_roles.py      for the database in MONGO_URL / DB_NAME (read only)"""
from __future__ import annotations

import asyncio
import os
from typing import Any, Dict, List

OTHER = {"sponsor": "cro", "cro": "sponsor"}


async def crossed(db: Any) -> Dict[str, List[dict]]:
    people, waiting = [], []
    for org in await db.organizations.find({"type": {"$in": list(OTHER)}}, {"_id": 0, "name": 1, "type": 1}).to_list(None):
        role = OTHER[org["type"]]
        for who in await db.users.find({"organization": org["name"], "role": role}, {"_id": 0, "full_name": 1, "email": 1, "status": 1}).to_list(None):
            people.append({**who, "role": role, "organization": org["name"], "kind": org["type"]})
        for row in await db.invitations.find({"org": org["name"], "role": role, "status": "pending"}, {"_id": 0, "email": 1, "expires_at": 1}).to_list(None):
            waiting.append({**row, "role": role, "organization": org["name"], "kind": org["type"]})
    return {"people": people, "waiting": waiting}


async def main() -> None:
    from motor.motor_asyncio import AsyncIOMotorClient
    found = await crossed(AsyncIOMotorClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]])
    for title, rows in found.items():
        print(f"{title}: {len(rows)}")
        for row in rows:
            print("  ", " | ".join(f"{key}: {value}" for key, value in row.items()))


if __name__ == "__main__":
    asyncio.run(main())
