"""Lock patient-test data from the reviewed brief before generating any schedule code."""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
from pathlib import Path

from fileio import write_atomic
from specmethod import expect
from specmethod.reader import ask, instructions, pages, protocol_text, spec_pages
from template_runner import _driver, parse_rules

FORMAT = 1
FILENAME = "protocol_tests.json"
BATCH_SIZE = 18
PARALLEL_BATCHES = 4
_PATH_SECTION = re.compile(r"^#+\s*(?:\d+\.\s*)?All patient paths\b[^\n]*\n(.*?)(?=^#+\s|\Z)", re.S | re.M | re.I)
_PATH = re.compile(r"^\s*(?:(?:[-*]|\d+[.)])\s+)?\**(P\d+)\b[^\n]*", re.M)


def path_lines(brief_md: str) -> dict[str, str]:
    section = _PATH_SECTION.search(brief_md)
    text = section.group(1) if section else brief_md
    return {m.group(1): m.group().strip() for m in _PATH.finditer(text)}


def requirements(brief: dict, brief_md: str) -> dict[str, dict]:
    """Enumerate the brief's paths, decision values, event cases and site data independently of the writer."""
    wanted = {f"path:{pid}": {"scenario": line} for pid, line in path_lines(brief_md).items()}
    if not wanted:
        wanted["path:routine"] = {"scenario": "Routine course with no intercurrent event."}
    for d in brief.get("decisions") or []:
        driver = _driver(brief, d)
        options = (driver or {}).get("choices") or d.get("values") or [None]
        for n, value in enumerate(options, 1):
            case = {"decision": d["id"], "value": value, "scenario": d.get("what")}
            if driver:
                case["record_input"] = {driver["id"]: value}
            wanted[f"decision:{d['id']}:{n}"] = case
    for event in brief.get("events") or []:
        for n, effect in enumerate(event.get("effects") or [{}], 1):
            wanted[f"event:{event['id']}:{n}"] = {
                "event": event["id"], "scenario": event.get("name"), "trigger": event.get("trigger"),
                "event_inputs": event.get("inputs") or [], "effect": effect,
            }
    for entry in brief.get("inputs") or []:
        if entry["id"] not in ("actual_visit_dates", "missed_visits"):
            wanted[f"input:{entry['id']}"] = {"input": entry["id"], "scenario": entry.get("note"), "stage": entry.get("stage")}
    return wanted


def _qualifies(test: dict, case: dict) -> bool:
    record = test["record"]
    assertions = test["expect"]
    for key, value in (case.get("record_input") or {}).items():
        if key not in record or type(record[key]) is not type(value) or record[key] != value:
            return False
    if eid := case.get("event"):
        events = record.get("events") or []
        event_inputs = case.get("event_inputs") or []
        entered = isinstance(events, list) and any(isinstance(e, dict) and e.get("id") == eid for e in events)
        derived = any(key in ("actual_visit_dates", "missed_visits") and record.get(key) for key in event_inputs)
        return entered or derived
    if iid := case.get("input"):
        return iid in record or any(e.get("input") == iid for e in assertions)
    return True


def _iso(value) -> bool:
    return isinstance(value, str) and len(value) == 10 and expect.resolve_date(value, {})[1] is None


def _input_value(spec: dict, value) -> bool:
    kind = spec.get("type")
    if kind == "date":
        return _iso(value)
    if kind == "bool":
        return type(value) is bool
    if kind == "choice":
        return isinstance(value, str) and value in (spec.get("choices") or [])
    if kind == "number":
        return type(value) in (float, int)
    if kind == "text":
        return isinstance(value, str)
    if kind == "map":
        return isinstance(value, dict)
    return True


def _record_problems(record: dict, P: dict) -> list[str]:
    inputs = {i["id"]: i for i in P["inputs"]}
    visits = {v["id"] for v in P["visits"]}
    events = {e["id"]: set(e.get("inputs") or []) for e in P["events"]}
    why = []
    for key, value in record.items():
        if key in ("actual_visit_dates", "missed_visits"):
            if not isinstance(value, dict) or any(
                v.split("#")[0] not in visits or not _iso(day) for v, day in value.items()
            ):
                why.append(f"{key} must contain dates for visits from the brief")
        elif key == "events":
            if not isinstance(value, list):
                why.append("events must be a list of entered events")
                continue
            for event in value:
                if not isinstance(event, dict) or not isinstance(event.get("id"), str) or event["id"] not in events:
                    why.append("record uses an event absent from the brief")
                    continue
                if not _iso(event.get("date")) or any(
                    field not in events[event["id"]] or field not in inputs or not _input_value(inputs[field], answer)
                    for field, answer in event.items() if field not in ("id", "date")
                ):
                    why.append(f"{event['id']} has an invalid date or input value")
        elif key == "horizon_days":
            if type(value) is not int or value < 0:
                why.append("horizon_days must be a nonnegative integer")
        elif key not in inputs or not _input_value(inputs[key], value):
            why.append(f"{key} is not a usable input value from the brief")
    return why


