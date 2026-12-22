"""Build a revision-locked suite. Supplemental requests can only append missing cases."""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
from pathlib import Path

import branch_coverage
from fileio import write_atomic
from specmethod import expect
from specmethod.reader import ask, instructions, pages, protocol_text, spec_pages
from template_runner import _driver, event_variants, parse_rules

FORMAT = 3   # 3 (2026-12-15): cases from the extraction too, brief gaps reported
FILENAME = "protocol_tests.json"
# Run state kept in the locked file across supplement rounds (2026-12-16): the once-per-run extra round and the protocol
# checker's results. In memory only, a resumed run (and every hand-run restart) asked the extra round again.
KEPT = ("reached_round_done", "protocol_check")
BATCH_SIZE = 18
# One visit assertion can check many rule states at once. Group them together by visit.
RULE_BATCH_SIZE = 96
PARALLEL_BATCHES = 4           # always at least this many test requests at once ...
MAX_PARALLEL_BATCHES = 8       # ... and up to this many when their tokens fit the account's limit (parallel_batches)


def test_model() -> str:
    """Who writes the protocol tests (2026-12-16, owner: template by the strong model, tests cheap but with full
    coverage). BRIEF_TEST_MODEL=cheap (default) | strong. With the cheap writer, every required case its tests leave
    uncovered (no valid test, or its tests set aside) goes once to the strong model (stage spec_expect_strong)."""
    from llm import CHEAP, STRONG
    return STRONG if (os.getenv("BRIEF_TEST_MODEL") or "cheap").strip().lower() == "strong" else CHEAP
_PATH_SECTION = re.compile(r"^#+\s*(?:\d+\.\s*)?All patient paths\b[^\n]*\n(.*?)(?=^#+\s|\Z)", re.S | re.M | re.I)
_PATH = re.compile(r"^\s*(?:(?:[-*]|\d+[.)])\s+)?\**(P\d+)\b[^\n]*", re.M)


def path_lines(brief_md: str) -> dict[str, str]:
    section = _PATH_SECTION.search(brief_md)
    text = section.group(1) if section else brief_md
    return {m.group(1): m.group().strip() for m in _PATH.finditer(text)}


def requirements(brief: dict, brief_md: str) -> dict[str, dict]:
    """Enumerate the brief's paths, decision values, event cases and site data independently of the writer."""
    wanted = {f"path:{pid}": {"path": pid, "scenario": line} for pid, line in path_lines(brief_md).items()}
    if not wanted:
        wanted["path:routine"] = {"scenario": "Routine course with no intercurrent event."}
    for arm in brief.get("arms") or []:
        for n, group in enumerate(arm.get("arms") or [], 1):
            matches = [i["id"] for i in brief.get("inputs") or [] if group in (i.get("choices") or [])]
            case = {"arm": arm["id"], "value": group, "at": arm.get("at_visit"), "needs_trace": True}
            if len(matches) == 1:
                case["record_input"] = {matches[0]: group}
            wanted[f"arm:{arm['id']}:{n}"] = case
    for d in brief.get("decisions") or []:
        driver = _driver(brief, d)
        choices = (driver or {}).get("choices") or []
        options = d.get("values") or choices or [None]
        answers = {str(c).casefold(): c for c in choices}
        if (driver or {}).get("type") == "bool":
            answers.update({"yes": True, "no": False})
        for n, value in enumerate(options, 1):
            case = {"decision": d["id"], "value": value, "scenario": d.get("what"), "needs_trace": True}
            if driver and str(value).casefold() in answers:
                case["record_input"] = {driver["id"]: answers[str(value).casefold()]}
            wanted[f"decision:{d['id']}:{n}"] = case
    inputs = {entry["id"]: entry for entry in brief.get("inputs") or []}
    for event in brief.get("events") or []:
        for n, effect in enumerate(event.get("effects") or [{}], 1):
            wanted[f"event:{event['id']}:{n}"] = {
                "event": event["id"], "scenario": event.get("name"), "trigger": event.get("trigger"),
                "event_inputs": event.get("inputs") or [], "effect": effect,
                "needs_trace": True,
            }
        variants, _ = event_variants([inputs[i] for i in event.get("inputs") or [] if i in inputs])
        for n, answers in enumerate(variants, 1):
            if len(answers) >= 2:
                wanted[f"event_answers:{event['id']}:{n}"] = {
                    "event": event["id"], "event_answers": answers, "scenario": event.get("name")}
    for entry in brief.get("inputs") or []:
        if entry["id"] not in ("actual_visit_dates", "missed_visits"):
            wanted[f"input:{entry['id']}"] = {"input": entry["id"], "scenario": entry.get("note"), "stage": entry.get("stage")}
    wanted.update(branch_coverage.conditions(brief, brief_md))
    return wanted


