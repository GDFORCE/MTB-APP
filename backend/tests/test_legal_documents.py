"""GET /api/legal: staff read the staff wording until an admin publishes a version, then everyone reads that one."""
import asyncio
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server  # noqa: E402


def test_staff_wording_until_a_version_is_published():
    async def flow():
        saved = await server.db.app_content.find_one({"key": "terms"})
        await server.db.app_content.delete_one({"key": "terms"})
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://t") as client:
                async def blocks(path):
                    answer = await client.get(f"/api/legal/{path}")
                    assert answer.status_code == 200, answer.text
                    return answer.json()["blocks"]
                assert await blocks("terms") == server.DEFAULT_LEGAL["terms"]["blocks"]        # patients: unchanged
                assert await blocks("terms?audience=staff") == server.STAFF_TERMS_BLOCKS
                assert await blocks("privacy?audience=staff") == server.STAFF_PRIVACY_BLOCKS
                assert await blocks("privacy") == server.DEFAULT_LEGAL["privacy"]["blocks"]
                new = [{"heading": "ToS v2.2", "body": "Published"}]
                await server.db.app_content.update_one({"key": "terms"}, {"$set": {"blocks": new, "version": "2.2"}})
                assert await blocks("terms?audience=staff") == new == await blocks("terms")
                assert (await client.get("/api/legal/terms?audience=other")).status_code == 422
        finally:
            await server.db.app_content.delete_one({"key": "terms"})
            if saved:
                await server.db.app_content.insert_one(saved)
    asyncio.new_event_loop().run_until_complete(flow())
