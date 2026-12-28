"""Where am I signed in (no. 289), the automatic sign-out keeps the phone's notices (no. 287), and the last 10 passwords (no. 293).

Needs the local Mongo (MONGO_URL); never run it against a shared database.
"""
import asyncio
import sys
import uuid
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import password_history  # noqa: E402
import server  # noqa: E402

PASSWORD = "Password1!"
PHONE, COMPUTER = "phone-0123456789abcdef", "computer-0123456789abcdef"


async def _person(db):
    uid = str(uuid.uuid4())
    await db.users.insert_one({"id": uid, "email": f"dev-{uid[:8]}@example.com", "full_name": "Dev Test", "role": "crc", "status": "Active",
                               "hashed_password": server.pwd_ctx.hash(PASSWORD), "created_at": server.now()})
    return uid, f"dev-{uid[:8]}@example.com"


async def _remove(db, uid):
    await db.users.delete_many({"id": uid})
    for coll in (db.refresh_tokens, db.push_tokens, db.audit_logs, db.user_devices, db.notifications):
        await coll.delete_many({"user_id": uid})


def _client():
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://testserver")


def test_one_row_for_each_device():
    async def flow():
        db = server.db
        uid, email = await _person(db)
        try:
            async with _client() as cli:
                def on(device, name, session=None):
                    return {"X-MTB-Device-Id": device, "X-MTB-Device": name, **({"Authorization": f"Bearer {session['access_token']}"} if session else {})}

                async def login(device, name):
                    return (await cli.post("/api/auth/login", json={"email": email, "password": PASSWORD}, headers=on(device, name))).json()

                async def notices():
                    return await db.notifications.count_documents({"user_id": uid, "code": "S28"})

                phone = await login(PHONE, "Samsung A54")
                assert await notices() == 0                       # the first one is no news
                token = f"ExponentPushToken[{uid}]"
                await cli.post("/api/push/register", json={"token": token, "platform": "android"}, headers=on(PHONE, "Samsung A54", phone))

                # Signed out by itself after 15 minutes: the phone goes on getting the notices, and coming back is nothing new.
                await cli.post("/api/auth/logout", json={"refresh_token": phone["refresh_token"]})
                assert await db.push_tokens.count_documents({"user_id": uid}) == 1
                phone = await login(PHONE, "Samsung A54")
                assert await notices() == 0 and await db.user_devices.count_documents({"user_id": uid}) == 1

                computer = await login(COMPUTER, "Chrome on Windows")
                assert await notices() == 1
                said = await db.notifications.find_one({"user_id": uid, "code": "S28"})
                assert "Chrome on Windows" in said["body"] and said["route"].endswith("change-password")
                await login(COMPUTER, "Chrome on Windows")
                assert await notices() == 1                       # once for each device

                rows = (await cli.get("/api/account/devices", headers=on(PHONE, "Samsung A54", phone))).json()
                assert [(r["name"], r["here"], r["signed_in"], r["new"]) for r in rows] == [
                    ("Samsung A54", True, True, False), ("Chrome on Windows", False, True, True)]
                own = await cli.post(f"/api/account/devices/{rows[0]['id']}/sign-out", headers=on(PHONE, "Samsung A54", phone))
                assert own.status_code == 400

                # From the computer: the phone's session and its notices end.
                rows = (await cli.get("/api/account/devices", headers=on(COMPUTER, "Chrome on Windows", computer))).json()
                other = next(r for r in rows if not r["here"])
                left = (await cli.post(f"/api/account/devices/{other['id']}/sign-out", headers=on(COMPUTER, "Chrome on Windows", computer))).json()
                assert [r["name"] for r in left] == ["Chrome on Windows"]
                assert await db.push_tokens.count_documents({"user_id": uid}) == 0
                assert (await cli.get("/api/auth/me", headers=on(PHONE, "Samsung A54", phone))).status_code == 401
                assert (await cli.get("/api/auth/me", headers=on(COMPUTER, "Chrome on Windows", computer))).status_code == 200

                phone = await login(PHONE, "Samsung A54")
                left = (await cli.post("/api/account/devices/others/sign-out", headers=on(COMPUTER, "Chrome on Windows", computer))).json()
                assert len(left) == 1 and (await cli.get("/api/auth/me", headers=on(PHONE, "Samsung A54", phone))).status_code == 401
                assert (await cli.get("/api/auth/me", headers=on(COMPUTER, "Chrome on Windows", computer))).status_code == 200
                assert "old_passwords" not in (await cli.get("/api/auth/me", headers=on(COMPUTER, "", computer))).json()

                # Signed in before this list existed: the phone that asks is "This one", never an unknown one to sign out.
                await db.user_devices.delete_many({"user_id": uid})
                rows = (await cli.get("/api/account/devices", headers=on(COMPUTER, "Chrome on Windows", computer))).json()
                assert (rows[0]["name"], rows[0]["here"], rows[0]["new"]) == ("Chrome on Windows", True, False)
                assert all(r["id"].startswith("session:") for r in rows[1:]) and await notices() == 1
        finally:
            await _remove(db, uid)

    asyncio.new_event_loop().run_until_complete(flow())


