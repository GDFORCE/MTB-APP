"""Step 3, the protocol as code (app/protocol_v3/schedule), on the test protocol's rule book, with a scripted model.

No network and no cost. The scripted model plays every role:
- an independent test writer, which writes one wrong test on purpose;
- a first program with a bug (Month 1 counted as two months);
- a judge;
- a corrected program.
These tests prove the plumbing and the program's own checks:
- the test writer never sees the rule book;
- the program writer never sees the hidden tests;
- expected dates are worked out by the program;
- the judge rejects the wrong test and the program is fixed, never bent to it;
- untested rules are covered;
- the checks that hold for every protocol catch a program that rewrites the past;
- answering a setting needs no AI.
They do not prove the model's judgement.
"""

import copy
import json

import pytest

from app.protocol_v3.conditions.run import StopRun
from app.protocol_v3.schedule import cases as cs
from app.protocol_v3.schedule import checks
from app.protocol_v3.schedule import contract as ct
from app.protocol_v3.schedule import program as prog
from app.protocol_v3.schedule.run import ScheduleRun, ScheduleSettings, check_saved, dates_for
from app.protocol_v3.visits.run import VisitRun, VisitSettings

import test_protocol_v3_rulebook as rb
from test_protocol_v3_visits import ANNUAL, FAIL, FOLLOW, NEURO, WITHDRAW, Scripted, build_step1, ev, protocol_pdf


class Client(Scripted):
    """The scripted model, answering with plain text when the answer is text (a program), JSON otherwise."""

    def call(self, messages, breakpoints=()):
        self.requests.append(messages)
        self.breakpoints.append(tuple(breakpoints))
        answer = self.respond(messages[-1]["content"])
        return {"text": answer if isinstance(answer, str) else json.dumps(answer), "status": "complete",
                "usage": self._usage(messages, cached=len(self.requests) > 1), "latency": 0.01}


@pytest.fixture
def step1(tmp_path):
    """A step-1 folder with its schedule rule book (step 2, vi-2), built by the visits stage with its scripted model."""
    folder = build_step1(tmp_path / "step1", protocol_pdf())
    VisitRun(folder, folder / "visits", Scripted(rb.responder()), VisitSettings(parallel=2, per_minute=6000),
             log=lambda m: None).execute()
    book = json.loads((folder / "visits" / "visits.json").read_text(encoding="utf-8"))
    names = {r["name"]: rid for rid, r in book["rules"].items()}
    # The programs below use these ids.
    assert names == {"Screen failure leaves the study": "R001",
                     "Neurological exam after a neurological change": "R002",
                     "Early termination visit after withdrawal": "R003"}
    return folder


# ------------------------------------------------------------------------------------------------
# The protocol's program, as the scripted model writes it

