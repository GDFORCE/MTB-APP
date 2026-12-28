"""The schedule pages of 28 December 2026 (nos. 238, 239, 240, 242, 244, 247)."""
import asyncio
import copy
import json

import fitz

import brief_changes
import brief_notices
import brief_routes as routes
import protocol_check
from brief_engine import protocol_words
from test_brief_routes import BRIEF, make, scripted_engine


def pdf(*pages: str) -> bytes:
    doc = fitz.open()
    for text in pages:
        doc.new_page().insert_textbox(fitz.Rect(40, 40, 560, 800), text, fontsize=9)
    return doc.tobytes()


PEOPLE = "Patient name Phone Date of birth\n" + "\n".join(f"Person{i} Kumar 98765{i:05d} 0{i % 9 + 1}/02/1980" for i in range(20))
PROTOCOL = "Study protocol. Screening and baseline visits. Inclusion criteria. Exclusion criteria. The investigator sees every participant on Day 15. "


def test_a_file_that_is_no_protocol_is_stopped_here():      # 238
    assert protocol_check.problem(pdf(PEOPLE)) == protocol_check.PEOPLE
    assert protocol_check.problem(pdf("Tax invoice for the supply of office chairs to the company. The total amount is due in thirty days. " * 8)) == protocol_check.OTHER
    # in doubt it goes on: a protocol, also with its team's phone numbers, a scan, a broken file, another language
    assert protocol_check.problem(pdf(PROTOCOL * 5)) is None
    assert protocol_check.problem(pdf(PROTOCOL + PEOPLE)) == protocol_check.PEOPLE      # one line of protocol does not hide a list of people
    assert protocol_check.problem(pdf(PROTOCOL * 12 + "Contacts: 9876543210, 9876543211, 9876543212, 9876543213, a@b.in, c@d.in")) is None
    assert protocol_check.problem(pdf("")) is None and protocol_check.problem(b"%PDF-1.4 tiny") is None
    assert protocol_check.problem_in("Studienplan f\u00fcr die Behandlung von Kindern mit Asthma im Krankenhaus. " * 12) is None


def test_nothing_is_kept_or_sent_for_such_a_file(monkeypatch, tmp_path):
    engine = scripted_engine()
    client, db, audits = make(monkeypatch, tmp_path, engine)
    got = client.post("/api/brief/analyze", files={"file": ("list.pdf", pdf(PEOPLE), "application/pdf")})
    assert got.status_code == 422 and got.json()["detail"] == {"code": "not_a_protocol", "message": protocol_check.PEOPLE, "pages": 1}
    assert not engine.calls and not audits and not [p for p in tmp_path.rglob("*") if p.is_file()]


def test_the_words_come_from_the_protocol_as_they_stand():      # 239
    table = "Procedure | Screening Day \u221228 to \u22121 | Visit 3 Day 8\u00b11 | Visit 4<br/>Day 15 | Visit 5 Day 18\nECG | X | X | X | X"
    idx = {"t": {"page": 9, "type": "table", "text": table}, "p": {"page": 4, "type": "text", "text": "**Visit 3** takes place on Day 8 &amp; no later."}}
    of = lambda **v: protocol_words.column_heading(table, {"name": "", **v})  # noqa: E731
    assert of(day=8) == "Visit 3 Day 8\u00b11" and of(day=15) == "Visit 4 Day 15" and of(day_from=-28, day_to=-1).startswith("Screening")
    assert of(day=1) is None and of(day=80) is None                                  # no column that surely fits: the page opens instead
    record = {"id": "V3", "name": "Visit 3", "day": 8, "src": {"blocks": ["t", "p", "gone"]}}
    assert protocol_words.passages(record, idx, True) == [{"page": 9, "text": "Visit 3 Day 8\u00b11", "table": True}, {"page": 4, "text": "Visit 3 takes place on Day 8 & no later."}]


def test_what_changed_is_found_by_the_visit_not_its_place():      # 242
    old, new = copy.deepcopy(BRIEF), copy.deepcopy(BRIEF)
    assert brief_changes.compare(old, new) == []
    new["visits"].reverse()
    assert brief_changes.compare(old, new) == []                                     # another order is no change
    new = copy.deepcopy(BRIEF)
    new["visits"][2].update(day=17)
    new["visits"].insert(2, {**BRIEF["visits"][2], "id": "V2A", "name": "Safety call", "day": 8, "window_before": 1, "window_after": 1, "mode": "telephone"})
    new["visits"].pop(0)
    new["activities"][0]["visits"] = ["V2"]
    rows = brief_changes.compare(old, new)
    assert [(r["kind"], r["name"], r["text"]) for r in rows] == [
        ("added", "Safety call", "New, on Day 8, \u00b11 day"), ("changed", "Week 2", "Day 15 \u2192 Day 17"),
        ("removed", "Vital signs at Week 2", "Not done any more"), ("removed", "Screening", "This visit is not in the new schedule")]
    assert brief_changes.stay_line({1: 4, 2: 1}, 2) == "4 patients are on version 1. They stay on version 1."
    assert brief_changes.stay_line({1: 1}, 2) == "1 patient is on version 1. This patient stays on version 1."


