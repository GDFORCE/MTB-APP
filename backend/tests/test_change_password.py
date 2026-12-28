"""Change password: the five rules, not the old password again, and other devices signed out.

Needs the local Mongo (MONGO_URL); never run it against a shared database.
"""
import asyncio
import sys
import uuid
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402

OLD, NEW = "Password1!", "Changed2@"


def test_change_password_rules_and_other_devices():
    uid = str(uuid.uuid4())
    email = f"pw-{uid[:8]}@example.com"

    async def flow():
        db = server.db
        await db.users.insert_one({
            "id": uid, "email": email, "full_name": "Pw Test", "role": "pi", "status": "Active",
            "hashed_password": server.pwd_ctx.hash(OLD), "created_at": server.now()})
        await db.push_tokens.insert_one({"user_id": uid, "token": f"ExponentPushToken[{uid}]"})
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app),
                                         base_url="http://testserver") as cli:
                async def login(password):
                    return await cli.post("/api/auth/login", json={"email": email, "password": password})

                async def me(token):
                    return (await cli.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})).status_code

                async def renew(session):
                    return await cli.post("/api/auth/refresh", json={"refresh_token": session["refresh_token"]})

                async def change(session, current, new, **extra):
                    return await cli.post(
                        "/api/auth/change-password", headers={"Authorization": f"Bearer {session['access_token']}"},
                        json={"current_password": current, "new_password": new, **extra})

                mine, other = (await login(OLD)).json(), (await login(OLD)).json()
                await asyncio.sleep(1.1)   # a token's issue time is in whole seconds

                for current, new, words in (("Wrong1!aa", NEW, "current password"), (OLD, OLD, "used this password before"),
                                            (OLD, "alllowercase", "uppercase"), (OLD, "NoSymbol12", "special"),
                                            (OLD, "Ab1!", "8 characters")):
                    refused = await change(mine, current, new, sign_out_others=True)
                    assert refused.status_code == 400 and words in refused.json()["detail"], refused.text
                assert await me(other["access_token"]) == 200

                ok = await change(mine, OLD, NEW, sign_out_others=True, refresh_token=mine["refresh_token"])
                assert ok.status_code == 200, ok.text
                assert await me(ok.json()["access_token"]) == 200       # this phone goes on
                assert await me(other["access_token"]) == 401           # the other phone is out at once
                assert (await renew(other)).status_code == 401
                again = await renew(mine)                               # and this one can renew later
                assert again.status_code == 200 and await me(again.json()["access_token"]) == 200
                assert await db.push_tokens.count_documents({"user_id": uid}) == 0
                assert (await login(OLD)).status_code == 401 and (await login(NEW)).status_code == 200

                # An older app that does not ask for it: the others are signed out all the same, this phone stays in.
                second = (await login(NEW)).json()
                await asyncio.sleep(1.1)
                assert "used this password before" in (await change(again.json(), NEW, OLD)).json()["detail"]
                old_app = await change(again.json(), NEW, "Third3@pw")
                assert old_app.status_code == 200 and await me(second["access_token"]) == 401
                assert (await renew(again.json())).status_code == 200
        finally:
            await db.users.delete_many({"id": uid})
            for coll in (db.refresh_tokens, db.push_tokens, db.audit_logs):
                await coll.delete_many({"user_id": uid})

    asyncio.new_event_loop().run_until_complete(flow())