CORRECT = '''import datetime
import calendar

MONTH_ONE = 1


def day(text):
    if not text:
        return None
    return datetime.date.fromisoformat(str(text)[:10])


def add_months(start, months):
    # a calendar month keeps the day of the month (the project's counting rule)
    total = start.month - 1 + months
    year = start.year + total // 12
    month = total % 12 + 1
    if start.day > calendar.monthrange(year, month)[1]:
        return None
    return start.replace(year=year, month=month)


def first(facts, key, kind):
    entries = (facts.get(kind) or {}).get(key) or []
    return entries[0] if entries else None


def entered(entry):
    if not entry:
        return None
    return day(entry.get("value")) or day(entry.get("date"))


def item(visit, n, status, when=None, because="", rules=None, earliest=None, latest=None, waiting=None,
         activities=None):
    return {"visit": visit, "n": n, "status": status, "date": when.isoformat() if when else None,
            "earliest": earliest.isoformat() if earliest else None,
            "latest": latest.isoformat() if latest else None, "time": None, "waiting": waiting,
            "because": because, "rules": rules or [], "activities": activities or []}


def compute(facts, this):
    out = []
    screening = day((first(facts, "V01", "visits") or {}).get("date"))
    implant = day((first(facts, "V02", "visits") or {}).get("date"))
    eligible = first(facts, "I01", "inputs")
    neuro = entered(first(facts, "I02", "inputs"))
    withdrawn = entered(first(facts, "I03", "inputs"))
    if screening:
        out.append(item("V01", 1, "done", screening, "entered", activities=["Informed consent", "Physical exam"]))
    else:
        out.append(item("V01", 1, "waiting", waiting="the screening visit", because="the first visit (p1)"))
    # R001: a participant who fails screening leaves the study (p1)
    if eligible and str(eligible.get("value")).lower() in ("no", "false"):
        when = screening.isoformat() if screening else None
        return {"visits": out, "ended": {"date": when, "why": "screen failure", "rules": ["R001"]}, "notes": []}

    def exam(base, when):
        # R002: a neurological change adds a neurological exam at each later visit (p2)
        if neuro and when and when > neuro:
            return base + ["Neurological exam"], ["R002"]
        return base, []

    if implant:
        out.append(item("V02", 1, "done", implant, "entered", activities=["Physical exam"]))
    else:
        out.append(item("V02", 1, "waiting", waiting="the implant date", because="the implant (p1)"))
    timed = [("V03", MONTH_ONE, 7), ("V04", 6, 14), ("V05", 12, 0), ("V05", 24, 0), ("V05", 36, 0)]
    for vid, months, window in timed:
        n = 1 if vid != "V05" else months // 12
        done = first(facts, vid, "visits") if n == 1 else None
        if done:
            when = day(done.get("date"))
            acts, rules = exam(["Physical exam", "CT scan"], when)
            out.append(item(vid, 1, "done", when, "entered", rules, activities=acts))
            continue
        if not implant:
            out.append(item(vid, n, "waiting", waiting="the implant date", because="counted from the implant (p1)"))
            continue
        when = add_months(implant, months)
        if withdrawn and when > withdrawn:
            # R003: withdrawal ends participation (p3)
            out.append(item(vid, n, "cancelled", when, "after the withdrawal (p3)", ["R003"]))
            continue
        acts, rules = exam(["Physical exam", "CT scan"], when)
        low = when - datetime.timedelta(days=window) if window else None
        high = when + datetime.timedelta(days=window) if window else None
        out.append(item(vid, n, "planned", when, "counted from the implant (p1)", rules, low, high, activities=acts))
    ended = None
    if withdrawn:
        # R003: an early termination visit within 30 days of withdrawal (p3)
        out.append(item("V06", 1, "planned", None, "within 30 days of withdrawal (p3)", ["R003"], withdrawn,
                        withdrawn + datetime.timedelta(days=30)))
        ended = {"date": withdrawn.isoformat(), "why": "withdrawal", "rules": ["R003"]}
    return {"visits": out, "ended": ended, "notes": []}
'''
BUGGY = CORRECT.replace("MONTH_ONE = 1", "MONTH_ONE = 2")
SETTINGS_NONE = '```json\n{"settings": []}\n```'


def reply(code):
    return f"```python\n{code}```\n{SETTINGS_NONE}\n"


# ------------------------------------------------------------------------------------------------
# The tests, as the independent test writer writes them (from the protocol, with ids and names only)

BASE = {"inputs": {"I01": [{"value": "yes", "date": "2027-01-04"}]},
        "visits": {"V01": [{"n": 1, "date": "2027-01-04", "status": "done"}],
                   "V02": [{"n": 1, "date": "2027-01-11", "status": "done"}]}}


def record(as_of, inputs=None, visits=None):
    out = copy.deepcopy(BASE)
    out["asOf"] = as_of
    out["inputs"].update(inputs or {})
    out["visits"].update(visits or {})
    return out


EVIDENCE = {"e1": ev(1, FOLLOW), "e2": ev(1, ANNUAL), "e3": ev(1, FAIL), "e4": ev(3, WITHDRAW), "e5": ev(2, NEURO)}
TYPICAL = {"id": "t1", "about": "an eligible participant with nothing unusual", "typical": True,
           "record": record("2027-01-11"),
           "expect": {"V03": {"status": "dated", "date": {"from": "V02", "add": {"months": 1}, "written": "1 month"},
                              "earliest": {"from": "V02", "add": {"months": 1, "days": -7}, "written": "1 month (±7 days)"},
                              "latest": {"from": "V02", "add": {"months": 1, "days": 7}, "written": "1 month (±7 days)"},
                              "notActivities": ["Neurological exam"]},
                      "V04": {"status": "dated", "date": {"from": "V02", "add": {"months": 6}, "written": "6 months"}},
                      "V05": {"status": "dated", "dates": [{"from": "V02", "add": {"years": 1}, "written": "annual"},
                                                         {"from": "V02", "add": {"years": 2}, "written": "annual"},
                                                         {"from": "V02", "add": {"years": 3}, "written": "3 years"}]},
                      "V06": {"status": "absent"}},
           "ended": False, "ev": ["e1", "e2"]}
