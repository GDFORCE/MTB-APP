"""Expected results written from the protocol BEFORE any code (locked), a second independent reading, and the
comparison of a schedule.py against both."""
from __future__ import annotations

import json
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

from fileio import write_atomic
from specmethod.reader import ask, instructions, pages, quote_problem, spec_pages, summary

HERE = Path(__file__).resolve().parent
TIMEOUT_S = 120


def ids_text(P: dict) -> str:
    day = f"Day {0 if P.get('day_zero') else 1}"
    if P.get("anchor_input"):
        first = f"Anchor date input: `{P['anchor_input']}` (visit {P['anchor']}, {day})."
    else:   # the brief does not settle it: the protocol decides, never a default (2026-12-10)
        first = (f"Anchor date input: NOT SETTLED by the brief ({P.get('anchor_unresolved') or 'no candidate'}). Read in the "
                 f"protocol which entered date is {day} (visit {P['anchor']}) and count each expected date `from` that input.")
    L = [first + (f" Screening date input: `{P['screen_input']}`." if P.get("screen_input") else "")]
    L += [f"visit {v['id']}: {v['name']}" for v in P["visits"]]
    L += [f"input {i['id']} ({i['type']}{', choices ' + str(i['choices']) if i.get('choices') else ''})" for i in P["inputs"]
          if i["id"] not in ("actual_visit_dates", "missed_visits")]
    L += [f"decision {d['id']} at {d['at']}: {d['what']}" for d in P["decisions"]]
    L += [f"event {e['id']}: {e['name']} (inputs {e.get('inputs')})" for e in P["events"]]
    return "\n".join(L)


def _add_months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    y, m = d.year + y, m + 1
    last = [31, 29 if (y % 4 == 0 and (y % 100 or y % 400 == 0)) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]
    return date(y, m, min(d.day, last))


def resolve_date(exp, record: dict):
    """{from, days|months} -> ISO date; a plain date passes; returns (date|None, problem|None)."""
    if exp in (None, ""):
        return None, None
    if isinstance(exp, str):
        try:
            return date.fromisoformat(exp[:10]).isoformat(), None
        except ValueError:
            return None, f"bad date {exp!r}"
    if not isinstance(exp, dict) or not isinstance(exp.get("from"), str):
        return None, "date arithmetic must name an input or actual visit in 'from'"
    if "months" in exp and "days" in exp:
        return None, "date arithmetic must use either days or months"
    src = exp["from"]
    base = record.get(src) or (record.get("actual_visit_dates") or {}).get(src)
    if not base:
        return None, f"date counted from {src!r}, which the record does not give"
    try:
        b = date.fromisoformat(str(base)[:10])
    except ValueError:
        return None, f"bad date in the record for {src!r}"
    unit = "months" if "months" in exp else "days"
    offset = exp.get(unit, 0)
    if type(offset) is not int:
        return None, f"{unit} offset must be an integer"
    try:
        target = _add_months(b, offset) if unit == "months" else b + timedelta(days=offset)
    except (ValueError, OverflowError):
        return None, f"{unit} offset is outside the calendar"
    return target.isoformat(), None


WINDOW_FIELDS = {"earliest": "window_start", "latest": "window_end"}
ROW_FIELDS = {"status", "date", "dates", "present", "count", "conditions", "earliest", "latest"}
STATUSES = {"planned", "done", "missed", "cancelled", "not_applicable", "on_hold", "undated"}


def assertion_problems(e: dict, record: dict, P: dict, pg: dict) -> list[str]:
    if not isinstance(e, dict):
        return ["an expectation must be an object"]
    why = []
    if "quote" in e or "page" in e:
        why += source_problems(e, pg)
    if "input" in e:
        if not isinstance(e["input"], str) or e["input"] not in {i["id"] for i in P.get("inputs", [])}:
            why.append(f"unknown input {e['input']}")
        if e.get("state") not in ("asked", "hidden", "pending", "not_pending"):
            why.append("input expectation must name an asked, hidden, pending or not_pending state")
        locations = {v["id"] for v in P["visits"]} | {"initial", "any", "ongoing"}
        if e.get("at") and (not isinstance(e["at"], str) or e["at"] not in locations):
            why.append(f"unknown input location {e['at']}")
        return why
    if "visit" in e and (not isinstance(e["visit"], str) or e["visit"] not in {v["id"] for v in P["visits"]}):
        why.append(f"unknown visit {e['visit']}")
    if not e.get("visit") and not (e.get("activity") and ("dates" in e or e.get("date"))):
        why.append("name a visit or a calendar activity with its expected dates")
    if "activity" in e and (not isinstance(e["activity"], str) or not e["activity"].strip()):
        why.append("activity must be a non-empty name")
    for key, minimum in (("n", 1), ("count", 0)):
        if key in e and (type(e[key]) is not int or e[key] < minimum):
            why.append(f"{key} must be an integer >= {minimum}")
    if "present" in e and type(e["present"]) is not bool:
        why.append("present must be true or false")
    if e.get("status") is not None and (not isinstance(e["status"], str) or e["status"] not in STATUSES):
        why.append(f"unknown visit status {e['status']}")
    if not (ROW_FIELDS & e.keys()):
        why.append("no observable result asserted")
    condition_states = e.get("conditions", {})
    if not isinstance(condition_states, dict) or any(
        state not in ("met", "not_met", "waiting", "always")
        or not isinstance(rule, str) or (P.get("rules") is not None and rule not in P["rules"])
        for rule, state in (condition_states.items() if isinstance(condition_states, dict) else [])
    ):
        why.append("conditions must map numbered rules from the brief to their expected states")
    dates = e.get("dates", [])
    if not isinstance(dates, list) or any(not v for v in dates):
        why.append("dates must be a list of dated occurrences")
        dates = []
    for exp in (e.get("date"), e.get("earliest"), e.get("latest"), *dates):
        _, prob = resolve_date(exp, record)
        if prob:
            why.append(prob)
    return why


