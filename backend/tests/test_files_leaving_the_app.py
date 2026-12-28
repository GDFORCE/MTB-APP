"""Files with patients in them (2026-12-28, screens 245, 262, 272, 312 and 313): what they are for, the foot of every page,
the hospital's number before the patient's, the visit lists and the deviations."""
import io
import sys
import uuid
from datetime import timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import brief_service as bs  # noqa: E402
import downloads  # noqa: E402
import hospital_numbers  # noqa: E402
import pdf_pages  # noqa: E402
import server  # noqa: E402
import visit_reasons as vr  # noqa: E402
from test_archived_and_site_numbers import get, org, patient, site, someone, trial  # noqa: E402
from test_registration_fixes import run  # noqa: E402
from test_right_numbers import day, record  # noqa: E402
from test_twenty_screen_changes import MISSING, call, missed  # noqa: E402

db = server.db
MONITOR = {"reason": "monitor"}


def pages(data):
    import unicodedata
    import fitz
    with fitz.open(stream=data, filetype="pdf") as doc:         # "ff" is one sign in the PDF
        return [" ".join(unicodedata.normalize("NFKC", p.get_text()).split()) for p in doc]


def cells(data):
    from openpyxl import load_workbook
    return [[[str(c) for c in row if c is not None] for row in sheet.iter_rows(values_only=True)] for sheet in load_workbook(io.BytesIO(data))]


async def report(who, kind, form="xlsx", why=MONITOR, **more):
    r = await call(who, "POST", "/reports/generate", json={"type": kind, "format": form, **({"why": why} if why else {}), **more})
    assert r.status_code == 200, r.text
    got = await call(who, "GET", f"/reports/{r.json()['id']}/download")
    assert got.status_code == 200, got.text
    return got.content


def test_every_page_says_where_it_comes_from():
    import role_report_files
    foot = pdf_pages.foot({"full_name": "रवि Rao"}, ["ABC-101"], [{"number": "01", "name": "Apollo"}], "for the visit of the monitor")
    assert foot.startswith("ABC-101 · Hospital 01, Apollo · printed ") and foot.endswith(" by रवि Rao for the visit of the monitor") and "(UTC)" in foot
    data = role_report_files.build("pdf", "Patient Status", ["x"], ["Patient"], [[f"01-{i}"] for i in range(80)], [1], foot)[0]
    text = pages(data)
    assert len(text) > 2 and all(f"page {i} of {len(text)}" in t and "Hospital 01, Apollo" in t for i, t in enumerate(text, 1))
    assert len(data) < 400_000
    many = pdf_pages.foot(None, ["A", "B", "C", "D"], [{"number": "02", "name": "B"}, {"number": "01", "name": "A"}])
    assert many.startswith("4 trials · Hospitals 01 A, 02 B · printed ") and " by " not in many


def test_a_condition_stands_beside_its_test():
    words = lambda c, **more: bs.condition_words({"condition": c, **more})  # noqa: E731
    assert words("Only women who can become pregnant [p1_b2]") == "only women who can become pregnant (p. 1)"
    assert words("Only women.", src={"pages": [3]}, note="footnote b") == "only women (footnote, p. 3)"
    assert words("CTCAE grade 2", src={"pages": [3, 4]}) == "CTCAE grade 2"
    assert not words(None) and not words("always")
    brief = {"visits": [{"id": "V1", "name": "Visit 1"}], "activities": [
        {"activity": "urine_pregnancy_test", "visits": ["V1"], "condition": "Only women [p1_b2]"}, {"activity": "ECG", "visits": ["V1"]}]}
    row = bs.normalize(brief, {"visits": [{"id": "V1", "target": "2026-12-01"}]}, "2026-12-01")["visits"][0]
    assert row["tests"] == ["Urine pregnancy test, only women (p. 1)", "ECG"] and row["activities"] == ["Urine pregnancy test", "ECG"]
    assert bs.outline(brief)["activities"][0]["condition"] == "only women (p. 1)"


