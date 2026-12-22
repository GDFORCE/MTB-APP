"""Who may view a trial that was shared with them, and what tells them about it.

Two kinds of share, both view only - they never let anyone edit the trial, add patients, upload files or open a
patient's record:

* ``org_trial_access`` ({org_id, trial_id, granted}): another organization. It covers that organization's sponsor, CRO,
  SMO and site users and its administrators; its other PIs and CRCs need a share or an invitation of their own.
* ``trial_shares`` ({trial_id, user_id, organization}): one PI or CRC of the sharer's own organization. It lapses when
  that person moves to another organization.

``server._can_work_on_trial`` holds the full-access rules; ``server._can_access_trial`` is either of the two.
"""
from __future__ import annotations

from typing import Any, List, Optional

import notify_service

INACTIVE = ("Suspended", "Deactivated", "Removed", "Inactive", "rejected")
ORG_ROLES = ("sponsor", "cro", "smo", "site")


def org_name(user: dict) -> str:
    return (user.get("organization") or "").strip()


async def shared_with(db: Any, user: dict, trial_id: Optional[str] = None) -> dict:
    """{trial id: the name for "Shared by ..."} of the trials ``user`` may view through a share (or of just one)."""
    org, one = org_name(user), {"trial_id": trial_id} if trial_id else {}
    staff = user.get("role") in ("pi", "crc")
    if not org or not (staff or user.get("role") in ORG_ROLES):
        return {}
    shared: dict = {}
    if not staff or user.get("org_admin"):
        organization = await db.organizations.find_one({"name": org}, {"_id": 0, "id": 1})
        grants = await db.org_trial_access.find({"org_id": organization["id"], "granted": True, **one},
                                                {"_id": 0}).to_list(2000) if organization else []
        shared = {g["trial_id"]: g.get("owner_org_name") or "another organization" for g in grants}
    if staff:
        rows = await db.trial_shares.find({"user_id": user["id"], "organization": org, **one}, {"_id": 0}).to_list(2000)
        shared.update({r["trial_id"]: r.get("shared_by_name") or org for r in rows})
    return shared


async def shared_by(db: Any, user: dict, trial_id: Optional[str]) -> Optional[str]:
    """Who shared this trial with ``user``; None when nobody did."""
    return (await shared_with(db, user, trial_id)).get(trial_id) if trial_id else None


async def owner_orgs(db: Any, trials: List[dict]) -> dict:
    """{trial id: the organization that decides who may open it}: the recorded owner, else the sponsor when it is an
    organization in the app, else the organization of the person who added the trial."""
    names = {(t.get("sponsor_name") or "").strip() for t in trials} - {""}
    creators = {row["id"]: org_name(row) for row in await db.users.find(
        {"id": {"$in": [t.get("created_by") for t in trials]}}, {"_id": 0, "id": 1, "organization": 1}).to_list(5000)}
    organizations = await db.organizations.find(
        {"$or": [{"id": {"$in": [t.get("owning_organization_id") for t in trials if t.get("owning_organization_id")]}},
                 {"name": {"$in": list(names | set(creators.values()) - {""})}}]}, {"_id": 0}).to_list(5000)
    by_id, by_name = {o["id"]: o for o in organizations}, {o["name"]: o for o in organizations}
    return {t["id"]: by_id.get(t.get("owning_organization_id")) or by_name.get((t.get("sponsor_name") or "").strip())
            or by_name.get(creators.get(t.get("created_by"), "")) for t in trials}


async def owned_trials(db: Any, org: dict) -> List[dict]:
    """The trials whose access this organization decides."""
    members = await db.users.distinct("id", {"organization": org["name"]})
    trials = await db.trials.find(
        {"$or": [{"owning_organization_id": org["id"]}, {"sponsor_name": org["name"]}, {"created_by": {"$in": members}}]},
        {"_id": 0, "id": 1, "title": 1, "protocol_id": 1, "sponsor_name": 1, "created_by": 1, "created_at": 1,
         "owning_organization_id": 1, "archived": 1}).sort("created_at", -1).to_list(2000)
    owners = await owner_orgs(db, trials)
    return [t for t in trials if (owners[t["id"]] or {}).get("id") == org["id"]]


