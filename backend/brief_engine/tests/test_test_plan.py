"""BRIEF_TEST_PLAN=situations (2026-12-16): required cases grouped by what they are about, groups never split across
requests, a test's expected status checked against its own record for free."""
import protocol_suite as ps

BRIEF = {
    "inputs": [
        {"id": "e8_date", "type": "date"},
        {"id": "e8_recovery_date", "type": "date"},
        {"id": "d6_answer", "type": "choice", "choices": ["counts_met", "counts_not_met"], "triggers": ["D6"]},
        {"id": "screening_date", "type": "date"},
    ],
    "decisions": [{"id": "D6", "values": ["counts_met", "counts_not_met"]}],
    "events": [{"id": "E8", "inputs": ["e8_date", "e8_recovery_date"]}],
}

CASES = {
    "path:P1": {}, "path:P2": {},
    "event:E8:1": {}, "event:E8:2": {},
    "extracted:case:E8:recovered_in_limit": {},
    "input:e8_recovery_date": {}, "extracted:input:e8_date": {},
    "extracted:rule:r_p68_2": {"applies_to": ["CYC_D1", "E8"]},
    "decision:D6:1": {}, "extracted:answer:D6:counts_not_met": {}, "input:d6_answer": {},
    "extracted:rule:r_p50_1": {"applies_to": ["CYC_D1"]},
    "extracted:visit:CYC_D1": {},
    "input:screening_date": {},
    "extracted:new_patient": {},
}


def test_every_name_of_one_case_lands_in_one_situation():
    groups = ps.situations(CASES, BRIEF)
    assert sorted(groups["event:E8"]) == sorted([
        "event:E8:1", "event:E8:2", "extracted:case:E8:recovered_in_limit", "input:e8_recovery_date",
        "extracted:input:e8_date", "extracted:rule:r_p68_2"])
    assert sorted(groups["decision:D6"]) == sorted(["decision:D6:1", "extracted:answer:D6:counts_not_met", "input:d6_answer"])
    assert sorted(groups["visit:CYC_D1"]) == ["extracted:rule:r_p50_1", "extracted:visit:CYC_D1"]
    assert groups["paths"] == ["path:P1", "path:P2"]
    assert groups["input:screening_date"] == ["input:screening_date"]
    assert sum(len(v) for v in groups.values()) == len(CASES)          # nothing lost


def test_a_situation_is_never_split_across_requests():
    groups = ps.situations(CASES, BRIEF)
    for size in (1, 3, 5, 48):
        batches = ps.situation_batches(CASES, BRIEF, size)
        assert sorted(k for b in batches for k, _ in b) == sorted(CASES)
        for keys in groups.values():
            assert sum(1 for b in batches if any(k in keys for k, _ in b)) == 1


def test_an_expected_status_the_record_rules_out_is_refused_for_free():
    t = {"record": {"actual_visit_dates": {"CYC_D1#2": "2027-02-15"}, "missed_visits": {"F1": "2027-03-01"}},
         "expect": [{"visit": "CYC_D1", "n": 2, "status": "cancelled"}, {"visit": "F1", "status": "planned"},
                    {"visit": "CYC_D1", "n": 3, "status": "cancelled"}, {"visit": "CYC_D1", "n": 2, "status": "done"}]}
    why = ps.record_contradictions(t)
    assert len(why) == 2
    assert "CYC_D1#2 cancelled" in why[0] and "attended" in why[0]
    assert "F1 planned" in why[1] and "missed" in why[1]


def test_plan_switch(monkeypatch):
    monkeypatch.delenv("BRIEF_TEST_PLAN", raising=False)
    assert ps.plan() == "situations"
    monkeypatch.setenv("BRIEF_TEST_PLAN", "cases")
    assert ps.plan() == "cases"


def test_a_case_whose_only_test_was_refused_by_its_record_is_asked_again_once(monkeypatch):
    import protocol_check as pc
    monkeypatch.setenv("BRIEF_TEST_PLAN", "situations")
    refused = {"story": "progression at F1", "covers": ["decision:D8:1", "path:P4"],
               "set_aside": ["expects CYC_D1#2 cancelled but the record gives it as attended on 2027-02-15"]}
    doc = {"requirements": {"decision:D8:1": {"decision": "D8"}, "path:P4": {}},
           "tests": [{"covers": ["path:P4"]}], "set_aside": [refused], "protocol_check": {}}
    got = pc.retry_refused(doc, {})
    assert list(got) == ["decision:D8:1"]                     # P4 still has a kept test
    assert "attended" in got["decision:D8:1"]["retry"]
    doc["protocol_check"]["missed_round_done"] = True
    assert pc.retry_refused(doc, {}) == {}                    # never a second time
    monkeypatch.setenv("BRIEF_TEST_PLAN", "cases")
    doc["protocol_check"]["missed_round_done"] = False
    assert pc.retry_refused(doc, {}) == {}
