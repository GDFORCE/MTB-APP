"""The "Needs attention" list for brief patients (brief_service.attention)."""
import brief_service as bs

BRIEF = {
    "inputs": [
        {"id": "eligible", "type": "choice", "stage": "V2", "choices": ["yes", "no"]},
        {"id": "week14_response", "type": "choice", "stage": "V5", "choices": ["CR", "PR"]},
        {"id": "consent_date", "type": "date", "stage": "initial"},
    ],
    "events": [{"id": "E1", "name": "Pregnancy"}],
    "visits": [{"id": v, "name": f"Visit {v}"} for v in ("V1", "V2", "V3", "V4", "V5")],
}


def visit(vid, status, date, earliest=None, latest=None):
    return {"visit": vid, "n": 1, "name": f"Visit {vid}", "status": status, "date": date,
            "earliest": earliest, "latest": latest}


def result(**extra):
    base = {"asOf": "2026-12-19", "ended": None, "askedAt": {}, "pending": [], "visits": [
        visit("V1", "done", "2026-12-01"),
        visit("V2", "planned", "2026-12-10", "2026-12-08", "2026-12-12"),   # window closed: overdue
        visit("V3", "planned", "2026-12-19"),                               # today
        visit("V4", "planned", "2026-12-17", "2026-12-15", "2026-12-21"),   # window open today
        visit("V5", "planned", "2027-01-20"),                               # later
    ]}
    base.update(extra)
    return base


def test_overdue_and_today():
    got = bs.attention(BRIEF, result())
    assert [v["visit"] for v in got["overdue"]] == ["V2"]
    assert [v["visit"] for v in got["today"]] == ["V3", "V4"]


def test_a_visit_of_today_with_days_left_is_no_task():
    found = bs.attention(BRIEF, result())
    last = {f"{v['visit']}#{v['n']}" for v in found["today"] if v["latest"] == result()["asOf"]}
    late = {f"{v['visit']}#{v['n']}" for v in found["overdue"]}
    assert len(found["today"]) > len(last) and late
    assert set(bs.open_items(BRIEF, result())) == late | last | {d["input"] for d in found["decisions"]}


def test_decision_due_when_its_visit_has_come_only():
    pending = [{"input": "eligible", "neededFor": ["V3"]}, {"input": "week14_response", "neededFor": ["V5"]},
               {"input": "consent_date", "neededFor": []}]
    got = bs.attention(BRIEF, result(pending=pending))
    by_input = {d["input"]: d for d in got["decisions"]}
    assert set(by_input) == {"eligible", "consent_date"}          # week 14 is asked at a later visit
    assert by_input["eligible"]["due"] == "2026-12-10"
    assert by_input["eligible"]["askedAt"] == "Visit V2"
    assert by_input["eligible"]["neededFor"] == ["Visit V3"]
    assert by_input["consent_date"]["due"] is None                # no visit: listed undated


def test_patient_asked_at_another_visit():
    pending = [{"input": "week14_response", "neededFor": []}]
    got = bs.attention(BRIEF, result(pending=pending, askedAt={"week14_response": "V3"}))
    assert [d["input"] for d in got["decisions"]] == ["week14_response"]


def test_event_days_are_not_decisions():
    got = bs.attention(BRIEF, result(pending=[{"input": "E1", "neededFor": []}]))
    assert got["decisions"] == []


def test_only_visits_after_participation_ended_and_nothing_on_error():
    # The visits the protocol wants after the end (2026-12-24) are still to be done; questions are not asked any more.
    got = bs.attention(BRIEF, result(ended={"date": "2026-12-15"}, pending=[{"input": "consent_date", "neededFor": []}]))
    assert [v["visit"] for v in got["today"]] == ["V3", "V4"] and got["decisions"] == []
    assert not any(bs.attention(BRIEF, {"asOf": "2026-12-19", "error": "x", "visits": []}).values())


def test_normalize_passes_pending_inputs_on():
    out = bs.normalize(BRIEF, {"visits": [], "pending_inputs": [{"input": "eligible", "needed_for": ["V3"]},
                                                                  {"input": "week14_response", "needed_for": []}],
                               "inputs_not_needed": ["week14_response"]}, "2026-12-19")
    assert out["pending"] == [{"input": "eligible", "neededFor": ["V3"]}]


def test_attention_route_lists_only_the_callers_patients(monkeypatch, tmp_path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    import brief_routes as routes
    from fake_db import DB, current_user, roles

    db = DB()
    db.trials.docs.append({"id": "T1", "title": "Tiny study"})
    db.patients.docs += [
        {"id": "p1", "full_name": "Asha K", "pi_id": "pi1", "trial_id": "T1", "brief": {"record": {}}},
        {"id": "p2", "full_name": "Other PI's patient", "pi_id": "pi2", "trial_id": "T1", "brief": {"record": {}}},
        {"id": "p3", "full_name": "Old schedule", "pi_id": "pi1", "trial_id": "T1"},
    ]

    async def schedule_for(_db, patient, as_of):
        return {"brief": BRIEF}, result(pending=[{"input": "eligible", "neededFor": ["V3"]}])
    monkeypatch.setattr(routes, "schedule_for", schedule_for)

    async def nothing(*a, **k):
        return None
    app = FastAPI()
    app.include_router(routes.create_router(roles, current_user, db=db, trial_for=nothing, require_patient=nothing,
                                            audit=nothing, engine=lambda *a: {}, background=False,
                                            preflight_check=lambda: []))
    client = TestClient(app)

    body = client.get("/api/brief/attention", headers={"x-role": "pi", "x-user": "pi1"}).json()
    assert [p["patientId"] for p in body["patients"]] == ["p1"]
    assert body["patients"][0]["trial"] == "Tiny study"
    assert body["counts"] == {"overdue": 1, "today": 2, "decisions": 1}
    assert body["checked"] == 1

    site = client.get("/api/brief/attention", headers={"x-role": "site", "x-user": "s1"}).json()
    assert site["patients"] == []
    assert client.get("/api/brief/attention", headers={"x-role": "sponsor", "x-user": "u1"}).status_code == 403