def extraction_requirements(run: Path) -> dict[str, dict]:
    """Required cases read from the extraction (skeleton visits, every date-changing sweep rule, a new patient), not
    from the brief: a fact the merge lost still gets a test, and that test then shows what the brief is missing
    (PICN parallel hand run 2026-12-15: the brief dropped the screening and start dates and every brief-based case
    went along with it)."""
    def load(name):
        path = run / name
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    sk = load("10_skeleton.json") or {}
    raw = load("30_rules.json")
    rules = raw if isinstance(raw, list) else (raw or {}).get("rules") or []
    visits = [v for v in sk.get("visits") or [] if isinstance(v, dict) and v.get("id")]
    if not visits and not rules:
        return {}
    wanted = {"extracted:new_patient": {
        "source": "extraction", "new_patient": True,
        "scenario": "A patient just added: only what the protocol needs entered when a patient is added (for example "
                    "the screening date or the planned first-dose date), no visit attended, no event. Assert the date "
                    "or window of every visit the protocol times from those entries."}}
    # normal completion of every schedule (2026-12-16, owner): ARENA's brief had no completion case, so no test asked
    # what a subject finishing SSA-P2 without SS4-E gets, and the template's extra ET visit passed 61/61 tests
    schedules = [s for s in sk.get("schedules") or [] if isinstance(s, dict) and s.get("id")] or [{"id": "main"}]
    for s in schedules:
        own = [v["id"] for v in visits if len(schedules) == 1 or v.get("schedule") == s["id"]]
        if not own:
            continue
        wanted[f"extracted:completion:{s['id']}"] = {
            "source": "extraction", "completion": s["id"], "visits": own[-3:],
            "scenario": f"A patient completes the {s.get('name') or s['id']} schedule normally: every visit attended up "
                        "to its last scheduled visit, does not go on to another part of the study, and the site enters "
                        "what it enters at the end (e.g. the last dose date). Assert, from the protocol, the visits that "
                        "follow (follow-up dates and windows) and whether an early-termination visit is done (present "
                        "or absent)."}
    for v in visits:
        if v.get("timing_text"):
            wanted[f"extracted:visit:{v['id']}"] = {
                "source": "extraction", "visit": v["id"], "name": v.get("name"), "timing": v["timing_text"],
                "scenario": f"{v.get('name') or v['id']} is dated as the protocol states: {v['timing_text']}"}
    for i in sk.get("inputs") or []:
        if isinstance(i, dict) and i.get("id"):
            wanted[f"extracted:input:{i['id']}"] = {
                "source": "extraction", "input": i["id"], "asked": i.get("asked"),
                "scenario": f"the site enters {i.get('what')} (asked {i.get('asked')}); show what it changes"}
    for d in sk.get("decisions") or []:
        for a in d.get("answers") or []:
            wanted[f"extracted:answer:{d['id']}:{a['value']}"] = {
                "source": "extraction", "decision_answer": [d["id"], a["value"]],
                "scenario": f"{d['id']} ({d.get('what')}) answered {a['value']}: {a.get('meaning')}"}
    for e in sk.get("events") or []:
        for c in e.get("cases") or []:
            wanted[f"extracted:case:{e['id']}:{c['case']}"] = {
                "source": "extraction", "event_case": [e["id"], c["case"]],
                "scenario": f"{e['id']} {e.get('name')}, case {c['case']}: {c.get('effect')}"}
    for r in rules:
        if isinstance(r, dict) and r.get("rule_id") and r.get("changes_dates") in ("yes", "unknown"):
            wanted[f"extracted:rule:{r['rule_id']}"] = {
                "source": "extraction", "rule_id": r["rule_id"], "kind": r.get("kind"),
                "applies_to": r.get("applies_to") or [], "pages": r.get("pages") or [],
                "scenario": f"WHEN {r.get('when')} -> {r.get('then')}"}
    return wanted