def _valid_tests(reply: dict, batch: dict, P: dict, pg: dict, prefix: str) -> tuple[list[dict], list[dict]]:
    raw = reply.get("tests")
    if not isinstance(raw, list):
        return [], [{"set_aside": ["the answer has no test list"]}]
    raw = [{**t, "id": f"{prefix}{n}"} if isinstance(t, dict) else t for n, t in enumerate(raw, 1)]
    accepted, rejected = expect.validate(raw, P, pg)
    valid = []
    for t in accepted:
        claims = t.get("covers")
        claims = list(dict.fromkeys(key for key in claims if isinstance(key, str))) if isinstance(claims, list) else []
        covered = [key for key in claims if key in batch and _qualifies(t, batch[key])]
        problems = _record_problems(t["record"], P)
        if not _iso(t.get("today")):
            problems.append("no valid as-of date")
        if not covered:
            problems.append("no matching required case")
        if any(isinstance(value, str)
               for e in t["expect"] for value in (e.get("date"), e.get("earliest"), e.get("latest"), *e.get("dates", []))):
            problems.append("expected dates must use arithmetic from the synthetic patient record")
        if problems:
            rejected.append({**t, "set_aside": problems})
            continue
        valid.append({**t, "covers": covered})
    return valid, rejected


def snapshot(brief: dict, brief_md: str, pg: dict) -> str:
    raw = json.dumps([FORMAT, brief, brief_md, pg], ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


async def write(run: Path, llm, brief: dict, brief_md: str, P: dict) -> dict:
    from template_writer import cited_pages

    out = run / "template"
    pg = pages(run)
    fingerprint = snapshot(brief, brief_md, pg)
    locked = out / FILENAME
    if locked.exists():
        doc = _read(locked)
        if doc.get("source") == fingerprint and doc.get("format") == FORMAT:
            return doc
    wanted = requirements(brief, brief_md)
    if not pg:
        raise ValueError("The protocol test suite needs the source protocol pages")
    text, sent = spec_pages(pg)
    if sent != "every page":
        cited = set(cited_pages(brief))
        supplemental = {n for n in cited if n in {int(k) for k in pg} and f"=== PAGE {n} ===" not in text}
        if supplemental:
            text += "\n\n# ADDITIONAL PAGES CITED IN THE REVIEWED BRIEF\n" + protocol_text(pg, supplemental)
    rules = parse_rules(brief_md)
    P = {**P, "rules": rules}
    prefix = (
        instructions("expect") + "\n\n" + instructions("protocol_tests")
        + f"\n\n# SOURCE PROTOCOL ({sent})\n{text}"
        + "\n\n# REVIEWED PROTOCOL BRIEF (records, data, conditions and reviewer answers)\n"
        + json.dumps(brief, ensure_ascii=False, separators=(",", ":"))
        + "\n\n# NUMBERED CONDITIONS\n" + "\n".join(f"{sid} {r['text']}" for sid, r in rules.items())
    )
    batches = list(wanted.items())
    partial = out / "protocol_test_batches"
    partial.mkdir(parents=True, exist_ok=True)
    limit = asyncio.Semaphore(PARALLEL_BATCHES)

    async def batch(n: int, entries: list[tuple[str, dict]]) -> dict:
        path = partial / f"{fingerprint[:20]}-{n}.json"
        if path.exists():
            return _read(path)
        todo = dict(entries)
        tests, set_aside = [], []
        async with limit:
            for retry in range(2):
                payload = (
                    f"# BRIEF IDS\n{expect.ids_text(P)}\n\n"
                    "# REQUIRED CASES FOR THIS BATCH\nCover every case below with at least one executable test. "
                    "Use the original case keys in covers. Skip an unresolved expectation rather than guess.\n"
                    + json.dumps(todo, ensure_ascii=False, indent=1)
                )
                reply = await ask(llm, "spec_expect", prefix, payload)
                ok, bad = _valid_tests(reply, todo, P, pg, f"B{n}.{retry + 1}.")
                tests.extend(ok)
                set_aside.extend(bad)
                supplied = {key for t in ok for key in t["covers"]}
                todo = {key: case for key, case in todo.items() if key not in supplied}
                if not todo:
                    break
        doc = {"tests": tests, "set_aside": set_aside}
        write_atomic(path, json.dumps(doc, ensure_ascii=False))
        return doc

    parts = await asyncio.gather(*(batch(n // BATCH_SIZE + 1, batches[n:n + BATCH_SIZE])
                                   for n in range(0, len(batches), BATCH_SIZE)))
    tests = [{**test, "id": f"T{n}"} for n, test in enumerate((t for p in parts for t in p["tests"]), 1)]
    covered = {key for t in tests for key in t["covers"]}
    doc = {
        "format": FORMAT, "source": fingerprint, "locked": True,
        "requirements": wanted, "missing": [key for key in wanted if key not in covered],
        "tests": tests, "set_aside": [t for p in parts for t in p["set_aside"]],
    }
    write_atomic(locked, json.dumps(doc, ensure_ascii=False, indent=1))
    return doc
