"""Organization Details request: PI sends it, an admin sees and applies it.

Needs the local Mongo (MONGO_URL); never run it against a shared database.
"""
import asyncio
import sys
import uuid
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402

RUN = uuid.uuid4().hex[:8]


def headers(user):
    return {"Authorization": f"Bearer {server.make_token(user['id'], user['role'], 'access')}"}


def user_doc(role, organization):
    return {"id": str(uuid.uuid4()), "email": f"{role}-{RUN}@example.com",
            "full_name": f"{role} {RUN}", "role": role, "organization": organization,
            "status": "Active", "created_at": server.now()}


def test_request_reaches_admin_and_status_returns_to_the_sender():
    old, new = f"Old {RUN}", f"New {RUN}"
    pi, other, admin = user_doc("pi", old), user_doc("crc", old), user_doc("admin", "")
    suspended = {**user_doc("admin", ""), "email": f"suspended-{RUN}@example.com", "status": "Suspended"}
    org = {"id": str(uuid.uuid4()), "name": old, "type": "site", "status": "active"}

    async def flow():
        db = server.db
        await db.users.insert_many([dict(pi), dict(other), dict(admin), dict(suspended)])
        await db.organizations.insert_one(dict(org))
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app),
                                         base_url="http://testserver") as cli:
                sent = await cli.post("/api/support/tickets", headers=headers(pi), json={
                    "category": "Organization Change",
                    "subject": f"Organization name: change to {new}",
                    "description": f"Now: {old}\nChange to: {new}"})
                assert sent.status_code == 200, sent.text
                ticket = sent.json()
                assert ticket["ticket_id"].startswith("#TKT-") and ticket["status"] == "Open"

                assert (await cli.get("/api/admin/tickets", headers=headers(pi))).status_code == 403
                assert (await cli.get("/api/support/tickets", headers=headers(other))).json() == []

                key = {"dedupe_key": f"A1:{ticket['id']}"}
                for _ in range(100):
                    notice = await db.notifications.find_one({**key, "user_id": admin["id"]})
                    if notice:
                        break
                    await asyncio.sleep(0.05)
                assert notice["params"] == {"focus": ticket["id"]} and new in notice["body"]
                # The lock screen shows neither the sender nor what they wrote.
                assert new not in str(notice["push"]) and pi["full_name"] not in str(notice["push"])
                assert await db.notifications.count_documents({**key, "user_id": suspended["id"]}) == 0

                rows = (await cli.get("/api/admin/tickets", headers=headers(admin))).json()
                row = next(r for r in rows if r["id"] == ticket["id"])
                assert row["user"]["name"] == pi["full_name"] and new in row["description"]

                edit = await cli.patch(f"/api/admin/organizations/{org['id']}",
                                       headers=headers(admin), json={"name": new})
                assert edit.status_code == 200, edit.text
                me = (await cli.get("/api/auth/me", headers=headers(pi))).json()
                assert me["organization"] == new

                done = await cli.patch(f"/api/admin/tickets/{ticket['id']}",
                                       headers=headers(admin), json={"status": "Resolved"})
                assert done.status_code == 200, done.text
                mine = (await cli.get("/api/support/tickets", headers=headers(pi))).json()
                assert [t["status"] for t in mine] == ["Resolved"]
                assert await db.notifications.count_documents({"user_id": pi["id"]}) >= 1
        finally:
            ids = [pi["id"], other["id"], admin["id"], suspended["id"]]
            await db.users.delete_many({"id": {"$in": ids}})
            await db.organizations.delete_many({"id": org["id"]})
            await db.support_tickets.delete_many({"user_id": {"$in": ids}})
            await db.notifications.delete_many({"user_id": {"$in": ids}})

    asyncio.new_event_loop().run_until_complete(flow())