_GAP = re.compile(r"^unknown (?:input|visit|input location) |is not an input in the brief|event absent from the brief"
                  r"|does not carry the input .* in the brief")
# suites locked before 2026-12-16 gave one combined reason for an event's unknown input as well as the gap itself
_LEGACY_EVENT = re.compile(r" has an invalid date or input value$")


def brief_gaps(set_aside: list[dict], pg: dict) -> list[dict]:
    """Tests set aside only because they need an input, visit or event the brief does not have, quoting the protocol:
    the brief is missing something the protocol needs ("fix the brief, not the code"). Always listed, whatever case
    the test was written for (2026-12-16: NCT05686928's re-challenge test was set aside for rechallenge_patch_date
    and also for the event entry carrying it, so it never reached brief_gaps)."""
    gaps = []
    for t in set_aside:
        # "no matching required case" only follows from the record problem itself
        why = [w for w in t.get("set_aside") or [] if isinstance(w, str) and w != "no matching required case"]
        claims = [c for c in t.get("covers") or [] if isinstance(c, str)]
        missing = [w for w in why if _GAP.search(w)]
        if missing:
            why = [w for w in why if not _LEGACY_EVENT.search(w)]
        if not missing or len(missing) != len(why) or expect.source_problems(t, pg):
            continue
        gaps.append({"needs": sorted(set(missing)), "cases": claims, "story": t.get("story"),
                     "page": t.get("page"), "quote": t.get("quote")})
    return gaps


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
                if not _iso(event.get("date")):
                    why.append(f"{event['id']} has an invalid date")
                for field, answer in event.items():
                    if field in ("id", "date"):
                        continue
                    if field not in inputs:          # a brief gap, named like a top-level unknown input
                        why.append(f"{field} is not an input in the brief")
                    elif field not in events[event["id"]]:
                        why.append(f"{event['id']} does not carry the input {field} in the brief")
                    elif not _input_value(inputs[field], answer):
                        why.append(f"{event['id']} has an invalid value for {field}")
        elif key == "horizon_days":
            if type(value) is not int or value < 0:
                why.append("horizon_days must be a nonnegative integer")
        elif key not in inputs:
            why.append(f"{key} is not an input in the brief")
        elif not _input_value(inputs[key], value):
            why.append(f"{key} is not a usable input value from the brief")
    return why


def record_contradictions(t: dict) -> list[str]:
    """An expected status its own record rules out (free, before any checker call; CG03 2026-12-16: a test expected
    CYC_D1#2 cancelled while its record gave CYC_D1#2 as attended, and failed every fix round)."""
    rec = t.get("record") if isinstance(t.get("record"), dict) else {}
    done = rec.get("actual_visit_dates") if isinstance(rec.get("actual_visit_dates"), dict) else {}
    missed = rec.get("missed_visits") if isinstance(rec.get("missed_visits"), dict) else {}
    out = []
    for e in t.get("expect") or []:
        if not isinstance(e, dict) or not isinstance(e.get("visit"), str) or not e.get("status"):
            continue
        n = e.get("n") if isinstance(e.get("n"), int) else 1
        key = e["visit"] if n == 1 else f"{e['visit']}#{n}"
        if key in done and e["status"] not in ("done",):
            out.append(f"expects {key} {e['status']} but the record gives it as attended on {done[key]}")
        elif key in missed and e["status"] not in ("missed",):
            out.append(f"expects {key} {e['status']} but the record gives it as missed")
    return out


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
        problems = _record_problems(t["record"], P)
        covered = [] if problems else [key for key in claims if key in batch and branch_coverage.matches_record(t, batch[key])]
        if not any(e.get("input") or e.get("conditions") or e.get("status")
                   or any(e.get(k) is not None for k in ("present", "count", "date", "dates", "earliest", "latest"))
                   for e in t["expect"]):
            problems.append("no concrete expected result")
        if not _iso(t.get("today")):
            problems.append("no valid as-of date")
        problems += record_contradictions(t)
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


