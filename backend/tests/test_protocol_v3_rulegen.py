"""Rule generation from a Condition Inventory (Issues 5-10, design docs/protocol-v3-executable-rules-design-2026-11-27.md).

A synthetic inventory (two sections, five conditions, ten requirement ids) on the v3 showcase definition, with
scripted model replies: no paid calls. Each test names the situation of requirement section 13 it covers.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from app.protocol_v3 import checks as v3checks
from app.protocol_v3.conditions.client import CallError
from app.protocol_v3.engine import compute_schedule
from app.protocol_v3.rulegen import checks as rc
from app.protocol_v3.rulegen import inventory as inv
from app.protocol_v3.rulegen import merge
from app.protocol_v3.rulegen import prompts as rp
from app.protocol_v3.rulegen.__main__ import main as rulegen_main
from app.protocol_v3.rulegen.run import RuleGen, Settings

ROOT = v3checks.ROOT
SHOWCASE = ROOT / "docs/schemas/examples/v3/showcase-protocol.json"
OLD_NCT = Path("D:/mtb_tmp/protocol-v3-runs/NCT01852942-2026-11-25/live-run/protocol.v3.json")
S103_DRAFT = ROOT / ".tmp/s103-offline-v3/protocol.v3.draft.json"

QUOTES = {
    "E0001": (1, "For grade 3 or higher toxicity hold Drug A until grade 1 or less."),
    "E0002": (1, "Repeat the CBC weekly after grade 3 toxicity."),
    "E0003": (1, "Participants in Cohort B do not repeat the CBC."),
    "E0004": (2, "If ANC is below 1.0 x 10^9/L hold Drug A."),
    "E0005": (2, "If ANC is 1.0 x 10^9/L or higher continue Drug A."),
    "E0006": (2, "Perform the end-of-treatment visit within 7 days of discontinuation."),
    "E0007": (3, "Contact the participant for survival every 3 months after end of treatment."),
    "E0008": (3, "If the sponsor halts the study, stop dosing for all participants."),
}
PAGES = {n: " ".join(q for p, q in QUOTES.values() if p == n) for n in (1, 2, 3)}
ALL_IDS = ["C001.A01", "C001.A02", "C001.X01", "C002.B01", "C002.B01.A01", "C002.B02", "C002.B02.A01",
           "C003.A01", "C004.A01", "C005.A01"]


# --------------------------------------------------------------------------------------------
# Synthetic inventory and base definition

def act(text, ev, timing=None):
    return {"text": text, "role": "required", "modality": "must", "kind": "treatment",
            "timing": timing or {"s": "not_specified"}, "ev": [ev]}


def cond(title, section, ev, actions=(), alternatives=(), exceptions=()):
    return {"title": title, "section": section, "trigger": {"s": "stated", "v": title, "ev": [ev]},
            "actions": list(actions), "alternatives": list(alternatives), "exceptions": list(exceptions),
            "related": [], "ev": {"primary": ev, "supporting": []}, "status": "identified", "unresolved": []}


def inventory():
    return {
        "sections": [{"id": "S01", "title": "Toxicity"}, {"id": "S02", "title": "Follow-up"}],
        "conditions": {
            "C001": cond("Grade 3 or higher toxicity", "S01", "E0001",
                         [act("Hold Drug A until grade 1 or less", "E0001"), act("Repeat the CBC weekly", "E0002")],
                         exceptions=[{"text": "Cohort B participants do not repeat the CBC", "ev": ["E0003"]}]),
            "C002": cond("ANC result", "S01", "E0004", alternatives=[
                {"when": "ANC below 1.0", "actions": [act("Hold Drug A", "E0004")], "ev": ["E0004"]},
                {"when": "ANC 1.0 or higher", "actions": [act("Continue Drug A", "E0005")], "ev": ["E0005"]}]),
            "C003": cond("Treatment discontinuation", "S02", "E0006",
                         [act("Perform the end-of-treatment visit within 7 days", "E0006",
                              {"s": "stated", "v": "within 7 days"})]),
            "C004": cond("Survival follow-up", "S02", "E0007",
                         [act("Contact the participant for survival every 3 months", "E0007",
                              {"s": "stated", "v": "every 3 months"})]),
            "C005": cond("Sponsor halts the study", "S02", "E0008", [act("Stop dosing for all participants", "E0008")]),
        },
        "evidence": {eid: {"page": p, "part": "pdf_text", "quote": q, "check": {"state": "exact"}}
                     for eid, (p, q) in QUOTES.items()},
        "links": [{"a": "C005", "b": "C001", "rel": "other", "ev": ["E0008"]}],
    }


def base():
    doc = json.loads(SHOWCASE.read_text(encoding="utf-8"))
    for aid in ("safety_follow_up", "survival_call", "sae_report"):
        doc["activities"].pop(aid)
    return doc


def cal(amount, unit):
    span = {"kind": "calendar", "amount": amount, "unit": unit, "calendar": "site"}
    if unit in ("month", "year"):
        span["missingDay"] = "review"  # the protocol does not say what the 31st + 1 month is
    return span


def grade(op, value, select="triggering"):
    return {"kind": "compare", "left": {"kind": "fact_value", "fact": "ae", "select": select, "field": "grade"},
            "op": op, "right": {"kind": "literal", "value": value}}


def anc(op, value, select="triggering"):
    return {"kind": "compare", "left": {"kind": "fact_value", "fact": "anc", "select": select}, "op": op,
            "right": {"kind": "literal", "value": value, "unit": "10^9/L"}}


def pause_drug_a(resume):
    return {"kind": "pause", "target": {"track": "cycle", "occurrences": "all_future", "components": ["drug_a"]},
            "resumeAt": None, "resumeWhen": resume, "onResume": "shift"}


def recorded(fact, basis="occurred", qualifier=None):
    out = {"kind": "fact_recorded", "fact": fact, "basis": basis}
    if qualifier:
        out["qualifier"] = qualifier
    return out


def activate(activity):
    return {"kind": "activate", "target": {"activity": activity, "occurrences": "all"}}


COHORT = {"label": "Cohort", "scope": "participant", "valueType": "choice", "choices": ["A", "B"], "capture": "staff",
          "captureRoles": ["crc"], "visibility": "site_team", "source": ["E0003"]}
STUDY_HALT = {"label": "Sponsor halts the study", "scope": "study", "valueType": "event", "precision": "date",
              "capture": "staff", "captureRoles": ["sponsor"], "visibility": "site_team", "source": ["E0008"]}
R_TOX_HOLD = {"label": "Hold Drug A for grade 3 or higher toxicity", "trigger": recorded("ae", qualifier=grade("gte", 3)),
              "scope": "participant", "actions": [pause_drug_a(grade("lte", 1, "last"))], "once": "every_time",
              "source": ["E0001"], "implements": ["C001.A01"]}
R_CBC = {"label": "Weekly CBC after grade 3 toxicity, except cohort B", "trigger": recorded("ae", qualifier=grade("gte", 3)),
         "condition": {"kind": "compare", "left": {"kind": "fact_value", "fact": "cohort", "select": "last"}, "op": "ne",
                       "right": {"kind": "literal", "value": "B"}},
         "scope": "participant", "actions": [activate("repeat_cbc")], "once": "every_time", "source": ["E0002", "E0003"],
         "implements": ["C001.A02", "C001.X01"]}
R_ANC_LOW = {"label": "Hold Drug A while ANC is below 1.0", "trigger": recorded("anc", "recorded", anc("lt", 1.0)),
             "scope": "participant", "actions": [pause_drug_a(anc("gte", 1.0, "last"))], "once": "every_time",
             "source": ["E0004"], "implements": ["C002.B01", "C002.B01.A01"]}
R_ANC_OK = {"label": "Continue Drug A when ANC is 1.0 or higher", "trigger": recorded("anc", "recorded", anc("gte", 1.0)),
            "scope": "participant",
            "actions": [{"kind": "resume", "target": {"track": "cycle", "occurrences": "all_future", "components": ["drug_a"]}}],
            "once": "every_time", "source": ["E0005"], "implements": ["C002.B02", "C002.B02.A01"]}
R_EOT = {"label": "End-of-treatment visit after discontinuation", "trigger": recorded("treatment_discontinuation", "effective"),
         "scope": "participant", "actions": [activate("eot_visit")], "once": "per_participant", "source": ["E0006"],
         "implements": ["C003.A01"]}


def survival(unit="month", amount=3):
    return {"label": "Survival contact", "kind": "contact",
            "schedule": {"kind": "triggered",
                         "timing": {"target": {"kind": "shift", "from": {"kind": "trigger_time", "basis": "effective"},
                                               "by": cal(amount, unit)}, "windowStatus": "unstated"},
                         "repeat": {"basis": "previous_target", "step": cal(amount, unit), "count": None,
                                    "openEnded": True, "showAhead": 2, "indexOrigin": 1}},
            "source": ["E0007"]}


R_SURVIVAL = {"label": "Survival contact after discontinuation", "trigger": recorded("treatment_discontinuation", "effective"),
              "scope": "participant", "actions": [activate("survival_contact")], "once": "per_participant",
              "source": ["E0007"], "implements": ["C004.A01"]}
R_HALT = {"label": "Stop dosing when the sponsor halts the study", "trigger": recorded("study_halt", "effective"),
          "scope": "participant",
          "actions": [{"kind": "dose_plan", "target": {"dose": "drug_a_levels", "occurrences": "all_future"},
                       "change": "discontinue"}],
          "once": "per_participant", "source": ["E0008"], "implements": ["C005.A01"]}


def disp(ref, *by, how="rule", **extra):
    return {"ref": ref, "as": how, "by": list(by), **extra}


def reply_g01(**drop):
    rules = {"r_tox_hold": R_TOX_HOLD, "r_cbc_weekly": R_CBC, "r_anc_low": R_ANC_LOW, "r_anc_ok": R_ANC_OK}
    dispositions = [disp("C001.A01", "rules.r_tox_hold"), disp("C001.A02", "rules.r_cbc_weekly"),
                    disp("C001.X01", "rules.r_cbc_weekly"), disp("C002.B01", "rules.r_anc_low"),
                    disp("C002.B01.A01", "rules.r_anc_low"), disp("C002.B02", "rules.r_anc_ok"),
                    disp("C002.B02.A01", "rules.r_anc_ok")]
    for rid in drop.get("rules", ()):
        rules.pop(rid)
    dispositions = [d for d in dispositions if d["ref"] not in drop.get("dispositions", ())]
    return {"facts": {"cohort": COHORT}, "rules": copy.deepcopy(rules),
            "inputsMeta": {"cohort": {"requestedBy": ["C001"], "description": "Cohort assigned at enrolment",
                                      "collection": "enrolment", "whenMissing": "wait"}},
            "dispositions": dispositions}


def reply_g02(survival_activity=None, **drop):
    rules = {"r_eot": R_EOT, "r_survival": R_SURVIVAL, "r_study_halt": R_HALT}
    for rid in drop.get("rules", ()):
        rules.pop(rid)
    dispositions = [disp("C003.A01", "rules.r_eot", "activities.eot_visit"),
                    disp("C004.A01", "rules.r_survival", "activities.survival_contact"),
                    disp("C005.A01", "rules.r_study_halt")]
    dispositions = [d for d in dispositions if d["ref"] not in drop.get("dispositions", ())]
    return {"facts": {"study_halt": STUDY_HALT}, "activities": {"survival_contact": survival_activity or survival()},
            "rules": copy.deepcopy(rules),
            "inputsMeta": {"study_halt": {"requestedBy": ["C005"], "description": "Date the sponsor halts the study",
                                          "collection": "when it happens", "whenMissing": "wait"}},
            "dispositions": dispositions}


# --------------------------------------------------------------------------------------------
# Scripted model

class Scripted:
    """Replies by (task kind, group or batch id); a list is used in order, its last entry repeated."""

    model = "gpt-6-sol"
    reasoning_effort = "medium"
    cache_ttl = "12h"

    def __init__(self, replies, fail_on=()):
        self.replies = {k: (list(v) if isinstance(v, list) else [v]) for k, v in replies.items()}
        self.fail_on = set(fail_on)
        self.calls: list[tuple[str, str]] = []
        self.tasks: list[str] = []
        self.prewarms = 0

    @staticmethod
    def usage():
        return {"input_tokens": 1000, "input_tokens_details": {"cached_tokens": 800}, "output_tokens": 200,
                "output_tokens_details": {"reasoning_tokens": 10}}

    def prewarm(self, prefix, breakpoints=()):
        self.prewarms += 1
        return {"text": "", "status": "complete", "usage": {"input_tokens": 900, "output_tokens": 0,
                                                            "input_tokens_details": {"cache_write_tokens": 900}}}

    def call(self, messages, breakpoints=()):
        task = messages[-1]["content"]
        kind = "generate" if task.startswith("TASK: GENERATE") else "correct"
        key = task.splitlines()[1].split()[1].rstrip(":")
        self.calls.append((kind, key))
        self.tasks.append(task)
        if (kind, key) in self.fail_on:
            raise CallError("no_credits", "credit balance exhausted")
        queue = self.replies.get((kind, key)) or [{}]
        answer = queue.pop(0) if len(queue) > 1 else queue[0]
        return {"text": json.dumps(answer), "status": "complete", "usage": self.usage()}

    def count(self, kind):
        return sum(1 for k, _ in self.calls if k == kind)


def make(tmp_path, client, inv_doc=None, base_doc=None, **settings):
    step1 = tmp_path / "step1"
    step1.mkdir(exist_ok=True)
    (step1 / "protocol.md").write_text("\n\n".join(f"<!-- Page {n} -->\n{text}" for n, text in PAGES.items()),
                                       encoding="utf-8")
    (tmp_path / "inventory.json").write_text(json.dumps(inv_doc or inventory()), encoding="utf-8")
    (tmp_path / "base.json").write_text(json.dumps(base_doc or base()), encoding="utf-8")
    return RuleGen(step1, tmp_path / "inventory.json", tmp_path / "base.json", tmp_path / "out", client,
                   Settings(per_minute=1_000_000, **settings), log=lambda m: None)


def complete_client(extra=None):
    return Scripted({("generate", "G01"): reply_g01(), ("generate", "G02"): reply_g02(), **(extra or {})})


def out_json(tmp_path, name):
    return json.loads((tmp_path / "out" / name).read_text(encoding="utf-8"))


def trace(tmp_path):
    return {row["item"]: row for row in out_json(tmp_path, "traceability.json")}


def fact_record(rid, fid, day, value=None, fields=None, basis="occurred"):
    rec = {"recordId": rid, "fact": fid, "state": "known", "recordedAt": f"{day}T09:00:00Z", "recordedBy": "crc-1",
           "origin": "manual", basis: {"date": day, "precision": "date", "estimated": False}}
    if basis != "occurred":
        rec["occurred"] = {"date": day, "precision": "date", "estimated": False}
    if value is not None:
        rec["value"] = value
    if fields:
        rec["fields"] = fields
    return rec


def schedule(doc, facts, as_of="2030-03-01"):
    record = rc.smoke_record(doc)
    record["facts"] = facts
    return compute_schedule(doc, record, as_of, require_approved=False)


def applied(result):
    return {r.get("rule") for r in result.get("rulesApplied") or []}


def waiting(result):
    return {r.get("rule") for r in result.get("rulesWaiting") or []}


# --------------------------------------------------------------------------------------------
# Ids, groups, prompt

def test_ids_cover_every_action_branch_and_exception():
    items = inv.items(inventory())
    assert list(items) == ALL_IDS
    assert items["C002.B01.A01"]["branch"] == "C002.B01"
    assert items["C001.X01"]["kind"] == "exception"
    assert inv.fingerprint(inventory()) == inv.fingerprint(inventory())


def test_groups_follow_sections_and_carry_linked_context():
    doc = inventory()
    groups = inv.groups(doc)
    assert [(g.id, g.conditions) for g in groups] == [("G01", ["C001", "C002"]), ("G02", ["C003", "C004", "C005"])]
    assert groups[1].context == ["C001"]
    # conditions added later by a review join their own section, not a group of their own
    doc["conditions"]["C006"] = cond("Late addition", "S01", "E0001", [act("x", "E0001")])
    assert inv.groups(doc)[0].conditions == ["C001", "C002", "C006"]


def test_prefix_is_identical_for_every_call_and_lists_engine_capabilities():
    a, b = rp.prefix(merge.prepare_base(base())[0]), rp.prefix(merge.prepare_base(base())[0])
    assert a == b
    caps = rp.capabilities()
    assert "pending" not in caps.split("triggers:")[1].split("\n")[0]
    assert "activate(target)" in caps and "request_input(" in caps


# --------------------------------------------------------------------------------------------
# Situations 1-5, 8, 11, 13, 22: a complete reply set

def test_complete_reply_set_needs_no_correction_call(tmp_path):
    """22, 8, 11, 13: every id implemented, nothing to correct, no correction call."""
    client = complete_client()
    result = make(tmp_path, client).execute()
    assert client.calls == [("generate", "G01"), ("generate", "G02")]
    assert result["remainingCritical"] == 0 and result["rounds"] == 0 and result["approvable"]
    rows = trace(tmp_path)
    assert all(rows[i]["status"] == "implemented" for i in ALL_IDS)
    # 8: two actions of one condition, each with its own rule
    assert rows["C001.A01"]["rules"] == ["r_tox_hold"] and rows["C001.A02"]["rules"] == ["r_cbc_weekly"]
    # 11: each branch and its action traced to its own rule
    assert rows["C002.B01"]["rules"] == ["r_anc_low"] and rows["C002.B02.A01"]["rules"] == ["r_anc_ok"]
    assert rows["C001.A02"]["affects"] == ["repeat_cbc"]
    md = (tmp_path / "out" / "traceability.md").read_text(encoding="utf-8")
    assert "| C002.B02.A01 | branch_action | E0005 | anc | r_anc_ok |" in md
    definition = out_json(tmp_path, "definition.json")
    assert definition["evidence"]["E0003"]["verification"] == "exact_text"
    assert not v3checks.document_errors(definition) and not v3checks.missing_references(definition)


def test_new_reused_and_shared_inputs(tmp_path):
    """1 new input, 2 reused input, 3 one input shared by several rules."""
    make(tmp_path, complete_client()).execute()
    inputs = out_json(tmp_path, "inputs.json")
    assert inputs["cohort"]["origin"] == "generated" and inputs["cohort"]["requestedBy"] == ["C001"]
    assert inputs["cohort"]["whenMissing"] == "wait" and inputs["cohort"]["roles"] == ["crc"]
    assert inputs["anc"]["origin"] == "base"
    assert inputs["anc"]["usedByRules"] == ["r_anc_low", "r_anc_ok"]
    assert inputs["ae"]["usedByRules"] == ["r_cbc_weekly", "r_tox_hold"]
    assert "backend v3 engine" in inputs["cohort"]["appSupport"]
    assert not [f for f in inputs if f.startswith("anc_")]


def test_generated_definition_runs_in_the_engine_with_recorded_inputs(tmp_path):
    """Consumption, 4 repeated assessments, 13 cohort exception, 5 study-level event."""
    make(tmp_path, complete_client()).execute()
    doc = out_json(tmp_path, "definition.json")
    assert not rc.record_problems(doc) and not rc.engine_problems(doc)
    tox = fact_record("r1", "ae", "2030-02-01", fields={"term": "rash", "grade": 3, "causality": "related"})
    cohort_a = fact_record("r2", "cohort", "2030-01-01", "A")
    cohort_b = fact_record("r2", "cohort", "2030-01-01", "B")
    assert {"r_tox_hold", "r_cbc_weekly"} <= applied(schedule(doc, [cohort_a, tox]))
    with_b = schedule(doc, [cohort_b, tox])
    assert "r_tox_hold" in applied(with_b) and "r_cbc_weekly" not in applied(with_b)
    # 4: the same assessment recorded twice stays two records of one input; each triggers on its own value
    two = schedule(doc, [fact_record("a1", "anc", "2030-02-01", 0.8), fact_record("a2", "anc", "2030-02-08", 1.6)])
    assert {"r_anc_low", "r_anc_ok"} <= applied(two)
    # 5: a study-level event recorded for the participant stops dosing
    halt = schedule(doc, [fact_record("h1", "study_halt", "2030-02-10", basis="effective")])
    assert "r_study_halt" in applied(halt)


def test_missing_information_is_not_a_negative_result(tmp_path):
    """17: an unknown value makes the rule wait; a new input must say what happens while it is missing."""
    make(tmp_path, complete_client()).execute()
    doc = out_json(tmp_path, "definition.json")
    no_grade = schedule(doc, [fact_record("r1", "ae", "2030-02-01", fields={"term": "rash"})])
    assert "r_tox_hold" not in applied(no_grade)
    assert "r_tox_hold" in waiting(no_grade)
    # an input without missing-information behaviour, and one to be asked for that no rule asks for
    gen = merge.new_state(copy.deepcopy(doc))
    gen.generated = {"facts.cohort"}
    problems = rc.link_problems(gen.doc, gen.generated, set(), {"cohort": {"requestedBy": ["C001"]}}, {})
    assert [p.category for p in problems] == ["missing_input_behaviour"]
    problems = rc.link_problems(gen.doc, gen.generated, set(), {"cohort": {"whenMissing": "ask"}}, {})
    assert "no rule raises request_input" in problems[0].message
    # absence assumed from no record is a visible note
    doc["rules"]["r_cbc_weekly"]["condition"] = {"kind": "event_presence", "fact": "sae", "expects": "absent",
                                                 "from": {"kind": "anchor", "anchor": "day1"},
                                                 "through": {"kind": "anchor", "anchor": "day1"}}
    notes = [p for p in rc.link_problems(doc, set(), set(), {}, {}) if p.category == "absence_assumed"]
    assert notes and not notes[0].critical


def test_repeated_assessment_split_per_visit_is_flagged():
    """4: one fact per visit for the same assessment is a duplicate input."""
    doc = merge.prepare_base(base())[0]
    for day in (8, 15):
        doc["facts"][f"anc_day{day}"] = {**doc["facts"]["anc"], "label": f"ANC at day {day}"}
    problems = rc.duplicate_problems(doc, {"facts.anc_day8", "facts.anc_day15"}, {})
    assert [(p.category, p.object) for p in problems] == [("duplicate_input", "facts.anc_day15")]
    assert "occurrences 'multiple'" in problems[0].message


# --------------------------------------------------------------------------------------------
# Situations 6, 7, 9, 10, 12, 21, 25: targeted correction

def test_missing_action_is_generated_alone_and_successful_rules_are_kept(tmp_path):
    """9, 10, 25: one missing action goes back alone; the rules that worked are neither sent nor changed."""
    fix = {"rules": {"r_cbc_weekly": {**R_CBC, "implements": ["C001.A02", "C001.X01"]},
                     # an attempt to rewrite a successful rule that no problem named is refused
                     "r_tox_hold": {**R_TOX_HOLD, "label": "rewritten"}},
           "dispositions": [disp("C001.A02", "rules.r_cbc_weekly"), disp("C001.X01", "rules.r_cbc_weekly")]}
    client = complete_client({("generate", "G01"): reply_g01(rules=["r_cbc_weekly"],
                                                               dispositions=["C001.A02", "C001.X01"]),
                                ("correct", "G01.1"): fix})
    result = make(tmp_path, client).execute()
    assert client.count("correct") == 1 and result["approvable"]
    task = client.tasks[-1]
    problems = [json.loads(p) for p in task.split("PROBLEMS:\n")[1].split("\n\nAFFECTED OBJECTS")[0].splitlines()]
    assert {(p["category"], p["object"]) for p in problems} == {
        ("missing_action", "item C001.A02"), ("missing_exception", "item C001.X01"),
        # the new cohort input is read by nothing once that rule is missing
        ("unlinked_input", "facts.cohort"),
        # the CBC visit no rule starts any more travels in the same request (matched to the CBC requirement by name)
        ("untriggered_activity", "activities.repeat_cbc")}
    affected = json.loads(task.split("AFFECTED OBJECTS (current JSON):\n")[1].split("\n\n")[0])
    assert "rules.r_tox_hold" not in affected and "rules.r_anc_low" not in affected
    definition = out_json(tmp_path, "definition.json")
    assert definition["rules"]["r_tox_hold"]["label"] == R_TOX_HOLD["label"]
    history = out_json(tmp_path, "reports/corrections.json")["history"]
    assert any(h.get("rejected") == "rules.r_tox_hold" for h in history)
    assert any(h.get("object") == "rules.r_cbc_weekly" and h.get("stage") == "correct" for h in history)


def test_missing_branch_and_action_repaired_in_one_request(tmp_path):
    """12, 21: a missing branch and a missing action of one group go back in one correction request."""
    fix = {"rules": {"r_cbc_weekly": R_CBC, "r_anc_ok": R_ANC_OK},
           "dispositions": [disp("C001.A02", "rules.r_cbc_weekly"), disp("C001.X01", "rules.r_cbc_weekly"),
                            disp("C002.B02", "rules.r_anc_ok"), disp("C002.B02.A01", "rules.r_anc_ok")]}
    client = complete_client({("generate", "G01"): reply_g01(
        rules=["r_cbc_weekly", "r_anc_ok"], dispositions=["C001.A02", "C001.X01", "C002.B02", "C002.B02.A01"]),
        ("correct", "G01.1"): fix})
    make(tmp_path, client).execute()
    initial = out_json(tmp_path, "reports/problems-initial.json")
    assert {"missing_branch", "missing_action", "missing_exception"} <= {p["category"] for p in initial}
    assert client.calls.count(("correct", "G01.1")) == 1 and client.count("correct") == 1
    assert trace(tmp_path)["C002.B02"]["status"] == "implemented"


def test_untriggered_event_visit_gets_a_rule(tmp_path):
    """7: an event-only visit no rule starts is sent back and gets its trigger."""
    fix = {"rules": {"r_eot": R_EOT}, "dispositions": [disp("C003.A01", "rules.r_eot", "activities.eot_visit")]}
    client = complete_client({("generate", "G02"): reply_g02(rules=["r_eot"], dispositions=["C003.A01"]),
                                ("correct", "G02.1"): fix})
    result = make(tmp_path, client).execute()
    initial = {(p["category"], p["object"]) for p in out_json(tmp_path, "reports/problems-initial.json")}
    assert ("untriggered_activity", "activities.eot_visit") in initial
    assert result["approvable"] and client.count("correct") == 1


def test_unlinked_input_gets_its_binding(tmp_path):
    """6: a new input no rule reads goes back with the condition that asked for it."""
    g01 = reply_g01()
    g01["facts"]["neutropenia_confirmed"] = {"label": "Neutropenia confirmed", "scope": "participant",
                                            "valueType": "boolean", "capture": "staff", "captureRoles": ["pi"],
                                            "visibility": "site_team", "source": ["E0004"]}
    g01["inputsMeta"]["neutropenia_confirmed"] = {"requestedBy": ["C002"], "whenMissing": "wait"}
    bound = {**R_ANC_LOW, "condition": {"kind": "compare", "left": {"kind": "fact_value", "fact": "neutropenia_confirmed",
                                                                    "select": "last"},
                                        "op": "eq", "right": {"kind": "literal", "value": True}}}
    # changing a rule no problem named must be stated as a dependency change; the first reply does not, so it is refused
    unstated = {"rules": {"r_anc_low": bound}}
    stated = {"rules": {"r_anc_low": bound},
              "dependencyChanges": [{"object": "rules.r_anc_low", "why": "the hold applies only once neutropenia is confirmed"}]}
    client = complete_client({("generate", "G01"): g01, ("correct", "G01.1"): [unstated, stated]})
    result = make(tmp_path, client).execute()
    initial = {(p["category"], p["object"]) for p in out_json(tmp_path, "reports/problems-initial.json")}
    assert ("unlinked_input", "facts.neutropenia_confirmed") in initial
    assert result["approvable"] and result["rounds"] == 2
    assert out_json(tmp_path, "inputs.json")["neutropenia_confirmed"]["usedByRules"] == ["r_anc_low"]
    history = out_json(tmp_path, "reports/corrections.json")["history"]
    assert any(h.get("rejected") == "rules.r_anc_low" for h in history)
    assert any(h.get("dependencyChange") == "rules.r_anc_low" for h in history)


# --------------------------------------------------------------------------------------------
# Situations 14-16, 18-20, 23: mappings, timing, bad corrections, unsupported, limits

def test_false_mapping_is_a_problem(tmp_path):
    """14: a disposition naming an object that does not exist, or 'unresolved' without a reason."""
    g02 = reply_g02()
    g02["dispositions"] = [disp("C003.A01", "rules.r_does_not_exist"), disp("C004.A01", "rules.r_survival"),
                           {"ref": "C005.A01", "as": "unresolved"}]
    client = complete_client({("generate", "G02"): g02, ("correct", "G02.1"): {}})
    make(tmp_path, client, max_rounds=1).execute()
    final = {(p["category"], p["object"]) for p in out_json(tmp_path, "reports/problems-final.json")}
    assert ("missing_mapping", "item C003.A01") in final and ("missing_mapping", "item C005.A01") in final


def test_month_interval_written_as_days_is_corrected(tmp_path):
    """16: 'every 3 months' as 90 days is sent back and replaced with calendar months."""
    client = complete_client({("generate", "G02"): reply_g02(survival(unit="day", amount=90)),
                                ("correct", "G02.1"): {"activities": {"survival_contact": survival()}}})
    result = make(tmp_path, client).execute()
    initial = out_json(tmp_path, "reports/problems-initial.json")
    assert [p["category"] for p in initial if p["items"] == ["C004.A01"]] == ["unit_mismatch"]
    assert result["approvable"]
    unit = out_json(tmp_path, "definition.json")["activities"]["survival_contact"]["schedule"]["repeat"]["step"]["unit"]
    assert unit == "month"


def test_stated_window_and_timing_must_be_represented():
    """15: a stated '±3 days' window needs a window; a stated '24 hours' needs an hour span."""
    doc = merge.prepare_base(base())[0]
    doc["activities"]["survival_contact"] = survival()
    doc["rules"]["r_survival"] = {k: v for k, v in R_SURVIVAL.items() if k != "implements"}
    items = {"C004.A01": {"condition": "C004", "kind": "action", "timing": {"s": "stated", "v": "every 3 months ±7 days"}},
             "C009.A01": {"condition": "C009", "kind": "action", "timing": {"s": "stated", "v": "within 24 hours"}}}
    dispositions = {"C004.A01": {"as": "rule", "by": ["rules.r_survival", "activities.survival_contact"]},
                    "C009.A01": {"as": "reporting_task", "by": ["activities.survival_contact"]}}
    found = {(p.category, p.items[0]) for p in rc.temporal_problems(items, dispositions, doc)}
    assert found == {("missing_window", "C004.A01"), ("unit_mismatch", "C009.A01")}


def test_correction_introducing_an_invalid_reference_is_caught_and_fixed(tmp_path):
    """18: the first correction names an activity that does not exist; the next round fixes it."""
    bad = {"rules": {"r_cbc_weekly": {**R_CBC, "actions": [activate("weekly_cbc_missing")]}},
           "dispositions": [disp("C001.A02", "rules.r_cbc_weekly"), disp("C001.X01", "rules.r_cbc_weekly")]}
    good = {"rules": {"r_cbc_weekly": R_CBC}}
    client = complete_client({("generate", "G01"): reply_g01(rules=["r_cbc_weekly"],
                                                               dispositions=["C001.A02", "C001.X01"]),
                                ("correct", "G01.1"): [bad, good]})
    result = make(tmp_path, client).execute()
    rounds = out_json(tmp_path, "reports/corrections.json")["rounds"]
    assert len(rounds) == 2 and rounds[0]["remaining"] > 0
    assert result["approvable"]


def test_correction_introducing_a_duplicate_rule_is_caught(tmp_path):
    """19: a correction that repeats an existing rule under a new id is reported as a duplicate."""
    fix = {"rules": {"r_cbc_weekly": R_CBC, "r_tox_hold_again": R_TOX_HOLD},
           "dispositions": [disp("C001.A02", "rules.r_cbc_weekly"), disp("C001.X01", "rules.r_cbc_weekly")]}
    client = complete_client({("generate", "G01"): reply_g01(rules=["r_cbc_weekly"],
                                                               dispositions=["C001.A02", "C001.X01"]),
                                ("correct", "G01.1"): fix})
    make(tmp_path, client, max_rounds=1).execute()
    final = {(p["category"], p["object"]) for p in out_json(tmp_path, "reports/problems-final.json")}
    assert ("duplicate_rule", "rules.r_tox_hold_again") in final


def test_duplicate_is_removed_in_the_next_round_and_the_original_stays_read_only(tmp_path):
    """19: the duplicate goes back with the original read only; the reply removes the duplicate."""
    fix = {"rules": {"r_cbc_weekly": R_CBC, "r_tox_hold_again": R_TOX_HOLD},
           "dispositions": [disp("C001.A02", "rules.r_cbc_weekly"), disp("C001.X01", "rules.r_cbc_weekly")]}
    # the second reply tries to remove the original too: refused, it is read only
    client = complete_client({("generate", "G01"): reply_g01(rules=["r_cbc_weekly"],
                                                              dispositions=["C001.A02", "C001.X01"]),
                              ("correct", "G01.1"): [fix, {"remove": ["rules.r_tox_hold_again", "rules.r_tox_hold"]}]})
    result = make(tmp_path, client).execute()
    second = client.tasks[-1]
    assert '"rules.r_tox_hold":' in second.split("RELATED OBJECTS (read only):\n")[1].split("\n\n")[0]
    assert result["approvable"]
    definition = out_json(tmp_path, "definition.json")
    assert "r_tox_hold_again" not in definition["rules"] and "r_tox_hold" in definition["rules"]
    history = out_json(tmp_path, "reports/corrections.json")["history"]
    assert any(h.get("change") == "removed" and h["object"] == "rules.r_tox_hold_again" for h in history)
    assert any(h.get("rejected") == "rules.r_tox_hold" for h in history)


def test_unsupported_requirement_stays_visible_and_is_never_retried(tmp_path):
    """20: an operation the engine lacks is disposed 'unsupported', reported, not retried, and blocks approval."""
    g02 = reply_g02(rules=["r_study_halt"], dispositions=["C005.A01"])
    g02["dispositions"].append(disp("C005.A01", how="unsupported", capability="study-wide dose stop across sites",
                                    why="needs a study-level operation"))
    g02["facts"] = {}
    g02["inputsMeta"] = {}
    client = complete_client({("generate", "G02"): g02})
    result = make(tmp_path, client).execute()
    assert client.count("correct") == 0
    assert out_json(tmp_path, "reports/unsupported.json")["C005.A01"]["capability"].startswith("study-wide")
    assert trace(tmp_path)["C005.A01"]["status"] == "unsupported"
    assert not result["approvable"]
    blocking = [oi for oi in out_json(tmp_path, "definition.json")["openItems"].values()
                if oi["reason"] == "unsupported" and oi["blocking"]]
    assert blocking and "C005.A01" in blocking[0]["description"]


def test_correction_that_keeps_failing_stops_at_the_round_limit(tmp_path):
    """23: no reply fixes the problem; the loop stops after the configured rounds and reports it."""
    client = complete_client({("generate", "G01"): reply_g01(rules=["r_anc_ok"], dispositions=["C002.B02"]),
                                ("correct", "G01.1"): {}})
    result = make(tmp_path, client, max_rounds=2).execute()
    assert client.count("correct") == 2 and result["rounds"] == 2
    assert not result["approvable"]
    unresolved = out_json(tmp_path, "reports/unresolved.json")["critical"]
    assert any(p["items"] == ["C002.B02"] for p in unresolved)
    assert trace(tmp_path)["C002.B02"]["status"].startswith("open: missing_branch")


def test_interrupted_run_resumes_from_saved_replies(tmp_path):
    """24: the second group fails for lack of credit; a resumed run calls only that group."""
    first = complete_client()
    first.fail_on = {("generate", "G02")}
    result = make(tmp_path, first).execute()
    assert result["failedCalls"] and result["failedCalls"][0]["code"] == "no_credits"
    assert first.count("correct") == 0  # the run halts: nothing more is sent after a credit failure
    assert first.prewarms == 1
    second = complete_client()
    result = make(tmp_path, second).execute()
    assert second.calls == [("generate", "G02")] and second.prewarms == 0
    assert result["approvable"]
    usage = out_json(tmp_path, "reports/usage.json")
    assert usage["thisInvocation"]["reusedSavedReplies"] == 1 and usage["thisInvocation"]["calls"] == 1


def test_a_cut_short_reply_is_reported_and_called_again_next_time(tmp_path):
    class CutShort(Scripted):
        def call(self, messages, breakpoints=()):
            reply = super().call(messages, breakpoints)
            if self.calls[-1] == ("generate", "G02"):
                reply = {**reply, "status": "cut_short", "text": reply["text"][:40]}
            return reply

    first = CutShort({("generate", "G01"): reply_g01(), ("generate", "G02"): reply_g02(), ("correct", "G02.1"): {}})
    result = make(tmp_path, first, max_rounds=0).execute()
    assert any(f["key"] == "generate.G02" and f["code"] == "cut_short" for f in result["failedCalls"])
    assert trace(tmp_path)["C005.A01"]["status"].startswith("open:")
    second = complete_client()
    assert make(tmp_path, second).execute()["approvable"]
    assert second.calls == [("generate", "G02")]


def test_usage_report_keeps_generation_and_correction_apart(tmp_path):
    client = complete_client({("generate", "G01"): reply_g01(rules=["r_anc_ok"], dispositions=["C002.B02"]),
                                ("correct", "G01.1"): {"rules": {"r_anc_ok": R_ANC_OK},
                                                       "dispositions": [disp("C002.B02", "rules.r_anc_ok")]}})
    make(tmp_path, client).execute()
    by_stage = out_json(tmp_path, "reports/usage.json")["thisInvocation"]["byStage"]
    assert by_stage["generate"]["calls"] == 2 and by_stage["correct"]["calls"] == 1
    assert by_stage["generate"]["reasoning"] == 20


def test_plan_estimates_without_calling(tmp_path):
    client = Scripted({})
    plan = make(tmp_path, client).plan()
    assert client.calls == [] and plan["groups"] == 2 and plan["requirementIds"] == len(ALL_IDS)
    assert plan["cost"]["generation"] > 0 and "reasoning" in plan["cost"]["includes"]


def test_a_live_run_refuses_an_unfinished_inventory(tmp_path):
    from app.protocol_v3.rulegen.run import InventoryIncomplete

    unfinished = {**inventory(), "run": {"complete": False, "failedCalls": [{"key": "consolidate.all.0"}]}}
    client = complete_client()
    with pytest.raises(InventoryIncomplete, match="consolidate.all.0"):
        make(tmp_path, client, inv_doc=unfinished).execute()
    assert client.calls == [] and client.prewarms == 0


def test_a_group_cannot_dispose_requirements_of_another_group(tmp_path):
    g01 = reply_g01()
    g01["dispositions"].append(disp("C005.A01", how="not_scheduling", why="taken over by mistake"))
    client = complete_client({("generate", "G01"): g01})
    make(tmp_path, client).execute()
    assert trace(tmp_path)["C005.A01"]["disposition"] == "rule"


def test_no_calls_mode_rebuilds_from_saved_replies(tmp_path):
    make(tmp_path, complete_client()).execute()
    gen = make(tmp_path, None)
    gen.no_calls = True
    assert gen.execute()["approvable"]


# --------------------------------------------------------------------------------------------
# Base handling and existing templates

def test_base_rules_are_replaced_and_what_depended_on_them_is_reported():
    doc, removed = merge.prepare_base(base())
    assert doc["rules"] == {} and len(removed["rules"]) == 8
    assert removed["listEntries"] and removed["listEntries"][0]["collection"] == "precedence"
    assert not v3checks.missing_references(doc)


def test_check_only_finds_the_known_failures_of_the_25_november_rules(capsys):
    """Phase 1 demonstration on the saved NCT01852942 definition: 8 pending rules, 3 never-started activities."""
    if not OLD_NCT.is_file():
        pytest.skip("the 25 November NCT01852942 definition is not on this machine")
    assert rulegen_main(["--check", str(OLD_NCT)]) == 1
    out = capsys.readouterr().out
    assert out.count("pending_in_rule:") == 8
    for aid in ("pregnancy_suspected_test", "unscheduled_visit", "poststudy_event_reporting"):
        assert f"untriggered_activity: activities.{aid}" in out


def test_check_only_on_existing_templates():
    """Existing templates load and are checked without errors from the checks themselves."""
    showcase = json.loads(SHOWCASE.read_text(encoding="utf-8"))
    assert not [p for p in rc.pending_problems(showcase, {}) + rc.trigger_problems(showcase, {})
                + rc.engine_problems(showcase) + rc.record_problems(showcase)]
    if S103_DRAFT.is_file():
        s103 = json.loads(S103_DRAFT.read_text(encoding="utf-8"))
        assert [p.object for p in rc.pending_problems(s103, {})] == ["rules.late_eos"]
        assert not rc.engine_problems(s103)