def test_a_file_with_patients_asks_what_it_is_for(monkeypatch):
    monkeypatch.setenv("DOWNLOADS_MANY_PER_DAY", "3")

    async def flow():
        care = await org("Care", "site")
        pi, boss = await someone("pi", care, "Pi"), await someone("site", care, "Boss", org_admin=True)
        study = await trial(pi)
        row = await patient(study, pi, subject_id="1001")
        make = lambda **more: call(pi, "POST", "/reports/generate", json={"type": "patient-status", "format": "pdf", **more})  # noqa: E731
        r = await make()
        assert r.status_code == 426 and "update the app" in r.json()["detail"]
        assert (await make(why={"reason": "other", "words": " . "})).status_code == 422
        assert (await call(pi, "POST", "/reports/generate", json={"type": "enrolment-summary", "format": "pdf"})).status_code == 200   # no patients in it
        text = pages(await report(pi, "patient-status", "pdf", {"reason": "other", "words": "Audit by the ministry"}))[0]
        assert "01-1001 · Made Up" in text and f"Hospital 01, {care['name']}" in text and "for “Audit by the ministry” · page 1 of 1" in text
        assert ["01-1001"] == [x[0] for x in cells(await report(boss, "patient-status"))[0][1:]]                                      # no name

        # The audit trail: the reason first, then the link.
        assert (await call(pi, "GET", "/audit/export")).status_code == 426
        ask = (await call(pi, "POST", "/downloads/why", json=MONITOR)).json()["why"]
        assert (await call(boss, "GET", "/audit/export", params={"why": ask})).status_code == 409                                     # somebody else's
        await call(pi, "PUT", f"/patients/{row['id']}/brief", json={"record": record(0, 0), "revision": 1, "reason": "No change"})
        r = await call(pi, "GET", "/audit/export", params={"why": ask})
        assert r.status_code == 200, r.text

        # The list: numbers only, for the administrator and MTB. The notice comes once.
        mine = (await get(boss, "/downloads"))["items"]
        assert {(x["file"], x["form"], x["why"]) for x in mine} >= {
            ("Patient Status", "PDF", "Audit by the ministry"), ("Patient Status", "Excel", "Visit of the monitor"), ("Audit trail", "Excel", "Visit of the monitor")}
        assert mine[-1]["patients"] == ["01-1001"] and mine[-1]["trials"] == [study["protocol_id"]] and "Made Up" not in str(mine)
        assert (await call(pi, "GET", "/downloads")).status_code == 403
        mtb = await someone("admin", {"name": ""}, "Mtb")
        assert {care["name"]} <= {x["org"] for x in (await get(mtb, "/downloads", limit=100))["items"]}
        notices = lambda: db.notifications.count_documents({"user_id": boss["id"], "code": "S26"})  # noqa: E731
        assert await notices() == 0
        for _ in range(3):
            await report(pi, "patient-status")
        assert await notices() == 1
        page = await get(boss, "/downloads", limit=2)
        more = await get(boss, "/downloads", limit=100, before=page["next"])
        assert len(more["items"]) == len((await get(boss, "/downloads"))["items"]) - 2
    run(flow())


def test_a_hospital_has_one_number_in_a_trial():
    async def flow():
        pharma, north, south = await org("Pharma", "sponsor"), await org("North", "site"), await org("South", "site")
        boss = await someone("sponsor", pharma, "Boss", org_admin=True)
        a, b = await someone("pi", north, "A"), await someone("pi", south, "B")
        study = await trial(boss, pharma["name"], owning_organization_id=pharma["id"])
        early, late = server.now() - timedelta(days=9), server.now() - timedelta(days=2)
        second = await site(pharma, study, b, south["name"], created_at=late)
        first = await site(pharma, study, a, north["name"], created_at=early)
        numbers = lambda: get(boss, f"/sponsor/trials/{study['id']}/site-numbers")  # noqa: E731
        assert await numbers() == {first["id"]: {"number": "01", "fixed": False}, second["id"]: {"number": "02", "fixed": False}}
        put = lambda s, n: call(boss, "PUT", f"/sponsor/trials/{study['id']}/sites/{s['id']}/number", json={"number": n})  # noqa: E731
        assert (await put(second, "01")).status_code == 409 and (await put(second, "a b!")).status_code == 422
        assert (await put(second, "in-204")).json() == {"number": "IN-204"}
        await patient(study, a, subject_id="1001")
        await patient(study, b, subject_id="1001")
        assert {x[0] for x in cells(await report(boss, "patient-status"))[0][1:]} == {"01-1001", "IN-204-1001"}
        assert [x[0] for x in cells(await report(b, "patient-status"))[0][1:]] == ["IN-204-1001 · Made Up"]          # the same at the hospital
        assert (await put(second, "05")).status_code == 409                                                           # a file was made
        # A new name keeps the number, a hospital added later gets the next one that was never given.
        await server.carry_organization_name(south, new := f"New {uuid.uuid4().hex[:6]}")
        await db.organizations.update_one({"id": south["id"]}, {"$set": {"name": new}})
        third = await site(pharma, study, await someone("pi", await org("East", "site"), "C"), "East", created_at=server.now())
        got = await numbers()
        assert (got[second["id"]]["number"], got[third["id"]]["number"]) == ("IN-204", "03")
        own = await trial(a)
        await patient(own, a, subject_id="7")
        assert [x[0] for x in cells(await report(a, "patient-status", trial_ids=[own["id"]]))[0][1:]] == ["01-7 · Made Up"]
    run(flow())