SCREEN_FAILURE = {"id": "t2", "about": "a screen failure leaves the study",
                  "record": {"asOf": "2027-01-04", "inputs": {"I01": [{"value": "no", "date": "2027-01-04"}]},
                             "visits": {"V01": [{"n": 1, "date": "2027-01-04", "status": "done"}]}},
                  "expect": {"V02": {"status": "absent"}, "V03": {"status": "absent"}, "V05": {"status": "absent"}},
                  "ended": {"date": {"from": "V01", "add": {"days": 0}}}, "ev": ["e3"]}
WITHDRAWAL = {"id": "t3", "about": "withdrawal after the Month 1 visit",
              "record": record("2027-03-01", {"I03": [{"value": "2027-03-01", "date": "2027-03-01"}]},
                               {"V03": [{"n": 1, "date": "2027-02-11", "status": "done"}]}),
              "expect": {"V04": {"status": "cancelled"}, "V05": {"status": "cancelled"},
                         "V06": {"status": "dated", "earliest": {"from": "I03", "add": {"days": 0}, "written": "within 30 days"},
                                 "latest": {"from": "I03", "add": {"days": 30}, "written": "within 30 days"}}},
              "ended": {"date": {"from": "I03", "add": {"days": 0}}}, "ev": ["e4"]}
WRONG = {"id": "t5", "about": "Month 1 is 30 days after the implant", "record": record("2027-01-11"),
         "expect": {"V03": {"status": "dated", "date": {"from": "V02", "add": {"days": 30}, "written": "1 month"}}},
         "ev": ["e1"]}
MONTH6 = {"id": "t6", "about": "the Month 6 window", "record": record("2027-01-11"),
          "expect": {"V04": {"status": "dated",
                             "earliest": {"from": "V02", "add": {"months": 6, "days": -14}, "written": "6 months (±14 days)"},
                             "latest": {"from": "V02", "add": {"months": 6, "days": 14}, "written": "6 months (±14 days)"}}},
          "ev": ["e1"]}
ANNUALS = {"id": "t7", "about": "annual follow-up until 3 years after the implant", "record": record("2027-01-11"),
           "expect": {"V05": {"status": "dated", "count": 3,
                              "dates": [{"from": "V02", "add": {"years": n}, "written": "3 years"} for n in (1, 2, 3)]}},
           "ev": ["e2"]}
NO_WITHDRAWAL = {"id": "t8", "about": "no early termination visit without a withdrawal",
                 "record": record("2027-02-11", visits={"V03": [{"n": 1, "date": "2027-02-11", "status": "done"}]}),
                 "expect": {"V06": {"status": "absent"},
                            "V04": {"status": "dated", "date": {"from": "V02", "add": {"months": 6}, "written": "6 months"}}},
                 "ended": False, "ev": ["e1", "e4"]}
BEFORE_IMPLANT = {"id": "t9", "about": "before the implant, the follow-up dates cannot be known",
                  "record": {"asOf": "2027-01-04", "inputs": {"I01": [{"value": "yes", "date": "2027-01-04"}]},
                             "visits": {"V01": [{"n": 1, "date": "2027-01-04", "status": "done"}]}},
                  "expect": {"V03": {"status": "waiting"}, "V04": {"status": "waiting"}}, "ev": ["e1"]}
NEURO_CHANGE = {"id": "c1", "about": "a neurological change adds the neurological exam at later visits",
                "record": record("2027-01-20", {"I02": [{"value": "2027-01-20", "date": "2027-01-20"}]}),
                "expect": {"V03": {"status": "present", "activities": ["Neurological exam"]}}, "ev": ["e5"]}


def judge(task):
    verdicts = []
    for line in task.split("FAILED TESTS:\n", 1)[1].splitlines():
        case = json.loads(line)
        wrong_test = "30 days after the implant" in (case.get("about") or "")
        verdicts.append({"failure": case["failure"], "verdict": "test_wrong" if wrong_test else "program_wrong",
                         "why": "The protocol says 1 month, a calendar month, not 30 days." if wrong_test else
                         "Month 1 is one month after the implant (p1), not two.", "ev": ["j1"]})
    return {"verdicts": verdicts, "evidence": {"j1": ev(1, FOLLOW)}}


