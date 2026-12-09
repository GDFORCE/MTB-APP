"""Open-ended protocols in the brief engine: no fixed end date, visits appear as time passes.

Test protocol: C1D1 = Day 1; then a cycle every 21 days counted from the ACTUAL previous cycle, until progression (E1);
after progression, follow-up every 12 weeks counted from the progression date, until death (E2). The template is run
through the real sandbox (brief_service.run_template / template_runner check), as the app does."""

import json
from pathlib import Path

import brief_service as bs

SRC = {"pages": [1], "blocks": [], "rules": []}
V = lambda vid, name, day, note=None: {"id": vid, "name": name, "schedule": "main", "period": "TP", "week": None,  # noqa: E731
                                       "day": day, "day_from": None, "day_to": None, "window_before": 3 if day != 1 else None,
                                       "window_after": 3 if day != 1 else None, "anchor": "C1D1", "mode": "onsite",
                                       "dose": None, "last_dose": False, "note": note, "src": SRC}
BRIEF = {
    "protocol": {"id": "OE-01", "title": "Open-ended", "version": "1", "sponsor": None, "design": None, "max_duration_weeks": None},
    "time_convention": {"anchor_visit": "C1D1", "day_zero_exists": False, "week_to_day": "day = 7*week + 1",
                        "target_date": "anchor + (day - 1)", "targets_from": "actual_anchor", "src": SRC},
    "schedules": [{"id": "main", "name": "Main", "table_ids": [], "who": "all", "selected_by": None, "src": SRC}],
    "periods": [], "arms": [], "dosing": {"route": None, "every": "21 days", "total_doses": None, "at_visits": [], "rules": [], "src": SRC},
    "visits": [V("C1D1", "Cycle 1 Day 1", 1),
               V("CXD1", "Cycle 2+ Day 1", 22, "Cycle 2 onward: every 21 days from the ACTUAL previous cycle day 1, until progression (E1)"),
               V("FU", "Follow-up", None, "every 12 weeks from the progression date (E1), until death (E2)")],
    "activities": [], "relations": [], "decisions": [], "inputs": [],
    "events": [{"id": "E1", "name": "Progression", "trigger": "disease progression", "inputs": [], "changes_dates": True,
                "effects": [{"case": "default", "effect": "stop cycles; start follow-up every 12 weeks"}], "note": None, "src": SRC},
               {"id": "E2", "name": "Death", "trigger": "death", "inputs": [], "changes_dates": True,
                "effects": [{"case": "default", "effect": "participation ends"}], "note": None, "src": SRC}],
    "conflicts": [], "not_scheduling": [], "dropped": [],
}
MD = """### Scheduling rules for the programmer
S1 [C1D1] WHEN always -> C1D1 = Day 1 | inputs: actual_visit_dates | if input missing: undated | source: (p1)
S2 [CXD1] WHEN no progression -> next cycle = actual previous cycle + 21 days | inputs: - | if input missing: planned | source: (p1)
S3 [FU, E1] WHEN progression -> follow-up every 84 days from progression | inputs: events | if input missing: - | source: (p1)
S4 [E2] WHEN death -> participation ends | inputs: events | if input missing: - | source: (p1)
### All patient paths
P1 cycles until progression, then follow-up until death.
"""

