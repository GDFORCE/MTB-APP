"""Blinded trials (2026-12-28, owner; screen 253): the treatment group is known only to unblinded people, and nothing else in
the app gives it away."""
import json

from test_archived_and_site_numbers import get, org, someone, trial
from test_audit_trail import auth
from test_new_schedule_to_confirm import send
from test_registration_fixes import client, run
from test_right_numbers import day

import blinding
import server

BRIEF = {"visits": [{"id": v, "name": n} for v, n in (("V1", "Visit 1"), ("V2", "Visit 2"), ("V3", "Visit 3"))], "events": [],
         "decisions": [{"id": "D1", "what": "Treatment", "at": "V1", "values": ["Drug A", "Placebo"], "changes_dates": True, "effect": ""}],
         "schedules": [{"id": "main", "name": "All", "selected_by": None}], "arms": [{"id": "R", "arms": ["Drug A", "Placebo"]}],
         "activities": [{"activity": "vital_signs", "visits": ["V1", "V2"]}, {"activity": "blood_level", "condition": "only the Drug A group", "visits": ["V2"]}],
         "inputs": [{"id": "day1_date", "type": "date", "stage": "initial"}, {"id": "arm", "type": "choice", "choices": ["Drug A", "Placebo"], "stage": "V1"},
                    {"id": "smoker", "type": "bool", "stage": "V1"}]}
# Drug A comes 14 days after Day 1, Placebo 21 days after it. Everything the program may write names the group.
CODE = '''
from datetime import date, timedelta

def generate_schedule(inputs, today):
    d1, arm = date.fromisoformat(inputs["day1_date"]), inputs.get("arm")
    done = inputs.get("actual_visit_dates") or {}
    rows = []
    for v, n in (("V1", 0), ("V2", None if arm is None else 14 if arm == "Drug A" else 21), ("V3", 40)):
        day = (d1 + timedelta(days=n)).isoformat() if n is not None else None
        rows.append({"id": v, "visit": v, "name": "Visit %s for %s" % (v[1], arm), "actual": done.get(v), "status": "done" if v in done else "planned" if day else "waiting",
                     "target": day, "note": "because of %s" % arm, "rules": ["S1"], "activities": ["vital_signs"] + (["blood_level"] if arm == "Drug A" else []),
                     "conditions": [{"rule": "S1", "state": "met", "note": str(arm)}]})
    rows.append({"id": "X", "visit": "X", "name": "Only %s" % arm, "status": "not_applicable"})
    return {"visits": rows, "ended": None, "path": str(arm), "schedule": str(arm), "flags": [{"rule": "S1", "msg": "group %s" % arm}],
            "inputs_not_needed": [] if arm == "Placebo" else ["smoker"], "pending_inputs": [] if arm else [{"input": "arm", "needed_for": ["V2"]}]}
'''


def entry(value):
    return [{"value": value, "date": day(0)}]


async def world():
    pharma, care, far = await org("Pharma", "sponsor"), await org("Care", "site"), await org("Far", "site")
    boss, pi, crc, chemist, elsewhere = [await someone(r, o, w, **m) for r, o, w, m in (
        ("sponsor", pharma, "boss", {"org_admin": True}), ("pi", care, "pi", {}), ("crc", care, "crc", {}), ("crc", care, "chemist", {}), ("pi", far, "elsewhere", {}))]
    study = await trial(boss, pharma["name"])
    await server.db.trial_briefs.update_one({"trial_id": study["id"]}, {"$set": {"brief": BRIEF, "template": {"code": CODE}, "brief_md": "S1 (arm): the Drug A group comes earlier"}})
    for who in (crc, chemist):
        await server.db.trial_team.insert_one({"id": study["id"] + who["id"], "trial_id": study["id"], "user_id": who["id"], "organization": care["name"]})

    async def joins(number, by=pi, **inputs):
        row = {"id": f"{study['id']}-{number}", "trial_id": study["id"], "pi_id": by["id"], "crc_id": crc["id"] if by is pi else None, "full_name": "Made Up", "subject_id": number,
               "status": "active", "brief": {"record": {"inputs": {"day1_date": entry(day(0)), **inputs}, "visits": {}}}, "brief_version": 1, "brief_revision": 1, "created_at": server.now()}
        await server.db.patients.insert_one(dict(row))
        return row
    return study, boss, pi, crc, chemist, elsewhere, joins


