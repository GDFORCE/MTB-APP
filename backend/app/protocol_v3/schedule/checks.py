"""Running a protocol's program on every test, and the checks that hold for every protocol (no AI).

Per test: the result's shape, then every expectation ("dated", "waiting", "present", "absent", "cancelled", windows,
counts, activities, the end of participation). A failure is one plain sentence.

For every protocol, on every usable test's record:
- **same input, same output**: the program run twice gives the same result;
- **entered facts are kept**: a visit entered as done or missed is in the result with its date and status;
- **an entry never changes the past**: removing the latest-dated entry from the record changes nothing dated before
  it (an event cancels or adds what comes after it, never what came before).

**Rule coverage**: every rule of the rule book must be cited ("rules") by some result of some test; a rule no result
cites is either not applied by the program or not exercised by any test.
"""

from __future__ import annotations

import copy
import json
import re
from typing import Any

from ..checks import normalize as norm_text
from . import contract as ct
from . import program as prog


def _tokens(text: Any) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", norm_text(str(text or ""))) if len(t) > 2 or t.isdigit()}


def _same_activity(a: str, b: str) -> bool:
    x, y = _tokens(a), _tokens(b)
    return bool(x and y) and len(x & y) / min(len(x), len(y)) >= 0.6


def _has(activities: list[Any], name: str) -> bool:
    return any(_same_activity(str(a), name) for a in activities or [])


def check_test(code: str, settings: dict[str, Any], test: dict[str, Any], names: dict[str, str],
               visit_ids: set[str], rule_ids: set[str]) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """(failures, the program's result) for one usable test."""
    label = f"{test['id']} ({test.get('about') or 'no description'})"

    def fail(message: str, visit: str | None = None, kind: str = "expect") -> dict[str, Any]:
        return {"test": test["id"], "visit": visit, "kind": kind, "message": f"{label}: {message}"}

    ran = prog.run(code, test["record"], settings)
    if not ran.get("ok"):
        return [fail(f"the program failed: {ran.get('error')}", kind="crash")], None
    value = ran["value"]
    shape = ct.result_problems(value, visit_ids, rule_ids)
    if shape:
        return [fail(p, kind="shape") for p in shape], value
    failures: list[dict[str, Any]] = []
    for vid, want in (test.get("resolved") or {}).items():
        name = f"{vid} ({names.get(vid, '?')})"
        entries = ct.live(value, vid)
        everything = [e for e in value["visits"] if e.get("visit") == vid]
        status = want["status"]
        if status == "absent":
            if entries:
                failures.append(fail(f"{name} must not be on this schedule but is {entries[0].get('status')}"
                                     f"{' on ' + str(entries[0].get('date')) if entries[0].get('date') else ''}.", vid))
            continue
        if status == "cancelled":
            if entries or not any(e.get("status") == "cancelled" for e in everything):
                got = ", ".join(sorted({str(e.get("status")) for e in everything})) or "not listed"
                failures.append(fail(f"{name} must be cancelled by what was entered; the program gives: {got}.", vid))
            continue
        if not entries:
            failures.append(fail(f"{name} must be on this schedule but is missing, cancelled or not applicable.", vid))
            continue
        if status == "waiting":
            if not any(e.get("status") == "waiting" for e in entries):
                failures.append(fail(f"{name} must be waiting (its date cannot be known yet); the program gives "
                                     f"{', '.join(str(e.get('date') or e.get('status')) for e in entries)}.", vid))
            continue
        if status == "dated":
            got = [e.get("date") for e in entries if e.get("date")]
            missing = [d for d in want.get("dates") or [] if d not in got]
            if missing:
                waits = [e.get("waiting") for e in entries if e.get("status") == "waiting"]
                failures.append(fail(f"{name} must be on {', '.join(str(d) for d in missing)}; the program gives "
                                     f"{', '.join(got) or 'no date'}" + (f" and says it waits for: {waits[0]}" if waits else "")
                                     + ".", vid))
            for key in ("earliest", "latest"):
                if want.get(key) and not any(e.get(key) == want[key] for e in entries):
                    failures.append(fail(f"{name}'s window must have {key} {want[key]}; the program gives "
                                         f"{', '.join(str(e.get(key)) for e in entries)}.", vid))
        if want.get("count") is not None and len(entries) != want["count"]:
            failures.append(fail(f"{name} must happen {want['count']} times; the program lists {len(entries)}.", vid))
        for activity in want.get("activities") or []:
            if not any(_has(e.get("activities"), activity) for e in entries):
                failures.append(fail(f"{name} must include {activity!r}; the program lists "
                                     f"{entries[0].get('activities') or 'no activities'}.", vid))
        for activity in want.get("notActivities") or []:
            if any(_has(e.get("activities"), activity) for e in entries):
                failures.append(fail(f"{name} must not include {activity!r} in this case.", vid))
    ended_want = test.get("endedExpected")
    ended = value.get("ended")
    if ended_want is False and ended:
        failures.append(fail(f"participation must not have ended; the program ends it on {ended.get('date')} "
                             f"({ended.get('why')})."))
    elif isinstance(ended_want, dict):
        if not ended:
            failures.append(fail("participation must have ended; the program does not end it."))
        elif ended_want.get("date") and ended.get("date") != ended_want["date"]:
            failures.append(fail(f"participation must end on {ended_want['date']}; the program says {ended.get('date')}."))
    return failures, value