TEMPLATE = '''
from datetime import date, timedelta

def _d(s):
    return date.fromisoformat(str(s)[:10])

def nominal_dates(anchor):
    return {"C1D1": anchor.isoformat(), "CXD1": (anchor + timedelta(days=21)).isoformat()}  # S1 S2

def _generate(inputs, today):
    today = _d(today)
    until = today + timedelta(days=int(inputs.get("horizon_days") or 182))
    actual = inputs.get("actual_visit_dates") or {}
    ev = {e["id"]: _d(e["date"]) for e in inputs.get("events") or []}
    visits, ended = [], None
    if "C1D1" not in actual:
        return {"schedule": ["main"], "path": ["P1"], "visits": [{"id": "C1D1", "visit": "C1D1", "n": 1, "name": "Cycle 1 Day 1",
                "status": "undated", "target": None, "window_start": None, "window_end": None, "actual": None,
                "dose_status": None, "rules": ["S1"], "note": "enter the C1D1 date"}], "ended": None, "pending_inputs": [], "flags": []}
    prev = _d(actual["C1D1"])
    visits.append({"id": "C1D1", "visit": "C1D1", "n": 1, "name": "Cycle 1 Day 1", "status": "done", "target": prev.isoformat(),
                   "window_start": None, "window_end": None, "actual": prev.isoformat(), "dose_status": "given", "rules": ["S1"], "note": ""})
    stop = ev.get("E1")
    n = 1
    while n < 500:                                                     # S2: one occurrence at a time, bounded
        n += 1
        target = prev + timedelta(days=STEP)
        key = "CXD1" if n == 1 else f"CXD1#{n}"
        if (stop and target >= stop) or target > until:
            if not stop and target > until:
                visits[-1]["note"] = "series continues; later dates appear as time passes"
            break
        got = actual.get(key)
        visits.append({"id": f"C{n}D1", "visit": "CXD1", "n": n, "name": f"Cycle {n} Day 1",
                       "status": "done" if got else "planned", "target": target.isoformat(),
                       "window_start": (target - timedelta(days=3)).isoformat(), "window_end": (target + timedelta(days=3)).isoformat(),
                       "actual": got, "dose_status": None, "rules": ["S2"], "note": ""})
        prev = _d(got) if (got and FROM_ACTUAL) else target
    if stop:                                                           # S3 follow-up after progression
        k, t = 0, stop
        while k < 500:
            k += 1
            t = stop + timedelta(days=84 * k)
            if t > until or ("E2" in ev and t >= ev["E2"]):            # S4
                break
            visits.append({"id": f"FU#{k}", "visit": "FU", "n": k, "name": f"Follow-up {k}", "status": "planned",
                           "target": t.isoformat(), "window_start": None, "window_end": None, "actual": None,
                           "dose_status": None, "rules": ["S3"], "note": ""})
    if "E2" in ev:
        ended = {"date": ev["E2"].isoformat(), "why": "death", "rules": ["S4"]}
    return {"schedule": ["main"], "path": ["P1"], "visits": visits, "ended": ended, "pending_inputs": [], "flags": []}

RULES_AT = {"C1D1": [("S1", "always")], "CXD1": [("S2", "met")], "FU": [("S3", "met")]}


def generate_schedule(inputs, today):
    out = _generate(inputs, today)
    for v in out["visits"]:                                            # every rule at its visit, with its state
        v["conditions"] = [{"rule": r, "state": st, "note": ""} for r, st in RULES_AT.get(v["visit"], [])]
    return out

STEP = 21
FROM_ACTUAL = True
RULE_EXAMPLES = {"S4": {"actual_visit_dates": {"C1D1": "2027-01-04"},
                        "events": [{"id": "E1", "date": "2027-04-01"}, {"id": "E2", "date": "2027-07-01"}],
                        "today": "2027-08-01"}}
PATH_EXAMPLES = {"P1": {"actual_visit_dates": {"C1D1": "2027-01-04"}, "events": [{"id": "E1", "date": "2027-06-01"}],
                        "today": "2027-07-01"}}
REPEATS = {"CXD1": {"every_days": 21, "from": "actual"},
           "FU": {"every_days": 84, "from": "planned",
                  "example": {"actual_visit_dates": {"C1D1": "2027-01-04"}, "events": [{"id": "E1", "date": "2027-04-01"}],
                              "today": "2027-04-02"}}}
REPEAT_EXAMPLE = {"actual_visit_dates": {"C1D1": "2027-01-04"}, "today": "2027-01-05"}
SKIPPED = {}
BRIEF_DISAGREEMENTS = []
'''


def _check(code, tmp_path):
    h = tmp_path / "handoff"
    h.mkdir(exist_ok=True)
    (h / "brief.md").write_text(MD, encoding="utf-8")
    (h / "brief.json").write_text(json.dumps(BRIEF), encoding="utf-8")
    f = tmp_path / "schedule.py"
    f.write_text(code, encoding="utf-8")
    return bs.check_template(f, h)


def _cycles(result):
    return [v for v in result["visits"] if v["visit"] == "CXD1"]


def test_visits_appear_as_time_passes(tmp_path):
    doc = {"brief": BRIEF, "template": {"passed": True, "code": TEMPLATE}}
    rec = {"inputs": {}, "visits": {"C1D1": [{"n": 1, "date": "2027-01-04", "status": "done"}]}}
    early = bs.dates(doc, rec, "2027-01-10", tmp_path)
    later = bs.dates(doc, rec, "2027-09-01", tmp_path)
    assert not early.get("error") and not later.get("error")
    assert len(_cycles(later)) > len(_cycles(early)) >= 8                 # ~26 weeks ahead, then more as time passes
    horizon = "2027-07-11"                                                 # 2027-01-10 + 182 days
    assert all(v["date"] <= horizon for v in _cycles(early))
    assert "continues" in early["visits"][-1]["because"]

    # a late actual cycle moves the following ones (counted from the ACTUAL previous cycle)
    late = {"inputs": {}, "visits": {"C1D1": [{"n": 1, "date": "2027-01-04", "status": "done"}],
                                     "CXD1": [{"n": 2, "date": "2027-01-28", "status": "done"}]}}   # due 01-25, 3 days late
    moved = {v["n"]: v["date"] for v in _cycles(bs.dates(doc, late, "2027-01-29", tmp_path))}
    assert moved[3] == "2027-02-18"

    # progression ends the cycles and starts follow-up every 12 weeks; death ends participation
    prog = {**rec, "inputs": {"E1": [{"value": "2027-04-01", "date": "2027-04-01"}]}}
    after = bs.dates(doc, bs.clean_record(BRIEF, prog), "2027-10-01", tmp_path)
    assert all(v["date"] < "2027-04-01" for v in _cycles(after))
    assert [v["date"] for v in after["visits"] if v["visit"] == "FU"][:2] == ["2027-06-24", "2027-09-16"]
    dead = {**rec, "inputs": {"E1": [{"value": "2027-04-01"}], "E2": [{"value": "2027-07-01"}]}}
    end = bs.dates(doc, bs.clean_record(BRIEF, dead), "2028-01-01", tmp_path)
    assert end["ended"]["date"] == "2027-07-01" and [v["n"] for v in end["visits"] if v["visit"] == "FU"] == [1]


