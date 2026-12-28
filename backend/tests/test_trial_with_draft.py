"""POST /api/trials keeps the new trial's id with the analysed protocol it was made from (owner, 2026-12-28)."""
from world_orgs import World, call, db, run


def test_the_draft_knows_the_trial_made_from_it():
    w = World()

    async def go():
        await w.save()
        await db.trial_drafts.insert_one({"_id": f"{w.sponsor['id']}:sha1", "user_id": w.sponsor["id"], "sha": "sha1", "status": "done"})
        try:
            body = {"title": "New study", "protocol_id": f"NEW-{w.run_id}", "phase": "Phase 2", "condition": "Asthma"}
            old_app = await call("POST", "/trials", w.sponsor, json={**body, "draft": "sha1"})
            assert (old_app.status_code, old_app.json()["detail"]) == (426, "Please update the app to save this trial.")
            assert not await db.trials.find_one({"protocol_id": body["protocol_id"]}) and await db.trial_drafts.find_one({"sha": "sha1"})
            made = (await call("POST", "/trials", w.sponsor, json={**body, "approved": True, "draft": "sha1"})).json()
            w.trials["new"] = made
            assert "draft" not in await db.trials.find_one({"id": made["id"]})
            drafts = (await call("GET", "/brief/drafts", w.sponsor)).json()["drafts"]
            assert [d["trialId"] for d in drafts] == [made["id"]]
            # A trial without a schedule is still accepted by the server: the schedule is attached right after.
            plain = await call("POST", "/trials", w.apollo_pi, json={**body, "approved": True, "draft": "sha1"})
            assert plain.status_code == 200
            w.trials["plain"] = plain.json()
            assert (await db.trial_drafts.find_one({"sha": "sha1", "user_id": w.sponsor["id"]}))["trial_id"] == made["id"]
        finally:
            await db.trial_drafts.delete_many({"user_id": w.sponsor["id"]})
            await w.clean()
    run(go())
