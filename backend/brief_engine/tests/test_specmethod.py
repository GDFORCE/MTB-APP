"""The spec method (BRIEF_METHOD=spec, backend/brief_engine/specmethod): the engine template filled from a spec, the
per-protocol hooks, the reading checks and the expectation comparison. Fixture: the CORONARY spec and brief.md from
the 2026-12-10 hand run (tests/fixtures/specmethod)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import template_runner as tr  # noqa: E402
from specmethod import expect  # noqa: E402
from specmethod.engine import build, disagreements, make_code  # noqa: E402
from specmethod.reader import check, quote_problem  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "specmethod"
SPEC = json.loads((FIX / "coronary_spec.json").read_text(encoding="utf-8"))
BRIEF_MD = (FIX / "coronary_brief.md").read_text(encoding="utf-8")
DONE = {"PRE": "2011-02-27", "OR": "2011-03-01", "D1": "2011-03-02", "D2": "2011-03-03", "DIS": "2011-03-09", "D30": "2011-03-31"}

HOOK = '''
def not_randomized(ctx):
    if ctx["value"]("eligible") is not False:
        return
    for row in ctx["rows"]:
        if row["id"] != "PRE":
            row["status"] = "not_applicable"
            row["target"] = None
            ctx["mark"](row)

HOOKS = [{"rule": "S34", "quote": "x", "page": 18, "fn": not_randomized}]
'''


def program(hooks=""):
    P = build(SPEC)
    code = make_code(P, BRIEF_MD, hooks, disagreements(SPEC))
    assert tr.validate(code) == []
    return tr.load(code)


def rows(result):
    return {v["visit"]: v for v in tr._plain(result)["visits"]}


def test_the_filled_engine_passes_the_sandbox_and_dates_from_surgery():
    r = rows(program().generate_schedule({"surgery_date": "2011-08-31", "eligible": True, "arm": "off-pump CABG", "do_tests": True}, "2011-08-31"))
    assert r["D30"]["target"] == "2011-09-30"
    assert r["M6"]["target"] == "2012-02-29"      # calendar months, clipped to the month's last day
    assert r["Y1"]["target"] == "2012-08-31"


def test_an_ending_keeps_attended_visits_and_cancels_the_rest():
    rec = {"surgery_date": "2011-03-01", "eligible": True, "arm": "on-pump CABG", "do_tests": True,
           "discontinued_date": "2011-05-15", "actual_visit_dates": DONE,
           "events": [{"id": "E1", "date": "2011-05-15", "discontinued_date": "2011-05-15"}]}
    r = rows(program().generate_schedule(rec, "2011-06-01"))
    assert r["D30"]["status"] == "done" and r["DIS"]["status"] == "done"
    assert r["M6"]["status"] == "cancelled" and r["Y1"]["status"] == "cancelled"


def test_a_second_ending_changes_nothing_after_the_first():
    rec = {"surgery_date": "2011-03-01", "eligible": True, "arm": "on-pump CABG", "do_tests": True,
           "discontinued_date": "2011-05-15", "common_end_date": "2014-09-01", "actual_visit_dates": DONE,
           "events": [{"id": "E1", "date": "2011-05-15", "discontinued_date": "2011-05-15"},
                      {"id": "E3", "date": "2014-09-01", "common_end_date": "2014-09-01"}]}
    r = rows(program().generate_schedule(rec, "2014-10-01"))
    assert r["Y1"]["status"] == "cancelled"
    assert r.get("FINAL", {}).get("status") != "planned"   # no final visit for someone whose follow-up already ended


def test_a_hook_for_this_protocol_changes_rows_and_counts_its_rule():
    r = rows(program(HOOK).generate_schedule({"eligible": False}, "2011-02-27"))
    assert r["D30"]["status"] == "not_applicable"
    assert "S34" in (r["D30"].get("rules") or [])


def test_a_hook_that_imports_os_is_refused():
    P = build(SPEC)
    code = make_code(P, BRIEF_MD, "import os\nHOOKS = []\n", disagreements(SPEC))
    assert tr.validate(code)


def test_quotes_need_four_words_unless_a_whole_table_cell():
    pg = {"19": {"md": "=== TABLE [p19_b3] ===<table><tr><td>ECG</td><td>X</td></tr></table>=== END TABLE [p19_b3] ===", "text": ""}}
    block = pg["19"]["md"]
    assert quote_problem(pg, 19, "ECG") is not None
    assert quote_problem(pg, 19, "ECG", block) is None
    assert quote_problem(pg, 19, "EC", block) is not None


def test_the_reading_check_names_a_bad_visit_kind():
    bad = json.loads(json.dumps(SPEC))
    bad["visits"][0]["kind"] = "sometimes"
    probs = check(bad, {}, [], set())
    assert any("is not fixed|screen|month|entered|event" in p["problem"] for p in probs)


def test_expected_dates_are_worked_out_by_code_and_compared():
    rec = {"surgery_date": "2011-08-31"}
    assert expect.resolve_date({"from": "surgery_date", "months": 6}, rec) == ("2012-02-29", None)
    assert expect.resolve_date({"from": "D30", "days": 1}, rec)[1]          # not in the record: a problem
    tests = [{"id": "T", "record": rec, "expect": [{"visit": "D30", "status": "planned", "date": {"from": "surgery_date", "days": 30}}]}]
    ok = {"T": {"visits": [{"visit": "D30", "status": "planned", "target": "2011-09-30"}]}}
    bad = {"T": {"visits": [{"visit": "D30", "status": "planned", "target": "2011-10-01"}]}}
    assert expect.compare(tests, ok) == []
    assert expect.compare(tests, bad)[0]["got"] == "planned 2011-10-01"
