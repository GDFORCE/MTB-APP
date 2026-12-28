"""Why somebody was changed (screen 301); 2026-12-28, owner. "Who may still get in?" (screen 300) was taken out again."""
import change_reason
import server
from test_archived_and_site_numbers import get, org, someone
from test_audit_trail import auth
from test_new_schedule_to_confirm import send
from test_registration_fixes import client, run


def test_why_somebody_was_changed_is_read_by_administrators_only():
    async def flow():
        care = await org("Care", "site")
        head, pi, crc = await someone("site", care, "head", org_admin=True), await someone("pi", care, "pi"), await someone("crc", care, "crc")
        await send(head, "POST", f"/org/{care['id']}/members/{pi['id']}/make-admin", {"reason": "a"}, 422)
        await send(head, "POST", f"/org/{care['id']}/members/{pi['id']}/make-admin", {"reason": "Runs the study team"}, 200)
        await send(head, "DELETE", f"/org/{care['id']}/members/{crc['id']}", {"reason": "Account not safe"}, 200)
        rows = {r["action"]: r["reason"] for r in (await get(head, "/audit/entries"))["items"] if r["action"].startswith("org.member")}
        assert rows == {"org.member_make_admin": "Runs the study team", "org.member_remove": "Account not safe"}
        told = await server.db.notifications.find({"user_id": {"$in": [pi["id"], crc["id"]]}}).to_list(None)
        assert "Runs the study team" not in str(told) and "not safe" not in str(told)
        async with client() as cli:                                      # an older app asks nothing
            other = await someone("crc", care, "other")
            assert (await cli.delete(f"/api/org/{care['id']}/members/{other['id']}", headers=auth(head))).status_code == 200
        row = await server.db.audit_logs.find_one({"action": "org.member_remove", "target_id": other["id"]})
        assert row["reason"] == change_reason.OLDER_APP
    run(flow())
