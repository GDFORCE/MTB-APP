"""Independent calendar expectations for the saved CG03 coverage audit."""
from datetime import date, timedelta
from itertools import product

# Arm schedules on pp. 36 and 50–54, with reviewer interpretations CF20–CF25.
REGIMENS = {
    "R1": (28, ()), "R2": (21, ()), "R3": (28, (8, 15)), "R4": (21, ()),
    "R5": (21, ()), "R6": (21, (8,)), "R7": (21, ()), "R8": (21, (8,)),
    "R9": (28, (15,)), "R10": (28, ()), "R11": (21, ()), "R12": (21, ()), "R13": (28, (8, 15)),
}
ARMS = ("Arm 1", "Arm 2")
T5 = date(2026, 2, 9)
F_WEEKS = (8, 16, 24, 32, 40, 48, 60, 72, 84, 96)
LEAD_IN = {"SCR": "2026-01-05", "T1": "2026-01-07", "T2": "2026-01-16",
           "T3": "2026-01-23", "T4": "2026-01-30"}


def day(offset):
    return (T5 + timedelta(days=offset)).isoformat()


def enrolled(arm="Arm 1", regimen="R3", *, start=True):
    return {
        "consent_date": "2026-01-05", "screening_eligibility": "eligible",
        "pathology_result": "confirmed", "sample_status": "passed",
        "assay_report_completed_date": "2026-01-22", "enrollment_date": LEAD_IN["T3"],
        "arm": arm, "regimen": regimen, "planned_t5_date": day(-1),
        "actual_visit_dates": {**LEAD_IN, **({"T5": day(0)} if start else {})},
        "events": [], "horizon_days": 70,
    }


def visit(vid, status=None, when=None, **extra):
    return {"visit": vid, **({"status": status} if status else {}),
            **({"date": when} if when else {}), **extra}


def scenario(label, record, today, expect, covers=(), pages=()):
    return {"id": label, "record": record, "today": today, "expect": expect,
            "covers": list(covers), "source_pages": list(pages)}


def date_cases():
    for arm in ARMS:
        for regimen, (interval, later) in REGIMENS.items():
            base = enrolled(arm, regimen)
            for shift in (0, 1):
                actuals = dict(base["actual_visit_dates"])
                if shift:
                    actuals["CYC_D1"] = day(interval + 1)
                target = day(interval + shift)
                followups = [visit(f"F{i}", "planned", day(weeks * 7)) for i, weeks in enumerate(F_WEEKS, 1)]
                expectations = [
                    visit("T5", "done", day(0)),
                    visit("CYC_D1", "done" if shift else "planned", target, n=1),
                    visit("CYC_D1", "planned", day(interval * 2 + shift), n=2),
                    *followups,
                ]
                if later:
                    expectations += [
                        visit("CYC_D8_15", "planned", day(d - 1), n=i)
                        for i, d in enumerate(later, 1)
                    ] + [
                        visit("CYC_D8_15", "planned", day(interval + shift + d - 1), n=i)
                        for i, d in enumerate(later, 1 + len(later))
                    ]
                else:
                    expectations.append(visit("CYC_D8_15", present=False))
                if regimen == "R7":
                    expectations += [{"administration_on": day(offset)} for offset in range(1, 5)]
                yield scenario(f"{arm}/{regimen}/{'shifted' if shift else 'routine'}",
                               {**base, "actual_visit_dates": actuals},
                               day(interval + 1 if shift else 0), expectations,
                               (f"D4:{arm}", f"D5:{regimen}"), (36, 50, 51, 52, 53, 54, 80))