def test_the_visit_lists_and_the_deviations():
    async def flow():
        pharma, care = await org("Pharma", "sponsor"), await org("Care", "site")
        sponsor = await someone("sponsor", pharma, "Sp", org_admin=True)
        pi, crc, other = await someone("pi", care, "Pi"), await someone("crc", care, "Crc"), await someone("pi", care, "Other")
        study = await trial(sponsor, pharma["name"], owning_organization_id=pharma["id"])
        await site(pharma, study, pi, care["name"])
        await db.trial_briefs.update_one({"trial_id": study["id"]}, {"$set": {"template": {"code": MISSING}}})
        one = await patient(study, pi, record(-28, -28), crc, subject_id="1001")
        two = await patient(study, pi, record(-3, -3), crc, subject_id="1002")

        async def save(rec, reason):
            now = await db.patients.find_one({"id": one["id"]})
            r = await call(crc, "PUT", f"/patients/{one['id']}/brief", json={"record": rec, "revision": now["brief_revision"], "reason": reason})
            assert r.status_code == 200, r.text
        assert (await get(pi, f"/trials/{study['id']}/deviations"))["items"] == []
        await save(record(-28, -28, -10), "Patient was ill")

        head, *rows = cells(await report(pi, "visit-list"))[0]
        assert head == ["Patient", "Trial", "Visit", "Planned day", "Allowed days", "Real day", "Days late", "Status", "Reason"]
        ill = next(r for r in rows if r[0] == "01-1001" and r[2] == "Visit 2")
        assert ill[3] == vr.words(day(-14)) and ill[5:] == [vr.words(day(-10)), "2 days late", "Done", f"Patient was ill ({crc['full_name']})"]
        assert len(rows) == 6 and [r[0] for r in rows] == ["01-1001"] * 3 + ["01-1002"] * 3
        seen = cells(await report(sponsor, "visit-list"))[0]
        assert next(r for r in seen if r[0] == "01-1001" and r[2] == "Visit 2")[-1] == "Reason given" and "ill" not in str(seen)

        soon = cells(await report(pi, "next-30-days"))[0][1:]
        assert [(r[0], r[2], r[3]) for r in soon] == [("01-1001", "Visit 3", vr.words(day(0))), ("01-1002", "Visit 2", vr.words(day(11))),
                                                      ("01-1002", "Visit 3", vr.words(day(25)))]
        assert {r[0] for r in cells(await report(pi, "next-30-days", patient_ids=[two["id"]]))[0][1:]} == {"01-1002"}
        assert [(p["label"], p["trial"]) for p in await get(pi, "/reports/patients")] == [("1001", study["protocol_id"]), ("1002", study["protocol_id"])]

        path = f"/trials/{study['id']}/deviations"
        [x] = (await get(pi, path))["items"]
        assert (x["patient"], x["visit"], x["reason"], x["can_add"]) == ("1001", "Visit 2", "Patient was ill", True)
        assert x["what"].startswith(f"Done on {vr.words(day(-10))}, 2 days late")
        assert (x["state"], x["done_on"], x["off"]) == ("late", vr.words(day(-10)), "2 days late")
        assert x["what"] == f"Done on {x['done_on']}, {x['off']} ({x['allowed']})"
        # Nobody decides anything; the patient's own PI and CRC write the reason, and write it again (owner, 2026-12-28).
        say = lambda who, words, key=x["key"]: call(who, "POST", f"{path}/reason", json={"patient_id": one["id"], "key": key, "reason": words})  # noqa: E731
        assert (await call(pi, "PUT", path, json={"patient_id": one["id"], "key": x["key"], "decision": "minor"})).status_code == 405
        assert [(await say(w, "Because")).status_code for w in (other, sponsor)] == [403, 403]
        assert (await say(crc, " . ")).status_code == 422
        assert (await say(crc, "Patient was ill, flu")).status_code == 200 and (await say(crc, "Patient was ill, flu")).status_code == 200
        [x] = (await get(pi, path))["items"]
        assert (x["reason"], x["reason_by"]) == ("Patient was ill, flu", crc["full_name"])
        assert [r["text"] for r in await vr.of_patient(db, one["id"])] == ["Patient was ill", "Patient was ill, flu"]
        logged = await db.audit_logs.find({"action": "visit.deviation_reason", "patient_id": one["id"]}).to_list(None)
        assert len(logged) == 1 and "flu" not in str(logged[0].get("detail"))
        [s] = (await get(sponsor, path))["items"]
        assert (s["reason"], s["reason_by"], s["can_add"]) == ("Reason given", "", False)
        text = pages(await report(sponsor, "deviations", "pdf", trial_ids=[study["id"]]))[0]
        assert "Reason given" in text and "flu" not in text and "decide" not in text and "Made Up" not in text

        # Back in its days it is gone; a missed one gets its reason the same way.
        await save(record(-28, -28, -13), "Typed wrongly")
        assert (await get(pi, path))["items"] == [] and (await say(crc, "Too late")).status_code == 409
        await save(missed(record(-28, -28), "V2", -14), "Could not come")
        assert (await say(pi, "The road was closed")).status_code == 200
        [m] = (await get(crc, path))["items"]
        assert m["what"].startswith("Missed (") and (m["state"], m["reason"], m["reason_by"]) == ("missed", "The road was closed", pi["full_name"])
        stranger = await someone("pi", await org("Far", "site"), "Far")
        assert (await call(stranger, "GET", path)).status_code == 403
    run(flow())


