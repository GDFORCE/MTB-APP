"""The flow map preview API (stage B): off by default, stateless, staff only."""

import json
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

import flowmap_routes
from app.flowmap.graph import describe_condition, describe_timing, graph

EXAMPLES = Path(__file__).resolve().parents[1] / "app" / "flowmap" / "examples"


def client(role="crc") -> TestClient:
    def user():
        if role not in flowmap_routes.STAFF_ROLES:
            raise HTTPException(403, "Insufficient role")
        return {"id": "u1", "role": role}
    app = FastAPI()
    app.include_router(flowmap_routes.create_router(user))
    return TestClient(app)


def test_the_preview_is_off_unless_switched_on(monkeypatch):
    monkeypatch.delenv("FLOWMAP_PREVIEW", raising=False)
    assert client().get("/api/flowmap/examples").status_code == 404


def test_patients_cannot_use_the_preview(monkeypatch):
    monkeypatch.setenv("FLOWMAP_PREVIEW", "1")
    assert client("patient").get("/api/flowmap/examples").status_code == 403


def test_examples_check_and_follow(monkeypatch):
    monkeypatch.setenv("FLOWMAP_PREVIEW", "1")
    c = client()
    listed = c.get("/api/flowmap/examples").json()
    assert {e["id"] for e in listed} == {"cycles_toxicity", "followup_calls", "patterns"}  # patterns: fm-5, 2026-11-30
    assert c.get("/api/flowmap/examples/../../server").status_code == 404
    m = c.get("/api/flowmap/examples/cycles_toxicity").json()
    checked = c.post("/api/flowmap/check", json={"map": m}).json()
    assert checked["blocking"] == 0
    sae = next(i for i in checked["requiredInputs"]["inputs"] if i["id"] == "sae")
    assert sae["timeDates"] == ["awareness"]  # the 24-hour report counts from the awareness time
    assert any(n["id"] == "lanes.treatment" for n in checked["graph"]["nodes"])
    record = {"entries": [{"id": "d1", "input": "c1d1", "dates": {"effective": "2026-01-05"}}]}
    result = c.post("/api/flowmap/follow", json={"map": m, "record": record, "asOf": "2026-01-05"}).json()
    assert next(o for o in result["occurrences"] if o["key"] == "dose#c2")["target"] == "2026-01-26"


def test_the_flowchart_says_everything_in_plain_words():
    m = json.loads((EXAMPLES / "cycles_toxicity.map.json").read_text(encoding="utf-8"))
    g = graph(m)
    hold = next(e for e in g["edges"] if e.get("id") == "arrows.a_hold")
    assert hold["from"] == "inputs.ae" and hold["to"] == "lanes.treatment"
    assert hold["label"] == "pause if grade at least 3; resume when grade at most 1"
    assert {"from": "lanes.treatment", "to": "lanes.safety", "kind": "NEXT", "label": "starts"} in g["edges"]
    survival = next(n for n in g["nodes"] if n["id"] == "steps.survival_call")
    assert survival["detail"] == ("the start of survival, + 12 weeks, every 12 weeks, end not stated (reviewer question "
                                  "Q3), window not stated (reviewer question Q1)")
    assert describe_timing({"anchor": {"kind": "ANCHOR-EVENT", "input": "sae", "date": "awareness",
                                       "occurrence": "each"}, "offset": {"kind": "OFFSET-ELAPSED", "hours": 24}}) == \
        "each sae (awareness date), + 24 hours, on the day"
    assert describe_condition({"kind": "ALL", "of": [{"kind": "COMPARE", "field": "grade", "op": ">=", "value": 3},
                                                     {"kind": "NOT", "of": {"kind": "VALUE-STATE", "input": "lab",
                                                                            "is": "pending"}}]}) == \
        "grade at least 3 and not (lab is pending)"
