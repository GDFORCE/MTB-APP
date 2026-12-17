"""Made-up patients follow the schedule (2026-12-16, owner): a protocol with no fixed-day visit (NCT01086358, every
visit counted from an earlier one) still gets made-up patients, by attending whatever visit the schedule shows next;
the rule cases they reach but no protocol test checks are marked "reached, dates not checked", and one extra test
round asks only for those."""
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import branch_coverage
import code_tests
import single_test
import template_runner as runner

BRIEF = {
    "visits": [{"id": "V1", "day": None}, {"id": "V2", "day": None}, {"id": "V3", "day": None}],
    "time_convention": {"day_zero_exists": False},
    "inputs": [{"id": "start", "type": "date", "stage": "initial"},
               {"id": "eligible", "type": "choice", "choices": ["no", "yes"], "triggers": ["D1"], "stage": "V1"}],
    "decisions": [{"id": "D1", "what": "eligibility", "at": "V1", "values": ["no", "yes"]}],
    "relations": [{"frm": "V1", "to": "V2"}, {"frm": "V2", "to": "V3"}],
}
# V1 on the start date; V2 7 days after V1 is attended, once eligibility is answered; V3 7 days after V2.
CODE = '''from datetime import date, timedelta
def nominal_dates(anchor):
    return {}
def _d(iso, n):
    return (date.fromisoformat(iso) + timedelta(days=n)).isoformat()
def generate_schedule(record, today):
    done = record.get("actual_visit_dates") or {}
    rows, pending = [], []
    rows.append({"visit": "V1", "status": "done" if "V1" in done else "planned", "target": record["start"],
                 "actual": done.get("V1"), "conditions": [{"rule": "S1", "state": "always"}]})
    el = record.get("eligible")
    if el is None:
        pending.append({"input": "eligible", "needed_for": ["V2", "V3"], "rule": "S2"})
    state = "waiting" if el is None else ("met" if el == "no" else "not_met")
    for v, prev in (("V2", "V1"), ("V3", "V2")):
        status = "not_applicable" if el == "no" else ("done" if v in done else "planned")
        rows.append({"visit": v, "status": status, "actual": done.get(v),
                     "target": _d(done[prev], 7) if prev in done and el == "yes" else None,
                     "conditions": [{"rule": "S2", "state": state}]})
    return {"visits": rows, "pending_inputs": pending}
'''


def test_no_fixed_day_visit_still_makes_up_patients_who_follow_the_schedule():
    ok, lines, sim = runner.simulate(runner.load(CODE), BRIEF)
    assert ok, lines
    assert sim["patients"] > 5 and not sim["problems"]
    ids = [s["id"] for s in sim["scenarios"]]
    # the routine patient answers eligibility with the answer that keeps it in the study, then attends V2 and V3
    entered = [s for s in sim["scenarios"] if s["id"].startswith("F.1a")]
    assert entered and "'eligible': 'yes'" in entered[0]["what"]
    assert "F.3" in ids and any(i.startswith("R3") for i in ids)
    followed = {tuple(a for _, a in p["answers"]): [v for v, _ in p["followed"]] for p in sim["paths"]}
    assert followed[("yes",)] == ["V1", "V2", "V3"] and followed[("no",)] == ["V1"]
    assert sim["reached"]["rule:S2:waiting"] and sim["reached"]["rule:S2:active"] and sim["reached"]["rule:S2:not_met"]


def test_routine_answers_go_into_later_stages():
    _, _, sim = runner.simulate(runner.load(CODE), BRIEF)
    r2 = next(s for s in sim["scenarios"] if s["id"] == "R2")
    assert dict((v, st) for v, st, *_ in r2["visits"])["V2"] == "done"   # not stuck waiting for eligibility


def test_reached_but_untested_cases_are_marked_dates_not_checked():
    doc = {"requirements": {"rule:S2:not_met": {"rule": "S2", "state": "not_met", "visits": ["V2"]},
                            "rule:S2:waiting": {"rule": "S2", "state": "waiting", "visits": ["V2"]}}, "tests": []}
    audit = branch_coverage.audit(doc, {}, [], {"reached": {"rule:S2:not_met": "F.1a1"}})
    assert audit["unchecked"] == {"rule:S2:not_met": "F.1a1"}
    tests = {"tests": 0, "fails": [], "coverage_missing": audit["missing"], "coverage": audit}
    what = [r["what"] for r in single_test.rows({"passed": True, "report": []}, tests) if r["part"] == "review"]
    assert "reached by made-up patient F.1a1, dates not checked: rule:S2:not_met" in what
    assert "no protocol test checks this and no made-up patient reached it: rule:S2:waiting" in what


def test_one_extra_round_asks_only_for_reached_cases_and_only_once(monkeypatch, tmp_path):
    (tmp_path / "handoff").mkdir()
    (tmp_path / "handoff" / "brief.md").write_text("# brief", encoding="utf-8")
    reqs = {"rule:S2:not_met": {"rule": "S2"}, "rule:S2:waiting": {"rule": "S2"}}
    docs = {"brief": BRIEF, "primary": {"requirements": reqs, "tests": []}}
    asked = []

    async def write(run, llm, brief, md, P, *, supplement=None, previous=None):
        asked.append(sorted(supplement))
        return {**previous, "tests": [{"id": "T1"}]}

    monkeypatch.setattr(code_tests.protocol_suite, "write", write)
    monkeypatch.setattr(code_tests, "evaluate", lambda *a, **k: {"fails": [], "coverage": {}, "again": True})
    tests = {"fails": [], "coverage": {"missing": list(reqs), "unchecked": {"rule:S2:not_met": "F.1a1"}}}
    got = asyncio.run(code_tests.fill_reached(tmp_path, None, tmp_path / "x.py", docs, {}, tests, {}))
    assert asked == [["rule:S2:not_met"]] and got.get("again") and docs["reached_round"] == ["rule:S2:not_met"]
    asyncio.run(code_tests.fill_reached(tmp_path, None, tmp_path / "x.py", docs, {}, tests, {}))
    assert len(asked) == 1                         # once per run
