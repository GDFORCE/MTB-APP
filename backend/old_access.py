"""Access to a trial that was given to another organization before 28 December 2026 (``org_trial_access``), when trials
were still shared. The owner ends it only after reading the list: ``given`` makes the list and changes nothing, ``end``
ends the rows that were agreed on. Nothing in the app calls ``end``.

    python -X utf8 old_access.py                 the list, for the database in MONGO_URL / DB_NAME (read only)
    python -X utf8 old_access.py end <id> ...    ends the rows with these ids, after the owner's yes"""
from __future__ import annotations

import asyncio
import os
import sys
from datetime import datetime, timezone
from typing import Any, List

import trial_access


async def close_waiting(db: Any) -> int:
    """Requests nobody can answer any more are closed, not deleted. Safe to run again."""
    done = await db.trial_access_requests.update_many({"status": "pending"}, {"$set": {
        "status": "closed", "closed_at": datetime.now(timezone.utc), "decision_reason": "Trials are no longer shared between organizations"}})
    return done.modified_count


async def given(db: Any) -> List[dict]:
    """One row for each organization that may still look at another's trial."""
    rows = await db.org_trial_access.find({"granted": True}, {"_id": 0}).to_list(None)
    trials = {t["id"]: t for t in await db.trials.find({"id": {"$in": [r["trial_id"] for r in rows]}}, {"_id": 0}).to_list(None)}
    orgs = {o["id"]: o for o in await db.organizations.find({"id": {"$in": [r["org_id"] for r in rows]}}, {"_id": 0}).to_list(None)}
    owners, out = await trial_access.owner_orgs(db, list(trials.values())), []
    for row in rows:
        trial, org = trials.get(row["trial_id"]), orgs.get(row["org_id"])
        if not trial or not org:
            continue
        owner = owners.get(trial["id"]) or {}
        members = await trial_access.members_of(db, org["name"])
        picked = await db.trial_shares.distinct("user_id", {"trial_id": trial["id"], "organization": org["name"]})
        out.append({
            "id": row.get("id") or f"{row['org_id']}:{row['trial_id']}", "trial": trial_access.label(trial), "given_by": owner.get("name") or row.get("owner_org_name") or "",
            "to": org["name"], "type": org.get("type") or "", "given_at": row.get("granted_at"),
            "patients": await db.patients.count_documents({"trial_id": trial["id"], **trial_access.patients_of(members)}),
            "works_there": await trial_access.has_trial(db, org["name"], trial),
            "people": sorted(p.get("full_name") or p["id"] for p in await db.users.find({"id": {"$in": picked}}, {"_id": 0, "id": 1, "full_name": 1}).to_list(None)),
            # After it ends the one that got the trial only this way cannot open it any more.
            "sponsor_and_cro": {owner.get("type"), org.get("type")} == {"sponsor", "cro"},
            "org_id": org["id"], "trial_id": trial["id"]})
    return sorted(out, key=lambda r: (r["given_by"], r["trial"], r["to"]))


async def end(db: Any, ids: List[str], write_audit: Any, by: dict) -> List[dict]:
    """Ends these rows of the list. They stay stored as ended; the organization's administrators and the picked people get
    one notice each. Whoever has patients or a site there keeps the trial through them."""
    now, done = datetime.now(timezone.utc), []
    for row in [r for r in await given(db) if r["id"] in ids]:
        trial = await db.trials.find_one({"id": row["trial_id"]}, {"_id": 0})
        changed = await db.org_trial_access.update_one({"org_id": row["org_id"], "trial_id": row["trial_id"], "granted": True},
                                                       {"$set": {"granted": False, "revoked_at": now, "ended": "no more sharing"}})
        if not changed.modified_count:
            continue
        mine = {"trial_id": row["trial_id"], "organization": row["to"]}
        picked = await db.trial_shares.distinct("user_id", mine)
        for share in await db.trial_shares.find(mine).to_list(None):
            await db.trial_shares_ended.replace_one({"_id": share["_id"]}, {**share, "ended_at": now}, upsert=True)
        await db.trial_shares.delete_many(mine)
        await db.trial_access_requests.update_many({"org_id": row["org_id"], "trial_id": row["trial_id"], "status": "granted"},
                                                   {"$set": {"status": "revoked", "revoked_at": now, "revoked_by_name": by.get("full_name") or ""}})
        admins = [a["id"] for a in await trial_access.org_admins(db, row["to"])]
        await trial_access.tell_ended(db, trial, "Trial access removed", f"{row['trial']} is no longer shared with your organization.", admins)
        await trial_access.tell_ended(db, trial, "Trial access removed", f"{row['trial']} is no longer shared with you.",
                                      [p for p in picked if p not in admins], personal=True)
        await write_audit(by, "org.trial_access_revoke", f"Access of {row['to']} to trial {row['trial']} ended", target_id=row["id"],
                          trial_id=row["trial_id"], org_id=row["org_id"])
        done.append(row)
    return done


def words(rows: List[dict]) -> str:
    lines = ["| id | Trial | Given by | To | Type | Patients there | People picked | Sponsor and CRO |", "|---|---|---|---|---|---|---|---|"]
    lines += [f"| {r['id']} | {r['trial']} | {r['given_by']} | {r['to']} | {r['type']} | {r['patients'] or 'none'}"
              f"{'' if r['patients'] or not r['works_there'] else ' (has a site)'} | {', '.join(r['people']) or 'nobody'} | "
              f"{'YES' if r['sponsor_and_cro'] else ''} |" for r in rows]
    return "\n".join(lines) if rows else "No organization can look at another's trial."


async def _main(args: List[str]) -> None:
    from motor.motor_asyncio import AsyncIOMotorClient
    if args[:1] == ["end"]:
        import server
        print(words(await end(server.db, args[1:], server.write_audit, {"id": "", "full_name": "MyTrialBoard", "role": "admin"})))
        return
    print(words(await given(AsyncIOMotorClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]])))


if __name__ == "__main__":
    asyncio.run(_main(sys.argv[1:]))