def source_problems(item: dict, pg: dict) -> list[str]:
    if type(item.get("page")) is not int or not isinstance(item.get("quote"), str):
        return ["no quote/page"]
    prob = quote_problem(pg, item["page"], item["quote"])
    return [prob] if prob else []


def validate(tests: list[dict], P: dict, pg: dict) -> tuple[list[dict], list[dict]]:
    """Usable tests and set-aside ones (unknown visit, bad date arithmetic, quote not on its page)."""
    ok, bad = [], []
    seen = set()
    for t in tests:
        if not isinstance(t, dict):
            bad.append({"set_aside": ["a test must be an object"]})
            continue
        why = []
        tid, record, assertions = t.get("id"), t.get("record"), t.get("expect")
        if not isinstance(tid, str) or not tid or tid in seen:
            why.append("test id is missing or repeated")
        if not isinstance(record, dict) or not isinstance(assertions, list) or not assertions:
            why.append("no record or no expectations")
        else:
            for e in assertions:
                why += assertion_problems(e, record, P, pg)
        why += source_problems(t, pg)
        if not why:
            seen.add(tid)
        (bad if why else ok).append({**t, "set_aside": why} if why else t)
    return ok, bad


async def write(run: Path, llm, P: dict, second: bool = False, read_text: str | None = None,
                source: str | None = None) -> dict:
    """The locked expectations (template/expectations.json) or the second reading (template/second_reading.json)."""
    out = run / "template" / ("second_reading.json" if second else "expectations.json")
    if out.exists():
        cached = json.loads(out.read_text(encoding="utf-8"))
        if source is None or cached.get("source") == source:
            return cached
    pg = pages(run)
    text, sent = spec_pages(pg)
    prefix = instructions("expect") + f"\n\n# THE PROTOCOL ({sent})\n\n" + text
    if second:
        payload = (f"# IDS\n{ids_text(P)}\n\nWrite up to 6 tests, on the paths easiest to get wrong: endings (death, withdrawal,"
                   " end of study), events at different stages, decisions that cancel or add visits. Use ids T101, T102, ...")
    else:
        payload = f"# IDS\n{ids_text(P)}\n\n# HOW THE SCHEDULE WAS READ (for ids and paths; the protocol decides)\n{read_text if read_text is not None else summary(P)}"
    got = await ask(llm, "spec_second" if second else "spec_expect", prefix, payload)
    tests = got.get("tests") or []
    ok, bad = validate(tests, P, pg)
    doc = {"tests": ok, "set_aside": bad, "locked": True, **({"source": source} if source else {})}
    out.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(out, json.dumps(doc, ensure_ascii=False, indent=1))
    return doc


def run_all(code_path: Path, tests: list[dict]) -> dict:
    tf = code_path.with_suffix(".tests.json")
    tf.write_text(json.dumps(tests, ensure_ascii=False), encoding="utf-8")
    try:
        done = subprocess.run([sys.executable, "-I", str(HERE / "run_tests.py"), str(code_path), str(tf)],
                              capture_output=True, text=True, encoding="utf-8", timeout=TIMEOUT_S)
        return json.loads(done.stdout.strip().splitlines()[-1])
    except (subprocess.TimeoutExpired, ValueError, IndexError):
        return {"_error": "the tests did not run (timeout or crash)"}


def calendar_date(row: dict):
    return row.get("actual") if row.get("status") == "done" else row.get("target")


def visit_id(row: dict) -> str:
    return row.get("visit") or str(row.get("id") or "").split("#")[0]


def occurrence(row: dict) -> int:
    suffix = str(row.get("id") or "").partition("#")[2]
    return row.get("n") or (int(suffix) if suffix.isdecimal() else 1)


def _activity_name(value: str) -> str:
    return " ".join(value.lower().replace("_", " ").split())


def _matching_rows(e: dict, rows: list[dict], activities: dict) -> list[dict]:
    found = [r for r in rows if not e.get("visit") or visit_id(r) == e["visit"]]
    if "activity" in e:
        wanted = _activity_name(e["activity"])
        found = [
            r for r in found
            if wanted in {_activity_name(str(a)) for a in
                          (r["activities"] if isinstance(r.get("activities"), list) else activities.get(visit_id(r), []))}
        ]
    if "n" in e:
        found = [r for r in found if occurrence(r) == e["n"]]
    if e.get("status") != "not_applicable" and ({"present", "activity", "dates", "count"} & e.keys()):
        found = [r for r in found if r.get("status") != "not_applicable"]
    return found


