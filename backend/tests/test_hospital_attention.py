"""Two approved screen changes of 27 December 2026: Needs Attention for a hospital's and an SMO's own people (No. 2), and
no box for what the app itself keeps ("Missed visits", No. 146)."""
import json
import sys
import uuid
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import brief_service  # noqa: E402
import local_day  # noqa: E402
import pytest  # noqa: E402
import server  # noqa: E402
from test_archived_and_site_numbers import archive, get, org, patient, someone, trial  # noqa: E402
from test_audit_trail import auth  # noqa: E402
from test_registration_fixes import client, run  # noqa: E402
from test_right_numbers import BRIEF, CODE, LATE  # noqa: E402

VISITS = {"overdue_visit", "window_closes_today", "visit_today"}


def test_a_hospital_sees_its_own_late_visits_by_number_with_the_pi_to_ask():
    async def flow():
        care, apollo = await org("Care", "site"), await org("Apollo", "site")
        pi, two, desk = [await someone(r, care, w) for r, w in (("pi", "Pi"), ("pi", "Two"), ("site", "Desk"))]
        other, away = await someone("pi", apollo, "Other"), await someone("site", apollo, "Away")
        study = await trial(pi, title="Asthma study")
        late, old = await patient(study, pi, LATE), await patient(study, two, brief=None)
        theirs = await patient(study, other, LATE)
        await server.db.visit_instances.insert_one({
            "id": str(uuid.uuid4()), "patient_id": old["id"], "trial_id": study["id"], "name": "Old visit", "status": "scheduled",
            "scheduled_date": server.now() - timedelta(days=9), "window_end": server.now() - timedelta(days=6)})
        rows = await get(desk, "/site/attention")
        assert {r["patient_id"] for r in rows} == {late["id"], old["id"]} and {r["type"] for r in rows} <= VISITS
        mine = await get(pi, "/tasks")
        ids = lambda items: sorted(r["id"] for r in items if r["type"] in VISITS and r["patient_id"] == late["id"])
        assert ids(rows) == ids(mine) != []                                   # what the PI is asked for, no more and no less
        by = {r["patient_id"]: r for r in rows}
        assert by[late["id"]]["pi_name"] == pi["full_name"] and by[old["id"]]["pi_name"] == two["full_name"]
        assert by[late["id"]]["subtitle"] == late["subject_id"] and (by[late["id"]]["trial_name"], by[late["id"]]["trial_code"]) == (study["title"], study["protocol_id"])
        said = json.dumps(rows)
        assert late["full_name"] not in said and old["full_name"] not in said and theirs["subject_id"] not in said
        home = await get(desk, "/site/dashboard")
        assert sorted(r["id"] for r in home["attention"]) == sorted(r["id"] for r in rows) and home["access_tasks"] == []
        # "This week" by trial: visits near today of the own patients, by id and never by name.
        near = home["near_visits"]
        assert all(set(v) == {"day", "trial_id", "protocol_id", "title", "patient"} for v in near) and late["full_name"] not in json.dumps(near)
        assert all(abs((date.fromisoformat(v["day"]) - local_day.today()).days) <= 6 for v in near) and theirs["id"] not in {v["patient"] for v in near}
        assert {r["patient_id"] for r in await get(away, "/site/attention")} <= {theirs["id"]}
        async with client() as cli:
            assert (await cli.get("/api/site/attention", headers=auth(pi))).status_code == 403
        await archive(study)
        assert await get(desk, "/site/attention") == [] == (await get(desk, "/site/dashboard"))["attention"]
    run(flow())


def with_box():
    return {**BRIEF, "inputs": [*(BRIEF.get("inputs") or []), {"id": "missed_visits", "type": "map", "stage": "ongoing"}]}


def test_the_missed_visits_box_is_gone_and_an_old_entry_harms_nobody():
    async def flow():
        care = await org("Care", "site")
        pi, desk = await someone("pi", care, "Pi"), await someone("site", care, "Desk")
        study = await trial(pi)
        await server.db.trial_briefs.update_one({"trial_id": study["id"]}, {"$set": {"brief": with_box()}})
        vid = BRIEF["visits"][-1]["id"]
        typed = [{"value": "Visit 3", "date": "2026-12-25"}]
        record = {**LATE, "visits": {**LATE["visits"], vid: [{"n": 1, "date": "2026-12-20", "status": "missed"}]}}
        good, hurt = await patient(study, pi, LATE), await patient(study, pi, {**record, "inputs": {**record["inputs"], "missed_visits": typed}})
        for who, path in ((pi, "/patients"), (pi, "/pi/dashboard"), (pi, "/tasks"), (pi, "/brief/attention"), (desk, "/site/dashboard"),
                          (desk, "/site/attention")):
            assert good["subject_id"] in json.dumps(await get(who, path)), path
        page = await get(pi, f"/patients/{hurt['id']}/brief")
        assert not page["schedule"].get("error") and "missed_visits" not in [i["id"] for i in page["brief"]["inputs"]]

        async def save(row, rec):
            async with client() as cli:
                revision = (await server.db.patients.find_one({"id": row["id"]}))["brief_revision"]
                return await cli.put(f"/api/patients/{row['id']}/brief", headers=auth(pi), json={"record": rec, "revision": revision})
        r = await save(good, {**LATE, "inputs": {**LATE["inputs"], "missed_visits": typed}})
        assert r.status_code == 422 and "Open the visit" in r.json()["detail"]
        r = await save(hurt, page["record"])                                  # any next save drops the old entry
        assert r.status_code == 200, r.text
        stored = (await server.db.patients.find_one({"id": hurt["id"]}))["brief"]["record"]
        assert "missed_visits" not in stored["inputs"] and stored["visits"] == record["visits"]
    run(flow())


def test_a_schedule_that_breaks_closes_only_that_patient(monkeypatch):
    async def flow():
        care = await org("Care", "site")
        pi = await someone("pi", care, "Pi")
        study = await trial(pi)
        good, bad = await patient(study, pi, LATE), await patient(study, pi, {**LATE, "mark": "bad"})
        real = brief_service.dates

        def dates(doc, record, *rest):
            if record.get("mark"):
                raise TypeError("broken")
            return real(doc, record, *rest)
        monkeypatch.setattr(brief_service, "dates", dates)
        for path in ("/patients", "/pi/dashboard"):
            said = json.dumps(await get(pi, path))
            assert good["subject_id"] in said and bad["subject_id"] in said
        assert good["id"] in json.dumps(await get(pi, "/tasks"))
        assert (await get(pi, f"/patients/{bad['id']}/brief"))["schedule"]["error"] == brief_service.NOT_WORKED_OUT
    run(flow())


@pytest.mark.parametrize("name", ["missed_visits", "events", "horizon_days", "actual_visit_dates"])
def test_an_entry_never_replaces_what_the_app_tells_the_template(name):
    out = brief_service.to_inputs(BRIEF, {"inputs": {name: [{"value": "x", "date": "2026-12-25"}]}, "visits": {}})
    assert out[name] != "x" and CODE
