"""Case 2 (owner, 2026-12-27): a hospital uploads a protocol the app has already read. Two hospitals and one sponsor, all
made up; the pipeline is a stand-in that reads its answers from the made-up file, so no AI is called."""

import hashlib
import json
import shutil

import pytest

import brief_reuse as reuse
from test_brief_routes import BRIEF, make, scripted_engine

FILE = {"id": "ABC-301", "title": "A study of ABC tablets", "sponsor": "Sample Pharma", "version": "Amendment 2",
        "version_date": "11 June 2020", "phase": "Phase 3"}
QUESTION = "Are targets counted from the actual baseline?"
OPTIONS = ["Target from actual V2", "Target from planned V2"]
SECRETS = ("Lakeview", "Asha Rao", "lakeview", "asha", "u-lake", "org-lake", "lake.pdf")


def engine_for():
    """The stand-in: "identity" is the file's own text; the answers, brief and template carry which run wrote them."""
    base, log = scripted_engine(), []

    def words(run):
        saved = json.loads((run / "50_answers.json").read_text()) if (run / "50_answers.json").exists() else {}
        return saved.get("C1")

    def shown(answer=None):
        return {"id": "C1", "question": QUESTION, "issue": "i", "allow_custom": True, "side_a": None, "side_b": None,
                "options": [{"index": i, "text": t, "recommended": i == 0} for i, t in enumerate(OPTIONS)]} | (
                    {"answer": {"option": OPTIONS.index(answer)} if answer in OPTIONS else {"text": answer}} if answer else {})

    def engine(cmd, run, stdin=None):
        log.append((cmd, run.parent.name))
        data = json.loads((run / "00_source.pdf").read_bytes().split(b"\n", 1)[1])
        if cmd == "identity":
            (run / "01_parse.json").write_text("{}")
            (run / "progress.json").write_text(json.dumps({"stages": {"parse": "done"}}))
            (run / "identity.json").write_text(json.dumps(data["file"]))
            return data["file"]
        if cmd == "questions":
            return {"questions": [] if words(run) else [shown()]}
        if cmd == "answered":
            return {"questions": [shown(words(run))] if data.get("asks", True) and words(run) else []}
        if cmd == "answer":
            a = stdin["C1"]
            (run / "50_answers.json").write_text(json.dumps({"C1": OPTIONS[a["option"]] if "option" in a else a["text"]}))
            for name in ("handoff", "template"):
                shutil.rmtree(run / name, ignore_errors=True)
            return {"pending": []}
        if cmd == "extract":
            (run / "10_skeleton.json").write_text(json.dumps({"read by": run.parent.name}))
            (run / "costs.jsonl").write_text(json.dumps({"stage": "x", "usd": 9.5, "in": 1, "out": 1}) + "\n")
            if not data.get("asks", True) and not words(run):
                (run / "50_answers.json").write_text("{}")
        out = base(cmd, run, stdin)
        if cmd == "extract" and (run / "handoff").is_dir():
            brief = json.loads(json.dumps(BRIEF))
            brief["protocol"].update(id=data["file"]["id"], title=data["file"]["title"])
            brief["conflicts"][0]["answer"] = words(run) or ""
            (run / "handoff" / "brief.json").write_text(json.dumps(brief))
        if cmd == "template":
            note = f"written for {words(run)}"
            (run / "template" / "status.json").write_text(json.dumps({"notes": note}))
        return out
    engine.log = log
    return engine


