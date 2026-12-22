"""Help & Support: a request is a conversation between its sender and the admins.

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


def user_doc(role, name):
    return {"id": str(uuid.uuid4()), "email": f"{role}-{RUN}@example.com", "full_name": name, "role": role,
            "organization": "", "status": "Active", "created_at": server.now()}


async def wait_for(find):
    for _ in range(100):
        row = await find()
        if row:
            return row
        await asyncio.sleep(0.05)
    raise AssertionError("notice did not arrive")


def test_replies_both_ways_and_who_sees_what():
    pi, crc = user_doc("pi", f"Doctor {RUN}"), user_doc("crc", f"Other {RUN}")
    patient, admin = user_doc("patient", f"Patient {RUN}"), user_doc("admin", f"Admin {RUN}")
    people = [pi, crc, patient, admin]

    async def flow():
        db = server.db
        await db.users.insert_many([dict(p) for p in people])
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app),
                                         base_url="http://testserver") as cli:
                async def send(user, **body):
                    return await cli.post("/api/support/tickets", headers=headers(user), json=body)

                # Nothing empty is accepted.
                assert (await send(pi, category="App problem", subject="x", description="  ")).status_code == 400
                assert (await send(pi, category="App problem", subject=" ", description="x")).status_code == 400
                assert (await send(pi, category="App problem", subject="x", description="y" * 5001)).status_code == 400

                ticket = (await send(pi, category="App problem", subject="Calendar closes", description="It closes.")).json()
                url, admin_url = f"/api/support/tickets/{ticket['id']}", f"/api/admin/tickets/{ticket['id']}"

                # Support replies: the phone alert opens the request and does not repeat the words.
                reply = f"Which phone? {RUN}"
                assert (await cli.post(f"{admin_url}/notes", headers=headers(admin), json={"text": "  "})).status_code == 400
                assert (await cli.post(f"{admin_url}/notes", headers=headers(admin), json={"text": reply})).status_code == 200
                notice = await db.notifications.find_one({"user_id": pi["id"], "title": "MTB support replied"})
                assert notice["body"] == reply and reply not in str(notice["push"])
                assert notice["route"] == "/(app)/clinical/profile/help" and notice["params"]["ticket"] == ticket["id"]

                # The sender sees the reply, but not which admin wrote it.
                mine = (await cli.get("/api/support/tickets", headers=headers(pi))).json()[0]
                assert [(n["text"], n["mine"]) for n in mine["notes"]] == [(reply, False)]
                assert admin["full_name"] not in str(mine) and admin["id"] not in str(mine)

                # Solved once = one alert; writing again opens it and tells the admins.
                for _ in range(2):
                    await cli.patch(admin_url, headers=headers(admin), json={"status": "Resolved"})
                assert await db.notifications.count_documents(
                    {"user_id": pi["id"], "title": "Support request solved"}) == 1
                assert (await cli.post(f"{url}/messages", headers=headers(pi), json={"text": " "})).status_code == 400
                again = await cli.post(f"{url}/messages", headers=headers(pi), json={"text": "Still closes"})
                assert again.status_code == 200 and again.json()["status"] == "Open"
                assert [n["mine"] for n in again.json()["notes"]] == [False, True]
                told = await wait_for(lambda: db.notifications.find_one(
                    {"user_id": admin["id"], "title": "New reply on a support ticket"}))
                assert told["params"]["focus"] == ticket["id"] and "Still closes" not in str(told)
                stored = (await cli.get(admin_url, headers=headers(admin))).json()
                assert stored["status"] == "Open" and stored["notes"][1]["from_user"] is True

                # Nobody else can read it or write on it.
                assert (await cli.get("/api/support/tickets", headers=headers(crc))).json() == []
                assert (await cli.post(f"{url}/messages", headers=headers(crc), json={"text": "hi"})).status_code == 404
                assert (await cli.post(f"{url}/messages", json={"text": "hi"})).status_code in (401, 403)

                # A patient's reply does not put their name in front of the admin; the notice opens their tickets.
                own = (await send(patient, category="Other", subject="Help", description="Please help")).json()
                await cli.post(f"/api/support/tickets/{own['id']}/messages", headers=headers(patient), json={"text": "More"})
                seen = (await cli.get(f"/api/admin/tickets/{own['id']}", headers=headers(admin))).json()
                assert patient["full_name"] not in str(seen)
                await cli.post(f"/api/admin/tickets/{own['id']}/notes", headers=headers(admin), json={"text": "Hello"})
                notice = await db.notifications.find_one({"user_id": patient["id"], "title": "MTB support replied"})
                assert notice["route"] == "/(app)/patient/profile" and notice["params"]["section"] == "tickets"

                # Staff get staff questions; patients keep theirs.
                staff = (await cli.get("/api/faq", params={"audience": "staff"})).json()
                sponsor = (await cli.get("/api/faq", params={"audience": "sponsor"})).json()
                plain = (await cli.get("/api/faq")).json()
                assert "add a patient" in str(staff) and "add a trial" in str(sponsor) and "miss a visit" in str(plain)
        finally:
            ids = [p["id"] for p in people]
            await db.users.delete_many({"id": {"$in": ids}})
            await db.support_tickets.delete_many({"user_id": {"$in": ids}})
            await db.notifications.delete_many({"user_id": {"$in": ids}})

    asyncio.new_event_loop().run_until_complete(flow())
