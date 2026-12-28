"""Guides seen once per person (nos. 254 and 283). Needs the local Mongo (MONGO_URL); never a shared database."""
import asyncio
import sys
import uuid
from datetime import timedelta
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import guides  # noqa: E402
import server  # noqa: E402


def test_each_guide_is_seen_once_by_whom_it_is_for():
    async def flow():
        db, ids = server.db, []

        async def person(role, days):
            uid = str(uuid.uuid4())
            ids.append(uid)
            await db.users.insert_one({"id": uid, "email": f"g-{uid[:8]}@example.com", "full_name": "G", "role": role, "status": "Active",
                                       "created_at": server.now() + timedelta(days=days)})
            return {"Authorization": f"Bearer {server.make_token(uid, role)}"}
        try:
            await guides.installed(db)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://testserver") as cli:
                async def left(h):
                    return (await cli.get("/api/account/guides", headers=h)).json()

                async def done(h, guide, how="read"):
                    return (await cli.post(f"/api/account/guides/{guide}", headers=h, json={"how": how})).status_code

                new, old, pi, site = await person("patient", 1), await person("patient", -400), await person("pi", -400), await person("site", 1)
                assert (await left(new))["first_steps"] is True
                assert (await left(old))["first_steps"] is False        # used the app before
                assert await done(new, "first_steps", "skipped") == 200 and (await left(new))["first_steps"] is False
                assert await left(site) == {"first_steps": False, "before_patient": False, "has_patients": False}
                assert await done(new, "before_patient") == 404 and await done(pi, "first_steps") == 404
                assert (await left(pi))["before_patient"] is True
                assert await done(pi, "before_patient") == 200 and await done(pi, "before_patient") == 200
                assert (await left(pi))["before_patient"] is False
                assert await db.audit_logs.count_documents({"user_id": ids[2], "action": "account.guide_read"}) == 1
        finally:
            await db.users.delete_many({"id": {"$in": ids}})
            await db.audit_logs.delete_many({"user_id": {"$in": ids}})
    asyncio.get_event_loop_policy().new_event_loop().run_until_complete(flow())