class People:
    """The sponsor, two hospitals and their people, each seeing the app through the same server."""

    def __init__(self, monkeypatch, tmp_path):
        self.engine = engine_for()
        self.client, self.db, self.audits = make(monkeypatch, tmp_path, self.engine)
        self.root = tmp_path / "work"
        orgs = {"u-spon": ("Sample Pharma", "org-spon", "sponsor", "Sam Sponsor"), "u-lake": ("Lakeview", "org-lake", "site", "Asha Rao"),
                "u-lake2": ("Lakeview", "org-lake", "site", "Ravi Lake"), "u-hill": ("Hillside", "org-hill", "site", "Uma Hill")}
        for uid, (name, oid, kind, person) in orgs.items():
            self.db.users.docs.append({"id": uid, "organization": name, "full_name": person, "role": "sponsor" if kind == "sponsor" else "pi"})
            if not any(o["id"] == oid for o in self.db.organizations.docs):
                self.db.organizations.docs.append({"id": oid, "name": name, "type": kind})
        self.db.trials.docs[:] = [{"id": "T1", "created_by": "u-lake"}, {"id": "T2", "created_by": "u-hill"}]
        app_user = {d["id"]: d for d in self.db.users.docs}
        import fake_db
        self.client.app.dependency_overrides[fake_db.current_user] = _who(app_user)
        self.sent = []

    def ask(self, method, path, who, **kw):
        got = getattr(self.client, method)("/api" + path, headers={"x-user": who, "x-role": "sponsor" if who == "u-spon" else "pi"}, **kw)
        self.sent.append((who, got.text))
        return got

    def upload(self, who, name="protocol.pdf", extra="", asks=True, **file):
        pdf = b"%PDF-1.4\n" + json.dumps({"file": {**FILE, **file}, "asks": asks, "extra": extra}).encode()
        return self.job(self.ask("post", "/brief/analyze", who, files={"file": (name, pdf, "application/pdf")}).json()["job_id"], who)

    def job(self, job_id, who):
        return self.ask("get", f"/brief/jobs/{job_id}", who).json()

    def post(self, job, what, who, body):
        return self.ask("post", f"/brief/jobs/{job['job_id']}/{what}", who, json=body)

    def read(self, who, option=1, **file):
        """Upload and answer: the first reading of a protocol, to its end."""
        job = self.upload(who, **file)
        assert job["status"] == "questions"
        return self.post(job, "answers", who, {"answers": {"C1": {"option": option}}}).json()

    def save(self, who, job, trial):
        return self.ask("put", f"/trials/{trial}/brief", who, json={"approved": True, "fileSha256": job["fileSha256"]})

    def ran(self, cmd):
        return [where for c, where in self.engine.log if c == cmd]

    def nothing_told(self, who="u-hill"):
        for reader, text in self.sent:
            if reader == who:
                assert not [s for s in SECRETS if s in text], text[:300]


def _who(users):
    from fastapi import Header

    def current(x_user: str = Header("u-spon")):
        return dict(users[x_user])
    return current


@pytest.fixture
def people(monkeypatch, tmp_path):
    return People(monkeypatch, tmp_path)


def test_the_same_file_from_two_hospitals_is_read_for_each(people):
    """Before: the second hospital got the first one's reading, and its answers, without being told."""
    lake = people.upload("u-lake", name="lake.pdf")
    hill = people.upload("u-hill")
    assert lake["status"] == hill["status"] == "questions" and lake["fileSha256"] != hill["fileSha256"]
    done = people.post(lake, "answers", "u-lake", {"answers": {"C1": {"option": 1}}}).json()
    assert done["status"] == "done"
    still = people.job(hill["job_id"], "u-hill")
    assert still["status"] == "questions" and "answer" not in still["questions"][0]           # not answered for them
    mine = people.post(hill, "answers", "u-hill", {"answers": {"C1": {"option": 0}}}).json()
    assert mine["result"]["conflicts"][0]["answer"] == OPTIONS[0]
    assert people.job(lake["job_id"], "u-lake")["result"]["conflicts"][0]["answer"] == OPTIONS[1]
    # Neither opens, answers, saves or rewrites the other's.
    for path, body in ((f"/brief/jobs/{lake['job_id']}/answers", {"answers": {}}), (f"/brief/jobs/{lake['job_id']}/choice", {"choice": "again"}),
                       (f"/brief/analyses/{lake['fileSha256']}/template", None)):
        assert people.ask("post", path, "u-hill", json=body).status_code == 404
    assert people.ask("get", f"/brief/jobs/{lake['job_id']}", "u-hill").status_code == 404
    assert people.save("u-hill", lake, "T2").status_code == 404
    people.nothing_told()