async def org_admins(db: Any, name: str) -> List[dict]:
    return await db.users.find({"organization": name, "org_admin": True, "status": {"$nin": list(INACTIVE)}},
                               {"_id": 0, "id": 1}).to_list(100)


def label(trial: dict) -> str:
    return trial.get("protocol_id") or trial.get("title") or "a trial"


async def tell_request(db: Any, trial: dict, request: dict, user_ids: List[str]) -> None:
    for uid in user_ids:
        await notify_service.deliver(
            db, uid, code="S20", title=f"Trial access request · {label(trial)}",
            body=f"{request['org_name']} wants to open this trial.", kind="trial_access_request",
            key=f"trial-access:{request['id']}", route="/(app)/org-admin/trial-access-requests", params={"tab": "others"},
            extra={"trial_id": trial["id"], "request_id": request["id"]})


async def tell_shared(db: Any, trial: dict, sharer: str, user_ids: List[str], request_id: Optional[str] = None) -> None:
    """``attention`` keeps it in the person's Needs attention list until they open the trial."""
    for uid in user_ids:
        await db.notifications.update_many({"user_id": uid, "trial_id": trial["id"], "attention": True},
                                           {"$set": {"attention": False}})
        await notify_service.deliver(
            db, uid, code="S20", title="Trial access allowed", body=f"{sharer} allowed you to open {label(trial)}.",
            kind="trial_access_decision", route="/(app)/clinical/trial-summary", params={"id": trial["id"]},
            extra={"trial_id": trial["id"], "request_id": request_id, "shared_by": sharer, "attention": True})


async def tell_ended(db: Any, trial: dict, title: str, body: str, user_ids: List[str],
                     request_id: Optional[str] = None, personal: bool = False) -> None:
    """Declined or removed. An earlier "allowed" notice must no longer lead to a trial they cannot open."""
    target = {"route": "/(app)/clinical/my-trials", "params": {}} if personal else \
        {"route": "/(app)/org-admin/trial-access-requests", "params": {"tab": "others"}}
    for uid in user_ids:
        await db.notifications.update_many(
            {"user_id": uid, "trial_id": trial["id"], "kind": "trial_access_decision"},
            {"$set": {"attention": False, **target}})
        await notify_service.deliver(
            db, uid, code="S20", title=title, body=body, kind="trial_access_decision", **target,
            extra={"trial_id": trial["id"], "request_id": request_id})


async def opened(db: Any, user: dict, trial_id: str) -> None:
    """The person opened a trial shared with them: it no longer needs their attention."""
    await db.notifications.update_many({"user_id": user["id"], "trial_id": trial_id, "attention": True},
                                       {"$set": {"attention": False, "read": True}})


async def attention(db: Any, user: dict) -> List[dict]:
    """Trial-access rows for Needs attention: requests this administrator must answer, and trials newly shared."""
    rows: List[dict] = []
    if user.get("org_admin"):
        org = await db.organizations.find_one({"name": org_name(user)}, {"_id": 0}) if org_name(user) else None
        waiting = await db.trial_access_requests.find(
            {"status": "pending", "org_id": {"$ne": org["id"]}}, {"_id": 0}).sort("created_at", 1).to_list(1000) if org else []
        if waiting:
            trials = {t["id"]: t for t in await owned_trials(db, org)}
            rows += [{"id": r["id"], "type": "trial_access_request", "subtitle": r.get("org_name") or "An organization",
                      "title": f"Wants to open {label(trials[r['trial_id']])}", "trial_id": r["trial_id"]}
                     for r in waiting if r["trial_id"] in trials]
    notices = await db.notifications.find({"user_id": user["id"], "attention": True}, {"_id": 0}).sort(
        "created_at", -1).to_list(100)
    names = {t["id"]: label(t) for t in await db.trials.find(
        {"id": {"$in": [n["trial_id"] for n in notices]}}, {"_id": 0, "id": 1, "protocol_id": 1, "title": 1}).to_list(100)}
    rows += [{"id": n["id"], "type": "trial_access_allowed", "subtitle": n.get("shared_by") or "Trial access",
              "title": f"Allowed you to open {names[n['trial_id']]}", "trial_id": n["trial_id"]}
             for n in notices if n["trial_id"] in names]
    return rows
