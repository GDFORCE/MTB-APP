"""Server + UI flow: upload -> parse -> extract -> questions -> answers -> brief (fake parser + fake LLM)."""
import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "tests"))
REAL_PARSE = ROOT / "runs/bp11_301/01_parse.json"
import os
PDF = Path(os.getenv("BP11_PDF", ROOT / "runs/bp11_301/00_source.pdf"))
if not REAL_PARSE.exists() or not PDF.exists():
    pytest.skip("needs runs/bp11_301/01_parse.json and the BP11 pdf", allow_module_level=True)

from fastapi.testclient import TestClient  # noqa: E402

import api, server  # noqa: E402
from test_pipeline import FakeLLM  # noqa: E402


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "RUNS_DIR", tmp_path)
    monkeypatch.setattr(server, "RUNS", tmp_path)
    monkeypatch.setattr(server, "parse_fn", lambda pdf, run: shutil.copy(REAL_PARSE, run / "01_parse.json"))
    monkeypatch.setattr(server, "make_llm", lambda run: FakeLLM())
    return TestClient(server.app)


def test_full_ui_flow(client):
    assert "Protocol → Brief" in client.get("/").text
    r = client.post("/api/upload", files={"file": ("BP11-301 protocol.pdf", PDF.read_bytes(), "application/pdf")},
                    data={"protocol_id": ""})
    pid = r.json()["id"]
    assert pid == "BP11-301_protocol"

    p = client.get(f"/api/runs/{pid}/progress").json()          # background job already ran (TestClient)
    states = {s["name"]: s["state"] for s in p["stages"]}
    assert states["parse"] == states["skeleton"] == states["merge"] == "done"
    assert states["review"] == "waiting" and not p["has_brief"] and p["review"]["status"] == "awaiting_review"
    assert client.get("/api/runs").json()[0]["review"] == "awaiting_review"

    qs = client.get(f"/api/protocols/{pid}/questions").json()["questions"]
    assert len(qs) == 4
    assert client.post(f"/api/runs/{pid}/run").status_code == 409   # can't finish with open questions
    r = client.post(f"/api/protocols/{pid}/answers",
                    json={"answers": {q["id"]: {"option": 0} for q in qs}}).json()
    assert r["ready_to_finish"]
    assert client.post(f"/api/runs/{pid}/run").json()["started"]

    p = client.get(f"/api/runs/{pid}/progress").json()
    assert p["has_brief"] and {s["name"]: s["state"] for s in p["stages"]}["handoff"] == "done"
    md = client.get(f"/api/runs/{pid}/brief").text
    assert "## Part B — YAML" in md and "Reviewer decisions" in md
    assert client.get(f"/api/runs/{pid}/files/decisions.json").json()["C1"]["resolved_by"] == "human"
    assert client.get(f"/api/runs/{pid}/files/../../etc/passwd").status_code == 404


def test_upload_rejects_non_pdf_and_reports_errors(client, monkeypatch):
    assert client.post("/api/upload", files={"file": ("x.txt", b"hi", "text/plain")}).status_code == 400

    def boom(pdf, run):
        raise RuntimeError("LLAMA_CLOUD_API_KEY not set")
    monkeypatch.setattr(server, "parse_fn", boom)
    pid = client.post("/api/upload", files={"file": ("a.pdf", b"%PDF-1.4", "application/pdf")}).json()["id"]
    p = client.get(f"/api/runs/{pid}/progress").json()
    assert "LLAMA_CLOUD_API_KEY" in p["error"] and {s["name"]: s["state"] for s in p["stages"]}["parse"] == "error"