def test_the_saved_schedule_is_offered_and_copied(people):
    first = people.read("u-lake", option=1, name="lake.pdf")
    before = len(people.engine.log)
    # The same protocol in another file (other bytes, other name; capitals, spaces and dashes differ).
    job = people.upload("u-hill", name="scan 7.pdf", extra="another file", id="abc 301", sponsor="SAMPLE-PHARMA", version="amendment 2",
                        version_date="2020-06-11")
    assert job["status"] == "match" and "result" not in job
    assert job["match"] == {"protocolId": "abc 301", "title": FILE["title"], "version": "amendment 2", "versionDate": "2020-06-11", "different": []}
    done = people.post(job, "choice", "u-hill", {"choice": "saved"}).json()
    # Ready at once, no question asked: the first one's schedule with its answers, exactly (owner, 2026-12-27).
    assert done["status"] == "done" and done["fromSaved"] and "questions" not in done
    same = lambda view: {k: v for k, v in view.items() if k not in ("protocol", "fileSha256")}  # noqa: E731
    assert same(done["result"]) == same(first["result"])
    status = json.loads((people.root / done["fileSha256"] / "brief" / "template" / "status.json").read_text())
    assert status["notes"] == f"written for {OPTIONS[1]}"
    code = [(people.root / j["fileSha256"] / "brief" / "template" / "schedule.py").read_bytes() for j in (first, done)]
    assert code[0] == code[1]
    assert people.post(done, "answers", "u-hill", {"answers": {"C1": {"option": 0}}}).status_code == 409      # not to be changed
    assert [d["status"] for d in people.ask("get", "/brief/drafts", "u-hill").json()["drafts"]] == ["done"]
    assert people.save("u-hill", done, "T2").json()["status"] == "ready"
    assert not {"extract", "template"} & {c for c, _ in people.engine.log[before:]}             # nothing read, nothing paid
    assert not [f for f in ("costs.jsonl", "lake.pdf") if (people.root / done["fileSha256"] / "brief" / f).exists()]
    people.nothing_told()


def test_a_later_change_in_one_hospital_never_reaches_the_original(people):
    lake = people.read("u-lake")
    folder = people.root / lake["fileSha256"] / "brief"
    (folder / "handoff" / "brief.json").write_text((folder / "handoff" / "brief.json").read_text().replace("Baseline", "Changed by them"))
    # A schedule that exists is never written again (owner, 2026-12-28).
    assert people.ask("post", f"/brief/analyses/{lake['fileSha256']}/template", "u-lake").status_code == 409
    (folder / "template" / "schedule.py").write_text("changed by them")
    done = people.post(people.upload("u-hill"), "choice", "u-hill", {"choice": "saved"}).json()
    assert [v["name"] for v in done["result"]["visits"]] == ["Screening", "Baseline", "Week 2"]
    # And a change to the copy reaches neither the original nor the first hospital.
    copy = people.root / done["fileSha256"] / "brief" / "template" / "schedule.py"
    copy.write_text("changed")
    original, = (people.root / "originals").iterdir()
    assert (original / "brief" / "template" / "schedule.py").read_text() != "changed"
    assert (folder / "template" / "schedule.py").read_text() != "changed"
    stored = json.dumps(people.db.protocol_originals.docs) + "".join(p.read_text() for p in original.rglob("*") if p.is_file())
    assert not [s for s in SECRETS if s in stored]


def test_read_it_again_reads_the_file_again(people):
    people.read("u-lake")
    offered = people.upload("u-hill")
    job = people.post(offered, "choice", "u-hill", {"choice": "again"}).json()
    assert job["status"] == "questions" and "answer" not in job["questions"][0] and "fromSaved" not in job
    assert people.ran("extract")[-1] == job["fileSha256"]
    first = people.post(job, "answers", "u-hill", {"answers": {"C1": {"option": 0}}}).json()
    # Again, now that this hospital has a finished reading of its own: a new folder, read from the start.
    again = people.upload("u-hill")
    assert again["status"] == "match"
    again = people.post(again, "choice", "u-hill", {"choice": "again"}).json()
    assert again["status"] == "questions" and again["fileSha256"] != first["fileSha256"]
    assert people.ran("extract")[-1] == again["fileSha256"]
    assert people.job(first["job_id"], "u-hill")["result"]["conflicts"][0]["answer"] == OPTIONS[0]   # the earlier one stays
    # A reading that stopped half way goes on when the file is uploaded again: not asked twice, not paid twice.
    resumed = people.upload("u-hill")
    assert resumed["status"] == "questions" and resumed["fileSha256"] == again["fileSha256"]
    # The original is still the first reading.
    assert len(people.db.protocol_originals.docs) == 1
    people.nothing_told()


@pytest.mark.parametrize("file", [{"version": "Amendment 3"}, {"version_date": "12 June 2020"}, {"version": "3.0", "version_date": "4 March 2021"}])
def test_a_different_version_is_said_and_read(people, file):
    people.read("u-lake")
    job = people.upload("u-hill", **file)
    assert job["status"] == "different" and set(job["match"]) == {"protocolId", "version", "versionDate"}
    assert job["match"]["version"] == file.get("version", FILE["version"])                     # their own file's, not the saved one's
    assert people.post(job, "choice", "u-hill", {"choice": "saved"}).status_code == 409
    job = people.post(job, "choice", "u-hill", {"choice": "read"}).json()
    assert job["status"] == "questions" and people.ran("extract")[-1] == job["fileSha256"]
    done = people.post(job, "answers", "u-hill", {"answers": {"C1": {"option": 0}}}).json()
    assert done["status"] == "done" and len(people.db.protocol_originals.docs) == 2
    people.nothing_told()