def _visit_mismatch(e: dict, record: dict, rows: list[dict], activities: dict) -> tuple[str, str] | None:
    found = _matching_rows(e, rows, activities)
    if "date" in e and e.get("activity") and not e.get("visit"):
        wanted = resolve_date(e["date"], record)[0]
        found = [r for r in found if calendar_date(r) == wanted]
    if "present" in e and bool(found) != e["present"]:
        return ("a visible row" if e["present"] else "no visible row", f"{len(found)} row(s)")
    if "count" in e and len(found) != e["count"]:
        return (f"{e['count']} row(s)", f"{len(found)} row(s)")
    if "dates" in e:
        wanted = sorted(resolve_date(d, record)[0] for d in e["dates"])
        got = sorted(calendar_date(r) or "(undated)" for r in found)
        if got != wanted:
            return (str(wanted), str(got))
    checks_single = any(key in e for key in ("status", "date", "conditions", "earliest", "latest"))
    if not checks_single:
        return None
    if not found:
        return (f"{e.get('status') or 'visit'} {resolve_date(e.get('date'), record)[0] or ''}".strip(), "no row")
    if "n" in e and len(found) != 1:
        return ("one row for this occurrence", f"{len(found)} row(s)")
    for row in found if "dates" in e else found[:1]:
        got_date = calendar_date(row)
        want_date = resolve_date(e.get("date"), record)[0]
        if (e.get("status") and row.get("status") != e["status"]) or (want_date and got_date != want_date):
            return (f"{e.get('status') or 'visit'} {want_date or ''}".strip(), f"{row.get('status')} {got_date or ''}".strip())
        for field, raw in WINDOW_FIELDS.items():
            if field in e and (want := resolve_date(e[field], record)[0]) != row.get(raw):
                return (f"{field} {want}", f"{field} {row.get(raw)}")
        states = {c.get("rule"): c.get("state") for c in row.get("conditions") or [] if isinstance(c, dict)}
        for rule, state in (e.get("conditions") or {}).items():
            if states.get(rule) != state:
                return (f"{rule} {state}", f"{rule} {states.get(rule) or 'not shown'}")
    return None


def _input_mismatch(e: dict, result: dict, rows: list[dict], inputs: dict) -> tuple[str, str] | None:
    key, state = e["input"], e["state"]
    pending = [p for p in result.get("pending_inputs") or [] if isinstance(p, dict) and p.get("input") == key]
    hidden = key in (result.get("inputs_not_needed") or [])
    at = (result.get("inputs_at") or {}).get(key) or inputs.get(key)
    if state in ("pending", "not_pending"):
        ok = (bool(pending) is (state == "pending")) and (
            not e.get("at") or any(e["at"] in (p.get("needed_for") or []) for p in pending)
        )
        got = f"pending for {[p.get('needed_for') for p in pending]}" if pending else "not pending"
    else:
        if any(visit_id(r) == at for r in rows):
            hidden |= not any(visit_id(r) == at and occurrence(r) == 1 and
                              r.get("status") not in ("done", "cancelled", "not_applicable") for r in rows)
        ok = hidden if state == "hidden" else not hidden and bool(at) and (not e.get("at") or e["at"] == at)
        got = "hidden" if hidden else f"asked at {at}" if at else "no question location"
    return None if ok else (f"{state} {e.get('at') or ''}".strip(), got)


def compare(tests: list[dict], results: dict, *, activities: dict | None = None, inputs: dict | None = None) -> list[dict]:
    """Every expectation that does not hold: {test, visit, expected, got, quote, page}."""
    fails = []
    if "_refused" in results or "_error" in results:
        return [{"test": "*", "visit": "*", "expected": "the program runs", "got": str(results.get("_refused") or results.get("_error")), "quote": "", "page": None}]
    for t in tests:
        r = results.get(t["id"])
        if not isinstance(r, dict) or "error" in r or not isinstance(r.get("visits"), list):
            fails.append({"test": t["id"], "visit": "*", "expected": "a schedule with a visits list",
                          "got": r.get("error", "no visits list") if isinstance(r, dict) else "no result",
                          "quote": t.get("quote"), "page": t.get("page"), "story": t.get("story")})
            continue
        rows = [v for v in r["visits"] if isinstance(v, dict)]
        for e in t["expect"]:
            mismatch = (_input_mismatch(e, r, rows, inputs or {}) if e.get("input")
                        else _visit_mismatch(e, t["record"], rows, activities or {}))
            if mismatch:
                label = e.get("visit") or e.get("input") or e["activity"]
                if e.get("n", 1) > 1:
                    label += f"#{e['n']}"
                fails.append({"test": t["id"], "visit": label, "expected": mismatch[0], "got": mismatch[1],
                              "quote": e.get("quote", t.get("quote")), "page": e.get("page", t.get("page")),
                              "story": t.get("story")})
    return fails