def responder(seen=None):
    seen = seen if seen is not None else {}

    def respond(task):
        stage = task.split("\n", 1)[0]
        seen.setdefault(stage, []).append(task)
        if stage == "TASK: TESTS":
            # T001..T008; T008 (BEFORE_IMPLANT) is one of the hidden ones (cases.hidden).
            return {"tests": copy.deepcopy([TYPICAL, SCREEN_FAILURE, WITHDRAWAL, WRONG, MONTH6, ANNUALS, NO_WITHDRAWAL,
                                            BEFORE_IMPLANT]), "evidence": EVIDENCE}
        if stage == "TASK: COVER":
            assert "neurological change" in task.lower()
            return {"tests": [copy.deepcopy(NEURO_CHANGE)], "evidence": EVIDENCE}
        if stage == "TASK: WRITE":
            return reply(BUGGY)
        if stage == "TASK: FIX":
            return reply(CORRECT)
        if stage == "TASK: JUDGE":
            return judge(task)
        if stage == "TASK: REPAIR":
            return {"evidence": {}}
        raise AssertionError(task[:80])
    return respond


def make_run(step1, tmp_path=None, respond=None):
    client = Client(respond or responder())
    run = ScheduleRun(step1, step1 / "schedule", client, ScheduleSettings(per_minute=6000), log=lambda m: None)
    return run, client


# ------------------------------------------------------------------------------------------------
# A whole run

def test_the_program_is_written_from_the_rule_book_and_checked_against_an_independent_reading(step1):
    seen = {}
    run, client = make_run(step1, respond=responder(seen))
    result = run.execute()
    assert result["complete"] and result["readyForUse"], result["failuresLeft"]
    t = result["tests"]
    assert (t["written"], t["rejected"], t["unusable"], t["onHold"]) == (9, 1, 0, 0)
    assert t["passed"] == t["of"] == 8 and t["hidden"] == {"passed": 1, "of": 1}
    # The wrong test was rejected by the judge; the program was fixed for its real mistake, never bent to the test.
    verdicts = {(v["test"], v["verdict"]) for v in result["verdicts"]}
    assert ("T004", "test_wrong") in verdicts and ("T001", "program_wrong") in verdicts
    assert [r["stage"] for r in result["rounds"]] == ["write", "fix"]
    saved = (step1 / "schedule" / "schedule.py").read_text(encoding="utf-8")
    assert "MONTH_ONE = 1" in saved
    # The neurological rule was cited by no result until COVER wrote a test for its protocol passage.
    assert len(seen["TASK: COVER"]) == 1 and result["rulesNotExercised"] == []
    # Independence: the test writer never sees the rule book; the program writer never sees a hidden test.
    for messages in client.requests:
        stage = messages[-1]["content"].split("\n", 1)[0]
        has_book = any(m["content"].startswith("RULE BOOK") for m in messages[2:])
        assert has_book == (stage in ("TASK: WRITE", "TASK: FIX", "TASK: JUDGE")), stage
    hidden = [x["id"] for x in json.loads((step1 / "schedule" / "tests.json").read_text(encoding="utf-8"))["tests"]
              if x["hidden"]]
    assert "T008" in hidden and all(f'"id":"{h}"' not in seen["TASK: WRITE"][0] for h in hidden)
    assert '"id":"T001"' in seen["TASK: WRITE"][0]  # a shown test is there, in the same form
    assert "R001" not in seen["TASK: TESTS"][0] and "COUNTED_FROM" not in seen["TASK: TESTS"][0]
    # The person's glance: the typical participant's calendar, and settings to answer (none here).
    md = (step1 / "schedule" / "report.md").read_text(encoding="utf-8")
    assert "Typical participants" in md and "2027-02-11" in md and "test_wrong" in md


def test_saved_replies_rebuild_without_any_call_and_the_saved_tests_rerun_with_no_ai(step1):
    run, _ = make_run(step1)
    first = run.execute()

    def refuse(task):
        raise AssertionError("no call may be made")

    again, quiet = make_run(step1, respond=refuse)
    again.no_calls = True
    second = again.execute()
    assert quiet.requests == []
    for key in ("complete", "tests", "verdicts", "failuresLeft", "rulesNotExercised"):
        assert second[key] == first[key], key
    checked = check_saved(step1)
    assert checked["passed"] == checked["of"] == 8 and not checked["failures"]