def test_check_passes_a_correct_open_ended_template(tmp_path):
    out = _check(TEMPLATE, tmp_path)
    assert out["passed"], out["report"]
    assert any(line.startswith("Repeats 2/2 OK") for line in out["report"]), out["report"]


def test_check_requires_every_rule_to_act_and_be_shown_at_its_visits(tmp_path):
    """A '# S4' comment is not an implementation: each rule must take effect for an example patient and every visit
    row must report the state of every rule that concerns it."""
    out = _check(TEMPLATE, tmp_path)
    assert {k: v for k, v in out["rules"].items() if k != "simulation"} == {
        "total": 4, "acting": 4, "notActing": [], "atVisits": 3, "unshown": {}, "disagreements": [], "more": []}

    no_death_example = _check(TEMPLATE.replace("RULE_EXAMPLES = {", "RULE_EXAMPLES_OFF = {"), tmp_path)
    assert not no_death_example["passed"] and no_death_example["rules"]["notActing"] == ["S4"]

    skipped = _check(TEMPLATE.replace("RULE_EXAMPLES = {", "RULE_EXAMPLES_OFF = {").replace("SKIPPED = {}", 'SKIPPED = {"S4": "later"}'), tmp_path)
    assert not skipped["passed"] and any("(of which SKIPPED: ['S4'])" in x for x in skipped["report"])

    hidden = _check(TEMPLATE.replace('"FU": [("S3", "met")]', '"FU": []'), tmp_path)
    assert not hidden["passed"] and hidden["rules"]["unshown"] == {"S3": ["FU"]}


def test_every_visit_shows_all_its_rules_even_when_the_template_leaves_one_out(tmp_path):
    code = TEMPLATE.replace('"FU": [("S3", "met")]', '"FU": []')
    doc = {"brief": BRIEF, "brief_md": MD, "template": {"code": code}}
    rec = {"inputs": {"E1": [{"value": "2027-04-01", "date": "2027-04-01"}]},
           "visits": {"C1D1": [{"n": 1, "date": "2027-01-04", "status": "done"}]}}
    out = bs.dates(doc, bs.clean_record(BRIEF, rec), "2027-07-01", tmp_path)
    first = out["visits"][0]
    assert first["conditions"] == [{"rule": "S1", "text": "WHEN always -> C1D1 = Day 1", "state": "always", "note": "",
                                    "events": []}]
    fu = next(v for v in out["visits"] if v["visit"] == "FU")
    assert [(c["rule"], c["state"]) for c in fu["conditions"]] == [("S3", "met")]     # applied via the row's rules
    assert fu["conditions"][0]["events"] == ["E1"]                                     # progression can be logged here
    no_rules = TEMPLATE.replace('"FU": [("S3", "met")]', '"FU": []').replace('"rules": ["S3"]', '"rules": []')
    fu = next(v for v in bs.dates({**doc, "template": {"code": no_rules}}, bs.clean_record(BRIEF, rec), "2027-07-01",
                                  tmp_path)["visits"] if v["visit"] == "FU")
    assert [(c["rule"], c["state"]) for c in fu["conditions"]] == [("S3", "not_shown")]


def test_check_catches_wrong_repeats(tmp_path):
    wrong_gap = _check(TEMPLATE.replace("STEP = 21", "STEP = 28"), tmp_path)
    assert not wrong_gap["passed"] and any("gaps [28] days, declared 21" in x for x in wrong_gap["report"])

    from_planned = _check(TEMPLATE.replace("FROM_ACTUAL = True", "FROM_ACTUAL = False"), tmp_path)
    assert not from_planned["passed"] and any("moved the next one by 0 days; 'actual' needs 2" in x for x in from_planned["report"])

    undeclared = _check(TEMPLATE.replace('"FU": {"every_days": 84', '"XX": {"every_days": 84'), tmp_path)
    assert not undeclared["passed"] and any("not declared in REPEATS: ['FU']" in x for x in undeclared["report"])

    no_horizon = _check(TEMPLATE.replace("or target > until:", ":").replace("if not stop and target > until:", "if False:"), tmp_path)
    assert not no_horizon["passed"] and any("past today + horizon" in x for x in no_horizon["report"])


def test_brief_repeats_reads_the_interval_from_the_visit_note():
    import importlib.util
    spec = importlib.util.spec_from_file_location("tr", Path(bs.ENGINE) / "template_runner.py")
    tr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tr)
    assert tr.brief_repeats(BRIEF) == {"CXD1": 21, "FU": 84}
