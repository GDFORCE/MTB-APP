"""Offline template body for the compact CG03 pilot. The exporter supplies RULES."""
from datetime import date, timedelta

RULES = {}


def generate_schedule(inputs, today):
    start = RULES["start"]
    cycles = RULES["cycles"]
    followup = RULES["followup"]
    withdrawal = RULES["withdrawal"]
    actuals = inputs.get(start["actual_input"]) or {}
    regimen = cycles["choices"].get(inputs.get(cycles["input"]))
    event = next((e for e in inputs.get("events", []) if e["id"] == withdrawal["event"]), None)
    exit_text = (event.get(withdrawal["effective_input"]) or event.get("date")) if event else None
    exit_date = date.fromisoformat(exit_text) if exit_text else None
    horizon = date.fromisoformat(today) + timedelta(days=inputs.get("horizon_days", 182))
    visits, pending, flags = [], [], []

    def add(visit, n=1, target=None, actual=None, status=None, window_days=None, routine=True, row_id=None):
        if actual:
            status = "done"
        elif routine and event is not None:
            if not exit_date or not target or target > exit_date:
                status = "cancelled"
            elif target == exit_date:
                status = "on_hold"
                flags.append({"msg": f"Review {visit}: same calendar day as withdrawal"})
        window = timedelta(days=window_days) if window_days is not None and target else None
        visits.append({
            "id": row_id or (visit if n == 1 else f"{visit}#{n}"),
            "visit": visit, "n": n, "status": status or ("planned" if target else "undated"),
            "target": target.isoformat() if target else None,
            "actual": actual,
            "window_start": (target - window).isoformat() if window is not None else None,
            "window_end": (target + window).isoformat() if window is not None else None,
        })

    ask_at = cycles["ask_at"]
    start_visit = start["visit"]
    planned = inputs.get(start["planned_input"])
    anchor = actuals.get(start_visit)
    anchor = date.fromisoformat(anchor) if anchor else None
    if event is None and not anchor:
        if not regimen:
            pending.append({"input": cycles["input"], "needed_for": [start_visit, cycles["day_one_visit"]]})
        if not planned:
            pending.append({"input": start["planned_input"], "needed_for": [start_visit]})
    add(ask_at, actual=actuals.get(ask_at))
    add(start_visit, target=date.fromisoformat(planned) if planned else None,
        actual=actuals.get(start_visit), status="on_hold" if not regimen else None)

    day_one_visit = cycles["day_one_visit"]
    later_visit = cycles["later_visit"]
    if not anchor or not regimen:
        add(day_one_visit)
    else:
        day_one = anchor
        later_n = 0
        for cycle_n in range(1, 501):
            for day in regimen["later_days"]:
                later_n += 1
                key = later_visit if later_n == 1 else f"{later_visit}#{later_n}"
                target = day_one + timedelta(days=day - 1)
                if target <= horizon:
                    add(later_visit, later_n, target, actuals.get(key), row_id=f"C{cycle_n}D{day}")
            target = day_one + timedelta(days=regimen["cycle_days"])
            key = day_one_visit if cycle_n == 1 else f"{day_one_visit}#{cycle_n}"
            actual = actuals.get(key)
            if target > horizon and not actual:
                break
            add(day_one_visit, cycle_n, target, actual, row_id=f"C{cycle_n + 1}D1")
            if event is not None and not actual and (not exit_date or target >= exit_date):
                break
            day_one = date.fromisoformat(actual) if actual else target

    for visit, weeks in followup["weeks"].items():
        target = anchor + timedelta(weeks=weeks) if anchor else None
        window = followup["outpatient_window_days"] if not (event and
                  (not target or not exit_date or target >= exit_date)) else None
        add(visit, target=target, actual=actuals.get(visit), window_days=window)
    if event is not None:
        add(withdrawal["termination_visit"], target=exit_date, routine=False)
        if not exit_date:
            pending.append({"input": withdrawal["effective_input"], "needed_for": [withdrawal["termination_visit"]]})
    return {"visits": visits, "pending_inputs": pending, "flags": flags,
            "inputs_at": {cycles["input"]: ask_at}}
