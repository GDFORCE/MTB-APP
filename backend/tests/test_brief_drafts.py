"""Unsaved trials: a protocol read for Add Trial but not saved is kept as the user's draft until saved or discarded."""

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

    assert client.put("/api/trials/T1/brief", json={"fileSha256": sha}).json()["version"] == 1
    assert client.get("/api/brief/drafts").json()["drafts"] == []


def test_a_draft_can_be_discarded(monkeypatch, tmp_path):
    client, db, audits = make(monkeypatch, tmp_path, scripted_engine())
    sha = upload(client).json()["fileSha256"]
    assert len(client.get("/api/brief/drafts").json()["drafts"]) == 1
    assert client.delete(f"/api/brief/drafts/{sha}").status_code == 200
    assert client.get("/api/brief/drafts").json()["drafts"] == []
    assert "trial.brief_draft_discard" in audits