def test_none_of_the_last_ten_passwords():
    from passlib.context import CryptContext
    quick = CryptContext(schemes=["bcrypt"], bcrypt__rounds=4)

    async def refused(user, password):
        try:
            await password_history.refuse_used(quick, user, password)
            return False
        except server.HTTPException as error:
            assert error.detail == "You used this password before. Please choose another one."
            return True

    async def flow():
        user = {"hashed_password": quick.hash("P0")}
        for n in range(1, 11):
            assert not await refused(user, f"P{n}")
            user = {**password_history.after_change(user), "hashed_password": quick.hash(f"P{n}")}
        assert len(user["old_passwords"]) == 9
        assert await refused(user, "P10") and await refused(user, "P1")
        assert not await refused(user, "P0")                      # eleven back

    asyncio.new_event_loop().run_until_complete(flow())


def test_a_tester_moves_their_own_day_and_nobody_can_on_a_real_system(monkeypatch):
    async def flow():
        db = server.db
        (uid, email), (other, other_email) = await _person(db), await _person(db)

        @server.app.get("/api/_day_for_test")
        async def day_for_test(user=server.Depends(server.current_user)):
            return {"today": server.local_day.today().isoformat()}

        try:
            async with _client() as cli:
                async def login(address):
                    r = (await cli.post("/api/auth/login", json={"email": address, "password": PASSWORD})).json()
                    return {"Authorization": f"Bearer {r['access_token']}"}

                async def today(who):
                    return (await cli.get("/api/_day_for_test", headers=who)).json()["today"]

                mine, theirs = await login(email), await login(other_email)
                real = await today(mine)
                assert (await cli.get("/api/system")).json() == {"test": False, "day": None, "zone": ""}
                assert (await cli.put("/api/system/day", json={"day": "2027-01-14"}, headers=mine)).status_code == 403

                monkeypatch.setenv("TEST_SYSTEM", "true")
                assert (await cli.get("/api/system")).json() == {"test": True, "day": None, "zone": ""}      # before the sign-in too
                assert (await cli.put("/api/system/day", json={"day": "2027-01-14"}, headers=mine)).status_code == 200
                assert await today(mine) == "2027-01-14" and await today(theirs) == real
                row = await db.audit_logs.find_one({"user_id": uid}, sort=[("created_at", -1)])
                assert row["created_at"].date() == server.now().date()
                monkeypatch.delenv("TEST_SYSTEM")
                assert await today(mine) == real                         # switched off: the kept day counts for nothing
                monkeypatch.setenv("TEST_SYSTEM", "true")
                await cli.put("/api/system/day", json={"day": None}, headers=mine)
                assert await today(mine) == real

                about = (await cli.get("/api/system/about", headers=mine)).json()
                assert about["ai"]["models"] and about["server"] == server.system_info.VERSION and about["news"] == []
        finally:
            await _remove(db, uid)
            await _remove(db, other)

    asyncio.new_event_loop().run_until_complete(flow())