def test_pages_differences_versions_and_simple_names(monkeypatch, tmp_path):
    brief = copy.deepcopy(BRIEF)
    side = lambda text, page: {"text": text, "src": {"pages": [page], "blocks": [], "rules": []}}  # noqa: E731
    brief["conflicts"].append({**BRIEF["conflicts"][0], "id": "C2", "issue": "Day of the last visit", "side_a": side("Day 30", 3), "side_b": side("Day 29", 12),
                               "assumption": "The visit table", "needs_human": False, "answer": None, "resolved_by": None})
    engine = scripted_engine()

    def reads(cmd, run, stdin=None):
        out = engine(cmd, run, stdin)
        if (run / "handoff" / "brief.json").exists():
            (run / "handoff" / "brief.json").write_text(json.dumps(brief), encoding="utf-8")
        return out
    client, db, audits = make(monkeypatch, tmp_path, reads)
    data = pdf(PROTOCOL * 5, PROTOCOL * 3)
    started = client.post("/api/brief/analyze", files={"file": ("p.pdf", data, "application/pdf")}).json()
    job = client.post(f"/api/brief/jobs/{started['job_id']}/answers", json={"answers": {"C1": {"option": 0}}}).json()
    # 240: only what the reading settled itself; the answered question is not one of them
    two = [{"id": "C2", "title": "Day of the last visit", "used": "The visit table", "sides": [{"text": "Day 30", "pages": [3]}, {"text": "Day 29", "pages": [12]}]}]
    assert job["result"]["differences"] == two
    # 239: the page of a reading, and of the saved trial
    page = client.get(f"/api/brief/jobs/{started['job_id']}/pages/2").json()
    assert (page["page"], page["pages"]) == (2, 2) and page["image"].startswith("data:image/jpeg;base64,") and page["width"] == 1400
    sha = started["fileSha256"]
    assert client.put("/api/trials/T1/brief", json={"approved": True, "fileSha256": sha}).status_code == 200
    assert client.get("/api/trials/T1/brief").json()["view"]["differences"] == two
    assert client.get("/api/trials/T1/brief/pages/1", headers={"x-role": "crc"}).json()["pages"] == 2
    assert client.get("/api/trials/T1/brief/pages/3").status_code == 404
    assert client.get("/api/trials/T1/brief/pages/1", headers={"x-role": "patient"}).status_code == 403
    monkeypatch.setattr(routes, "run_dir", lambda key: tmp_path / "gone")                # the reading's folder is gone: the kept document
    assert client.get("/api/trials/T1/brief/pages/2").json()["page"] == 2
    monkeypatch.undo()
    monkeypatch.setenv("FLOWMAP_WORK_DIR", str(tmp_path / "work"))

    # 247: a simple name; the protocol's name stays, no date and no version changes
    said = client.put("/api/trials/T1/visit-words", json={"visit": "V3", "name": " Last treatment  visit", "what": "Blood test. About 1 hour."}).json()
    assert said["visitWords"] == {"V3": {"name": "Last treatment visit", "what": "Blood test. About 1 hour."}} and audits[-1] == "trial.visit_words"
    assert client.put("/api/trials/T1/visit-words", json={"visit": "V9", "name": "x"}).status_code == 404
    assert client.put("/api/trials/T1/visit-words", json={"visit": "V3", "name": "x"}, headers={"x-role": "crc"}).status_code == 403
    assert client.get("/api/trials/T1/brief").json()["version"] == 1
    record = {"inputs": {"screening_date": [{"value": "2027-01-01"}]}, "visits": {"V2": [{"n": 1, "date": "2027-01-04", "status": "done"}]}}
    db.patients.docs.append({"id": "P1", "trial_id": "T1", "user_id": "pu", "full_name": "Ann", "subject_id": "S-1", "brief": {"record": record}, "brief_version": 1, "brief_revision": 0})
    of = lambda got: {v["visit"]: v for v in got.json()["schedule"]["visits"]}  # noqa: E731
    mine = of(client.get("/api/me/brief", params={"asOf": "2027-01-05"}, headers={"x-role": "patient", "x-user": "pu"}))["V3"]
    assert (mine["plain"], mine["what"], mine["date"]) == ("Last treatment visit", "Blood test. About 1 hour.", "2027-01-18")
    staff = of(client.get("/api/patients/P1/brief", params={"asOf": "2027-01-05"}, headers={"x-role": "crc"}))["V3"]
    assert (staff["name"], staff["plain"]) == ("Week 2", "Last treatment visit")
    assert "plain" not in of(client.get("/api/patients/P1/brief", headers={"x-role": "sponsor"}))["V3"]
    assert "Last treatment visit" in brief_notices.patient_label(staff) and "Week 2" in brief_notices.visit_label(staff)

    # 242 and 244: the next version. The patient stays on theirs and is marked; the name stays with its own visit.
    assert client.get("/api/trials/T1/brief/changes").status_code == 404                 # nothing to compare yet
    brief["visits"][2]["day"] = 17
    assert client.get("/api/trials/T1/brief/changes", params={"file": sha}, headers={"x-role": "crc"}).status_code in (403, 404)
    client.get("/api/trials/T1/brief")
    next(p for p in (tmp_path / "work").rglob("handoff/brief.json")).write_text(json.dumps(brief), encoding="utf-8")
    before = client.get("/api/trials/T1/brief/changes", params={"file": sha}).json()
    assert before["saved"] is False and before["version"] == 2 and before["rows"] == [{"kind": "changed", "name": "Week 2", "text": "Day 15 \u2192 Day 17"}]
    assert client.put("/api/trials/T1/brief", json={"approved": True, "fileSha256": sha, "expectedVersion": 1}).status_code == 200
    after = client.get("/api/trials/T1/brief/changes").json()
    assert after["saved"] is True and after["rows"] == before["rows"] and after["patients"] == "1 patient is on version 1. This patient stays on version 1."
    patients = [dict(p) for p in db.patients.docs] + [{**db.patients.docs[0], "id": "P2", "brief_version": 2}]
    asyncio.run(routes.summarize_patients(db, patients, "2027-01-05"))
    assert [p.get("older_version") for p in patients] == [1, None]
    db.trial_briefs.docs[0]["brief"]["visits"][2]["name"] = "Safety call"                 # this id is another visit now
    assert client.get("/api/trials/T1/brief").json()["visitWords"] == {}
