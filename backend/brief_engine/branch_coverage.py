"""Coverage of independent patient tests, separate from the template's own examples."""
from __future__ import annotations

import json
import re

from template_runner import acting_rules, parse_rules, rule_visits


def conditions(brief: dict, md: str) -> dict[str, dict]:
    """Obligations come from the brief, never from the states the candidate happens to emit."""
    rules = parse_rules(md)
    visits = rule_visits(rules, brief)
    lines = dict(re.findall(r"^\s*(S\d+)\s+\[[^\]]*\]\s*(.*)$", md, re.M))
    cases = {}
    for sid, rule in rules.items():
        targets = visits[sid]
        # Study-level rules can be observable only in flags or the end of participation.
        states = ["active"]
        if targets and not re.match(r"WHEN\s+always\b", rule["text"], re.I):
            states.append("not_met")
            missing = re.search(r"\|\s*if input missing:\s*([^|]+)", lines.get(sid, ""), re.I)
            if missing and re.search(r"\b(wait\w*|pending|unknown|unresolved|undated)\b", missing[1], re.I):
                states.append("waiting")
        for state in states:
            cases[f"rule:{sid}:{state}"] = {"rule": sid, "state": state, "visits": targets}
    return cases


def combinations(simulation: dict) -> dict[str, dict]:
    """Keep the distinct multi-answer histories explored by the walker. Never copy its predictions."""
    cases = {}
    for path in simulation.get("paths", []):
        answers = dict(path["answers"])
        if len(answers) < 2:
            continue
        key = json.dumps(answers, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        cases["combination:" + key] = {"record_input": answers}
    return cases


def matches_record(test: dict, case: dict) -> bool:
    record = test["record"]
    if case.get("new_patient"):
        return not record.get("actual_visit_dates") and not record.get("missed_visits") and not record.get("events")
    for key, value in case.get("record_input", {}).items():
        if key not in record or type(record[key]) is not type(value) or record[key] != value:
            return False
    if eid := case.get("event"):
        events = record.get("events") or []
        entered = isinstance(events, list) and any(
            isinstance(e, dict) and e.get("id") == eid and
            all(type(e.get(k)) is type(v) and e[k] == v for k, v in case.get("event_answers", {}).items())
            for e in events)
        derived = any(key in ("actual_visit_dates", "missed_visits") and record.get(key)
                      for key in case.get("event_inputs", []))
        return entered or derived
    if iid := case.get("input"):
        return (iid in record or any(e.get("input") == iid for e in test["expect"])
                or any(isinstance(e, dict) and iid in e for e in record.get("events") or []))
    return True


def _tokens(value) -> set[str]:
    if isinstance(value, str):
        return set(re.split(r"[\s,;]+", value))
    return {v for v in value if isinstance(v, str)} if isinstance(value, list) else set()


def _observed(test: dict, result: dict, wanted: dict, combinations_seen: set[str]) -> set[str]:
    """A covers label alone is never proof. Require the branch and an independent assertion."""
    paths = _tokens(result.get("path"))
    branches = _tokens(result.get("branch_cases"))
    hidden = _tokens(result.get("inputs_not_needed"))
    hidden.update(p["input"] for p in result.get("pending_inputs") or []
                  if isinstance(p, dict) and isinstance(p.get("input"), str))
    observed = set()
    for key in set(test.get("covers", [])) | combinations_seen:
        case = wanted.get(key)
        if not case or not matches_record(test, case):
            continue
        if case.get("path") and case["path"] not in paths:
            continue
        if case.get("needs_trace") and key not in branches:
            continue
        if case.get("event_answers") and not any(b.startswith(f"event:{case['event']}:") for b in branches):
            continue
        if hidden.intersection(case.get("record_input", {})):
            continue
        if "rule" in case:
            if not case["visits"] and case["rule"] in acting_rules(result):
                observed.add(key)
            continue
        observed.add(key)

    # Reuse verified outcomes across batches. expect.compare checks the exact row, occurrence
    # and state. Unasserted states on a result are not independent tests of those states.
    for assertion in test["expect"]:
        if "input" in assertion:
            continue
        for sid, state in assertion.get("conditions", {}).items():
            key = f"rule:{sid}:" + ("active" if state in ("always", "met") else state)
            if key in wanted and assertion.get("visit") in wanted[key]["visits"]:
                observed.add(key)
    return observed


def audit(doc: dict, results: dict, failures: list[dict], simulation: dict) -> dict:
    """Separate tests that reached the wrong result from branches still needing a patient."""
    wanted = {**doc["requirements"], **combinations(simulation)}
    verified, attempted = {}, {}
    combinations_seen = {key for key in wanted if key.startswith(("combination:", "event_answers:"))}
    failed = {f["test"] for f in failures}
    for t in doc["tests"]:
        tid = t["id"]
        result = results.get(tid)
        if not isinstance(result, dict) or "error" in result or not isinstance(result.get("visits"), list):
            continue
        observed = _observed(t, result, wanted, combinations_seen)
        for key in observed:
            attempted.setdefault(key, []).append(tid)
            if tid not in failed and "*" not in failed:
                verified.setdefault(key, []).append(tid)
    missing = [k for k in wanted if k not in attempted]
    return {"total": len(wanted), "verified": verified,
            "failed": {k: v for k, v in attempted.items() if k not in verified},
            "missing": missing,
            "unchecked": reached_unchecked(missing, simulation),
            "unreported": unreported(doc, results, wanted, set(missing)),
            "limits": simulation.get("limits", [])}


def reached_unchecked(missing: list[str], simulation: dict) -> dict[str, str]:
    """Cases no protocol test checks but a made-up patient reached (2026-12-16, owner): {case: patient id}. That shows
    the case can happen and the code runs through it, not that its dates are right: the only answer to compare with is
    the code's own. Rule cases come from the simulation's `reached`; every whole-path combination is reached by the
    path it was read from."""
    reached = dict(simulation.get("reached") or {})
    for path in simulation.get("paths", []):
        answers = dict(path["answers"])
        if len(answers) >= 2:
            key = "combination:" + json.dumps(answers, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
            reached.setdefault(key, path["id"])
    return {k: reached[k] for k in missing if k in reached}


def unreported(doc: dict, results: dict, wanted: dict, missing: set[str]) -> list[dict]:
    """A case a test was written for (listed in its `covers`, record matching) that counts as untested only because
    the result does not report the branch: no `path` at the top level naming it, or no `branch_cases` entry. That is a
    code defect, not a missing test (2026-12-16, NCT01086358: `path` written inside `schedule` hid P1-P3 silently)."""
    out, done = [], set()
    for t in doc["tests"]:
        result = results.get(t["id"])
        if not isinstance(result, dict) or "error" in result or not isinstance(result.get("visits"), list):
            continue
        paths, branches = _tokens(result.get("path")), _tokens(result.get("branch_cases"))
        for key in t.get("covers") or []:
            case = wanted.get(key)
            if key not in missing or key in done or not case or not matches_record(t, case):
                continue
            if case.get("path") and case["path"] not in paths:
                where = "inside `schedule`" if case["path"] in _tokens((result.get("schedule") or {}).get("path")
                                                                       if isinstance(result.get("schedule"), dict) else None) else ""
                why = (f"the result's top-level `path` is {sorted(paths) or 'missing'}, expected {case['path']}"
                       + (f" (it is {where}: return `path` at the top level)" if where else ""))
            elif case.get("needs_trace") and key not in branches:
                why = f"`branch_cases` lacks {key} (got {sorted(branches) or 'none'})"
            else:
                continue
            done.add(key)
            out.append({"case": key, "test": t["id"], "why": why})
    return out