@pytest.mark.parametrize("file", [{"sponsor": "Other Pharma"}, {"id": "ABC-302"}])
def test_another_sponsor_or_id_is_a_new_trial(people, file):
    people.read("u-lake")
    job = people.upload("u-hill", name="lake.pdf", **file)          # even with the same file name
    assert job["status"] == "questions" and "match" not in job


def test_an_unclear_or_missing_version_is_asked(people):
    people.read("u-lake", version_date="1 September 2019")
    job = people.upload("u-hill", version=None, version_date="01/09/2019")
    assert job["status"] == "confirm" and not people.ran("extract")[2:]
    assert job["confirm"] == {"protocolId": "ABC-301", "sponsor": "Sample Pharma", "version": "", "versionDate": "",
                              "ask": ["version", "versionDate"], "dateSays": "01/09/2019", "dateOptions": ["2019-09-01", "2019-01-09"]}
    said = {"protocolId": "ABC-301", "sponsor": "Sample Pharma", "version": "Amendment 2", "versionDate": ""}
    assert people.post(job, "protocol", "u-hill", said).status_code == 422
    assert people.post(job, "protocol", "u-hill", {**said, "versionDate": "31/12/2019"}).status_code == 422
    assert people.post(job, "protocol", "u-hill", {**said, "versionDate": "2019-01-09"}).json()["status"] == "different"
    # Uploaded again: what the hospital said is kept.
    assert people.upload("u-hill", version=None, version_date="01/09/2019")["status"] == "different"

    other = people.upload("u-hill", extra="2", version=None, version_date="01/09/2019")
    assert people.post(other, "protocol", "u-hill", {**said, "versionDate": "2019-09-01"}).json()["status"] == "match"


def test_a_protocol_without_a_date_is_read_and_never_offered(people):
    people.read("u-lake")
    job = people.upload("u-hill", version_date=None)
    said = {"protocolId": "ABC-301", "sponsor": "Sample Pharma", "version": "Amendment 2", "none": ["versionDate"]}
    job = people.post(job, "protocol", "u-hill", said).json()
    assert job["status"] == "questions"                              # neither offered nor called another version
    people.post(job, "answers", "u-hill", {"answers": {"C1": {"option": 0}}})
    assert len(people.db.protocol_originals.docs) == 1


def test_a_different_title_or_phase_is_shown_side_by_side(people):
    people.read("u-lake", phase="Phase II/III")
    assert people.upload("u-hill", phase="Phase 2/3")["match"]["different"] == []
    job = people.upload("u-hill", extra="2", title="ABC tablets in adults")
    assert job["status"] == "match" and job["match"]["different"] == [
        {"what": "Title", "yours": "ABC tablets in adults", "saved": FILE["title"]}, {"what": "Phase", "yours": "Phase 3", "saved": "Phase II/III"}]
    done = people.post(job, "choice", "u-hill", {"choice": "saved"}).json()
    assert done["result"]["protocol"]["title"] == "ABC tablets in adults"                       # their own file's title
    people.save("u-hill", done, "T2")
    assert people.db.trial_briefs.docs[0]["brief"]["protocol"]["title"] == "ABC tablets in adults"


def test_a_sponsors_reading_helps_a_hospital_and_a_sponsor_is_not_asked(people):
    done = people.read("u-spon")
    assert done["status"] == "done"
    assert people.upload("u-hill")["status"] == "match"
    assert people.upload("u-spon", extra="b", version_date="01/09/2019")["status"] == "questions"


def test_a_schedule_without_open_questions_is_ready_at_once(people):
    assert people.upload("u-lake", asks=False)["status"] == "done"
    job = people.post(people.upload("u-hill", asks=False), "choice", "u-hill", {"choice": "saved"}).json()
    assert job["status"] == "done" and job["fromSaved"] and len(people.ran("extract")) == 1


def test_an_answer_that_names_the_hospital_or_its_people_is_not_passed_on(people):
    job = people.upload("u-lake")
    people.post(job, "answers", "u-lake", {"answers": {"C1": {"text": "As agreed with Ravi  Lake"}}})
    assert not people.db.protocol_originals.docs and people.upload("u-hill")["status"] == "questions"


