"""Reviewer answers -> targeted edits on the real BP11 run-1 brief."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from apply_decisions import apply_all  # noqa: E402
from checks import check  # noqa: E402
from schema import Brief, Edit  # noqa: E402

GOLD = Brief.model_validate_json((ROOT / "gold/BP11-301.brief.json").read_text(encoding="utf-8"))


def E(path, value, d="C1"):
    return Edit(path=path, value_json=json.dumps(value), decision=d, reason="test")


def test_edits_fix_day_zero_and_v2_like_the_real_run():
    b = GOLD.model_copy(deep=True)
    b.time_convention.day_zero_exists = True                     # what run 1 extracted
    b.visits[1].day_to = 0
    fixed, log = apply_all(b, [E("time_convention.day_zero_exists", False),
                               E("visits[id=V2].day_to", -1),
                               E("visits[id=V2].note", "exactly 7 days before V3 (C1)")])
    assert fixed.time_convention.day_zero_exists is False and fixed.visits[1].day_to == -1
    assert all(x["status"] == "applied" for x in log)
    assert fixed.visits[0] == GOLD.visits[0]                     # nothing else touched


def test_bad_edits_are_rejected_not_applied():
    fixed, log = apply_all(GOLD, [E("visits[id=V99].day", 3),                 # no such visit
                                  E("visits[id=V4].day", "fifteen"),          # wrong type
                                  E("nonexistent.field", 1),                  # no such field
                                  Edit(path="visits[id=V4].day", value_json="{bad", decision="C1", reason="x")])
    assert [x["status"] for x in log] == ["rejected"] * 4
    assert fixed == GOLD


def test_append_replace_remove_and_composite_keys():
    rel = GOLD.relations[0].model_dump() | {"frm": "E2", "to": "ET", "rule": "ET = last dose + 28 d"}
    fixed, log = apply_all(GOLD, [
        E("relations[+]", rel),
        E("activities[activity=pregnancy_test,variant=urine].note", "before dose"),
        E("decisions[id=D2]", None)])
    assert fixed.relations[-1].rule == "ET = last dose + 28 d"
    assert [a.note for a in fixed.activities if a.activity == "pregnancy_test" and a.variant == "urine"] == ["before dose"]
    assert [d.id for d in fixed.decisions] == ["D1"]


def test_event_triggered_decision_any_is_valid():
    b = GOLD.model_copy(deep=True)
    b.decisions[1].at = "any"
    assert not [i for i in check(b, [], _doc()) if i["ref"] == "any"]


def test_day_zero_contradiction_is_one_warning():
    b = GOLD.model_copy(deep=True)
    b.time_convention.day_zero_exists = True
    issues = check(b, [], _doc())
    assert [i["type"] for i in issues if "day" in i["type"]] == ["day_zero_contradiction"]


def _doc():
    import render
    p = ROOT / "runs/bp11_301/01_parse.json"
    if not p.exists():
        pytest.skip("needs runs/bp11_301/01_parse.json")
    return render.load(json.loads(p.read_text(encoding="utf-8")))
