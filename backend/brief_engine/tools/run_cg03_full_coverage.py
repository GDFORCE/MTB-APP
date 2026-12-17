"""Audit the full saved CG03 schedule, including a finite arm/regimen/event matrix."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from itertools import product
import json
from pathlib import Path
import sys
from time import perf_counter

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

from cg03_full_cases import (ARMS, LEAD_IN, REGIMENS, date_cases, day, enrolled,  # noqa: E402
                             entry_cases, event_cases)
from fileio import write_atomic  # noqa: E402
from protocol_suite import path_lines  # noqa: E402
from specmethod.expect import compare, occurrence, visit_id  # noqa: E402
import template_runner as runner  # noqa: E402


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save(path, value):
    write_atomic(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def schedule(module, record, today):
    try:
        answer = module.generate_schedule(record, today)
    except Exception as error:  # noqa: BLE001 - one failed case must not hide the rest
        return {"error": f"{type(error).__name__}: {error}"}
    return answer if isinstance(answer, dict) else {"error": "schedule is not a mapping"}


def row_invariants(answer, record):
    if "error" in answer:
        return [answer["error"]]
    rows = answer.get("visits")
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        return ["schedule has no usable visit rows"]
    problems = []
    keys = [(visit_id(row), occurrence(row)) for row in rows]
    for key, count in Counter(keys).items():
        if count > 1:
            problems.append(f"duplicate occurrence {key[0]}#{key[1]}")
    by_key = dict(zip(keys, rows, strict=True))
    for key, actual in (record.get("actual_visit_dates") or {}).items():
        visit, _, n = key.partition("#")
        row = by_key.get((visit, int(n or 1))) or {}
        if row.get("status") != "done" or row.get("actual") != actual:
            problems.append(f"recorded attendance changed or missing: {key}")
    for row in rows:
        target, start, end = (row.get(key) for key in ("target", "window_start", "window_end"))
        if target and start and end and not start <= target <= end:
            problems.append(f"target outside visit window: {visit_id(row)}")
    return problems


def audited_assertions(module, cases, brief):
    tests, answers, special = [], {}, []
    for case in cases:
        cid = case["id"]
        out = schedule(module, case["record"], case["today"])
        answers[cid] = runner._plain(out)
        plain = []
        for assertion in case["expect"]:
            if "administration_on" in assertion:
                when = assertion["administration_on"]
                found = any((row.get("target") or row.get("actual")) == when and row.get("dose_status") == "planned"
                            for row in out.get("visits") or [])
                if not found:
                    special.append({"test": cid, "visit": "administration", "expected": when,
                                    "got": "no dated dose row"})
            elif "observable" in assertion:
                pending = out.get("pending_inputs") or []
                if not any("consent" in str(p.get("input", "")).lower() for p in pending):
                    special.append({"test": cid, "visit": "consent", "expected": assertion["observable"],
                                    "got": "no pending re-consent input"})
            else:
                plain.append(assertion)
        tests.append({**case, "expect": plain})
    stages = {i["id"]: i["stage"] for i in brief["inputs"]}
    failures = special + compare(tests, answers, inputs=stages)
    grouped = defaultdict(list)
    for failure in failures:
        grouped[failure["test"]].append(failure)
    return [{
        "id": case["id"], "covers": case.get("covers") or [], "source_pages": case.get("source_pages") or [],
        "assertions": len(case["expect"]), "failures": grouped[case["id"]],
    } for case in cases]


def audit_examples(module, markdown):
    expected = path_lines(markdown)
    examples = getattr(module, "PATH_EXAMPLES", {})
    rows = []
    states = defaultdict(set)
    for label, story in expected.items():
        record = examples.get(label)
        if record is None:
            rows.append({"id": label, "scenario": story, "problems": ["no example"]})
            continue
        answer = schedule(module, record, record.get("today"))
        rows.append({"id": label, "scenario": story, "problems": row_invariants(answer, record)})
        for row in answer.get("visits") or []:
            for condition in row.get("conditions") or []:
                if condition.get("rule") and condition.get("state"):
                    states[condition["rule"]].add(condition["state"])
    return rows, {key: sorted(value) for key, value in states.items()}


def milestones(arm, regimen):
    before = {"consent_date": "2026-01-05", "actual_visit_dates": {"SCR": LEAD_IN["SCR"]}, "horizon_days": 63}
    yield "screening", LEAD_IN["SCR"], before
    pretreatment = enrolled(arm, regimen, start=False)
    yield "before-T5", day(-7), pretreatment
    running = enrolled(arm, regimen)
    yield "after-T5", day(1), running
    cycle = {**running, "actual_visit_dates": {**running["actual_visit_dates"], "CYC_D1": day(REGIMENS[regimen][0])}}
    yield "after-cycle-2", day(REGIMENS[regimen][0] + 1), cycle
    followup = {**cycle, "actual_visit_dates": {**cycle["actual_visit_dates"], "F1": day(56)}}
    yield "after-F1", day(57), followup
    terminal = {**followup, "actual_visit_dates": {**followup["actual_visit_dates"], "F10": day(672)},
                "events": [{"id": "E4", "date": day(42), "treatment_stop_date": day(42)}]}
    yield "after-F10", day(673), terminal
    # F10 was 2027-12-13 in this history, so the first call is 2028-06-13.
    calls = {**terminal, "actual_visit_dates": {**terminal["actual_visit_dates"], "C1": "2028-06-13"}}
    yield "after-C1", "2028-06-14", calls


def robustness(module, brief):
    total = Counter()
    failed = Counter()
    examples = {}

    def exercise(group, case, record, today):
        total[group] += 1
        problems = row_invariants(schedule(module, record, today), record)
        if problems:
            failed[group] += 1
        for problem in set(problems):
            entry = examples.setdefault((group, problem), {"count": 0, "examples": []})
            entry["count"] += 1
            if len(entry["examples"]) < 4:
                entry["examples"].append(case)

    events = [e["id"] for e in brief["events"]]
    input_samples = {"date": day(1), "map": {}, "number": 1, "text": "synthetic entry", "bool": True}
    for arm, regimen in product(ARMS, REGIMENS):
        prefix = f"{arm}/{regimen}"
        for stage, today, record in milestones(arm, regimen):
            if stage == "screening" and (arm, regimen) != (ARMS[0], next(iter(REGIMENS))):
                continue  # same record before either choice exists
            for eid in events:
                history = [*(record.get("events") or []), {"id": eid, "date": today}]
                exercise("event_at_stage", f"{prefix}/{stage}/{eid}", {**record, "events": history}, today)
        record = enrolled(arm, regimen)
        for i in brief["inputs"]:
            key = i["id"]
            without = {k: v for k, v in record.items() if k != key}
            exercise("missing_input", f"{prefix}/{key}", without, day(1))
            choices = i.get("choices") or []
            value = record.get(key, choices[0] if choices else input_samples.get(i["type"]))
            exercise("provided_input", f"{prefix}/{key}", {**record, key: value}, day(1))
    base = enrolled()
    for earlier, later in product(events, repeat=2):
        history = [{"id": earlier, "date": day(9)}, {"id": later, "date": day(12)}]
        exercise("ordered_event_pair", f"Arm 1/R3/{earlier}>{later}", {**base, "events": history}, day(13))
    return {"executed": dict(total), "failed_cases": dict(failed),
            "failure_groups": [{"group": group, "problem": problem, **item}
                               for (group, problem), item in sorted(examples.items())]}


def brief_inventory(brief, outcomes):
    covered = defaultdict(list)
    for row in outcomes:
        for key in row["covers"]:
            covered[key].append(row)

    def result(key, **details):
        cases = covered[key]
        status = ("unverified" if not cases else "failed" if any(row["failures"] for row in cases) else "passed")
        return {"key": key, "status": status, "tested_by": [row["id"] for row in cases], **details}

    decisions = [result(f"{d['id']}:{value}", stage=d["at"], pages=d["src"]["pages"])
                 for d in brief["decisions"] for value in d["values"]]
    events = [result(f"{e['id']}:{n}", branch=effect["case"], effect=effect["effect"], pages=e["src"]["pages"])
              for e in brief["events"] for n, effect in enumerate(e["effects"], 1)]
    inputs = [result(f"input:{i['id']}:missing", key_name=i["id"], type=i["type"], stage=i["stage"])
              for i in brief["inputs"]]
    return {"decision_values": decisions, "event_cases": events, "missing_inputs": inputs}


def main():
    started = perf_counter()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--schedule", type=Path, help="A full CG03 schedule candidate, defaulting to the saved one")
    args = parser.parse_args()
    run, out = args.run.resolve(), args.out.resolve()
    if run == out or run in out.parents:
        parser.error("--out must be separate from the saved run")
    handoff = run / "handoff"
    brief = read(handoff / "brief.json")
    if brief["protocol"]["id"] != "CG03-EOC":
        parser.error("the case fixtures require the saved CG03-EOC brief")
    markdown = (handoff / "brief.md").read_text(encoding="utf-8")
    code_file = args.schedule or (run / "template" / "schedule.py")
    code = code_file.read_text(encoding="utf-8")
    problems = runner.validate(code)
    if problems:
        parser.error(", ".join(problems))
    module = runner.load(code)
    pages = read(handoff / "protocol_pages.json")
    old_tests = []
    for name in ("expectations.json", "second_reading.json"):
        old_tests.extend(read(run / "template" / name)["tests"])
    quote_issues = [t["id"] for t in old_tests
                    if not runner.quote_on_page(t["quote"], pages.get(str(t["page"]), {}))]

    print("Running the stock checker and every documented path example.", flush=True)
    passed, report, rules = runner.check_detail(code, markdown, brief, pages)
    sim = rules.pop("simulation", {})
    paths, states = audit_examples(module, markdown)
    print("Running the calendar checks, locked expectations, and event branch assertions.", flush=True)
    cases = [*date_cases(), *entry_cases(), *event_cases()]
    outcomes = audited_assertions(module, cases, brief)
    independent = audited_assertions(module, old_tests, brief)
    coverage = brief_inventory(brief, outcomes)
    print("Running the event-stage matrix and ordered event pairs.", flush=True)
    matrix = robustness(module, brief)
    summary = {
        "protocol": brief["protocol"]["id"], "candidate": str(code_file),
        "standard_check_passed": passed, "scheduled_path_examples": len(paths),
        "path_examples_passing_invariants": sum(not row["problems"] for row in paths),
        "standard_simulated_patients": sim.get("patients"), "standard_whole_paths": len(sim.get("paths", [])),
        "standard_simulation_review": len(sim.get("review", [])),
        "numbered_rules_total": rules.get("total"), "rules_marked_acting": rules.get("acting"),
        "rules_with_observed_state": len(states), "rules_at_visits": rules.get("atVisits"),
        "input_case_results": {key: dict(Counter(row["status"] for row in rows)) for key, rows in coverage.items()},
        "protocol_assertion_cases": len(outcomes), "protocol_assertion_cases_passing": sum(not c["failures"] for c in outcomes),
        "saved_expectation_cases": len(independent), "saved_expectation_cases_passing": sum(not c["failures"] for c in independent),
        "saved_expectation_quote_issues": quote_issues, "matrix_cases": matrix["executed"],
        "matrix_failed_cases": matrix["failed_cases"],
        "elapsed_seconds": round(perf_counter() - started, 2),
    }
    out.mkdir(parents=True, exist_ok=True)
    save(out / "full_coverage.json", {
        "summary": summary, "standard_report": report, "standard_simulation_problems": sim.get("problems"),
        "standard_simulation_review": sim.get("review"), "documented_paths": paths, "rule_states": states,
        "source_expected_cases": outcomes, "saved_expectations": independent, "branch_inventory": coverage,
        "robustness": matrix,
    })
    print(json.dumps(summary, indent=2))
    complete = (passed and not quote_issues and all(not row["problems"] for row in paths)
                and not matrix["failed_cases"] and all(not c["failures"] for c in outcomes + independent)
                and all(row["status"] == "passed" for rows in coverage.values() for row in rows))
    return 0 if complete else 1


if __name__ == "__main__":
    raise SystemExit(main())