def test_the_schedule_on_paper():
    async def flow():
        care = await org("Care", "site")
        pi = await someone("pi", care, "Pi")
        study = await trial(pi)
        await db.trial_briefs.update_one({"trial_id": study["id"]}, {"$set": {
            "approval": {"name": "Dr. Meera", "at": server.now()},
            "brief": {"periods": [{"id": "SCR", "name": "Screening"}], "activities": [
                {"activity": "urine_pregnancy_test", "visits": ["V1"], "condition": "Only women [p1_b2]"}],
                "visits": [{"id": "V1", "name": "Screening visit", "period": "SCR", "day": -14, "window_before": 2, "window_after": 2, "mode": "onsite"},
                           {"id": "V2", "name": "Call", "period": "SCR", "day_from": 5, "day_to": 9, "mode": "telephone"}]}}})
        r = await call(pi, "GET", f"/trials/{study['id']}/brief/pdf")
        assert r.status_code == 200, r.text
        [text] = pages(r.content)
        for words in ("Version 1", "Approved by Dr. Meera on", "V1 · Screening visit", "Day -14", "±2 days", "Urine pregnancy test, only women (p. 1)",
                      "(by phone)", "Day 5 to 9", f"{study['protocol_id']} · printed", f"by {pi['full_name']} · page 1 of 1"):
            assert words in text, (words, text)
        assert (await call(await someone("pi", await org("Far", "site"), "Far"), "GET", f"/trials/{study['id']}/brief/pdf")).status_code in (403, 404)
    run(flow())


@pytest.mark.parametrize("number, before", [("01-9", "01-10"), ("01-2", "02-1")])
def test_numbers_are_sorted_as_numbers(number, before):
    assert sorted([before, number], key=downloads._number) == [number, before] and hospital_numbers.TYPED.fullmatch(number)
