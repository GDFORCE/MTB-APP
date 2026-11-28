"""Offline experiments on the v3 engine for the system capability audit (27 Nov 2026).

Each probe takes the showcase definition and record, keeps only the probe's own rules, adds small changes, runs
compute_schedule and compares what happened with what the capability should do. Nothing in the app is changed.
Run from backend/: python -X utf8 <this file> <out.json>
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, ".")
from app.protocol_v3 import checks  # noqa: E402
from app.protocol_v3.engine import compute_schedule  # noqa: E402

ROOT = checks.ROOT
DEF = json.loads((ROOT / "docs/schemas/examples/v3/showcase-protocol.json").read_text(encoding="utf-8"))
REC = json.loads((ROOT / "docs/schemas/examples/v3/showcase-participant-record.json").read_text(encoding="utf-8"))
RESULTS = []


def base(rules=None, keep_facts=("consent", "arm_assignment")):
    d = copy.deepcopy(DEF)
    d["rules"] = rules or {}
    d["precedence"] = []
    r = copy.deepcopy(REC)
    r["facts"] = [f for f in r["facts"] if f["fact"] in keep_facts]
    return d, r


def t(day):
    return {"date": day, "precision": "date", "estimated": False}


def fact(rid, fid, day, value=None, fields=None, basis="occurred", supersedes=None):
    rec = {"recordId": rid, "fact": fid, "state": "known", "recordedAt": f"{day}T12:00:00Z", "recordedBy": "crc-1",
           "origin": "manual", basis: t(day)}
    if basis != "occurred":
        rec["occurred"] = t(day)
    if value is not None:
        rec["value"] = value
    if fields:
        rec["fields"] = fields
    if supersedes:
        rec["supersedes"] = supersedes
    return rec


def cal(n, unit="day"):
    s = {"kind": "calendar", "amount": n, "unit": unit, "calendar": "site"}
    if unit in ("month", "year"):
        s["missingDay"] = "review"
    return s


def ae_val(field):
    return {"kind": "fact_value", "fact": "ae", "select": "triggering", "field": field}


def lit(v, unit=None):
    out = {"kind": "literal", "value": v}
    if unit:
        out["unit"] = unit
    return out


def rule(trigger, actions, label="probe", **extra):
    return {"label": label, "trigger": trigger, "scope": "participant", "actions": actions, "once": "every_time",
            "source": ["e_tox"], **extra}


def on_ae(qualifier=None):
    tr = {"kind": "fact_recorded", "fact": "ae", "basis": "occurred"}
    if qualifier:
        tr["qualifier"] = qualifier
    return tr


ACT_CBC = {"kind": "activate", "target": {"activity": "repeat_cbc", "occurrences": "all"}}


def run(d, r, as_of="2028-06-01"):
    errors = checks.document_errors(d)
    if errors:
        return {"definitionError": str(errors[0])[:300]}
    try:
        return compute_schedule(d, r, as_of, require_approved=False)
    except Exception as error:  # noqa: BLE001
        return {"engineError": f"{type(error).__name__}: {str(error)[:300]}"}


def applied(out, rid="probe"):
    return [a for a in out.get("rulesApplied") or [] if a.get("rule") == rid and not a.get("skipped")]


def occs(out, activity):
    return [o for o in out.get("occurrences") or [] if o.get("activity") == activity]


def record(pid, capability, expected, actual, ok, note=""):
    RESULTS.append({"probe": pid, "capability": capability, "expected": expected, "actual": actual, "pass": bool(ok),
                    "note": note})


def guard(pid, capability, fn):
    try:
        fn()
    except Exception as error:  # noqa: BLE001 - a crash is itself the finding
        record(pid, capability, "runs", f"probe crashed: {type(error).__name__}: {str(error)[:200]}", False)


# ------------------------------------------------------------------------------------------------
def p_any():
    q = {"kind": "any", "conditions": [{"kind": "compare", "left": ae_val("grade"), "op": "gte", "right": lit(3)},
                                       {"kind": "compare", "left": ae_val("term"), "op": "eq", "right": lit("neutropenia")}]}
    d, r = base({"probe": rule(on_ae(q), [ACT_CBC])})
    r["facts"].append(fact("a1", "ae", "2028-03-01", fields={"term": "neutropenia", "grade": 2, "causality": "related"}))
    yes = len(applied(run(d, r)))
    r["facts"][-1]["fields"] = {"term": "rash", "grade": 2, "causality": "related"}
    no = len(applied(run(d, r)))
    record("any", "OR logic (any)", "grade-2 neutropenia applies; grade-2 rash does not", f"{yes} / {no} applications",
           yes == 1 and no == 0)


def p_not_nested():
    q = {"kind": "not", "condition": {"kind": "all", "conditions": [
        {"kind": "compare", "left": ae_val("grade"), "op": "lt", "right": lit(3)},
        {"kind": "in", "value": ae_val("causality"), "values": [lit("unrelated"), lit("unlikely")]}]}}
    d, r = base({"probe": rule(on_ae(q), [ACT_CBC])})
    r["facts"].append(fact("a1", "ae", "2028-03-01", fields={"term": "rash", "grade": 2, "causality": "related"}))
    yes = len(applied(run(d, r)))
    r["facts"][-1]["fields"]["causality"] = "unrelated"
    no = len(applied(run(d, r)))
    record("not_nested", "NOT over nested AND with 'in'", "related grade 2 applies; unrelated grade 2 does not",
           f"{yes} / {no}", yes == 1 and no == 0)


def p_between():
    q = {"kind": "between", "value": {"kind": "fact_value", "fact": "anc", "select": "triggering"},
         "low": lit(0.5, "10^9/L"), "high": lit(1.0, "10^9/L"), "inclusive": "both"}
    d, r = base({"probe": rule({"kind": "fact_recorded", "fact": "anc", "basis": "recorded", "qualifier": q}, [ACT_CBC])})
    res = []
    for v in (0.5, 0.8, 1.0, 1.2):
        r2 = copy.deepcopy(r)
        r2["facts"].append({**fact("n1", "anc", "2028-03-01", v), "unit": "10^9/L"})
        res.append(len(applied(run(d, r2))))
    record("between", "numeric range (between, inclusive)", "0.5, 0.8, 1.0 apply; 1.2 does not", str(res), res == [1, 1, 1, 0])


def p_duration():
    q = {"kind": "compare", "op": "gt", "right": lit(30),
         "left": {"kind": "duration", "unit": "day",
                  "from": {"kind": "fact_time", "fact": "consent", "select": "last", "field": "occurred"},
                  "to": {"kind": "fact_time", "fact": "ae", "select": "triggering", "field": "occurred"}}}
    d, r = base({"probe": rule(on_ae(q), [ACT_CBC])})
    r["facts"].append(fact("a1", "ae", "2028-03-01", fields={"term": "rash", "grade": 1, "causality": "related"}))
    late = len(applied(run(d, r)))
    r["facts"][-1]["occurred"] = t("2028-02-10")
    r["facts"][-1]["recordedAt"] = "2028-02-10T12:00:00Z"
    early = len(applied(run(d, r)))
    record("duration", "time between two inputs (duration value)", "41 days after consent applies; 21 days does not",
           f"{late} / {early}", late == 1 and early == 0)


def p_compare_two_inputs():
    # compare the triggering ANC with the first (baseline) ANC: "fall of more than 50% from baseline"
    q = {"kind": "compare", "op": "lt", "left": {"kind": "fact_value", "fact": "anc", "select": "triggering"},
         "right": {"kind": "math", "op": "multiply", "left": {"kind": "fact_value", "fact": "anc", "select": "first"},
                   "right": lit(0.5)}}
    d, r = base({"probe": rule({"kind": "fact_recorded", "fact": "anc", "basis": "recorded", "qualifier": q}, [ACT_CBC])})
    r["facts"] += [{**fact("n1", "anc", "2028-02-01", 4.0), "unit": "10^9/L"}, {**fact("n2", "anc", "2028-03-01", 1.5), "unit": "10^9/L"}]
    n = len(applied(run(d, r)))
    record("compare_inputs", "compare one input with another (baseline x factor, math)", "the fall to 1.5 from 4.0 applies once",
           f"{n} application(s)", n == 1)


def p_history_metric():
    q = {"kind": "compare", "op": "gte", "right": lit(2),
         "left": {"kind": "metric", "op": "count", "orderBy": "effective_time",
                  "series": {"kind": "facts", "fact": "ae"},
                  "where": {"kind": "compare", "left": {"kind": "candidate_value", "field": "grade"}, "op": "gte", "right": lit(3)}}}
    d, r = base({"probe": rule(on_ae(), [ACT_CBC], condition=q)})
    r["facts"] += [fact("a1", "ae", "2028-03-01", fields={"term": "x", "grade": 3, "causality": "related"}),
                   fact("a2", "ae", "2028-03-20", fields={"term": "y", "grade": 4, "causality": "related"})]
    out = run(d, r)
    record("history_metric", "count of earlier records meeting a condition (history)", "applies at the second grade>=3 event only",
           [a["at"] for a in applied(out)] or out.get("engineError") or out.get("definitionError"), len(applied(out)) == 1)


def p_change_timing():
    tm = {"target": {"kind": "shift", "from": {"kind": "trigger_time", "basis": "effective"}, "by": cal(14)}, "windowStatus": "unstated"}
    d, r = base({"probe": rule(on_ae(), [{"kind": "change_timing", "target": {"activity": "ct_scan", "occurrences": "next"}, "timing": tm}])})
    before = [o.get("target") for o in occs(run(d, r), "ct_scan")][:3]
    r["facts"].append(fact("a1", "ae", "2028-03-01", fields={"term": "x", "grade": 1, "causality": "related"}))
    out = run(d, r)
    after = [o.get("target") for o in occs(out, "ct_scan")][:3]
    record("change_timing", "reschedule the next occurrence (change_timing)", "the next CT moves to 2028-03-15",
           {"before": before, "after": after, "error": out.get("engineError") or out.get("definitionError")},
           "2028-03-15" in json.dumps(after) and before != after)


def p_change_interval():
    d, r = base({"probe": rule(on_ae(), [{"kind": "change_interval", "target": {"activity": "ct_scan", "occurrences": "all_future"},
                                          "step": cal(12, "week"), "from": {"kind": "trigger_time", "basis": "effective"}}])})
    before = [o.get("target") for o in occs(run(d, r), "ct_scan")][:4]
    r["facts"].append(fact("a1", "ae", "2028-03-01", fields={"term": "x", "grade": 1, "causality": "related"}))
    out = run(d, r)
    after = [o.get("target") for o in occs(out, "ct_scan")][:4]
    record("change_interval", "change a repeat's interval from a date (change_interval)", "CT every 12 weeks after the event",
           {"before": before, "after": after, "error": out.get("engineError") or out.get("definitionError")}, before != after)


def p_combine():
    act = {"kind": "combine_appointments", "first": {"activity": "ct_scan", "occurrences": "all"},
           "second": {"activity": "dose", "occurrences": "all"}, "when": {"kind": "literal", "value": True}, "keepTimeFrom": "first"}
    d, r = base({"probe": rule(on_ae(), [act])})
    r["facts"].append(fact("a1", "ae", "2028-03-01", fields={"term": "x", "grade": 1, "causality": "related"}))
    out = run(d, r)
    marked = [o for o in out.get("occurrences") or [] if "combined with" in json.dumps(o)]
    changed = [o for o in marked if o.get("target") != next((b.get("target") for b in occs(run(*base({})), o["activity"]) if b.get("index") == o.get("index")), None)]
    record("combine", "combine two appointments (combine_appointments)", "some occurrence shows it is combined",
           {"applied": len(applied(out)), "occurrencesMarked": len(marked), "timesChanged": len(changed), "sample": marked[:1]},
           len(marked) > 0 and len(changed) > 0, "only a note is added; times are not changed and 'when' is not evaluated")


def p_business():
    d, r = base({})
    d["activities"]["repeat_cbc"]["schedule"]["timing"]["target"]["by"] = {"kind": "business", "amount": 5, "calendar": "site"}
    d["rules"] = {"probe": rule(on_ae(), [ACT_CBC])}
    r["facts"].append(fact("a1", "ae", "2028-03-03", fields={"term": "x", "grade": 1, "causality": "related"}))  # a Friday
    out = run(d, r)
    first = [o.get("target") for o in occs(out, "repeat_cbc")][:1]
    record("business_days", "business-day offsets (Mon-Fri, site calendar)", "Friday 3 March + 5 business days = 2028-03-10",
           first or out.get("engineError") or out.get("definitionError"), "2028-03-10" in json.dumps(first))


def p_cancel():
    d, r = base({"probe": rule(on_ae(), [{"kind": "cancel", "target": {"activity": "ct_scan", "occurrences": "next"}, "reason": "toxicity"}])})
    r["facts"].append(fact("a1", "ae", "2028-03-01", fields={"term": "x", "grade": 1, "causality": "related"}))
    out = run(d, r)
    st = [(o.get("target") or o.get("earliest"), o.get("status")) for o in occs(out, "ct_scan")][:5]
    record("cancel", "cancel the next occurrence (cancel)", "the 2028-03-30 CT is cancelled", st,
           any(s == "cancelled" for _, s in st))


def p_substitute():
    d, r = base({"probe": rule(on_ae(), [{"kind": "substitute", "target": {"activity": "ct_scan", "occurrences": "next"}, "withModality": "phone"}])})
    r["facts"].append(fact("a1", "ae", "2028-03-01", fields={"term": "x", "grade": 1, "causality": "related"}))
    out = run(d, r)
    shown = [o for o in occs(out, "ct_scan") if "phone" in json.dumps(o)]
    record("substitute", "change how a visit is done (substitute modality)", "the next CT shows modality phone",
           {"occurrencesShowingPhone": len(shown), "error": out.get("engineError") or out.get("definitionError")}, len(shown) == 1)


def p_set_fact_chain():
    r1 = rule(on_ae({"kind": "compare", "left": ae_val("grade"), "op": "gte", "right": lit(4)}),
              [{"kind": "set_fact", "fact": "treatment_discontinuation", "value": lit("toxicity")}], label="stop on grade 4")
    r2 = rule({"kind": "fact_recorded", "fact": "treatment_discontinuation", "basis": "occurred"},
              [{"kind": "activate", "target": {"activity": "eot_visit", "occurrences": "all"}}], label="eot")
    d, r = base({"a_stop": r1, "b_eot": r2})
    r["facts"].append(fact("a1", "ae", "2028-03-01", fields={"term": "x", "grade": 4, "causality": "related"}))
    out = run(d, r)
    record("rule_chain", "one rule's result triggers another (set_fact -> fact_recorded)", "EOT visit activated",
           {"applied": [a["rule"] for a in out.get("rulesApplied") or []], "eot": len(occs(out, "eot_visit")),
            "error": out.get("engineError") or out.get("definitionError")}, len(occs(out, "eot_visit")) >= 1)


def p_set_anchor():
    d, r = base({"probe": rule(on_ae(), [{"kind": "set_anchor", "anchor": "day1", "mode": "replace",
                                          "time": {"kind": "shift", "from": {"kind": "trigger_time", "basis": "effective"}, "by": cal(7)}}])})
    before = run(d, r)["anchors"]["day1"]["date"]
    r["facts"].append(fact("a1", "ae", "2028-03-01", fields={"term": "x", "grade": 1, "causality": "related"}))
    after = run(d, r)["anchors"]["day1"]["date"]
    record("set_anchor", "move a reference date (set_anchor replace)", "Day 1 becomes 2028-03-08",
           {"before": before, "after": after}, after == "2028-03-08",
           "dates counted from actual doses do not move, as defined")


def p_became_true():
    cond = {"kind": "compare", "op": "gte", "right": lit(2),
            "left": {"kind": "metric", "op": "count", "orderBy": "effective_time", "series": {"kind": "facts", "fact": "ae"}}}
    d, r = base({"probe": rule({"kind": "condition_became_true", "condition": cond, "asOf": {"kind": "as_of"}}, [ACT_CBC])})
    r["facts"] += [fact("a1", "ae", "2028-03-01", fields={"term": "x", "grade": 1, "causality": "related"}),
                   fact("a2", "ae", "2028-03-10", fields={"term": "y", "grade": 1, "causality": "related"})]
    out = run(d, r)
    record("became_true", "trigger when a condition becomes true (condition_became_true)", "applies once, on 2028-03-10",
           [a["at"] for a in applied(out)] or out.get("engineError") or out.get("definitionError") or out.get("rulesWaiting"),
           [a["at"][:10] for a in applied(out)] == ["2028-03-10"])


def p_correction():
    q = {"kind": "compare", "left": ae_val("grade"), "op": "gte", "right": lit(3)}
    d, r = base({"probe": rule(on_ae(q), [ACT_CBC])})
    r["facts"].append(fact("a1", "ae", "2028-03-01", fields={"term": "x", "grade": 3, "causality": "related"}))
    first = len(applied(run(d, r)))
    corr = fact("a1b", "ae", "2028-03-01", fields={"term": "x", "grade": 1, "causality": "related"}, supersedes="a1")
    corr["recordedAt"] = "2028-03-05T12:00:00Z"
    r["facts"].append(corr)
    out = run(d, r)
    record("correction", "a corrected record replaces the original (supersedes)", "applies before the correction, not after",
           f"{first} / {len(applied(out))}", first == 1 and len(applied(out)) == 0)


def p_once():
    res = {}
    for once in ("every_time", "per_participant"):
        d, r = base({"probe": {**rule(on_ae(), [ACT_CBC]), "once": once}})
        r["facts"] += [fact("a1", "ae", "2028-03-01", fields={"term": "x", "grade": 1, "causality": "related"}),
                       fact("a2", "ae", "2028-03-10", fields={"term": "y", "grade": 1, "causality": "related"})]
        res[once] = len(applied(run(d, r)))
    d, r = base({"probe": {**rule(on_ae(), [ACT_CBC]), "maxApplications": 1}})
    r["facts"] += [fact("a1", "ae", "2028-03-01", fields={"term": "x", "grade": 1, "causality": "related"}),
                   fact("a2", "ae", "2028-03-10", fields={"term": "y", "grade": 1, "causality": "related"})]
    res["maxApplications=1"] = len(applied(run(d, r)))
    record("repeat_trigger", "repeated events: every time vs once vs a limit", "every_time 2, per_participant 1, limit 1",
           res, res == {"every_time": 2, "per_participant": 1, "maxApplications=1": 1})


def p_missing():
    q = {"kind": "compare", "left": ae_val("grade"), "op": "gte", "right": lit(3)}
    d, r = base({"probe": rule(on_ae(), [ACT_CBC], condition=q)})
    r["facts"].append(fact("a1", "ae", "2028-03-01", fields={"term": "x"}))
    out = run(d, r)
    waiting = [w for w in out.get("rulesWaiting") or [] if w.get("rule") == "probe"]
    record("missing_waits", "missing value waits, is not treated as 'no'", "rule listed as waiting for the grade",
           waiting, bool(waiting) and not applied(out))


def p_absence():
    q = {"kind": "event_presence", "fact": "sae", "expects": "absent",
         "from": {"kind": "fact_time", "fact": "ae", "select": "triggering", "field": "occurred"},
         "through": {"kind": "shift", "from": {"kind": "fact_time", "fact": "ae", "select": "triggering", "field": "occurred"}, "by": cal(7)}}
    d, r = base({"probe": rule(on_ae(), [ACT_CBC], condition=q)})
    r["facts"].append(fact("a1", "ae", "2028-03-01", fields={"term": "x", "grade": 1, "causality": "related"}))
    out = run(d, r)
    r2 = copy.deepcopy(r)
    r2["facts"].append({**fact("n9", "anc", "2028-03-20", 2.0), "unit": "10^9/L"})  # any unrelated later entry
    out2 = run(d, r2)
    record("absence", "'no SAE within 7 days' with nothing recorded", "decided once the 7 days have passed",
           {"nothingElseRecorded": {"applied": len(applied(out)), "waiting": [w["waitingFor"] for w in out.get("rulesWaiting") or [] if w.get("rule") == "probe"]},
            "afterAnUnrelatedLaterEntry": {"applied": len(applied(out2))}},
           len(applied(out)) == 1,
           "the absence is decided only when some other record is entered after the period; then no record counts as absent")


def p_derived():
    d, r = base({})
    d["facts"]["bmi"] = {"label": "BMI", "scope": "participant", "valueType": "number", "capture": "derived",
                         "derivedBy": "dose_calc", "visibility": "site_team", "source": ["e_tox"]}
    calc_id = next(iter(d.get("calculations") or {}), None)
    if calc_id:
        d["facts"]["bmi"]["derivedBy"] = calc_id
    q = {"kind": "compare", "left": {"kind": "fact_value", "fact": "bmi", "select": "last"}, "op": "gt", "right": lit(30)}
    d["rules"] = {"probe": rule(on_ae(), [ACT_CBC], condition=q)}
    r["facts"].append(fact("a1", "ae", "2028-03-01", fields={"term": "x", "grade": 1, "causality": "related"}))
    out = run(d, r)
    waiting = [w for w in out.get("rulesWaiting") or [] if w.get("rule") == "probe"]
    record("derived", "a calculated (derived) input", "computed by the engine from its calculation",
           {"calculation": calc_id, "waiting": waiting, "applied": len(applied(out)), "error": out.get("engineError") or out.get("definitionError")},
           bool(applied(out)), "the engine never runs calculations: the derived input stays unknown")


def p_pending():
    d, r = base({"probe": rule(on_ae(), [ACT_CBC], condition={"kind": "pending", "issue": "oi_survival_window"})})
    r["facts"].append(fact("a1", "ae", "2028-03-01", fields={"term": "x", "grade": 1, "causality": "related"}))
    out = run(d, r)
    record("pending", "a rule with a 'pending' placeholder", "never applies; listed as waiting on the open item",
           {"applied": len(applied(out)), "waiting": [w for w in out.get("rulesWaiting") or [] if w.get("rule") == "probe"],
            "error": out.get("engineError") or out.get("definitionError")}, not applied(out))


def p_hours_deadline():
    d, r = base({})
    d["activities"]["sae_report"] = {
        "label": "Report SAE", "kind": "obligation",
        "schedule": {"kind": "triggered", "timing": {"target": None, "bounds": [
            {"side": "earliest", "at": {"kind": "trigger_time", "basis": "effective"}, "inclusive": True},
            {"side": "latest", "at": {"kind": "shift", "from": {"kind": "trigger_time", "basis": "effective"},
                                      "by": {"kind": "elapsed", "amount": 24, "unit": "hour"}}, "inclusive": True}],
            "windowStatus": "stated"}}, "source": ["e_sae"]}
    d["rules"] = {"probe": rule({"kind": "fact_recorded", "fact": "sae", "basis": "awareness"},
                                [{"kind": "activate", "target": {"activity": "sae_report", "occurrences": "all"}}])}
    rec = fact("s1", "sae", "2028-03-01", basis="awareness")
    rec["awareness"] = {"instant": "2028-03-01T15:30:00+01:00", "precision": "minute", "estimated": False}
    r["facts"].append(rec)
    out = run(d, r)
    o = occs(out, "sae_report")
    record("hours_deadline", "reporting deadline in hours (24 h from awareness)", "latest = 2028-03-02T15:30",
           [{k: x.get(k) for k in ("status", "earliest", "latest")} for x in o] or out.get("engineError") or out.get("definitionError"),
           any("2028-03-02T15:30" in str(x.get("latest")) for x in o))


def p_asymmetric_window():
    d, r = base({})
    first = d["activities"]["ct_scan"]["schedule"]["first"]
    first["window"] = {"early": cal(3), "late": cal(10), "inclusive": True}
    out = run(d, r)
    o = occs(out, "ct_scan")[:1]
    record("asymmetric_window", "asymmetric window (-3/+10 days)", "earliest = target - 3, latest = target + 10",
           [{k: x.get(k) for k in ("target", "earliest", "latest")} for x in o] or out.get("engineError") or out.get("definitionError"),
           bool(o) and o[0].get("earliest") and o[0].get("latest"), "checked by reading the three dates")


def p_study_scope():
    d, r = base({})
    d["facts"]["study_halt"] = {"label": "Sponsor halts the study", "scope": "study", "valueType": "event", "capture": "staff",
                                "captureRoles": ["sponsor"], "visibility": "site_team", "source": ["e_tox"]}
    d["rules"] = {"probe": {**rule({"kind": "fact_recorded", "fact": "study_halt", "basis": "effective"},
                                   [{"kind": "cancel", "target": {"activity": "ct_scan", "occurrences": "all_future"}, "reason": "study halted"}]),
                            "scope": "study", "appliesTo": "all_participants"}}
    without = run(d, r)
    r["facts"].append(fact("h1", "study_halt", "2028-04-01", basis="effective"))
    with_fact = run(d, r)
    record("study_scope", "study-wide event", "applies only when the study event is in this participant's record",
           f"without the record: {len(applied(without))}; with it: {len(applied(with_fact))}",
           len(applied(without)) == 0 and len(applied(with_fact)) == 1,
           "nothing in v3 copies a study event into every participant's record")


def p_precedence():
    r_a = rule(on_ae(), [{"kind": "cancel", "target": {"activity": "ct_scan", "occurrences": "next"}, "reason": "a"}], label="a")
    r_b = rule(on_ae(), [{"kind": "change_timing", "target": {"activity": "ct_scan", "occurrences": "next"},
                          "timing": {"target": {"kind": "shift", "from": {"kind": "trigger_time", "basis": "effective"}, "by": cal(3)},
                                     "windowStatus": "unstated"}}], label="b")
    d, r = base({"r_a": r_a, "r_b": r_b})
    d["precedence"] = [{"higher": "r_b", "lower": "r_a", "mode": "wins_on_overlap", "source": ["e_tox"]}]
    r["facts"].append(fact("a1", "ae", "2028-03-01", fields={"term": "x", "grade": 1, "causality": "related"}))
    out = run(d, r)
    record("precedence", "two rules acting on the same occurrence, one declared higher", "the higher rule's effect wins",
           {"order": [a["rule"] for a in out.get("rulesApplied") or []],
            "ct": [(o.get("target"), o.get("status")) for o in occs(out, "ct_scan")][:2], "error": out.get("engineError") or out.get("definitionError")},
           None, "precedence only orders application; read the outcome")


for name, fn in list(globals().items()):
    if name.startswith("p_") and callable(fn):
        guard(name[2:], name, fn)

Path(sys.argv[1]).write_text(json.dumps(RESULTS, ensure_ascii=False, indent=1), encoding="utf-8")
for x in RESULTS:
    mark = "PASS" if x["pass"] else ("READ" if x["pass"] is None else "FAIL")
    print(f"{mark:4} {x['probe']:18} {x['capability'][:60]:60} -> {json.dumps(x['actual'], ensure_ascii=False)[:230]}")
