"""Validate and exercise a narrow, offline CG03 brief against saved schedule attempts."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path
from time import perf_counter

HERE = Path(__file__).resolve().parent
ENGINE = HERE.parent
sys.path.insert(0, str(ENGINE))

from fileio import write_atomic  # noqa: E402
from specmethod.expect import compare  # noqa: E402
from template_runner import quote_on_page  # noqa: E402
from template_writer import request_prefix, tokens  # noqa: E402


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def dump(value):
    return json.dumps(value, ensure_ascii=False, indent=2)


def evidence_in(value):
    if isinstance(value, dict):
        yield from value.get("evidence", [])
        for child in value.values():
            yield from evidence_in(child)


def visit(visit_id, status=None, target=None, **extra):
    result = {"visit": visit_id, **extra}
    if status is not None:
        result["status"] = status
    if target is not None:
        result["date"] = target.isoformat() if isinstance(target, date) else target
    return result


def build_paths(brief):
    rules = brief["rules"]
    start, cycles, followup, withdrawal = (rules[key] for key in ("start", "cycles", "followup", "withdrawal"))
    planned, first_day, shifted_day = "2026-02-08", date(2026, 2, 9), date(2026, 3, 10)
    start_id, choice, t4 = start["visit"], cycles["input"], cycles["ask_at"]
    day_one, later = cycles["day_one_visit"], cycles["later_visit"]
    effective_input, et = withdrawal["effective_input"], withdrawal["termination_visit"]
    first_f, second_f = followup["weeks"]
    first_f_date = (first_day + timedelta(weeks=followup["weeks"][first_f])).isoformat()
    base = {
        "arm": brief["arm"], "consent_date": "2026-01-05", "screening_eligibility": "eligible",
        "pathology_result": "confirmed", "sample_status": "passed", "assay_report_completed_date": "2026-01-22",
        "enrollment_date": "2026-01-23", start["planned_input"]: planned,
    }
    lead_in = {"SCR": "2026-01-05", "T1": "2026-01-07", "T2": "2026-01-16", "T3": "2026-01-23"}

    def step(label, story, today, actual, checks, **entries):
        record = {**base, **entries, start["actual_input"]: {**lead_in, **actual}}
        return {"id": label, "story": story, "today": today, "record": record, "expect": checks}

    entry = step("await-regimen", "Regimen is requested at T4 before treatment", "2026-01-29", {}, [
        {"input": choice, "state": "asked", "at": t4},
        {"input": choice, "state": "pending", "at": start_id},
        visit(start_id, "on_hold", planned),
    ])
    paths = [{"id": "await-regimen", "steps": [entry]}]
    for regimen, pattern in cycles["choices"].items():
        selected = {choice: regimen}
        booked = {t4: "2026-01-30"}
        started = {**booked, start_id: first_day.isoformat()}
        dose_days = pattern["later_days"]
        completed_cycle = {
            later if i == 1 else f"{later}#{i}": (first_day + timedelta(days=day - 1)).isoformat()
            for i, day in enumerate(dose_days, 1)
        }
        shifted = {**started, **completed_cycle, day_one: shifted_day.isoformat()}
        routine = [
            step(f"{regimen}-booked", "Planned T5 leaves dependent dates undated", "2026-02-01", booked, [
                visit(start_id, "planned", planned), visit(day_one, "undated"), visit(first_f, "undated"),
            ], **selected),
            step(f"{regimen}-started", "Actual T5 triggers the chosen regimen and follow-up", first_day.isoformat(),
                 started, [
                     visit(start_id, "done", first_day),
                     visit(day_one, "planned", first_day + timedelta(days=pattern["cycle_days"]), n=1),
                     *[visit(vid, "planned", first_day + timedelta(weeks=weeks))
                       for vid, weeks in followup["weeks"].items()],
                     *[visit(later, "planned", first_day + timedelta(days=day - 1), n=i)
                       for i, day in enumerate(dose_days, 1)],
                     *([] if dose_days else [visit(later, present=False)]),
                 ], **selected),
            step(f"{regimen}-shifted", "A shifted actual Day 1 moves treatment dates and keeps the F1 origin",
                 shifted_day.isoformat(), shifted, [
                     visit(day_one, "done", shifted_day, n=1),
                     visit(day_one, "planned", shifted_day + timedelta(days=pattern["cycle_days"]), n=2),
                     visit(first_f, "planned", first_f_date),
                     *[visit(later, "planned", shifted_day + timedelta(days=day - 1), n=i + len(dose_days))
                       for i, day in enumerate(dose_days, 1)],
                 ], **selected),
        ]
        paths.append({"id": f"{regimen}-routine", "steps": [entry, *routine]})
        stage_cases = [
            ("before-T5", "Withdrawal after selection and before treatment", "2026-02-05", booked,
             [visit(start_id, "cancelled"), visit(first_f, "cancelled")], routine[:1]),
            ("during-treatment", "Withdrawal before the first later dose or cycle", "2026-02-12", started,
             [visit(start_id, "done", first_day), visit(day_one, "cancelled", n=1), visit(first_f, "cancelled"),
              *([visit(later, "cancelled", n=1)] if dose_days else [])], routine[:2]),
            ("after-F1", "Withdrawal after recorded F1 preserves that visit", "2026-04-07",
             {**shifted, first_f: first_f_date},
             [visit(first_f, "done", first_f_date), visit(second_f, "cancelled")], routine),
        ]
        for stage, story, effective, actuals, checks, prior in stage_cases:
            event = {"id": withdrawal["event"], "date": effective, effective_input: effective}
            case = step(f"{regimen}-{stage}", story, effective, actuals,
                        [*checks, visit(et, "planned", effective, count=1)], **selected, events=[event])
            paths.append({"id": case["id"], "steps": [entry, *prior, case]})

    # Separate source-reviewed outcomes exercise the calendar and event interpretation independently of its data.
    gold = [
        step("gold-F1-window", "p80 and CF01/CF04: actual T5 plus eight weeks, outpatient window ±14 days",
             "2026-02-09", {"T4": "2026-01-30", "T5": "2026-02-09"}, [
                 visit("F1", "planned", "2026-04-06", earliest="2026-03-23", latest="2026-04-20"),
                 visit("F2", "planned", "2026-06-01"),
                 visit("CYC_D8_15", "planned", "2026-02-16", n=1),
                 visit("CYC_D8_15", "planned", "2026-02-23", n=2),
             ], regimen="R3"),
        step("gold-effective-exit", "p85: the explicit withdrawal date takes precedence over the event's general date",
             "2026-04-09", {"T4": "2026-01-30", "T5": "2026-02-09", "F1": "2026-04-06"}, [
                 visit("F1", "done", "2026-04-06"), visit("F2", "cancelled"),
                 visit("ET", "planned", "2026-04-07", count=1),
             ], regimen="R1", events=[{"id": "E1", "date": "2026-04-09", "study_exit_date": "2026-04-07"}]),
        step("gold-event-date-exit", "The dated event is sufficient when no separate exit date is entered",
             "2026-02-12", {"T4": "2026-01-30", "T5": "2026-02-09"}, [
                 visit("F1", "cancelled"), visit("ET", "planned", "2026-02-12", count=1),
             ], regimen="R1", events=[{"id": "E1", "date": "2026-02-12"}]),
        step("gold-undated-exit", "p85 and reviewed brief: known withdrawal needs a site-entered effective date",
             "2026-02-12", {"T4": "2026-01-30", "T5": "2026-02-09"}, [
                 visit("F1", "cancelled"), visit("ET", "undated", count=1),
                 {"input": "study_exit_date", "state": "pending", "at": "ET"},
             ], regimen="R3", events=[{"id": "E1"}]),
    ]
    gold[0].update(followup["evidence"][0])
    for case in gold[1:]:
        case.update(withdrawal["evidence"][-1])
    return paths, gold


def evaluate(candidate, test_file, tests, input_stages):
    started = perf_counter()
    result = subprocess.run(
        [sys.executable, "-I", str(ENGINE / "specmethod" / "run_tests.py"), str(candidate), str(test_file)],
        capture_output=True, text=True, encoding="utf-8", check=True, timeout=120,
    )
    elapsed = perf_counter() - started
    failures = compare(tests, json.loads(result.stdout), inputs=input_stages)
    return {"candidate": candidate.name, "seconds": round(elapsed, 3),
            "failed_cases": sorted({failure["test"] for failure in failures}), "failures": failures}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True, help="Saved CG03 brief run")
    parser.add_argument("--out", type=Path, required=True, help="Separate output folder for this pilot")
    args = parser.parse_args()
    run, out = args.run.resolve(), args.out.resolve()
    if run == out or run in out.parents:
        parser.error("--out must be separate from the saved run")
    compact = read(HERE / "cg03_compact_brief.json")
    extracted = read(run / "handoff" / "brief.json")
    protocol = extracted["protocol"]["id"]
    if protocol != compact["protocol"]:
        parser.error(f"expected the {compact['protocol']} run, got {protocol}")
    pages = read(run / "handoff" / "protocol_pages.json")
    evidence = list(evidence_in(compact["rules"]))
    for item in evidence:
        if not quote_on_page(item["quote"], pages.get(str(item["page"]), {})):
            parser.error(f"source quote does not match page {item['page']}: {item['quote']}")
    decisions = {item["id"]: item for item in extracted["conflicts"]}
    for rule in compact["rules"].values():
        for ref in rule.get("review", []):
            decision = decisions.get(ref) or {}
            if decision.get("resolved_by") != "human" or not decision.get("answer"):
                parser.error(f"missing reviewer answer {ref}")

    timing_start = perf_counter()
    paths, gold = build_paths(compact)
    path_index = [{"id": path["id"], "steps": [step["id"] for step in path["steps"]]} for path in paths]
    derived = list({step["id"]: step for path in paths for step in path["steps"]}.values())
    tests = derived + gold
    reviewed = {ref: decisions[ref]["answer"] for rule in compact["rules"].values() for ref in rule.get("review", [])}
    coder_context = ("Implement only the scoped calendar behavior below using the existing schedule interface. "
                     "These path expectations are fixed.\n\n"
                     f"## Compact brief\n{dump(compact)}\n\n## Reviewer decisions\n{dump(reviewed)}\n\n"
                     f"## Ordered paths\n{dump(path_index)}\n\n## Shared test steps\n{dump(derived)}\n")
    body = (HERE / "cg03_compact_schedule.py").read_text(encoding="utf-8")
    candidate, test_file = out / "compact_schedule.py", out / "locked_tests.json"
    out.mkdir(parents=True, exist_ok=True)
    write_atomic(out / "paths.json", dump({"paths": path_index, "steps": derived}) + "\n")
    write_atomic(out / "coder_request.txt", coder_context)
    write_atomic(test_file, dump(tests) + "\n")
    write_atomic(candidate, body.replace("RULES = {}", f"RULES = {compact['rules']!r}", 1))
    generation_seconds = perf_counter() - timing_start
    input_stages = {compact["rules"]["cycles"]["input"]: compact["rules"]["cycles"]["ask_at"]}
    archived = sorted((run / "template").glob("attempt_*.py"))
    if not archived:
        archived = [p for p in [run / "template" / "schedule.py"] if p.is_file()]
    baseline = [evaluate(code, test_file, tests, input_stages) for code in archived]
    result = evaluate(candidate, test_file, tests, input_stages)
    _, old_request = request_prefix(run)
    report = {
        "source_quotes_checked": len(evidence), "paths": len(paths), "derived_cases": len(derived),
        "separate_expectation_cases": len(gold), "assertions": sum(len(t["expect"]) for t in tests),
        "context_tokens_estimate": {"compact_brief_alone": tokens(dump(compact)),
                                    "compact_slice_with_derived_tests": tokens(coder_context),
                                    "current_full_protocol_prefix_before_tests": old_request["total_tokens"]},
        "measurement_note": "Different scopes. This comparison cannot estimate full-protocol savings. "
                            "Seconds measure local execution. Archived attempts were manual.",
        "direct_runner_only": {"gold-undated-exit": "The current app requires a date on logged study events."},
        "offline_artifact_generation_seconds": round(generation_seconds, 3),
        "archived_attempts": baseline, "compact_candidate": result,
    }
    write_atomic(out / "report.json", dump(report) + "\n")
    print(dump(report))
    return int(bool(result["failures"]))


if __name__ == "__main__":
    raise SystemExit(main())
