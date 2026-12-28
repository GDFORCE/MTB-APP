"""Add Patient names only people of one's own organization, also in a trial that several hospitals run (no. 92)."""
import pytest

from world_orgs import World, call, run


@pytest.fixture()
def w():
    world = World()
    for n, pi, crc in (("a1", "apollo_pi", "apollo_crc"), ("c1", "care_pi", "care_crc"), ("n1", "north_pi", "north_crc"), ("s1", "south_pi", "south_crc")):
        world.patient(n, "abc", pi, crc)
    run(world.save())
    yield world
    run(world.clean())


def test_a_hospital_and_an_smo_see_their_own_people(w):
    async def go():
        for admin, pis, crcs in ((w.apollo_admin, [w.apollo_pi], [w.apollo_crc]), (w.care_admin, [w.care_pi], [w.care_crc]),
                                 (w.smo_admin, [w.north_pi, w.south_pi], [w.north_crc, w.south_crc])):
            r = await call("GET", f"/patients/invite/staff?trial_id={w.abc['id']}", admin)
            assert r.status_code == 200, r.text
            body = r.json()
            assert {p["id"] for p in body["pis"]} == {p["id"] for p in pis}
            assert {p["crc"] for p in body["pis"]} == {p["full_name"] for p in crcs}
            # Nobody of another organization anywhere in the answer, and another hospital's PI is not taken when named.
            others = [p for k, p in w.people.items() if p["organization"] != admin["organization"]]
            assert not [p["full_name"] for p in others if p["full_name"] in r.text or p["id"] in r.text]
            other = w.care_pi if admin is not w.care_admin else w.apollo_pi
            named = (await call("GET", f"/patients/invite/staff?trial_id={w.abc['id']}&pi_id={other['id']}", admin)).json()
            assert named["pi"] is None and other["full_name"] not in str(named)
        # At the SMO each PI comes with their own clinic.
        rows = (await call("GET", f"/patients/invite/staff?trial_id={w.abc['id']}", w.smo_admin)).json()["pis"]
        assert {p["hospital"] for p in rows} == {w.north, w.south}
    run(go())
