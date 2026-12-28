"""Made-up organizations for the tests of 28 December 2026: a sponsor's trial at Apollo and Care, an SMO with two
hospitals, a hospital that may only look at the trial. Everything is removed again afterwards."""
import asyncio
import sys
import uuid
from datetime import timedelta
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server  # noqa: E402

LOOP = asyncio.new_event_loop()
db = server.db
KEPT = ("users", "organizations", "trials", "patients", "files", "invitations", "org_sites", "org_trial_access",
        "trial_shares", "trial_archives", "trial_team", "team_requests", "visit_instances", "schedule_versions", "ownership_transfers", "trial_briefs")


def run(coro):
    return LOOP.run_until_complete(coro)


async def call(method, path, who, **kw):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://t") as client:
        return await client.request(method, f"/api{path}", headers={
            "Authorization": f"Bearer {server.make_token(who['id'], who['role'], 'access')}"}, **kw)


class World:
    """``w.apollo_pi`` is a person, ``w.org('apollo')`` an organization, ``w.abc`` the sponsor's trial."""

    def __init__(self):
        self.run_id, self.people, self.orgs, self.trials, self.patients = uuid.uuid4().hex[:8], {}, {}, {}, {}
        self.start = server.now() - timedelta(days=30)
        for key, kind in (("apollo", "site"), ("care", "site"), ("pharma", "sponsor"), ("smo", "smo"), ("looker", "site")):
            self.orgs[key] = {"id": str(uuid.uuid4()), "name": f"{key.title()} {self.run_id}", "type": kind,
                              "name_key": server.organization_name_key(f"{key.title()} {self.run_id}")}
        self.north, self.south = f"North {self.run_id}", f"South {self.run_id}"
        self.person("sponsor", "sponsor", "pharma", True)
        for org in ("apollo", "care", "looker"):
            self.person(f"{org}_admin", "site", org, True)
            self.person(f"{org}_pi", "pi", org)
            self.person(f"{org}_crc", "crc", org)
        self.person("smo_admin", "smo", "smo", True)
        self.person("smo_office", "smo", "smo")
        for key, place in (("north", self.north), ("south", self.south)):
            self.person(f"{key}_pi", "pi", "smo", sites=[place], site=place)
            self.person(f"{key}_crc", "crc", "smo", sites=[place], site=place)
        self.trial("abc", "sponsor", "pharma")
        self.trial("own", "apollo_pi")

    def __getattr__(self, key):
        for group in ("people", "trials", "patients"):
            if key in self.__dict__.get(group, {}):
                return self.__dict__[group][key]
        raise AttributeError(key)

    def name(self, org):
        return self.orgs[org]["name"]

    def person(self, key, role, org, admin=False, **more):
        self.people[key] = {
            "id": str(uuid.uuid4()), "email": f"{key}.{self.run_id}@example.com", "full_name": f"{key} {self.run_id}", "role": role,
            "organization": self.orgs[org]["name"], "org_admin": admin, "status": "Active", "phone": "",
            "created_at": self.start + timedelta(minutes=len(self.people)), **more}
        return self.people[key]

    def trial(self, key, by, sponsor=None, **more):
        self.trials[key] = {"id": str(uuid.uuid4()), "title": f"{key} study", "protocol_id": f"{key.upper()}-{self.run_id}",
                            "created_by": self.people[by]["id"], "sponsor_name": self.orgs[sponsor]["name"] if sponsor else "",
                            "status": "active", "created_at": self.start, **more}
        return self.trials[key]

    def patient(self, key, trial, pi, crc=None, **more):
        self.patients[key] = {
            "id": str(uuid.uuid4()), "trial_id": self.trials[trial]["id"], "pi_id": self.people[pi]["id"] if pi else None,
            "crc_id": self.people[crc]["id"] if crc else None, "created_by": self.people[pi or crc]["id"], "status": "active",
            "full_name": f"Secret {key}", "subject_id": f"{key}-{self.run_id}", "created_at": self.start, **more}
        return self.patients[key]

    async def save(self):
        for coll, rows in (("organizations", self.orgs), ("users", self.people), ("trials", self.trials), ("patients", self.patients)):
            if rows:
                await db[coll].insert_many([{**row} for row in rows.values()])
        return self

    async def clean(self):
        ids = [r["id"] for g in (self.people, self.orgs, self.trials, self.patients) for r in g.values()]
        for coll in KEPT:
            await db[coll].delete_many({"$or": [{k: {"$in": ids}} for k in (
                "id", "trial_id", "org_id", "owner_id", "user_id", "created_by", "scope.id", "invited_by", "patient_id")]})
        await db.notifications.delete_many({"user_id": {"$in": ids}})