def _latest_entry(record: dict[str, Any]) -> tuple[str, int, Any] | None:
    """(input id, index, date) of the latest-dated input entry in the record."""
    best = None
    for iid, entries in (record.get("inputs") or {}).items():
        for i, e in enumerate(entries if isinstance(entries, list) else []):
            day = ct.parse_day((e or {}).get("date")) or ct.parse_day((e or {}).get("value"))
            if day and (best is None or day > best[2]):
                best = (iid, i, day)
    return best


def invariants(code: str, settings: dict[str, Any], test: dict[str, Any], value: dict[str, Any]) -> list[dict[str, Any]]:
    record = test["record"]
    label = f"{test['id']} ({test.get('about') or 'no description'})"
    out: list[dict[str, Any]] = []

    def fail(message: str) -> None:
        out.append({"test": test["id"], "visit": None, "kind": "invariant", "message": f"{label}: {message}"})

    again = prog.run(code, record, settings, nonce=2)
    if not again.get("ok") or again["value"] != value:
        fail("the same record gave a different result on a second run; the program must depend on the record only.")
    for vid, entries in (record.get("visits") or {}).items():
        for e in entries if isinstance(entries, list) else []:
            if not isinstance(e, dict) or not e.get("date"):
                continue
            status = e.get("status") or "done"
            if not any(r.get("visit") == vid and r.get("date") == e["date"] and r.get("status") == status
                       for r in value.get("visits") or []):
                fail(f"{vid} was entered as {status} on {e['date']}, but the result does not keep it.")
    latest = _latest_entry(record)
    if latest:
        iid, index, day = latest
        before = copy.deepcopy(record)
        del before["inputs"][iid][index]
        if not before["inputs"][iid]:
            del before["inputs"][iid]
        earlier = prog.run(code, before, settings)
        if earlier.get("ok"):
            after_entries = {(r.get("visit"), r.get("date"), r.get("status")) for r in value.get("visits") or []}
            for r in earlier["value"].get("visits") or []:
                d = ct.parse_day(r.get("date"))
                if d and d < day and r.get("status") in ("done", "planned") \
                        and (r.get("visit"), r.get("date"), r.get("status")) not in after_entries:
                    fail(f"entering {iid} on {day.isoformat()} changed {r.get('visit')} on {r.get('date')}, which comes "
                         "before it: an entry may change only what comes after it.")
    return out


def cited_rules(results: dict[str, Any]) -> set[str]:
    cited: set[str] = set()
    for result in results.values():
        value = result.get("result") or {}
        for e in value.get("visits") or []:
            if isinstance(e, dict):
                cited.update(str(r) for r in e.get("rules") or [])
        if isinstance(value.get("ended"), dict):
            cited.update(str(r) for r in value["ended"].get("rules") or [])
    return cited


def check_all(code: str | None, settings: dict[str, Any], tests: list[dict[str, Any]], names: dict[str, str],
              visit_ids: set[str], rule_ids: set[str]) -> dict[str, Any]:
    """Every usable, not rejected test: failures, invariant failures, results, and the rules the results cite."""
    usable = [t for t in tests if not t.get("unusable") and not t.get("rejected") and not t.get("onHold")]
    problems = prog.source_problems(code)
    if problems:
        return {"passed": 0, "of": len(usable), "failures": [
            {"test": None, "visit": None, "kind": "source", "message": f"The program cannot run: {p}"} for p in problems],
            "results": {}, "cited": set(), "hidden": {"passed": 0, "of": sum(t["hidden"] for t in usable)}}
    failures: list[dict[str, Any]] = []
    results: dict[str, Any] = {}
    passed = hidden_passed = 0
    for test in usable:
        found, value = check_test(code, settings, test, names, visit_ids, rule_ids)  # type: ignore[arg-type]
        if value is not None and not any(f["kind"] in ("crash", "shape") for f in found):
            found += invariants(code, settings, test, value)  # type: ignore[arg-type]
        results[test["id"]] = {"passed": not found, "failures": [f["message"] for f in found], "result": value,
                               "hidden": test["hidden"]}
        failures += found
        passed += not found
        hidden_passed += (not found) and test["hidden"]
    return {"passed": passed, "of": len(usable), "failures": failures, "results": results,
            "cited": cited_rules(results),
            "hidden": {"passed": hidden_passed, "of": sum(t["hidden"] for t in usable)}}


def failure_key(failure: dict[str, Any]) -> str:
    """What a judged failure is remembered by: the test, the visit and the sentence (dates included)."""
    return json.dumps([failure.get("test"), failure.get("visit"), failure.get("message")], ensure_ascii=False)