def entry_cases():
    for did, key, at, next_visit, answers, allowed in (
        ("D1", "screening_eligibility", "SCR", "T1", ("eligible", "ineligible", "pending"), "eligible"),
        ("D2", "pathology_result", "T2", "T3", ("confirmed", "not confirmed", "pending"), "confirmed"),
        ("D3", "sample_status", "T2", "T3", ("passed", "failed", "pending"), "passed"),
    ):
        for value in (*answers, None):
            base = enrolled(start=False)
            base["actual_visit_dates"] = {k: LEAD_IN[k] for k in LEAD_IN if k <= at or k == "SCR"}
            if at == "SCR":
                base["actual_visit_dates"] = {"SCR": LEAD_IN["SCR"]}
                for item in ("pathology_result", "sample_status", "assay_report_completed_date"):
                    base.pop(item)
            for item in ("arm", "regimen", "planned_t5_date", "enrollment_date"):
                base.pop(item)
            if value is None:
                base.pop(key)
            else:
                base[key] = value
            expected = ([visit(next_visit, "undated")] if value == allowed else
                        [visit(next_visit, "on_hold"), {"input": key, "state": "pending", "at": next_visit}]
                        if value in (None, "pending") else [visit(next_visit, "not_applicable")])
            covered = (f"{did}:{value}",) if value is not None else (f"input:{key}:missing",)
            yield scenario(f"{did}/{value or 'missing'}", base, LEAD_IN[at], expected, covered, (42, 77, 79))
    for key, at, wait_for in (
        ("assay_report_completed_date", "T2", "T3"), ("arm", "T3", "T4"), ("regimen", "T4", "T5"),
        ("planned_t5_date", "T4", "T5"),
    ):
        base = enrolled(start=False)
        base["actual_visit_dates"] = {k: LEAD_IN[k] for k in LEAD_IN if k <= at or k == "SCR"}
        del base[key]
        checks = [{"input": key, "state": "pending", "at": wait_for},
                  visit(wait_for, "undated" if key == "planned_t5_date" else "on_hold")]
        yield scenario(f"{key}/missing", base, LEAD_IN[at], checks, (f"input:{key}:missing",), (79, 80))

    # Only an eligible patient reaches these simultaneous T2 gates. Exercise each reachable combination.
    pathology = ("confirmed", "not confirmed", "pending", None)
    samples = ("passed", "failed", "pending", None)
    for diagnosis, sample in product(pathology, samples):
        base = enrolled(start=False)
        base["actual_visit_dates"] = {key: LEAD_IN[key] for key in ("SCR", "T1", "T2")}
        for key, value in (("pathology_result", diagnosis), ("sample_status", sample)):
            if value is None:
                base.pop(key)
            else:
                base[key] = value
        refused = diagnosis == "not confirmed" or sample == "failed"
        cleared = diagnosis == "confirmed" and sample == "passed"
        expected = "not_applicable" if refused else "undated" if cleared else "on_hold"
        yield scenario(f"T2/{diagnosis or 'missing'}/{sample or 'missing'}", base, LEAD_IN["T2"],
                       [visit("T3", expected)], pages=(42, 79))


