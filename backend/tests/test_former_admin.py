"""Whoever hands the administrator's rights over keeps none of them, with the same sign-in (owner, 2026-12-28)."""
import json
import uuid

import pytest

from world_orgs import World, call, db, run, server
import org_routes  # after server


@pytest.fixture()
def w():
    world = World()
    world.person("sponsor_next", "sponsor", "pharma")
    world.trial("smo_own", "north_pi")
    run(world.save())
    yield world
    run(world.clean())


def needs_admin(dependant):
    return dependant.call is org_routes.org_admin_ctx or any(needs_admin(d) for d in dependant.dependencies)


def admin_routes(org_id):
    """Every address whose door is ``org_admin_ctx``, read from the server itself: a new one is tested too."""
    for route in server.app.routes:
        if getattr(route, "dependant", None) and needs_admin(route.dependant):
            path = route.path.removeprefix("/api").replace("{org_id}", org_id)
            for method in route.methods:
                yield method, "/".join(str(uuid.uuid4()) if part.startswith("{") else part for part in path.split("/"))


async def transfer(w, org, old, new):
    path = f"/org/{w.orgs[org]['id']}/ownership-transfer"
    asked = await call("POST", path, old, json={"successor_id": new["id"], "reason": "Another job", "handover": "keep"})
    assert asked.status_code == 200, asked.text
    assert (await call("POST", f"{path}/{asked.json()['id']}/accept", new)).status_code == 200


async def refused(method, path, who, **kw):
    r = await call(method, path, who, **kw)
    assert r.status_code == 403, f"{method} {path}: {r.status_code} {r.text[:200]}"


def test_every_administrator_page_asks_the_database_each_time(w):
    async def go():
        for org, old, new in (("smo", w.smo_admin, w.smo_office), ("pharma", w.sponsor, w.sponsor_next), ("apollo", w.apollo_admin, w.apollo_pi)):
            org_id = w.orgs[org]["id"]
            routes = list(admin_routes(org_id))
            assert len(routes) > 20
            assert (await call("GET", f"/org/{org_id}/members", old)).status_code == 200
            await refused("GET", f"/org/{org_id}/members", new)
            await transfer(w, org, old, new)
            for method, path in routes:
                await refused(method, path, old)
            # The new administrator needs no new sign-in.
            assert (await call("GET", f"/org/{org_id}/members", new)).status_code == 200
            me = (await call("GET", "/auth/me", old)).json()
            assert not me["org_admin"] and me["id"] == old["id"]
            assert (await call("GET", "/auth/me", new)).json()["org_admin"]
    run(go())


def test_the_other_things_only_an_administrator_does(w):
    async def go():
        trial, site = w.abc["id"], str(uuid.uuid4())
        invitation = {"email": f"someone.{w.run_id}@example.com", "role": "pi", "full_name": "Some One"}
        await transfer(w, "pharma", w.sponsor, w.sponsor_next)
        staff = f"/patients/invite/staff?trial_id={w.smo_own['id']}"
        assert (await call("GET", staff, w.smo_admin)).status_code == 200
        await transfer(w, "smo", w.smo_admin, w.smo_office)
        for method, path, body in (
            ("POST", "/invitations", {**invitation, "org": w.name("pharma")}),
            ("GET", f"/sponsor/pi-lookup?email=pi.{w.run_id}@example.com", None),
            ("POST", "/sponsor/pi-hospitals", {"sites": []}),
            ("POST", f"/sponsor/trials/{trial}/sites", {"name": "Apollo", "city": "Chennai", "state": "Tamil Nadu", "pi_name": "Dr Kiran Das",
                                                        "pi_email": f"pi.{w.run_id}@example.com", "department": "Oncology"}),
            ("PUT", f"/sponsor/trials/{trial}/sites/{site}/pi", {"pi_name": "Dr Kiran Das", "pi_email": f"pi.{w.run_id}@example.com"}),
            ("DELETE", f"/sponsor/trials/{trial}/sites/{site}", None),
        ):
            await refused(method, path, w.sponsor, **({"json": body} if body is not None else {}))
        await refused("GET", staff, w.smo_admin)
        assert (await call("GET", staff, w.smo_office)).status_code == 200
        # A trial of their own organization stays readable, without the administrator's buttons.
        seen = await call("GET", f"/trials/{trial}", w.sponsor)
        assert seen.status_code == 200 and '"can_add_site": true' not in json.dumps(seen.json())
        assert await db.users.count_documents({"organization": w.name("pharma"), "org_admin": True}) == 1
    run(go())