def snapshot(brief: dict, brief_md: str, pg: dict, version: int = FORMAT) -> str:
    raw = json.dumps([version, brief, brief_md, pg], ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def save(run: Path, doc: dict) -> dict:
    """Write the locked suite back after code changed its run state (flags, checker results, set-aside tests)."""
    (run / "template").mkdir(parents=True, exist_ok=True)
    write_atomic(run / "template" / FILENAME, json.dumps(doc, ensure_ascii=False, indent=1))
    return doc


def plan() -> str:
    """BRIEF_TEST_PLAN (2026-12-16, owner: cut the test cost, keep every case covered). `situations` (default): the
    required cases are grouped by what they are about (one event, one decision, one input, one visit, the paths) and a
    group is never split across requests, so one test can cover the brief's, the extraction's and the input's names for
    the same case; the rule-state round is not asked (part 1 already checks every rule acts and is shown at its visits);
    a dispute whose quote is on its page takes the test out of the failures. `cases`: the earlier 18-case batches.
    CG03 hand run: 299 tests over 116 different situations, the same story written up to 12 times."""
    return "cases" if (os.getenv("BRIEF_TEST_PLAN") or "situations").strip().lower() in ("cases", "old") else "situations"


SITUATION_BATCH = 48          # case keys per request in the situations plan (a group is never split)
SITUATION_TEXT = (
    "# HOW TO COVER THIS BATCH\nThe cases are grouped by situation: every key in one group is about the same event, "
    "decision, input, visit or the patient paths, named by the brief, the extraction or the input. Write the FEWEST "
    "tests that cover every key of a group: one test lists in `covers` every key it verifies (for example the brief's "
    "event case, the extraction's name for the same case, its date input and the extracted rule). A test may also list keys of "
    "other situations it verifies (the patient path it follows, a decision it answers): another batch then needs no "
    "test of its own for them. Write another test only for a different case or answer, never the same story again. For every event case that changes dates, place "
    "the event BETWEEN two scheduled visits with the next one not yet attended (not on a visit day): that is where a "
    "schedule goes wrong. Make every expected status agree with the record: a visit in actual_visit_dates was "
    "attended and cannot be expected cancelled, missed or planned.\n")


def _owner(key: str, case: dict, brief: dict) -> str:
    """What a required case is about: the event, decision or input it belongs to, else its visit, else the paths."""
    events = {e["id"]: set(e.get("inputs") or []) for e in brief.get("events") or []}
    decisions = {d["id"] for d in brief.get("decisions") or []}
    drivers = {}
    for d in brief.get("decisions") or []:
        driver = _driver(brief, d)
        if driver:
            drivers[driver["id"]] = d["id"]

    def of_input(iid):
        for eid, ins in events.items():
            if iid in ins:
                return f"event:{eid}"
        return f"decision:{drivers[iid]}" if iid in drivers else f"input:{iid}"

    kind = key.split(":")[0]
    if kind == "path":
        return "paths"
    if kind in ("decision", "event", "event_answers"):
        return f"{kind.replace('_answers', '')}:{key.split(':')[1]}"
    if kind == "arm":
        rec = case.get("record_input") or {}
        return of_input(next(iter(rec))) if rec else f"arm:{key.split(':')[1]}"
    if kind == "input":
        return of_input(key.split(":", 1)[1])
    if kind == "extracted":
        sub = key.split(":")[1]
        if sub == "answer":
            did = key.split(":")[2]
            return f"decision:{did}" if did in decisions else f"xdecision:{did}"
        if sub == "case":
            eid = key.split(":")[2]
            return f"event:{eid}"
        if sub == "input":
            return of_input(key.split(":", 2)[2])
        if sub == "visit":
            return "visit:" + key.split(":", 2)[2]
        if sub == "completion":
            return "completion:" + key.split(":", 2)[2]
        if sub == "rule":
            ids = [i for i in case.get("applies_to") or [] if isinstance(i, str)]
            for i in ids:
                if i in events:
                    return f"event:{i}"
            for i in ids:
                if i in decisions:
                    return f"decision:{i}"
            return f"visit:{ids[0]}" if ids else "rules"
        return "new_patient"
    if kind == "rule":
        return "rule:" + ",".join(case.get("visits") or [])
    return kind


def situation_batches(cases: dict, brief: dict, size: int = SITUATION_BATCH) -> list[list]:
    """Cases grouped by situation (`_owner`), groups packed whole into requests of about `size` keys."""
    groups: dict[str, list] = {}
    for k, v in cases.items():
        groups.setdefault(_owner(k, v, brief), []).append((k, v))
    out, cur = [], []
    for name in sorted(groups, key=lambda g: (g.split(":")[0], g)):
        entries = groups[name]
        if cur and len(cur) + len(entries) > size:
            out.append(cur)
            cur = []
        cur.extend(entries)
    if cur:
        out.append(cur)
    return out


def situations(cases: dict, brief: dict) -> dict[str, list[str]]:
    groups: dict[str, list[str]] = {}
    for k, v in cases.items():
        groups.setdefault(_owner(k, v, brief), []).append(k)
    return groups


def batches(cases: dict) -> list[list]:
    if len(cases) <= BATCH_SIZE:
        return [list(cases.items())] if cases else []
    ordinary = [(k, v) for k, v in cases.items() if "rule" not in v]
    states = sorted(((k, v) for k, v in cases.items() if "rule" in v),
                    key=lambda item: (item[1]["visits"], item[1]["state"]))
    return [entries[i:i+size] for entries, size in ((ordinary, BATCH_SIZE), (states, RULE_BATCH_SIZE))
            for i in range(0, len(entries), size)]


def parallel_batches(prefix: str) -> int:
    """4 to 8 test requests at once (2026-12-22). Each carries the whole protocol, so the number is what fits in 80% of
    the account's tokens per minute: BRIEF_TPM, default 1,000,000 (OpenAI's Build tier; Launch has 4,000,000)."""
    from template_writer import tokens
    try:
        per_minute = int(os.getenv("BRIEF_TPM", "1000000"))
    except ValueError:
        per_minute = 1_000_000
    fits = int(per_minute * 0.8 / max(1, tokens(prefix)))
    return max(PARALLEL_BATCHES, min(MAX_PARALLEL_BATCHES, fits))


async def write(run: Path, llm, brief: dict, brief_md: str, P: dict,
                *, supplement: dict | None = None, previous: dict | None = None) -> dict:
    from template_writer import cited_pages

    out = run / "template"
    pg = pages(run)
    fingerprint = snapshot(brief, brief_md, pg)
    locked = out / FILENAME
    if previous is not None:
        if previous["source"] != fingerprint or _read(locked) != previous:
            raise ValueError("The reviewed brief or locked suite changed during test generation")
        old = previous
    else:
        if locked.exists():
            doc = _read(locked)
            if doc.get("source") == fingerprint and doc.get("format") == FORMAT:
                return doc
        old = {"tests": [], "set_aside": [],
               "requirements": {**requirements(brief, brief_md), **extraction_requirements(run)}}
    wanted = {**old["requirements"], **(supplement or {})}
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
        + "\n\n# NUMBERED CONDITIONS\n" + "\n".join(f"{sid} [{', '.join(r['ids'])}] {r['text']}" for sid, r in rules.items())
        + "\n\n# BRIEF IDS\n" + expect.ids_text(P)
    )
    # First use the path and decision tests to verify as many conditions as possible.
    # Only ask for individual rule states that still lack evidence AFTER execution.
    todo_cases = supplement if supplement is not None else {
        k: v for k, v in wanted.items() if not k.startswith(("rule:", "event_answers:"))}
    grouped = plan() == "situations"
    requests = situation_batches(todo_cases, brief) if grouped else batches(todo_cases)
    partial = out / "protocol_test_batches"
    partial.mkdir(parents=True, exist_ok=True)
    limit = asyncio.Semaphore(parallel_batches(prefix))

    writer = test_model()

    async def batch(n: int, entries: list[tuple[str, dict]], model: str = writer, stage: str = "spec_expect") -> dict:
        key = hashlib.sha256(json.dumps([fingerprint, len(old["tests"]), entries, old.get("round", 0)]
                                        + ([model] if stage != "spec_expect" else []),
                                        sort_keys=True).encode()).hexdigest()
        path = partial / f"{key}.json"
        if path.exists():
            return _read(path)
        async with limit:
            todo = dict(entries)
            groups = situations(todo, brief) if grouped else {}
            payload = (
                (SITUATION_TEXT + "# SITUATIONS (group: its case keys)\n"
                 + "\n".join(f"- {g}: {', '.join(keys)}" for g, keys in groups.items()) + "\n\n" if grouped else "")
                + ("# MISSING CASES ONLY\nThese cases still lack verified execution. Check the trigger, stage and "
                 "distinguishing assertions. Write new patients only for the listed gaps.\n" if previous else "")
                + "# REQUIRED CASES FOR THIS BATCH\nCover every case below with at least one executable test. "
                "Use the original case keys in covers. Skip an unresolved expectation rather than guess.\n"
                + json.dumps(todo, ensure_ascii=False, indent=1)
            )
            reply = await ask(llm, stage, prefix, payload, model=model)
            tests, set_aside = _valid_tests(reply, {**wanted, **todo} if grouped else todo, P, pg, f"B{n}.")
        doc = {"tests": tests, "set_aside": set_aside}
        write_atomic(path, json.dumps(doc, ensure_ascii=False))
        return doc

    parts = await asyncio.gather(*(batch(n, entries) for n, entries in enumerate(requests, 1)))
    # full coverage at the cheap price: what the cheap writer left uncovered goes once to the strong model
    from llm import STRONG
    if writer != STRONG:
        covered = {k for t in old["tests"] for k in t.get("covers") or []}
        covered |= {k for part in parts for t in part["tests"] for k in t.get("covers") or []}
        left = {k: v for k, v in todo_cases.items() if k not in covered}
        if left:
            again = situation_batches(left, brief) if grouped else batches(left)
            parts += await asyncio.gather(*(batch(len(requests) + n, entries, STRONG, "spec_expect_strong")
                                            for n, entries in enumerate(again, 1)))
            requests = requests + again
    tests = list(old["tests"])
    # Keep IDs and expectations stable across every repair. Do not charge another execution
    # for an identical patient, assertion set and coverage claim returned by a retry.
    def signature(test):
        return json.dumps([test[k] for k in ("record", "today", "expect", "covers")], sort_keys=True)
    seen = {signature(t) for t in tests}
    # ids never reused: the protocol checker may have moved earlier tests to set_aside
    used = [int(m.group(1)) for t in [*tests, *old["set_aside"]] if isinstance(t, dict)
            for m in [re.fullmatch(r"T(\d+)", str(t.get("id") or ""))] if m]
    nxt = max(used, default=0)
    for part in parts:
        for test in part["tests"]:
            key = signature(test)
            if key not in seen:
                nxt += 1
                tests.append({**test, "id": f"T{nxt}"})
                seen.add(key)
    doc = {
        "format": FORMAT, "source": fingerprint, "locked": True,
        "requirements": wanted,
        "batches_per_round": [*old.get("batches_per_round", []), len(requests)],
        "round": old.get("round", 0) + 1,
        "tests": tests, "set_aside": old["set_aside"] + [t for p in parts for t in p["set_aside"]],
    }
    for key in KEPT:                   # run state saved in the locked file (resumes never repeat a round)
        if key in old:
            doc[key] = old[key]
    doc["brief_gaps"] = brief_gaps(doc["set_aside"], pg) + list((doc.get("protocol_check") or {}).get("brief_gaps") or [])
    write_atomic(locked, json.dumps(doc, ensure_ascii=False, indent=1))
    return doc
