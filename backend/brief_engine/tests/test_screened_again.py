"""Every protocol whose rules screen a patient again is tried after "not eligible" (2026-12-27)."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT.parent), str(ROOT.parent / "tests")]

import schema  # noqa: E402
import template_runner as tr  # noqa: E402
import types  # noqa: E402

spec = importlib.util.spec_from_file_location("screening_again_case", ROOT.parent / "tests" / "test_screening_again.py")


def case():
    text = Path(spec.origin).read_text(encoding="utf-8")
    space = {}
    exec(text[text.index("BRIEF = {"):text.index("DOC = {")], space)       # the same protocol and template, no app imports
    return space["BRIEF"], space["CODE"]


def module(code):
    m = types.ModuleType("schedule_case")
    exec(code, m.__dict__)
    return m


def test_a_template_that_keeps_the_patient_out_fails():
    brief, code = case()
    brief = {**brief, "relations": [], "time_convention": {"anchor_visit": "BL"}}
    ok, lines = tr.check_screened_again(module(code), brief)
    assert ok, lines
    ends = code.replace('"ended": end', '"ended": end or ({"date": again, "why": "x"} if again else None)')
    assert ends != code
    ok, lines = tr.check_screened_again(module(ends), brief)
    assert not ok and "still out of the study" in "\n".join(lines)
    old_day = code.replace("again or inputs", "inputs")
    ok, lines = tr.check_screened_again(module(old_day), brief)
    assert not ok and "rescreening_date" in "\n".join(lines)
    assert tr.check_screened_again(module(code), {**brief, "events": brief["events"][:1]}) == (True, [])


def test_the_reading_carries_days_and_times():
    base = dict(id="E6", name="Rescreening", trigger="t", inputs=[], effects=[], changes_dates=True, note=None,
                src={"pages": [1], "blocks": [], "rules": []}, more=[])
    assert schema.Event(**base).screen_again is None                       # readings saved before have no such field
    assert schema.Event(**base, screen_again={"after_days": 10, "times": -1}).screen_again.after_days == 10