def test_one_participants_dates_mid_study(step1):
    make_run(step1)[0].execute()
    withdrawn = record("2027-03-01", {"I03": [{"value": "2027-03-01", "date": "2027-03-01"}]},
                       {"V03": [{"n": 1, "date": "2027-02-13", "status": "done"}]})  # Month 1 was two days late
    result = dates_for(step1, withdrawn)
    assert result["ok"], result
    by = {(e["visit"], e["n"]): e for e in result["result"]["visits"]}
    assert by[("V03", 1)]["date"] == "2027-02-13" and by[("V03", 1)]["status"] == "done"  # entered facts win
    assert by[("V04", 1)]["status"] == "cancelled" and by[("V06", 1)]["latest"] == "2027-03-31"
    assert result["result"]["ended"]["date"] == "2027-03-01"


def test_an_older_visit_map_is_refused(tmp_path):
    folder = build_step1(tmp_path / "step1", protocol_pdf())
    (folder / "visits").mkdir()
    (folder / "visits" / "visits.json").write_text(json.dumps({"visitInventoryVersion": "1.0", "visits": {}}),
                                                   encoding="utf-8")
    with pytest.raises(StopRun, match="rule book"):
        ScheduleRun(folder, folder / "schedule", None, ScheduleSettings(), log=lambda m: None)


def test_the_plan_makes_no_call(step1):
    run, client = make_run(step1)
    plan = run.plan()
    assert client.requests == [] and plan["totals"]["calls"] >= 5 and plan["ruleBookTokens"] > 0


# ------------------------------------------------------------------------------------------------
# Dates are worked out by the program, never by an AI; a test must quote its numbers

def test_expected_dates_are_worked_out_from_anchors_in_the_record():
    rec = record("2027-03-01", {"I03": [{"value": "2027-03-01", "date": "2027-03-01"}]},
                 {"V03": [{"n": 1, "date": "2027-01-31", "status": "done"}]})
    assert ct.resolve({"from": "V02", "add": {"months": 1, "days": -7}}, rec) == ("2027-02-04", None)
    assert ct.resolve({"from": "I03", "add": {"days": 30}}, rec) == ("2027-03-31", None)
    assert ct.resolve({"from": "V02", "add": {"weeks": 2}}, rec) == ("2027-01-25", None)
    day, why = ct.resolve({"from": "V03", "add": {"months": 1}}, rec)  # 31 January + 1 month
    assert day is None and "month-end rule" in why
    assert "fraction of a month" in ct.resolve({"from": "V02", "add": {"months": 29.5}}, rec)[1]
    assert "hours need an entered time" in ct.resolve({"from": "V02", "add": {"hours": 6}}, rec)[1]
    timed = record("2027-01-11", visits={"V02": [{"n": 1, "date": "2027-01-11", "time": "20:00", "status": "done"}]})
    assert ct.resolve({"from": "V02", "add": {"hours": 6}}, timed) == ("2027-01-12", None)
    assert "not in the record" in ct.resolve({"from": "V09", "add": {"days": 1}}, rec)[1]


def test_a_test_that_invents_a_number_or_uses_an_unknown_id_is_not_used():
    evidence = {"e1": {"page": 1, "quote": FOLLOW}}
    visits, inputs = {"V01", "V02", "V03"}, {"I01"}
    good = cs.validate({"id": "T001", "record": record("2027-01-11"), "ev": ["e1"],
                        "expect": {"V03": {"status": "dated", "date": {"from": "V02", "add": {"months": 1},
                                                                      "written": "1 month"}}}}, visits, inputs, evidence)
    assert not good.get("unusable") and good["resolved"]["V03"]["dates"] == ["2027-02-11"]
    invented = cs.validate({"id": "T002", "record": record("2027-01-11"), "ev": ["e1"],
                            "expect": {"V03": {"status": "dated", "date": {"from": "V02", "add": {"days": 45}}}}},
                           visits, inputs, evidence)
    assert invented["unusable"] and any("45" in p for p in invented["problems"])
    unknown = cs.validate({"id": "T003", "record": record("2027-01-11"), "ev": ["e1"],
                           "expect": {"V77": {"status": "absent"}}}, visits, inputs, evidence)
    assert unknown["unusable"] and unknown["unknownIds"] == ["V77"]
    assert sum(cs.hidden(f"T{n:03d}") for n in range(1, 401)) in range(70, 131)  # about one in four


