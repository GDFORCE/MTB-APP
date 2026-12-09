"""The tests of a protocol's program: written by a separate AI request from the protocol pages alone (it never sees the
rule book or the program), then checked and resolved here, by the program.

A test is a participant's record and what must come out, with the quotations that state it. Before a test is used:
- its quotations must be found on their pages (checked by the run, with one repair call);
- every id it uses must be a visit or input of the rule book (an unknown one is reported: the rule book may lack it);
- every expected date is worked out here from an anchor in the record (``contract.resolve``); the AI never does date
  arithmetic;
- every number it states ("written", or the amounts when nothing is written) must be in its quotations.
A test that fails any of these is kept, marked ``unusable`` with the reasons, and not run.

About a quarter of the usable tests are **hidden**: the program writer never sees them, so passing them shows the
program follows the protocol and not just the tests it was shown. Which ones is fixed by the test's id.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from ..checks import normalize as norm_text
from ..visits.paths import number_in
from . import contract as ct

#: One test in this many is hidden from the program writer.
HIDDEN_ONE_IN = 4


def _strings(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(v) for v in value if v not in (None, "")]
    return [str(value)] if value not in (None, "") else []


def clean(parsed: Any, start: int, source: str) -> list[dict[str, Any]]:
    """The tests of one reply, numbered T001.. from ``start``; the AI's own id is kept as "given"."""
    out = []
    for i, raw in enumerate((parsed or {}).get("tests") or [] if isinstance(parsed, dict) else []):
        if not isinstance(raw, dict):
            continue
        test = dict(raw)
        test["given"] = raw.get("id")
        test["id"] = f"T{start + len(out):03d}"
        test["ev"] = _strings(raw.get("ev"))
        test["source"] = source
        out.append(test)
    return out


def hidden(test_id: str) -> bool:
    return int(hashlib.sha256(test_id.encode("utf-8")).hexdigest(), 16) % HIDDEN_ONE_IN == 0


def _numbers_ok(spec: Any, quotes: str) -> list[str]:
    """Numbers an expectation states must be in the test's quotations: those of "written" when given (the protocol's
    words, e.g. "Day 14" for 13 days after Day 1), else those of the amounts."""
    problems = []
    for expr in spec if isinstance(spec, list) else [spec]:
        if not isinstance(expr, dict):
            continue
        written = expr.get("written")
        values = re.findall(r"\d+(?:\.\d+)?", str(written)) if written else \
            [str(abs(float(v))) for v in (expr.get("add") or {}).values() if isinstance(v, (int, float))]
        for value in values:
            if float(value) and not number_in(quotes, value):
                problems.append(f"{value} ({written or expr.get('add')}) is in none of the test's quotations")
    return problems


def validate(test: dict[str, Any], visit_ids: set[str], input_ids: set[str],
             evidence: dict[str, Any]) -> dict[str, Any]:
    """The test with "resolved" expectations, or marked "unusable" with "problems"."""
    problems: list[str] = []
    unknown: list[str] = []
    record = test.get("record")
    if not isinstance(record, dict):
        return {**test, "unusable": True, "problems": ["the test has no record"]}
    if not ct.parse_day(record.get("asOf")):
        problems.append("the record has no asOf date")
    for iid in (record.get("inputs") or {}):
        if iid not in input_ids:
            unknown.append(iid)
    for vid, entries in (record.get("visits") or {}).items():
        if vid not in visit_ids:
            unknown.append(vid)
        for e in entries if isinstance(entries, list) else []:
            if not isinstance(e, dict) or not ct.parse_day(e.get("date")):
                problems.append(f"record visit {vid} has an entry with no date")
    quotes = " ".join(norm_text(str((evidence.get(e) or {}).get("quote") or "")) for e in test.get("ev") or [])
    if not test.get("ev"):
        problems.append("the test cites no quotation")
    resolved: dict[str, Any] = {}
    for vid, spec in (test.get("expect") or {}).items():
        if vid not in visit_ids:
            unknown.append(vid)
            continue
        if isinstance(spec, str):
            spec = {"status": spec}
        if not isinstance(spec, dict) or spec.get("status") not in ct.EXPECT:
            problems.append(f"{vid}: status must be one of {sorted(ct.EXPECT)}")
            continue
        out: dict[str, Any] = {"status": spec["status"]}
        dates = spec.get("dates") if isinstance(spec.get("dates"), list) else [spec["date"]] if spec.get("date") else []
        out["dates"] = []
        for expr in dates:
            day, why = ct.resolve(expr, record)
            if why:
                problems.append(f"{vid}: {why}")
            out["dates"].append(day)
        for key in ("earliest", "latest"):
            if spec.get(key):
                out[key], why = ct.resolve(spec[key], record)
                if why:
                    problems.append(f"{vid}.{key}: {why}")
        if spec.get("count") is not None:
            try:
                out["count"] = int(spec["count"])
            except (TypeError, ValueError):
                problems.append(f"{vid}: count must be a whole number")
        for key in ("activities", "notActivities"):
            if spec.get(key):
                out[key] = _strings(spec[key])
        if out["status"] == "dated" and not (out["dates"] or out.get("earliest") or out.get("latest")):
            problems.append(f"{vid}: 'dated' needs a date, dates, earliest or latest")
        problems += [f"{vid}: {p}" for p in _numbers_ok(dates + [spec.get(k) for k in ("earliest", "latest")], quotes)]
        resolved[vid] = out
    ended = test.get("ended")
    if isinstance(ended, dict):
        day, why = ct.resolve(ended.get("date"), record) if ended.get("date") else (None, None)
        if why:
            problems.append(f"ended: {why}")
        resolved_ended: Any = {"date": day}
    else:
        resolved_ended = False if ended is False else None  # None: not checked
    if unknown:
        problems.append(f"uses ids the rule book does not have: {', '.join(sorted(set(unknown)))}")
    if not resolved and resolved_ended is None:
        problems.append("the test expects nothing")
    out_test = {**test, "resolved": resolved, "endedExpected": resolved_ended, "hidden": hidden(test["id"])}
    if problems:
        out_test.update({"unusable": True, "problems": problems, "unknownIds": sorted(set(unknown))})
    return out_test


def uncovered_passages(vmap: dict[str, Any], cited: set[str]) -> list[dict[str, Any]]:
    """The rules no test result cites, as protocol passages (the rule's own quotations, never its rule-book wording):
    what the COVER request is asked to write tests for."""
    evidence = vmap.get("evidence") or {}
    out = []
    for rid, rule in sorted((vmap.get("rules") or {}).items()):
        if rule.get("removed") or rid in cited:
            continue
        ev = rule.get("ev") or {}
        ids = [ev.get("primary"), *(ev.get("supporting") or [])] if isinstance(ev, dict) else list(ev)
        quotes = [{"page": evidence[q].get("page"), "quote": evidence[q].get("quote")} for q in ids if q in evidence]
        if quotes:
            out.append({"rule": rid, "passages": quotes})
    return out


def compact(test: dict[str, Any]) -> str:
    """A test as the program writer sees it: id, what it tests, record, what must come out."""
    return json.dumps({"id": test["id"], "about": test.get("about"), "record": test.get("record"),
                       "expect": test.get("expect"), "ended": test.get("ended")}, ensure_ascii=False,
                      separators=(",", ":"))