def tells(data):
    text = json.dumps(data, default=str).lower()
    return [w for w in ("placebo", "drug a") if w in text]


def test_a_trial_that_is_not_blinded_stays_as_it_is():
    async def flow():
        study, boss, pi, *_, joins = await world()
        him = await joins("1001", arm=entry("Placebo"))
        page = await get(pi, f"/patients/{him['id']}/brief")
        assert page["blinded"] is None and page["record"]["inputs"]["arm"] and "arm" in [i["id"] for i in page["brief"]["inputs"]]
        assert page["schedule"]["path"] == "Placebo" and page["schedule"]["visits"][1]["name"] == "Visit 2 for Placebo"
        assert (await get(pi, f"/trials/{study['id']}/blinding")) == {"blinded": False, "canMark": False, "canName": False, "unblinded": False, "possible": True}
        await send(pi, "PUT", f"/trials/{study['id']}/blinding", {"blinded": True, "questions": ["arm"]}, 403)      # the sponsor added it
        await send(pi, "POST", f"/patients/{him['id']}/group/open", {"reason": "He fell"}, 409)
    run(flow())


def test_nobody_but_the_unblinded_person_learns_the_group():
    async def flow():
        study, boss, pi, crc, chemist, elsewhere, joins = await world()
        path = f"/trials/{study['id']}/blinding"
        before = await joins("1001", arm=entry("Placebo"))                       # answered while the trial was still open
        page = await get(pi, f"/patients/{before['id']}/brief")
        changed = {**page["record"], "inputs": {**page["record"]["inputs"], "arm": entry("Drug A")}}
        await send(pi, "PUT", f"/patients/{before['id']}/brief", {"record": changed, "revision": 1, "reason": "typed wrong"})
        offered = {q["id"]: q for q in (await get(boss, path))["questions"]}
        assert offered["arm"]["likely"] and not offered["smoker"]["likely"] and "changes the visits" in offered["arm"]["shows"][0] and not offered["smoker"]["shows"]
        await send(boss, "PUT", path, {"blinded": True, "questions": ["arm"]})
        # The hospital's PI names its own people; nobody of another hospital.
        await send(crc, "PUT", f"{path}/people", {"people": [crc["id"]]}, 403)
        await send(pi, "PUT", f"{path}/people", {"people": [elsewhere["id"]]}, 422)
        assert {p["id"] for p in (await get(pi, path))["people"]} >= {pi["id"], crc["id"], chemist["id"]}
        await send(pi, "PUT", f"{path}/people", {"people": [chemist["id"]]})
        after = await joins("1002")
        await blinding.joined(server.db, after)
        far = await joins("2001", by=elsewhere)
        assert [n["title"] for n in await server.db.notifications.find({"user_id": chemist["id"], "code": "S30"}).sort("created_at", 1).to_list(None)] == ["You are unblinded", "Enter the treatment group"]

        for who in (pi, crc, boss):
            for call in ("GET", "PUT"):
                async with client() as cli:
                    r = await (cli.get(f"/api/trials/{study['id']}/groups", headers=auth(who)) if call == "GET"
                               else cli.put(f"/api/patients/{after['id']}/group", headers=auth(who), json={"answers": {"arm": "Placebo"}}))
                assert r.status_code == 403, r.text
        listed = await get(chemist, f"/trials/{study['id']}/groups")
        assert [(p["subject"], p["answers"]) for p in listed["patients"]] == [("1002", {}), ("1001", {"arm": "Drug A"})]      # its own hospital's only
        await send(chemist, "PUT", f"/patients/{far['id']}/group", {"answers": {"arm": "Placebo"}}, 403)
        await send(chemist, "PUT", f"/patients/{after['id']}/group", {"answers": {"arm": "Other"}}, 422)

        waiting = (await get(pi, f"/patients/{after['id']}/brief"))["schedule"]
        assert waiting["visits"][1]["status"] == "waiting" and waiting["pending"] == []
        await send(chemist, "PUT", f"/patients/{after['id']}/group", {"answers": {"arm": "Placebo"}})
        await send(chemist, "PUT", f"/patients/{after['id']}/group", {"answers": {"arm": "Drug A"}}, 422)          # a change needs a reason
        # The dates follow the group; no words do.
        for him, second in ((before, 14), (after, 21)):
            page = await get(pi, f"/patients/{him['id']}/brief")
            assert page["schedule"]["visits"][1]["date"] == day(second) and page["blinded"] == {"entered": True, "opened": []}
            assert "arm" not in page["record"]["inputs"] and "arm" not in [i["id"] for i in page["brief"]["inputs"] + page["enrolment"]["inputs"]]
            assert [v["visit"] for v in page["schedule"]["visits"]] == ["V1", "V2", "V3"]
            shown = page["schedule"]
            assert [v.pop("tests") for v in shown["visits"]][1] == ["Vital signs", "Blood level, only the Drug A group"]      # the same words for everybody
            assert tells(shown) == [] and shown["notAsked"] == ["arm"]
        same = [json.dumps({**(await get(pi, f"/patients/{h['id']}/brief"))["schedule"], "visits": None}) for h in (before, after)]
        assert same[0] == same[1]

        # A page from before that still sends the group changes nothing; a save works and tells nothing.
        page = await get(pi, f"/patients/{after['id']}/brief")
        sent = {**page["record"], "visits": {"V1": [{"n": 1, "date": day(0), "status": "done"}]}, "inputs": {**page["record"]["inputs"], "arm": entry("Drug A")}}
        saved = await send(pi, "PUT", f"/patients/{after['id']}/brief", {"record": sent, "revision": page["revision"], "reason": ""})
        assert saved["schedule"]["visits"][1]["date"] == day(21) and "arm" not in saved["record"]["inputs"]
        seen = (await send(pi, "POST", f"/trials/{study['id']}/brief/preview", {"record": sent, "patientId": after["id"]}))["schedule"]
        assert seen["visits"][1]["date"] == day(21) and seen["visits"][0]["status"] == "done"
        assert (await send(pi, "POST", f"/trials/{study['id']}/brief/preview", {"record": sent}))["schedule"]["visits"][1]["status"] == "waiting"
        assert [p["id"] for p in await server.db.patients.find({"trial_id": study["id"]}).to_list(None) if tells(p)] == []
        # The History, also the rows written before the trial was blinded; the sponsor's own page of a patient.
        for who, where in ((pi, f"patients/{before['id']}"), (pi, f"patients/{after['id']}"), (pi, "entries"), (boss, "entries"), (crc, "entries")):
            assert tells(await get(who, f"/audit/{where}")) == [], where
        assert "Blinded" in json.dumps(await get(pi, f"/audit/patients/{before['id']}"))
        assert tells([v for v in (await get(boss, f"/patients/{after['id']}/brief"))["schedule"]["visits"]]) == []
        assert tells(await server.db.notifications.find({"user_id": {"$in": [pi["id"], crc["id"], boss["id"]]}, "withdrawn": False}).to_list(None)) == []

        # Somebody who moved to another organization no longer knows it.
        await server.db.users.update_one({"id": chemist["id"]}, {"$set": {"organization": "Elsewhere"}})
        async with client() as cli:
            r = await cli.get(f"/api/trials/{study['id']}/groups", headers=auth({**chemist, "organization": "Elsewhere"}))
        assert r.status_code == 403
        # Ended: the group is an ordinary answer again.
        await send(boss, "PUT", path, {"blinded": False}, 422)
        await send(boss, "PUT", path, {"blinded": False, "reason": "The study is over"})
        page = await get(pi, f"/patients/{after['id']}/brief")
        assert page["record"]["inputs"]["arm"][0]["value"] == "Placebo" and page["schedule"]["path"] == "Placebo"
    run(flow())