# ------------------------------------------------------------------------------------------------
# The checks that hold for every protocol

def usable(test, step1):
    book = json.loads((step1 / "visits" / "visits.json").read_text(encoding="utf-8"))
    evidence = {k: {"page": v["page"], "quote": v["quote"]} for k, v in EVIDENCE.items()}
    out = cs.validate({**copy.deepcopy(test), "id": "T001"}, set(book["visits"]), set(book["inputs"]), evidence)
    assert not out.get("unusable"), out.get("problems")
    return out, set(book["visits"]), set(book["rules"])


def test_a_program_that_rewrites_the_past_or_forgets_what_was_entered_is_caught(step1):
    test, visit_ids, rule_ids = usable(WITHDRAWAL, step1)
    names = {}
    assert checks.check_all(CORRECT, {}, [test], names, visit_ids, rule_ids)["failures"] == []
    # Withdrawal that also cancels the Month 1 visit, which came before it.
    past = CORRECT.replace("        if withdrawn and when > withdrawn:", "        if withdrawn:")
    past = past.replace('            when = day(done.get("date"))\n',
                        '            when = day(done.get("date"))\n            if withdrawn:\n'
                        '                out.append(item(vid, 1, "cancelled", when, "withdrawn (p3)", ["R003"]))\n'
                        '                continue\n')
    kinds = {f["kind"] for f in checks.check_all(past, {}, [test], names, visit_ids, rule_ids)["failures"]}
    assert "invariant" in kinds
    # A program whose answer depends on something other than the record.
    moody = CORRECT.replace("    out = []\n", "    out = []\n    if this.get('run'):\n        return {'visits': [], "
                                              "'ended': None, 'notes': []}\n", 1)
    messages = [f["message"] for f in checks.check_all(moody, {}, [test], names, visit_ids, rule_ids)["failures"]]
    assert any("second run" in m for m in messages)


def test_the_sandbox_never_runs_a_forbidden_import(step1):
    test, visit_ids, rule_ids = usable(TYPICAL, step1)
    result = checks.check_all("import os\n" + CORRECT, {}, [test], {}, visit_ids, rule_ids)
    assert result["passed"] == 0 and "import of 'os' is not allowed" in result["failures"][0]["message"]


def test_a_setting_answered_later_needs_no_new_ai_call(tmp_path):
    folder = tmp_path / "schedule"
    folder.mkdir()
    code = '''import datetime


def compute(facts, this):
    numbering = (this.get("settings") or {}).get("day_numbering")
    start = datetime.date.fromisoformat(facts["visits"]["V02"][0]["date"])
    if numbering is None:
        entry = {"visit": "V03", "n": 1, "status": "waiting", "date": None, "waiting": "setting day_numbering",
                 "because": "Day 14 (p27)", "rules": []}
    else:
        when = start + datetime.timedelta(days=14 - numbering)
        entry = {"visit": "V03", "n": 1, "status": "planned", "date": when.isoformat(), "waiting": None,
                 "because": "Day 14 (p27)", "rules": []}
    return {"visits": [entry], "ended": None, "notes": []}
'''
    (folder / "schedule.py").write_text(code, encoding="utf-8")
    rec = record("2027-01-11")
    assert prog.dates_for(folder, rec)["result"]["visits"][0]["status"] == "waiting"
    (folder / "settings.json").write_text(json.dumps({"declared": [{"name": "day_numbering"}],
                                                      "answers": {"day_numbering": 1}}), encoding="utf-8")
    assert prog.dates_for(folder, rec)["result"]["visits"][0]["date"] == "2027-01-24"


def test_the_reply_must_hold_the_program_and_its_settings():
    code, settings, problems = prog.extract(f"```python\n{CORRECT}```\n```json\n"
                                            '{"settings":[{"name":"month_end","question":"?"}]}\n```')
    assert code and settings == [{"name": "month_end", "question": "?"}] and not problems
    assert prog.extract(f"```python\n{CORRECT}```")[2] == [
        'the reply had no ```json block with {"settings": [...]} (give {"settings": []} when none)']
    assert prog.extract("no code here")[0] is None