def test_the_version_and_its_date_are_saved_apart(people):
    done = people.read("u-lake")
    assert (done["result"]["protocol"]["version"], done["result"]["protocol"]["versionDate"]) == ("Amendment 2", "2020-06-11")
    people.save("u-lake", done, "T1")
    assert people.db.trial_briefs.docs[0]["protocol_info"] == {"protocolId": "ABC-301", "sponsor": "Sample Pharma", "version": "Amendment 2",
                                                               "versionDate": "2020-06-11", "phase": "Phase 3"}


def test_colleagues_of_one_hospital_share_their_reading(people):
    job = people.upload("u-lake")
    same = people.upload("u-lake2")
    assert same["fileSha256"] == job["fileSha256"] and people.job(job["job_id"], "u-lake2")["status"] == "questions"


# ------------------------------------------------------------------------------------------------
# Readings from before: one folder per file, whoever uploaded it

def old_reading(people, uploaders):
    pdf = b"%PDF-1.4\n" + json.dumps({"file": FILE, "asks": True, "extra": ""}).encode()
    sha = hashlib.sha256(pdf).hexdigest()
    run = people.root / sha / "brief"
    run.mkdir(parents=True)
    (run / "00_source.pdf").write_bytes(pdf)
    (people.root / sha / "uploaders.json").write_text(json.dumps(uploaders))
    people.engine("extract", run)
    people.engine("answer", run, {"C1": {"option": 1}})
    people.engine("extract", run)
    people.engine("template", run)
    people.engine.log.clear()
    return sha, run


def tree(run):
    return {str(p.relative_to(run)): p.read_bytes() for p in run.rglob("*") if p.is_file()}


def test_an_older_folder_two_hospitals_shared_is_split_when_used(people):
    sha, run = old_reading(people, ["u-lake", "u-hill"])
    (run / "template" / "schedule.py").unlink()                  # the schedule itself was never written: it can be finished
    people.db.trial_briefs.docs.append({"trial_id": "T1", "version": 1, "file_sha256": sha, "saved_by": "u-lake", "brief": {}, "template": {"code": "x"}})
    before, kept = tree(run), json.dumps(people.db.trial_briefs.docs)
    job = people.ask("post", f"/brief/analyses/{sha}/template", "u-hill").json()
    assert job["status"] == "done" and job["fileSha256"] == sha and people.ran("template") != [sha]
    assert people.ask("get", f"/brief/jobs/{job['job_id']}", "u-lake").status_code == 404
    assert tree(run) == before and json.dumps(people.db.trial_briefs.docs) == kept
    # Uploading that file now is a reading of their own.
    assert people.upload("u-hill")["status"] == "questions"
    assert tree(run) == before


def test_an_older_folder_of_one_hospital_goes_on_as_before(people):
    sha, run = old_reading(people, ["u-lake", "u-lake2"])
    job = people.upload("u-lake")
    assert job["status"] == "done" and job["fileSha256"] == sha and not people.ran("template")
    assert not people.db.protocol_originals.docs                      # it may have been changed since: never offered
    assert people.save("u-lake", job, "T1").status_code == 200


def test_a_printed_date_counts_only_when_it_can_mean_one_day():
    for text, day in (("2019-09-01", "2019-09-01"), ("11 June 2020", "2020-06-11"), ("June 11, 2020", "2020-06-11"), ("11JUN2020", "2020-06-11"),
                      ("25/12/2020", "2020-12-25"), ("12.25.2020", "2020-12-25"), ("05/05/2020", "2020-05-05"), ("01/09/2019", None),
                      ("June 2020", None), ("11 Jun 20", None), ("31 Feb 2020", None), ("1 Jan 2019, 2 Feb 2020", None), (None, None)):
        assert reuse.read_day(text)["day"] == day, text


def test_versions_are_compared_by_what_they_say():
    same = reuse.same_version
    assert same("Version 3.0") == same("v3.0") == same("3.0") and same("Amendment No. 2") == same("amendment-2")
    assert len({same("Version 2"), same("Amendment 2"), same("2.1"), same("21"), same("Amendment V"), same("Amendment")}) == 6


def test_the_work_folder_never_serves_an_original(people):
    people.read("u-lake")
    kept = people.db.protocol_originals.docs[0]
    for who, trial in (("u-lake", "T1"), ("u-hill", "T2")):
        for name in (kept["_id"], kept["folder"], "originals", "../originals/" + kept["folder"]):
            assert people.ask("post", f"/brief/analyses/{name}/template", who).status_code in (400, 404)
            assert people.ask("put", f"/trials/{trial}/brief", who, json={"approved": True, "fileSha256": name}).status_code in (400, 404)