def test_opened_in_an_emergency_it_is_seen_once_and_written_down():
    async def flow():
        study, boss, pi, crc, chemist, elsewhere, joins = await world()
        him = await joins("1001")
        await send(boss, "PUT", f"/trials/{study['id']}/blinding", {"blinded": True, "questions": ["arm"]})
        await send(pi, "PUT", f"/trials/{study['id']}/blinding/people", {"people": [chemist["id"]]})
        r = await send(crc, "POST", f"/patients/{him['id']}/group/open", {"reason": "He fell"}, 409)
        assert "Ask chemist" in r["detail"] or chemist["full_name"] in r["detail"]
        await send(chemist, "PUT", f"/patients/{him['id']}/group", {"answers": {"arm": "Placebo"}})
        await send(crc, "POST", f"/patients/{him['id']}/group/open", {"reason": "  "}, 422)
        await send(elsewhere, "POST", f"/patients/{him['id']}/group/open", {"reason": "He fell"}, 403)
        await send(chemist, "POST", f"/patients/{him['id']}/group/open", {"reason": "He fell"}, 403)       # not this patient's coordinator
        got = await send(crc, "POST", f"/patients/{him['id']}/group/open", {"reason": "He fell and needs an operation"})
        assert got["answers"] == [{"name": "Arm", "value": "Placebo", "date": day(0)}]
        page = await get(pi, f"/patients/{him['id']}/brief")
        assert [o["name"] for o in page["blinded"]["opened"]] == [crc["full_name"]] and tells(page["schedule"]["visits"][0]) == []
        told = {n["user_id"]: n for n in await server.db.notifications.find({"code": "S29"}).to_list(None) if "1001" in n["body"] and study["protocol_id"] in n["body"]}
        assert set(told) == {pi["id"], boss["id"]} and all(n["urgent"] and "operation" not in n["body"] and not tells(n["body"]) for n in told.values())
        rows = lambda data: [x for x in data["items"] if x["action"] == "patient.group_opened"]  # noqa: E731
        assert rows(await get(pi, f"/audit/patients/{him['id']}"))[0]["reason"] == "He fell and needs an operation"
        # A sponsor reads only what its own people did (owner, 2026-12-28): it hears of this from the urgent notice above.
        assert rows(await get(boss, "/audit/entries")) == []
    run(flow())


def test_a_trial_whose_groups_have_the_same_visits_still_keeps_the_group():
    async def flow():
        study, boss, pi, crc, chemist, _, joins = await world()
        plain = {**BRIEF, "inputs": BRIEF["inputs"][:1], "decisions": []}
        await server.db.trial_briefs.update_one({"trial_id": study["id"]}, {"$set": {"brief": plain}})
        him = await joins("1001")
        await send(boss, "PUT", f"/trials/{study['id']}/blinding", {"blinded": True, "questions": []})
        await send(pi, "PUT", f"/trials/{study['id']}/blinding/people", {"people": [chemist["id"]]})
        (asked,) = (await get(chemist, f"/trials/{study['id']}/groups"))["questions"]
        assert asked["choices"] == ["Drug A", "Placebo"]
        await send(chemist, "PUT", f"/patients/{him['id']}/group", {"answers": {asked["id"]: "Drug A"}})
        assert (await send(pi, "POST", f"/patients/{him['id']}/group/open", {"reason": "He fell"}))["answers"][0]["value"] == "Drug A"
        assert not (await get(pi, f"/patients/{him['id']}/brief"))["schedule"].get("error")
    run(flow())