def event_cases():
    base = enrolled()
    end_date = day(10)
    later = day(56)
    stop = visit("CYC_D1", "cancelled", n=1)
    stay = visit("F1", "planned", later)
    leave = [stop, visit("F1", "cancelled"), visit("ET", "planned", end_date, count=1)]
    fully_ending = {"treatment_stop_date": end_date, "study_exit_date": end_date}
    stop_only = {"treatment_stop_date": end_date}
    held = [visit("CYC_D1", "on_hold", n=1), stay, visit("ET", present=False)]
    for eid, case_no, title, fields, assertions, pages in (
        ("E1", 1, "voluntary withdrawal", fully_ending, leave, (54, 85)),
        ("E2", 1, "investigator removal", fully_ending, leave, (85,)),
        ("E3", 1, "confirmed progression", stop_only,
         [stop, visit("F1", "cancelled"), visit("ET", present=False)], (43, 48, 50)),
        ("E4", 1, "treatment stops, study continues", stop_only, [stop, stay, visit("ET", present=False)], (48, 50)),
        ("E5", 1, "toxicity stops treatment only", stop_only, [stop, stay, visit("ET", present=False)], (49, 54, 85)),
        ("E5", 2, "toxicity also ends participation", fully_ending, leave, (49, 54, 85)),
        ("E6", 1, "authorized cycle delay",
         {"event_date": day(31)}, [visit("CYC_D1", "planned", day(31), n=1), stay], (50,)),
        ("E10", 1, "approved unrelated-event hold", {}, held, (55, 56)),
        ("E12", 1, "grade 1 permits continued treatment without fixed delay", {"grade": 1},
         [visit("CYC_D1", "planned", day(28), n=1), stay], (72, 73)),
        ("E13", 1, "grade 3 suspension pending site disposition", {"grade": 3},
         [visit("CYC_D1", "on_hold", n=1), visit("ET", present=False)], (72, 85)),
        ("E13", 2, "grade 4 study removal", {"grade": 4, **fully_ending}, leave, (72, 85)),
        ("E14", 1, "grade 4 proteinuria ends participation", fully_ending, leave, (72, 85)),
        ("E15", 1, "bowel perforation ends participation", fully_ending, leave, (73, 85)),
        ("E16", 1, "suspected condition holds treatment pending work-up", {"diagnosed": False}, held, (74, 75)),
        ("E17", 1, "suspected condition holds treatment pending work-up", {"diagnosed": False}, held, (75,)),
        ("E23", 1, "clinically indicated unexpected visit", {},
         [visit("UNS", "done", end_date, count=1), stay], (48, 49, 84)),
        ("E27", 1, "amended consent for existing participant", {},
         [stay, {"observable": "dated or pending amended consent"}], (94,)),
    ):
        event = {"id": eid, "date": fields.get("event_date", end_date),
                 **{k: v for k, v in fields.items() if k != "event_date"}}
        yield scenario(f"{eid}.{case_no}/{title}", {**base, "events": [event]},
                       day(32) if eid == "E6" else day(11), assertions,
                       (f"{eid}:{case_no}",), pages)

    for regimen, (interval, _) in REGIMENS.items():
        # Immediate holding is independently observable. Resumption, CBC cadence and deadlines are separate
        # assertions and are deliberately left outside the coverage claim for these compound branches.
        record = {**enrolled(regimen=regimen), "events": [{"id": "E8", "date": day(interval)}]}
        yield scenario(f"E8/{regimen}/initial-hold", record, day(interval),
                       [visit("CYC_D1", "on_hold", day(interval), n=1)], pages=(56, 69))

    yield scenario("E6/delay-not-selected", base, day(1),
                   [visit("CYC_D1", "planned", day(28), n=1)], ("E6:2",), (50,))
    yield scenario("E23/routine-pre-cycle", {**base, "actual_visit_dates": {
        **base["actual_visit_dates"], "CYC_D1": day(28)}}, day(28), [
            visit("CYC_D1", "done", day(28), n=1), visit("UNS", present=False),
        ], ("E23:3",), (49,))
    e4 = {"id": "E4", "date": day(10), "treatment_stop_date": day(10)}
    e1 = {"id": "E1", "date": day(15), "study_exit_date": day(15)}
    yield scenario("E4/then-E1", {**base, "events": [e4, e1]}, day(16), [
        stop, visit("F1", "cancelled"), visit("ET", "planned", day(15), count=1),
    ], ("E4:2",), (50, 85))
    yield scenario("E3/suspected-without-confirmation", {**base, "events": [
        {"id": "E23", "date": end_date}]}, day(11), [
        visit("CYC_D1", "planned", day(28), n=1), visit("UNS", "done", end_date),
    ], ("E3:2",), (48, 50))
    sample_failed = enrolled(start=False)
    sample_failed["actual_visit_dates"] = {key: LEAD_IN[key] for key in ("SCR", "T1", "T2")}
    sample_failed["sample_status"] = "failed"
    sample_failed["events"] = [{"id": "E25", "date": LEAD_IN["T2"], "sample_status": "failed"}]
    yield scenario("E25/sample-failure", sample_failed, LEAD_IN["T2"], [
        visit("T3", "not_applicable"), visit("T5", "not_applicable"),
    ], ("E25:1",), (42, 45, 79))

    for anchor, weekday, latest in ((0, "ordinary", 29), (4, "Friday", 35)):
        base = enrolled(regimen="R1")
        base["actual_visit_dates"]["T5"] = day(anchor)
        yield scenario(f"E7/{weekday}", base, day(anchor), [
            visit("CYC_D1", "planned", day(anchor + 28), n=1,
                  earliest=day(anchor + 27), latest=day(latest)),
        ], (f"E7:{1 if anchor == 0 else 2}",), (50,))
