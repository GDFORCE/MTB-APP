"""Unsaved trials: a protocol read for Add Trial but not saved is kept as the user's draft until saved or discarded."""

import brief_routes
from test_brief_routes import make, scripted_engine, upload


def test_an_analysed_protocol_is_a_draft_until_the_trial_is_saved(monkeypatch, tmp_path):
    client, db, audits = make(monkeypatch, tmp_path, scripted_engine())
    started = upload(client).json()
    sha = started["fileSha256"]

    # Stopped at the questions: already a draft, so the user can come back to answer them.
    drafts = client.get("/api/brief/drafts").json()["drafts"]
    assert [(d["fileSha256"], d["jobId"], d["status"]) for d in drafts] == [(sha, started["job_id"], "questions")]
    assert client.get("/api/brief/drafts", headers={"x-user": "u2"}).json()["drafts"] == []   # only the uploader's

    client.post(f"/api/brief/jobs/{started['job_id']}/answers", json={"answers": {"C1": {"option": 0}}})
    draft = client.get("/api/brief/drafts").json()["drafts"][0]
    assert draft["status"] == "done"

    details = {"title": "Tiny study (edited)", "phase": "Phase 2", "indications": ["Asthma"]}
    assert client.put(f"/api/brief/drafts/{sha}", json={"details": details, "protocolId": "BR-01", "source": "upload"}).status_code == 200
    draft = client.get("/api/brief/drafts").json()["drafts"][0]
    assert (draft["title"], draft["protocolId"], draft["details"], draft["source"]) == ("Tiny study (edited)", "BR-01", details, "upload")
    assert client.put(f"/api/brief/drafts/{sha}", json={"protocolId": "X"}, headers={"x-user": "u2"}).status_code == 404

    assert client.put("/api/trials/T1/brief", json={"approved": True, "fileSha256": sha}).json()["version"] == 1
    assert client.get("/api/brief/drafts").json()["drafts"] == []


def test_a_draft_can_be_discarded(monkeypatch, tmp_path):
    client, db, audits = make(monkeypatch, tmp_path, scripted_engine())
    sha = upload(client).json()["fileSha256"]
    assert len(client.get("/api/brief/drafts").json()["drafts"]) == 1
    assert client.delete(f"/api/brief/drafts/{sha}").status_code == 200
    assert client.get("/api/brief/drafts").json()["drafts"] == []
    assert "trial.brief_draft_discard" in audits


def test_a_trial_whose_schedule_could_not_be_attached_is_finished_and_not_made_twice(monkeypatch, tmp_path):
    """Owner, 2026-12-28: attaching fails, the person leaves and reopens the unsaved trial: one trial, with its schedule."""
    client, db, audits = make(monkeypatch, tmp_path, scripted_engine())
    started = upload(client).json()
    client.post(f"/api/brief/jobs/{started['job_id']}/answers", json={"answers": {"C1": {"option": 0}}})
    sha = started["fileSha256"]
    draft = lambda who="u1": client.get("/api/brief/drafts", headers={"x-user": who}).json()["drafts"]  # noqa: E731
    assert draft()[0]["trialId"] is None
    db.trials.docs[0]["created_by"] = "u1"
    db.trials.docs.append({"id": "T2", "created_by": "u2"})
    assert client.put(f"/api/brief/drafts/{sha}", json={"trialId": "T2"}).status_code == 404         # somebody else's trial
    assert client.put(f"/api/brief/drafts/{sha}", json={"trialId": "T1"}).status_code == 200
    assert client.put("/api/trials/T1/brief", json={"approved": True, "fileSha256": sha, "expectedVersion": 7}).status_code == 409      # not attached
    assert draft()[0]["trialId"] == "T1"
    # Reopened from Home: the same trial gets its schedule, and nothing is left to save.
    assert client.put(f"/api/trials/{draft()[0]['trialId']}/brief", json={"approved": True, "fileSha256": sha}).json()["version"] == 1
    assert draft() == [] and [t["id"] for t in db.trials.docs if t.get("created_by") == "u1"] == ["T1"]


def test_a_trial_that_is_gone_or_has_its_schedule_is_not_offered(monkeypatch, tmp_path):
    client, db, audits = make(monkeypatch, tmp_path, scripted_engine())
    sha = upload(client).json()["fileSha256"]
    db.trials.docs[0]["created_by"] = "u1"
    client.put(f"/api/brief/drafts/{sha}", json={"trialId": "T1"})
    db.trial_briefs.docs.append({"trial_id": "T1", "file_sha256": "another", "saved_by": "u1"})
    assert client.get("/api/brief/drafts").json()["drafts"][0]["trialId"] is None


def test_a_reading_that_stopped_keeps_the_answers_and_goes_on(monkeypatch, tmp_path):      # 145, 146, 147
    good, broken = scripted_engine(), {"on": True}

    def engine(cmd, run, stdin=None):
        if cmd == "extract" and broken["on"] and (run / "50_answers.json").exists():
            raise RuntimeError("insufficient_quota: add credit at platform.openai.com, OPENAI_API_KEY")
        return good(cmd, run, stdin)

    client, db, audits = make(monkeypatch, tmp_path, engine)
    started = upload(client).json()
    job, sha = started["job_id"], started["fileSha256"]
    picked = {"C1": {"option": 0}}
    # What was picked but not sent yet is still there after leaving the page.
    assert client.put(f"/api/brief/drafts/{sha}", json={"answers": picked}).status_code == 200
    assert client.get("/api/brief/drafts").json()["drafts"][0]["answers"] == picked
    assert client.post(f"/api/brief/jobs/{job}/again").status_code == 409          # nothing stopped

    stopped = client.post(f"/api/brief/jobs/{job}/answers", json={"answers": picked}).json()
    assert stopped["status"] == "failed" and "write to support" in stopped["error"]["message"]
    assert not any(word in stopped["error"]["message"] for word in ("openai", "OPENAI", "credit", "quota"))
    assert [(q["id"], q["answer"]) for q in stopped["asked"]] == [("C1", {"option": 0})]
    assert client.post(f"/api/brief/jobs/{job}/again", headers={"x-user": "u2"}).status_code == 404

    broken["on"] = False
    done = client.post(f"/api/brief/jobs/{job}/again").json()
    assert done["status"] == "done" and done["asked"][0]["answer"] == {"option": 0} and done["result"]["template"]["written"]


def test_people_never_read_about_keys_or_credit(monkeypatch):
    for code in ("no_credit", "bad_key", "rate_limited", "timeout", "interrupted", "internal", "something new"):
        said = brief_routes.for_people({"code": code, "message": "OPENAI_API_KEY is missing. Add credit at platform.openai.com"})["message"]
        assert said and not any(word in said for word in ("OPENAI", "credit", "key", "platform"))
