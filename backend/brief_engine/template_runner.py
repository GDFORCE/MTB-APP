"""Runs a trial's AI-written template (schedule.py) safely: the check that decides whether it may be used, and one
patient's dates. Always started as its own process by the app (``python -I template_runner.py ...``), with a time
limit, so a slow or broken template can never stop the server.

    python -I template_runner.py check <schedule.py> <brief.md> <brief.json> [<protocol_pages.json>]
                                                                                      -> check report (exit 0 = passed)
    python -I template_runner.py run   <schedule.py>   < {"inputs": {...}, "today": "YYYY-MM-DD"}   -> JSON result

Safeguards (the same approach as app/flowmap/sandbox.py):
- ``validate`` reads the source before anything runs: imports only from ALLOWED_MODULES; no open/eval/exec/compile/
  __import__/globals/input and similar; no dunder attributes (``x.__class__``...); at most MAX_SOURCE characters.
- The code runs with a restricted ``__import__`` that refuses every other module, in a separate isolated process
  (``-I``), JSON in and JSON out, under the caller's time limit.
- Stated plainly: a Python-level sandbox is a strong safeguard, not a proof; memory is not capped on Windows. In
  production run the same command inside an OS-level sandbox (a container with no network) as well.
"""
from __future__ import annotations

import ast
import builtins
import importlib.util
import itertools
import json
import math
import re
import sys
from datetime import date, datetime
from pathlib import Path


def _sibling(name: str):
    """A module next to this file, loaded by path: the app runs this file with ``python -I``, which leaves its own
    folder off sys.path."""
    spec = importlib.util.spec_from_file_location(f"brief_{name}", Path(__file__).with_name(f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


quotes = _sibling("quotes")                              # the one quote check (quotes.on_page)
enrolment_dates = _sibling("anchor").enrolment_dates     # the protocol's own gaps between the enrolment dates

MAX_SOURCE = 400_000
ALLOWED_MODULES = {"__future__", "datetime", "calendar", "math", "json", "re", "typing", "collections", "dataclasses",
                   "enum", "functools", "itertools", "copy", "decimal", "operator", "string"}
FORBIDDEN_NAMES = {"open", "eval", "exec", "compile", "__import__", "globals", "locals", "vars", "input", "breakpoint",
                   "exit", "quit", "help", "memoryview", "setattr", "delattr", "__builtins__", "__loader__", "__spec__"}
ALLOWED_DUNDERS = {"__init__", "__name__", "__post_init__", "__eq__", "__lt__", "__le__", "__gt__", "__ge__",
                   "__hash__", "__repr__", "__str__", "__iter__", "__len__", "__contains__", "__getitem__", "__dict__"}
CHECK_ANCHOR = date(2027, 1, 4)


def validate(code: object) -> list[str]:
    """Problems that stop a template from being run at all (empty list = it may run)."""
    if not isinstance(code, str) or not code.strip():
        return ["the template is empty"]
    if len(code) > MAX_SOURCE:
        return [f"the template is longer than {MAX_SOURCE} characters"]
    try:
        tree = ast.parse(code)
    except SyntaxError as error:
        return [f"syntax error on line {error.lineno}: {error.msg}"]
    problems: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods = [a.name.split(".")[0] for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            mods = [(node.module or "").split(".")[0]] if node.level == 0 else ["(relative import)"]
        else:
            mods = []
        problems += [f"line {node.lineno}: import of {m} is not allowed" for m in mods if m not in ALLOWED_MODULES]
        if isinstance(node, ast.Name) and node.id in FORBIDDEN_NAMES:
            problems.append(f"line {node.lineno}: {node.id} is not allowed")
        if isinstance(node, ast.Attribute) and node.attr.startswith("__") and node.attr not in ALLOWED_DUNDERS:
            problems.append(f"line {node.lineno}: attribute {node.attr} is not allowed")
        if isinstance(node, ast.Global):       # module state shared between patients; nonlocal (closures) is fine
            problems.append(f"line {node.lineno}: global is not allowed")
    if not any(isinstance(n, ast.FunctionDef) and n.name == "generate_schedule" for n in tree.body):
        problems.append("no top-level generate_schedule(inputs, today) function")
    return problems[:30]


def _safe_import(name, globals=None, locals=None, fromlist=(), level=0):  # noqa: A002 - builtins signature
    if level != 0 or name.split(".")[0] not in ALLOWED_MODULES:
        raise ImportError(f"import of {name} is not allowed in a template")
    return builtins.__import__(name, globals, locals, fromlist, level)


def load(code: str, name: str = "template"):
    """The template as a module object, executed with the restricted import (call ``validate`` first)."""
    safe = {k: v for k, v in vars(builtins).items() if k not in FORBIDDEN_NAMES}
    safe["__import__"] = _safe_import
    spec = importlib.util.spec_from_loader(name, loader=None)
    module = importlib.util.module_from_spec(spec)
    module.__dict__["__builtins__"] = safe
    sys.modules[name] = module                  # dataclasses look the module up by name
    exec(compile(code, f"<{name}>", "exec"), module.__dict__)  # noqa: S102 - validated, isolated process
    return module


def _plain(value):
    """JSON-safe copy of a template's answer (dates as YYYY-MM-DD)."""
    if isinstance(value, (datetime, date)):
        return value.isoformat()[:10] if not isinstance(value, datetime) else value.isoformat()
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_plain(v) for v in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def run(code: str, inputs: dict, today: str) -> dict:
    problems = validate(code)
    if problems:
        return {"ok": False, "error": "the template was refused: " + "; ".join(problems)}
    try:
        module = load(code)
        value = module.generate_schedule(inputs, today)
    except NotImplementedError as error:
        return {"ok": False, "error": f"the brief does not say what happens here: {error}", "silent": True}
    except Exception as error:  # noqa: BLE001 - reported to the caller, never raised
        return {"ok": False, "error": f"{type(error).__name__}: {error}"}
    if not isinstance(value, dict):
        return {"ok": False, "error": "generate_schedule did not return a dict"}
    return {"ok": True, "value": _plain(value)}


def _expected_dates(brief: dict) -> dict:
    """codegen/check_coverage.py's own date expectation (one source of truth)."""
    path = Path(__file__).parent / "codegen" / "check_coverage.py"
    spec = importlib.util.spec_from_file_location("check_coverage_ref", path)
    ref = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ref)
    return ref.expected_dates(brief, CHECK_ANCHOR)


_RULE_LINE = re.compile(r"^\s*S(\d+)\s*\[([^\]]*)\]\s*(.*)$", re.M)
ACTING = {"met", "always"}          # a visit condition in one of these states is the rule taking effect
CONDITION_STATES = {"met", "not_met", "waiting", "always"}


def parse_rules(brief_md: str) -> dict[str, dict]:
    """The brief's S-rules: {"S12": {"ids": ["V2", "D5"], "text": "WHEN ... -> ..."}} (text without inputs/source)."""
    out = {}
    for n, ids, rest in _RULE_LINE.findall(brief_md or ""):
        ids = re.sub(r"\s*[-–]\s*", "-", ids)                # "V4 – V7" stays one range token
        out[f"S{n}"] = {"ids": [t for t in re.split(r"[,\s]+", ids) if t], "text": rest.split(" | ")[0].strip()}
    return out


def rule_visits(rules: dict[str, dict], brief: dict) -> dict[str, list[str]]:
    """Which visits each rule concerns: the visit ids in its brackets (``V4-V7`` ranges expanded) and the visit at which
    each decision it names is asked. A rule naming only events or study-level items concerns no single visit."""
    visit_ids = [str(v.get("id")) for v in brief.get("visits") or [] if v.get("id")]
    known = set(visit_ids)
    decided_at = {str(d.get("id")): str(d.get("at")) for d in brief.get("decisions") or [] if d.get("at")}
    number = {v: int(m.group(1)) for v in visit_ids if (m := re.fullmatch(r"V(\d+)", v))}
    out: dict[str, list[str]] = {}
    for sid, rule in rules.items():
        found: list[str] = []
        for token in rule["ids"]:
            span = re.fullmatch(r"V(\d+)\s*[-–]\s*V?(\d+)", token)
            if span:
                lo, hi = int(span.group(1)), int(span.group(2))
                found += [v for v, k in number.items() if lo <= k <= hi]
            elif token in known:
                found.append(token)
            elif decided_at.get(token) in known:
                found.append(decided_at[token])
        out[sid] = list(dict.fromkeys(found))
    return out


def _sid(value) -> str | None:
    m = re.fullmatch(r"S?(\d+)", str(value or "").strip())
    return f"S{m.group(1)}" if m else None


def _ids(value) -> list[str]:
    values = value if isinstance(value, (list, tuple, set)) else [value]
    return [s for s in (_sid(v) for v in values) if s]


def _visit_of(entry: dict) -> str:
    return str(entry.get("visit") or str(entry.get("id") or "").split("#")[0])


def acting_rules(out: dict) -> set[str]:
    """The rules a template's answer shows taking effect: on a visit (``rules``, or a condition met/always), in a flag,
    a pending input or the end of participation."""
    got: set[str] = set()
    for e in out.get("visits") or []:
        if not isinstance(e, dict):
            continue
        got.update(_ids(e.get("rules") or []))
        for c in e.get("conditions") or []:
            if isinstance(c, dict) and c.get("state") in ACTING:
                got.update(_ids(c.get("rule")))
    for key in ("flags", "pending_inputs"):
        for f in out.get(key) or []:
            if isinstance(f, dict):
                got.update(_ids(f.get("rule")))
    ended = out.get("ended")
    if isinstance(ended, dict):
        got.update(_ids(ended.get("rule")) + _ids(ended.get("rules") or []))
    return got


def unshown_conditions(out: dict, by_visit: dict[str, list[str]]) -> dict[str, set[str]]:
    """{rule: visits} where a visit row of the answer does not report the state of a rule that concerns that visit."""
    wanted: dict[str, list[str]] = {}
    for sid, visits in by_visit.items():
        for v in visits:
            wanted.setdefault(v, []).append(sid)
    gaps: dict[str, set[str]] = {}
    for e in out.get("visits") or []:
        if not isinstance(e, dict):
            continue
        visit = _visit_of(e)
        shown = {s for c in e.get("conditions") or [] if isinstance(c, dict) and c.get("state") in CONDITION_STATES
                 for s in _ids(c.get("rule"))}
        for sid in wanted.get(visit, []):
            if sid not in shown:
                gaps.setdefault(sid, set()).add(visit)
    return gaps


def check_rules(m, brief_md: str, brief: dict) -> tuple[bool, list[str], dict]:
    """Every rule of the protocol represented, not just mentioned in a comment:
    - ACTS: each S-rule takes effect in the answer for at least one example patient (PATH_EXAMPLES, or its own
      RULE_EXAMPLES["S<n>"] patient, where it must act). SKIPPED does not count: a skipped rule is an unimplemented one.
    - SHOWN: in every example answer, every visit row reports the state (met / not_met / waiting / always) of every
      rule that concerns that visit, so all the conditions at a visit are visible on it.
    Returns (passed, report lines, {"total", "acting", "notActing", "unshown"})."""
    rules = parse_rules(brief_md)
    by_visit = rule_visits(rules, brief)
    examples = dict(getattr(m, "PATH_EXAMPLES", {}) or {})
    own = getattr(m, "RULE_EXAMPLES", {}) or {}
    lines: list[str] = []
    acting: set[str] = set()
    unshown: dict[str, set[str]] = {}
    fail = False

    def answer(label: str, inp) -> dict | None:
        nonlocal fail
        if not isinstance(inp, dict):
            lines.append(f"  {label} BAD: the example must be a dict of inputs with 'today'")
            fail = True
            return None
        try:
            out = m.generate_schedule(inp, inp.get("today"))
        except NotImplementedError:
            return None                                      # reported by the path check as SILENT
        except Exception as error:  # noqa: BLE001
            lines.append(f"  {label} CRASH: {error!r}")
            fail = True
            return None
        if not isinstance(out, dict):
            return None
        for sid, visits in unshown_conditions(out, by_visit).items():
            unshown.setdefault(sid, set()).update(visits)
        return out

    for pid, inp in examples.items():
        out = answer(str(pid), inp)
        if out is not None:
            acting |= acting_rules(out)
    for key, inp in own.items():
        sid = _sid(key)
        out = answer(f"RULE_EXAMPLES[{key!r}]", inp)
        if out is None or sid is None:
            continue
        got = acting_rules(out)
        acting |= got
        if sid not in got:
            lines.append(f"  {sid}: its RULE_EXAMPLES patient does not show it taking effect")
    order = lambda s: int(s[1:])  # noqa: E731
    not_acting = sorted(set(rules) - acting, key=order)
    skipped = sorted({s for s in (_sid(k) for k in (getattr(m, "SKIPPED", {}) or {})) if s} & set(not_acting), key=order)
    lines.insert(0, f"Rules acting {len(rules) - len(not_acting)}/{len(rules)}  never take effect in any example: {not_acting}"
                 + (f" (of which SKIPPED: {skipped})" if skipped else ""))
    gaps = {s: sorted(v) for s, v in sorted(unshown.items(), key=lambda kv: order(kv[0]))}
    concerned = [s for s, v in by_visit.items() if v]
    lines.insert(1, f"Rules shown at their visits {len(concerned) - len(gaps)}/{len(concerned)}"
                 + (f"  missing from visit conditions (rule: visits): {gaps}" if gaps else ""))
    fail |= bool(not_acting) or bool(gaps) or not rules
    return not fail, lines, {"total": len(rules), "acting": len(rules) - len(not_acting), "notActing": not_acting,
                             "atVisits": len(concerned), "unshown": gaps}


DISAGREEMENT_KEYS = ("item", "json_says", "text_says", "page", "quote", "used")


def _norm(text: str) -> str:
    """Text as compared for quotes (the one quote check, quotes.norm)."""
    return quotes.norm(text)


def quote_on_page(quote: object, page: dict | str | None) -> bool:
    """Every part of the quote (split at an ellipsis) is on the page, in the pipeline's reading or LlamaParse's text:
    the one quote check of the pipeline (quotes.on_page)."""
    return quotes.on_page(quote, page)


def check_disagreements(m, pages: dict | None) -> tuple[bool, list[str], list[dict]]:
    """BRIEF_DISAGREEMENTS: where the brief's JSON is narrower than, or disagrees with, brief.md or the protocol pages.
    It must be defined (an explicit [] when none); each item needs item, json_says, text_says, page, quote and used,
    and its quote must be on its page. Every item is listed to review (status.json, walkthrough.md, the app)."""
    if not hasattr(m, "BRIEF_DISAGREEMENTS"):
        return False, ["Brief   BRIEF_DISAGREEMENTS is not defined: list where the brief's JSON is narrower than or "
                       "disagrees with the text (an explicit [] when it never does)"], []
    items = m.BRIEF_DISAGREEMENTS
    if not isinstance(items, list):
        return False, ["Brief   BRIEF_DISAGREEMENTS must be a list"], []
    bad, out = [], []
    for k, item in enumerate(items, 1):
        if not isinstance(item, dict):
            bad.append(f"item {k} is not a dict")
            continue
        empty = [key for key in DISAGREEMENT_KEYS if key != "json_says" and not str(item.get(key) or "").strip()]
        if "json_says" not in item:
            empty.insert(0, "json_says")
        try:
            page = int(item.get("page"))
        except (TypeError, ValueError):
            page = None
            if "page" not in empty:
                empty.append("page")
        found = None if pages is None or page is None else quote_on_page(item.get("quote"), pages.get(str(page)))
        row = {key: item.get(key) for key in DISAGREEMENT_KEYS} | {"quote_found": found}
        out.append(row)
        if empty:
            bad.append(f"{item.get('item') or f'item {k}'}: missing {', '.join(empty)}")
        elif found is False:
            bad.append(f"{item['item']}: the quote is not on page {page}: {str(item.get('quote'))[:120]!r}")
    lines = [f"Brief   {len(items)} disagreement(s) between the JSON and the text"
             + ("" if pages is not None else " (quotes not checked: no protocol pages)")]
    lines += [f"  PROBLEM {b}" for b in bad]
    lines += [f"  REVIEW {r['item']}: JSON says {r['json_says']!r}; text says {r['text_says']!r} (p{r['page']}) -> uses "
              f"{r['used']}" for r in out]
    return not bad, lines, out


def brief_more(brief: dict) -> list[dict]:
    """Every `more` item in brief.json (what a record's fields could not hold), to review against the template."""
    out = []
    for kind, value in brief.items():
        records = value if isinstance(value, list) else [value] if isinstance(value, dict) else []
        for record in records:
            if isinstance(record, dict):
                for item in record.get("more") or []:
                    if isinstance(item, dict):
                        out.append({"kind": kind, "id": record.get("id") or record.get("frm") or kind,
                                    "what": item.get("what"), "text": item.get("text"), "pages": item.get("pages") or []})
    return out


def check(code: str, brief_md: str, brief: dict) -> tuple[bool, list[str]]:
    """The template's check on the restricted loader: every S-rule takes effect in some example and is shown at every
    visit it concerns (``check_rules``), every patient path has a running example, nominal dates match the brief,
    open-ended series repeat as stated. Returns (passed, report lines)."""
    passed, lines, _ = check_detail(code, brief_md, brief)
    return passed, lines


def check_detail(code: str, brief_md: str, brief: dict, pages: dict | None = None) -> tuple[bool, list[str], dict]:
    lines: list[str] = []
    problems = validate(code)
    if problems:
        return False, ["REFUSED: " + p for p in problems], {}
    try:
        m = load(code)
    except Exception as error:  # noqa: BLE001
        return False, [f"CRASH while loading: {type(error).__name__}: {error}"], {}
    fail = False
    ok, more, coverage = check_rules(m, brief_md, brief)
    lines += more
    fail |= not ok

    sec = re.search(r"#+\s*(?:\d+\.\s*)?All patient paths(.*?)(?:\n#+\s|\Z)", brief_md, re.S | re.I)
    paths = set(re.findall(r"\bP(\d+)\b", sec.group(1) if sec else ""))
    examples = getattr(m, "PATH_EXAMPLES", {}) or {}
    miss = sorted(paths - {str(k).lstrip("P") for k in examples}, key=int)
    lines.append(f"Paths   {len(paths) - len(miss)}/{len(paths)}  missing: {miss}")
    fail |= bool(miss) or not paths
    for pid, inp in examples.items():
        try:
            out = m.generate_schedule(inp, inp.get("today"))
            if not isinstance(out, dict) or not isinstance(out.get("visits"), list):
                lines.append(f"  {pid} BAD: generate_schedule must return a dict with a visits list")
                fail = True
        except NotImplementedError as error:
            lines.append(f"  {pid} SILENT: {error}")
        except Exception as error:  # noqa: BLE001
            lines.append(f"  {pid} CRASH: {error!r}")
            fail = True

    ok, more = check_cases(m, brief, brief_md)
    lines += more
    fail |= not ok

    want = _expected_dates(brief)
    if not hasattr(m, "nominal_dates"):
        lines.append("Dates   nominal_dates() missing")
        fail = True
    else:
        try:
            got = {k: str(v) for k, v in m.nominal_dates(CHECK_ANCHOR).items()}
            bad = {k: (got.get(k), w) for k, w in want.items() if got.get(k) != w}
            lines.append(f"Dates   {len(want) - len(bad)}/{len(want)} OK" + (f"  wrong (got, want): {bad}" if bad else ""))
            fail |= bool(bad)
        except Exception as error:  # noqa: BLE001
            lines.append(f"Dates   CRASH: {error!r}")
            fail = True
    ok, more = check_enrolment(m, brief)
    lines += more
    fail |= not ok
    ok, more, sim = simulate(m, brief)
    lines += more
    fail |= not ok
    coverage = {**coverage, "simulation": sim} if coverage else coverage
    ok, more, disagreements = check_disagreements(m, pages)
    lines += more
    fail |= not ok
    extra = brief_more(brief)
    lines.append(f"Brief   {len(extra)} `more` item(s) in brief.json (logic its fields could not hold)")
    lines += [f"  REVIEW more {x['kind']} {x['id']}: {x['what']}: {str(x['text'])[:160]}" for x in extra[:15]]
    if coverage:
        coverage = {**coverage, "disagreements": disagreements, "more": extra}
    ok, more = check_not_before(m, brief)
    lines += more
    fail |= not ok
    ok, more = check_screened_again(m, brief)
    lines += more
    fail |= not ok
    ok, more = check_repeats(m, brief)
    return not fail and ok, lines + more, coverage


def check_screened_again(m, brief: dict) -> tuple[bool, list[str]]:
    """The protocol screens a patient again after "not eligible" (2026-12-27: APD334-202 passed every check, yet its visits
    stayed cancelled). The app puts the first screening aside and asks the template for the patient with the event alone:
    they must be in the study, the screening visit planned on the event's own day, and, once eligible, the later visits
    dated. Tried on every example patient of the template; one that works is enough (the others may be other schedules)."""
    from datetime import timedelta
    spec = importlib.util.spec_from_file_location("brief_screening_again", Path(__file__).parent.parent / "screening_again.py")
    again = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(again)
    found = again.events(brief)
    if not found:
        return True, []
    start, _ = enrolment_dates(brief, CHECK_ANCHOR)
    types = {i["id"]: i for i in brief.get("inputs") or [] if i.get("id")}
    asked = [i for d in brief.get("decisions") or [] if d.get("at") in again.screening_visits(brief) and (i := _driver(brief, d))]
    fixed = {k: v for k, v in types.items() if v.get("stage") == "initial"}
    bases = [{}]
    for ex in [*(getattr(m, "PATH_EXAMPLES", {}) or {}).values(), *(getattr(m, "RULE_EXAMPLES", {}) or {}).values()]:
        base = {k: v for k, v in ex.items() if k in fixed and fixed[k].get("type") in ("choice", "bool")} if isinstance(ex, dict) else {}
        if base not in bases:
            bases.append(base)
    day, later = CHECK_ANCHOR + timedelta(days=30), CHECK_ANCHOR + timedelta(days=44)
    lines, fail = [], False
    of_events = {k for e in brief.get("events") or [] for k in e.get("inputs") or []}
    for e in found:
        problem = "crashes for every example patient"
        for base in bases:
            own = {e["dateInput"]: day.isoformat()} if e["dateInput"] else {}
            inp = {**start, **base, **own, "events": [{"id": e["event"], "date": day.isoformat(), **own}], "actual_visit_dates": {},
                   "missed_visits": {}, "history": {}, "horizon_days": 182}
            for a in asked:
                inp.pop(a["id"], None)
            try:
                out = m.generate_schedule(inp, CHECK_ANCHOR.isoformat())
                if out.get("ended"):
                    problem = "the patient is still out of the study"
                    continue
                if e["dateInput"] and not again._open_on(out, day.isoformat()):
                    problem = f"no screening visit is planned on the day of {e['dateInput']}"
                    continue
                # every date entered after the new screening: the planned first dose, and one asked at a visit
                dates = {k: later.isoformat() for k, i in types.items() if i.get("type") == "date" and k not in of_events
                         and (k not in start or str(start[k]) >= CHECK_ANCHOR.isoformat())}
                answers = [{a["id"]: c for a, c in zip(asked, combo)} for combo in
                           itertools.product(*[([True, False] if a.get("type") == "bool" else a["choices"]) for a in asked])]
                if e["dateInput"] and not any(sum(str(v.get("target") or "")[:10] > day.isoformat() for v in
                                                  m.generate_schedule({**inp, **dates, **x}, day.isoformat()).get("visits") or []) for x in answers[:200]):
                    problem = "no later visit gets a date once the patient is eligible"
                    continue
            except Exception as error:  # noqa: BLE001 - another example patient may still work
                problem = f"crash: {error!r}"
                continue
            problem = ""
            break
        if problem:
            lines.append(f"  {e['event']} ({e['name']}) after \"not eligible\": {problem}")
            fail = True
    return not fail, [f"Screened again {len(found)} event(s) {'OK' if not fail else 'FAILED'}"] + lines


def check_enrolment(m, brief: dict) -> tuple[bool, list[str]]:
    """A patient just added with only what Add Patient asks (its date inputs, all on CHECK_ANCHOR) must already see a
    date for every fixed-day visit: a hold on a dose or on eligibility stops the dose, not the dates (owner: upload ->
    skeleton, the start date -> dates). Fails when fixed-day visits exist but no date is asked at enrolment: such a
    patient sees no date until a visit's actual date is entered (PICN parallel hand run, 2026-12-15, passed the whole
    simulation that way because every undated visit had a pending input naming it)."""
    start = [i["id"] for i in brief.get("inputs") or [] if i.get("stage") == "initial" and i.get("type") == "date"]
    fixed = [str(v["id"]) for v in brief.get("visits") or [] if v.get("id") and v.get("day") is not None]
    if not fixed:
        return True, ["Enrolment skipped: no fixed-day visits"]
    if not start:
        return False, [f"Enrolment NO START DATE: {len(fixed)} fixed-day visit(s) but brief.json asks no date input at "
                       "enrolment (stage \"initial\", type \"date\"), so a new patient sees no dates until a visit is "
                       "attended. The brief must declare the planned anchor date (and any other date Add Patient needs)"]
    inp, review = enrolment_dates(brief, CHECK_ANCHOR)    # each date at the gap the protocol states, not all one day
    inp.update({"events": [], "actual_visit_dates": {}, "missed_visits": {}, "horizon_days": 182})
    try:
        out = m.generate_schedule(inp, CHECK_ANCHOR.isoformat())
    except NotImplementedError as error:
        return False, [f"Enrolment SILENT for a new patient: {error}"]
    except Exception as error:  # noqa: BLE001
        return False, [f"Enrolment CRASH for a new patient with only {start}: {error!r}"]
    dated = {_visit_of(e) for e in (out or {}).get("visits") or [] if isinstance(e, dict) and e.get("target")}
    missing = [v for v in fixed if v not in dated]
    return not missing, [f"Enrolment {len(fixed) - len(missing)}/{len(fixed)} fixed-day visits dated for a new patient "
                         f"with only {start}" + (f"  undated: {missing}" if missing else "")] + [f"  REVIEW {r}" for r in review]


# ------------------------------------------------------------------------------------------------
# Simulated patients: every path tried with made-up entries, checked, never stored anywhere

# No caps (2026-12-16, owner): every answer combination of every event and every whole path is tried. The only bound
# is time: the check's process limit (BRIEF_TEMPLATE_CHECK_TIMEOUT). A made-up patient followed visit by visit stops at
# FOLLOW_DAYS after enrolment, because an open-ended series never ends by itself.
FOLLOW_DAYS = 730


def _tbl(out: dict) -> dict:
    """{visit key: (status, target, dose_status)} of one answer."""
    rows = {}
    for e in out.get("visits") or []:
        if isinstance(e, dict):
            key = _visit_of(e) + ("" if int(e.get("n") or 1) == 1 else f"#{e.get('n')}")
            rows[key] = (e.get("status"), str(e["target"])[:10] if e.get("target") else None, e.get("dose_status"))
    return rows


def _driver(brief: dict, decision: dict) -> dict | None:
    """The choice input that records a decision: it names the decision in `triggers` and offers its values."""
    values = {str(v).lower() for v in decision.get("values") or []}
    best = None
    tied = False
    for i in brief.get("inputs") or []:
        if decision.get("id") not in (i.get("triggers") or []):
            continue
        if i.get("type") == "bool":
            i = {**i, "choices": [True, False]}
        if i.get("choices"):
            overlap = len(values & {str(c).lower() for c in i["choices"]})
            # A triggering field can be context for a derived decision. In particular, a
            # regimen choice is not the answer to every decision referencing that regimen.
            if values and not overlap and i.get("type") != "bool":
                continue
            if best is None or overlap > best[0]:
                best = (overlap, i)
                tied = False
            elif overlap == best[0]:
                tied = True
    return best[1] if best and not tied else None


def event_variants(inputs: list[dict]) -> tuple[list[dict], int]:
    """Every combination of the event's finite answers (no cap)."""
    choices = {}
    for entry in inputs:
        if entry.get("type") == "bool":
            choices[entry["id"]] = [True, False]
        elif entry.get("type") == "choice" and entry.get("choices"):
            choices[entry["id"]] = list(dict.fromkeys(entry["choices"]))
    total = math.prod(len(values) for values in choices.values())
    variants = [dict(zip(choices, values)) for values in itertools.product(*choices.values())]
    return variants, total


# 2026-12-16 (owner; ARENA hand walk-through): rules the brief states but a template can ignore and still pass
_ADDS_VISIT = re.compile(r"\b(?:an?|one|extra|additional|unscheduled|added|adds?)\s+(?:extra\s+|additional\s+|"
                         r"unscheduled\s+|site\s+|re-?start\s+|clinic\s+)*visit\b", re.I)
_NO_ADD = re.compile(r"\bno\s+(?:extra|additional|unscheduled|new)\s+visit|\bvisits? unchanged\b(?!.*\b(?:extra|unscheduled|"
                     r"additional)\b)", re.I)
_NOT_BEFORE = re.compile(r"\bnot (?:be )?(?:before|earlier than)\s+(?:the\s+)?([A-Za-z][\w-]*)", re.I)


def _shown(t: dict) -> int:
    """Visit rows a patient sees (not hidden as not_applicable / cancelled)."""
    return sum(1 for row in t.values() if row[0] not in ("not_applicable", "cancelled"))


def adds_visit(brief: dict, event: dict) -> str:
    """The logic item (or effect) of `event` that says entering it adds a visit, e.g. "an unscheduled visit on
    unscheduled_date" or "next dose at the site (an extra site visit)"; "" when none does."""
    texts = [(x.get("id"), x.get("rule") or "") for x in brief.get("logic") or []
             if event.get("id") in (x.get("applies_to") or [])]
    texts += [(event.get("id"), (c or {}).get("effect") or "") for c in event.get("effects") or [] if isinstance(c, dict)]
    for ref, text in texts:
        # each clause on its own: "...; follow-up continues (no extra visit)" must not read as adding a visit
        # (ACT16903 2026-12-18: the no-extra-visit words were only looked for before the first ";")
        if any(_ADDS_VISIT.search(part) and not _NO_ADD.search(part) for part in re.split(r"[;.]\s", text)):
            return str(ref)
    return ""


def not_before_rules(brief: dict) -> list[tuple[str, str, str]]:
    """(logic id, date input, visit id): an item reading a date input that says it may not be before a visit."""
    visits = {str(v.get("id")): v for v in brief.get("visits") or [] if v.get("id")}
    names = {}
    for v in brief.get("visits") or []:
        for alias in (str(v.get("id")), str(v.get("name") or "").split(" ")[-1]):
            names.setdefault(alias.casefold(), str(v.get("id")))
    dates = {i["id"] for i in brief.get("inputs") or [] if i.get("type") == "date" and i.get("stage") != "initial"}
    out = []
    for x in brief.get("logic") or []:
        for mt in _NOT_BEFORE.finditer(x.get("rule") or ""):
            vid = names.get(mt.group(1).casefold().rstrip(",.;"))
            for i in x.get("inputs") or []:
                if vid in visits and i in dates:
                    out.append((str(x.get("id")), i, vid))
    return out


def case_checklist(brief: dict, brief_md: str) -> dict[str, str]:
    """Every case the template must handle and report (2026-12-16, owner: the first draft covers every case): each
    patient path (`path:P3`), each decision value (`decision:D2:1`), each event case (`event:E4:2`) and each arm
    (`arm:RAND:1`); numbers are 1-based positions in the brief's values / effects / arms. The writer gets this list
    with its first request; `check_cases` fails a template whose examples never report one of them."""
    out: dict[str, str] = {}
    sec = re.search(r"#+\s*(?:\d+\.\s*)?All patient paths(.*?)(?:\n#+\s|\Z)", brief_md, re.S | re.I)
    for line in (sec.group(1) if sec else "").splitlines():
        mt = re.match(r"\s*(P\d+)\b\s*(.*)", line)
        if mt:
            out[f"path:{mt.group(1)}"] = mt.group(2).strip()[:160]
    for d in brief.get("decisions") or []:
        for n, v in enumerate(d.get("values") or [], 1):
            out[f"decision:{d['id']}:{n}"] = f"{d['id']} ({d.get('what') or ''}) = {v}"
    for e in brief.get("events") or []:
        for n, c in enumerate(e.get("effects") or [], 1):
            out[f"event:{e['id']}:{n}"] = f"{e['id']} ({e.get('name') or ''}), case {(c or {}).get('case')}"
    for a in brief.get("arms") or []:
        for n, g in enumerate(a.get("arms") or [], 1):
            out[f"arm:{a['id']}:{n}"] = f"{a['id']} = {g}"
    return out


def case_check_enabled() -> bool:
    import os
    return (os.getenv("BRIEF_CASE_CHECK") or "1").strip() != "0"


def _reported(out: dict) -> set[str]:
    keys = set()
    path = out.get("path")
    for p in (path if isinstance(path, list) else re.split(r"[\s,;]+", str(path or ""))):
        if isinstance(p, str) and re.fullmatch(r"P\d+", p.strip()):
            keys.add(f"path:{p.strip()}")
    for b in out.get("branch_cases") or []:
        if isinstance(b, str):
            keys.add(b.strip())
    return keys


def check_cases(m, brief: dict, brief_md: str) -> tuple[bool, list[str]]:
    """Free, right after a draft: every case of `case_checklist` is reported (top-level `path` or `branch_cases`) by
    at least one of the template's own examples (PATH_EXAMPLES, RULE_EXAMPLES). A case no example reports is either
    not handled or not reported: both fail, so the first fix round gets it before any protocol test is paid for."""
    if not case_check_enabled():
        return True, []
    wanted = case_checklist(brief, brief_md)
    if not wanted:
        return True, []
    seen: set[str] = set()
    for inp in [*(getattr(m, "PATH_EXAMPLES", {}) or {}).values(), *(getattr(m, "RULE_EXAMPLES", {}) or {}).values()]:
        if not isinstance(inp, dict):
            continue
        try:
            out = m.generate_schedule(inp, inp.get("today"))
        except Exception:  # noqa: BLE001                 # crashes are reported by the path / rule checks
            continue
        if isinstance(out, dict):
            seen |= _reported(out)
    miss = [k for k in wanted if k not in seen]
    line = f"Cases   {len(wanted) - len(miss)}/{len(wanted)} reported by the examples"
    lines = [line + (f"  not reported by the examples: {miss}" if miss else "")]
    lines += [f"  {k}: {wanted[k]}" for k in miss[:20]]
    return not miss, lines


def check_not_before(m, brief: dict) -> tuple[bool, list[str]]:
    """A date the brief says may not be before a visit: entered 7 days before that visit's planned date, the answer must
    warn (a flag, a "⚠" note on a row, or the input asked again in pending_inputs), when the same date entered after
    the visit changes the answer (the input matters for that patient). Patients: the start dates, every fixed visit up
    to that visit attended on its nominal date; the template's own RULE_EXAMPLES / PATH_EXAMPLES naming the input are
    tried too, since the visit may only exist on some path."""
    from datetime import timedelta
    rules = not_before_rules(brief)
    if not rules:
        return True, []
    lines, fail = [], False
    try:
        nominal = {k: str(v)[:10] for k, v in m.nominal_dates(CHECK_ANCHOR).items()}
    except Exception:  # noqa: BLE001
        nominal = {}
    examples = [*(getattr(m, "PATH_EXAMPLES", {}) or {}).values(), *(getattr(m, "RULE_EXAMPLES", {}) or {}).values()]

    def warnings(out: dict, inp_id: str) -> int:
        """Flags + the input asked again + rows with a "⚠" note: the early date must raise this above the late one."""
        return (len(out.get("flags") or [])
                + sum(1 for p in out.get("pending_inputs") or [] if isinstance(p, dict) and p.get("input") == inp_id)
                + sum(1 for e in out.get("visits") or []
                      if isinstance(e, dict) and str(e.get("note") or "").lstrip().startswith("⚠")))

    for lid, inp_id, vid in rules:
        tried, ok = 0, False
        for ex in [x for x in examples if isinstance(x, dict) and inp_id in x] or []:
            try:
                plan = None
                for e in m.generate_schedule({k: v for k, v in ex.items() if k != inp_id}, ex.get("today")).get("visits") or []:
                    if isinstance(e, dict) and _visit_of(e) == vid and e.get("target"):
                        plan = str(e["target"])[:10]
                plan = plan or nominal.get(vid)
                if not plan:
                    continue
                early = (date.fromisoformat(plan) - timedelta(days=7)).isoformat()
                late = (date.fromisoformat(plan) + timedelta(days=7)).isoformat()
                out0 = m.generate_schedule({**ex, inp_id: late}, late)
                out1 = m.generate_schedule({**ex, inp_id: early}, early)
            except Exception as error:  # noqa: BLE001
                lines.append(f"  {lid}: CRASH trying {inp_id} before {vid}: {error!r}")
                fail = True
                continue
            tried += 1
            if warnings(out1, inp_id) > warnings(out0, inp_id):
                ok = True
                break
        if not tried:
            lines.append(f"  REVIEW {lid}: {inp_id} may not be before {vid}; no example patient enters {inp_id}, so it "
                         "was not tried")
        elif not ok:
            lines.append(f"  {lid}: {inp_id} entered 7 days before {vid} gives no warning (flag, ⚠ note or asked again); "
                         f"the brief says it may not be before {vid}")
            fail = True
    return not fail, [f"Not-before {len(rules)} rule(s) {'OK' if not fail else 'FAILED'}"] + lines


def simulate(m, brief: dict) -> tuple[bool, list[str], dict]:
    """Make up patients for every path and check what the template answers, without storing anything:
    - routine: the start dates, then each fixed visit attended on its nominal date, one at a time;
    - missed visits: one fixed visit missed, then two in a row, after each stage (a missed visit must not show done);
    - every decision answer, given at its visit (with the visits before it attended);
    - every event at every stage (before the first visit and after each one), once per answer it can carry
      (yes/no inputs both ways; events driven only by the visit record are tried by the missed-visit patients).
    Problems (fail): a crash, a fixed visit missing from the answer, an attended visit not shown as done, an event
    changing what happened before its date, a target outside its own window, fixed visits dated out of order.
    To review (no fail): the brief says an event or decision changes dates but no simulated patient's visits
    changed, or says it does not but they did.
    Returns (passed, report lines, {"patients", "problems", "review", "scenarios"})."""
    from datetime import timedelta
    if not hasattr(m, "nominal_dates"):
        return True, ["Simulation skipped: nominal_dates() missing"], {}
    try:
        nominal = {k: str(v)[:10] for k, v in m.nominal_dates(CHECK_ANCHOR).items()}
    except Exception as error:  # noqa: BLE001
        return False, [f"Simulation CRASH in nominal_dates: {error!r}"], {}
    visits = {str(v["id"]): v for v in brief.get("visits") or [] if v.get("id")}
    # `must`: fixed-day visits, which every answer must show and date in order. `fixed`: the stages the made-up
    # patients go through (attended up to the k-th). With no fixed-day visit (every visit counted from an earlier one
    # or from an event, NCT01086358) the stages are the visits a routine patient attends by following the schedule.
    must = sorted((v for v in visits if v in nominal and visits[v].get("day") is not None), key=lambda v: nominal[v])
    fixed = list(must)
    order = {str(v.get("id")): k for k, v in enumerate(brief.get("visits") or [])}
    anchor = str((brief.get("time_convention") or {}).get("anchor_visit") or (must[0] if must else ""))
    repeating = set(brief_repeats(brief))
    start_day = nominal.get(anchor) or (nominal[must[0]] if must else CHECK_ANCHOR.isoformat())
    start, start_review = enrolment_dates(brief, date.fromisoformat(start_day))   # protocol's own gaps between them
    day = lambda iso, n: (date.fromisoformat(iso) + timedelta(days=n)).isoformat()  # noqa: E731
    problems: list[str] = []
    review: list[str] = list(start_review)
    scenarios: list[dict] = []
    last_out: dict = {}
    reached: dict[str, str] = {}                    # rule case (rule:S5:not_met) -> first made-up patient showing it
    # visits counted from another visit (the brief's relations): when that visit is on hold, they cannot be firm either
    counted_from: dict[str, set[str]] = {}
    sources: dict[str, set[str]] = {}               # the reverse: what each visit is counted from
    flagged_rel: set[str] = set()
    for rel in brief.get("relations") or []:
        if rel.get("frm") and rel.get("to"):
            counted_from.setdefault(str(rel["frm"]), set()).add(str(rel["to"]))
            sources.setdefault(str(rel["to"]), set()).add(str(rel["frm"]))

    routine_given: list[tuple[int, dict]] = []      # answers the routine patient gave, after attending n visits

    def stage(k: int) -> tuple[dict, str]:
        """Inputs after the first k fixed visits were attended on their nominal dates, and the stage's date. With no
        fixed-day visit the stages come from the routine patient, whose answers given by then are included."""
        done = {v: nominal[v] for v in fixed[:k]}
        when = nominal[fixed[k - 1]] if k else start_day
        given = {key: val for n, g in routine_given if n <= k for key, val in g.items()}
        return {**start, **given, "events": [], "actual_visit_dates": done, "missed_visits": {}, "horizon_days": 182}, when

    def run(sid: str, what: str, inp: dict, today: str, base: dict | None = None, since: str | None = None):
        try:
            out = m.generate_schedule(inp, today)
        except NotImplementedError as error:
            review.append(f"{sid}: the template says the brief is silent ({error})")
            return None
        except Exception as error:  # noqa: BLE001
            problems.append(f"{sid} ({what}): CRASH {error!r}")
            return None
        if not isinstance(out, dict):
            problems.append(f"{sid} ({what}): did not return a dict")
            return None
        t = _tbl(out)
        own = []
        present = {k.split("#")[0] for k in t}
        anchored = bool(start) or anchor in (inp.get("actual_visit_dates") or {})    # dates can be worked out
        for v in (must if anchored else []):
            if v in repeating:                 # a series stopped before its first occurrence may have no row
                continue
            if v not in present:
                own.append(f"{v} missing from the answer")
        for v, d in (inp.get("actual_visit_dates") or {}).items():
            if v in t and t[v][0] != "done":
                own.append(f"{v} was attended on {d} but shows '{t[v][0]}'")
        for e in out.get("visits") or []:
            if isinstance(e, dict) and e.get("target") and e.get("window_start") and e.get("window_end")                     and str(e["target"])[:10] not in start.values():      # a date the made-up patient typed in
                if not str(e["window_start"])[:10] <= str(e["target"])[:10] <= str(e["window_end"])[:10]:
                    own.append(f"{_visit_of(e)} target {e['target']} outside its window {e['window_start']}..{e['window_end']}")
        # a visit on hold (not attended): the visits counted from it must not stay planned on the old dates
        attended = inp.get("actual_visit_dates") or {}
        for v, row in t.items():
            if row[0] != "on_hold" or v in attended:
                continue
            seen, todo = set(), list(counted_from.get(v.split("#")[0], ()))
            while todo:
                w = todo.pop()
                if w in seen:
                    continue
                seen.add(w)
                todo += counted_from.get(w, ())
                r = t.get(w)
                if r and r[0] == "planned" and w not in attended and r[1] and (not row[1] or r[1] > row[1]):
                    own.append(f"{w} counts from {v}, which is on hold, but still shows planned on {r[1]}")
        # a planned date counted from something that will not happen for this patient (2026-12-09). The template says
        # what each row is counted from (`counted_from`): a visit that is not_applicable or cancelled on this path, or
        # an event or entry not in the inputs, fails. brief.json's relations are only an index (often narrower than the
        # protocol: a visit with another start on another path), so a later visit whose only listed sources are all
        # gone is listed to review, once per visit.
        entered = {str(e.get("id")) for e in inp.get("events") or [] if isinstance(e, dict)}
        for e in out.get("visits") or []:
            if not isinstance(e, dict) or not e.get("counted_from"):
                continue
            v = _visit_of(e) if not e.get("id") else str(e["id"])
            row = t.get(v) or t.get(_visit_of(e))
            if not row or row[0] != "planned" or not row[1] or v in attended:
                continue
            for src in (e["counted_from"] if isinstance(e["counted_from"], list) else [e["counted_from"]]):
                src = str(src)
                gone = (t.get(src) or (None,))[0] in ("not_applicable", "cancelled")
                if gone or (src not in t and src.split("#")[0] not in visits and src not in entered and inp.get(src) in (None, "")):
                    own.append(f"{v} is counted from {src}, which {'will not happen' if gone else 'has not happened'} "
                               f"for this patient, but still shows planned on {row[1]}")
        for v, row in t.items():
            src = sources.get(v.split("#")[0]) or set()
            if row[0] != "planned" or not row[1] or v in attended or not src or not src <= set(t):
                continue
            later = all(nominal.get(x) and row[1] > nominal[x] for x in src)
            if later and all(t[x][0] in ("not_applicable", "cancelled") for x in src):
                key = f"relgone:{v.split('#')[0]}:{sorted(src)}"
                if key not in flagged_rel:
                    flagged_rel.add(key)
                    review.append(f"{v} shows planned on {row[1]}, but brief.json counts it only from "
                                  f"{', '.join(sorted(src))}, which will not happen for this patient (e.g. {sid}) - "
                                  f"say what dates it in the row's counted_from, or fix the template")
        dated = [t[v][1] for v in must if v in t and t[v][1] and t[v][0] not in ("cancelled",)]
        if dated != sorted(dated):
            own.append("fixed visits are dated out of order")
        if base is not None and since:
            for v, row in base.items():
                if row[1] and row[1] < since and t.get(v) != row and row[0] == "done":
                    own.append(f"{v} (before the event, {row[0]} {row[1]}) changed to {t.get(v)}")
        problems.extend(f"{sid} ({what}): {p}" for p in own)
        changed = sorted(v for v in set(t) | set(base or {}) if base is not None and t.get(v) != base.get(v))
        scenarios.append({"id": sid, "what": what, "today": today,
                          "visits": [[v, *row] for v, row in t.items()], "changed": changed,
                          "flags": sorted({str(f.get("rule")) for f in out.get("flags") or [] if isinstance(f, dict)}),
                          "ended": (out.get("ended") or {}).get("why") if isinstance(out.get("ended"), dict) else None,
                          "problems": own})
        last_out["out"] = out
        for rid in acting_rules(out):
            reached.setdefault(f"rule:{rid}:active", sid)
        for e in out.get("visits") or []:
            for c in (e.get("conditions") or []) if isinstance(e, dict) else []:
                if isinstance(c, dict) and c.get("state") in ("met", "always", "not_met", "waiting"):
                    state = "active" if c["state"] in ("met", "always") else c["state"]
                    for s_ in _ids(c.get("rule")):
                        reached.setdefault(f"rule:{s_}:{state}", sid)
        return t

    kinds = {i["id"]: i for i in brief.get("inputs") or []}

    def staying(inp: dict, today: str) -> int:
        """How many visits stay on the schedule for these entries (a crash counts as none: run() reports it)."""
        try:
            return sum(1 for row in _tbl(m.generate_schedule(inp, today)).values()
                       if row[0] not in ("not_applicable", "cancelled"))
        except Exception:  # noqa: BLE001
            return -1

    def answer_pending(out: dict, inp: dict, when: str) -> dict:
        """What staff enter when the schedule waits for it: a date input gets the day it is entered on; a question
        gets the answer that keeps the most visits on the schedule (the patient who stays in the study; the other
        answers are tried by the decision and whole-path patients). Inputs already entered are never changed."""
        given: dict = {}
        for p in out.get("pending_inputs") or []:
            iid = p.get("input") if isinstance(p, dict) else None
            spec = kinds.get(iid) if isinstance(iid, str) else None
            if not spec or iid in inp or iid in given or iid in ("actual_visit_dates", "missed_visits"):
                continue
            if spec.get("type") == "date":
                given[iid] = when
            elif spec.get("type") == "bool" or (spec.get("type") == "choice" and spec.get("choices")):
                choices = [True, False] if spec.get("type") == "bool" else list(dict.fromkeys(spec["choices"]))
                given[iid] = max(choices, key=lambda c: (staying({**inp, **given, iid: c}, day(when, 1)),
                                                         -choices.index(c)))
        return given

    def follow(sid: str, what: str, inp: dict, today: str, t: dict | None,
               given_log: list | None = None) -> list[tuple[str, str]]:
        """One made-up patient attends the next visit the answer shows, on its target date (the day after the last
        visit when the schedule gives none, as staff would enter it), then the next, until no visit is left or
        FOLLOW_DAYS have passed. When the next visits wait for an entry (a pending input naming them), it is entered
        first (answer_pending; logged in given_log as (visits attended, answers)). Every step is checked by run().
        Returns the visits attended, in order: [(visit key, date)]."""
        chain: list[tuple[str, str]] = []
        end = day(start_day, FOLLOW_DAYS)
        prev = None
        entered = 0
        while t is not None:
            out = last_out.get("out") or {}
            waiting = {str(n) for p in out.get("pending_inputs") or [] if isinstance(p, dict) for n in p.get("needed_for") or []}
            attended = inp.get("actual_visit_dates") or {}
            todo = [(row[1] or "9999-12-31", order.get(k.split("#")[0], len(order)), int(k.split("#")[1]) if "#" in k else 1, k)
                    for k, row in t.items() if row[0] == "planned" and k not in attended
                    and k not in waiting and k.split("#")[0] not in waiting]
            if not todo:
                given = answer_pending(out, inp, prev or today) if waiting else {}
                if not given:
                    break
                inp = {**inp, **given}
                if given_log is not None:
                    given_log.append((len(chain), given))
                entered += 1
                t = run(f"{sid}.{len(chain)}a{entered}", f"{what}, then entered {given}", inp, day(prev or today, 1))
                continue
            target, _, _, key = min(todo)
            when = t[key][1] or day(prev or today, 1 if prev else 0)
            if prev and when < prev:
                when = prev                             # never before the visit attended last
            if when > end:
                break
            prev = when
            chain.append((key, when))
            inp = {**inp, "actual_visit_dates": {**attended, key: when}}
            t = run(f"{sid}.{len(chain)}", f"{what}, then attended {key} on {when}", inp, day(when, 1))
        return chain

    # routine. No fixed-day visit: a routine patient (nothing answered) follows the schedule; the visits it attends
    # become the stages, with the dates it attended them on.
    if not fixed:
        t0 = run("F0", "routine, just enrolled", {**start, "events": [], "actual_visit_dates": {}, "missed_visits": {},
                                                  "horizon_days": 182}, day(start_day, 1))
        chain = follow("F", "routine, following the schedule",
                       {**start, "events": [], "actual_visit_dates": {}, "missed_visits": {}, "horizon_days": 182},
                       day(start_day, 1), t0, routine_given)
        fixed = [k for k, _ in chain]
        nominal = {**nominal, **dict(chain)}
    bases = {}
    for k in range(len(fixed) + 1):
        inp, when = stage(k)
        bases[k] = run(f"R{k}", "routine, " + (f"attended up to {fixed[k - 1]}" if k else "just enrolled"),
                       inp, day(when, 1)) or {}

    # decisions
    for d in brief.get("decisions") or []:
        drv = _driver(brief, d)
        if not drv:
            review.append(f"{d['id']}: not simulated - its answer is free text or worked out from other entries")
            continue
        k = next((n for n, v in enumerate(fixed) if v.split("#")[0] == d.get("at")), 0)   # answered before its visit
        inp0, when = stage(k)
        outs = []
        for c in drv["choices"]:
            t = run(f"{d['id']}={c}", f"decision {d['id']} answered '{c}' ({drv['id']})", {**inp0, drv["id"]: c},
                    day(when, 1), bases.get(k))
            if t is not None:
                outs.append(t)
        differ = len({json.dumps(sorted(t.items())) for t in outs}) > 1
        if d.get("changes_dates") and outs and not differ:
            review.append(f"{d['id']}: the brief says it changes dates, but every answer ({drv['id']}) gives the same visits")

    # missed visits: one fixed visit missed (its target passed, recorded in missed_visits), then two in a row.
    # The missed visit must not show as done; visits attended before it must not change. Changes seen here also
    # count for events that are driven only by the visit record (e.g. "misses more than 1 scheduled visit").
    missed_change = False
    for k in range(1, len(fixed)):                      # never the first visit: it anchors the dates
        for n_miss in (1, 2):
            if k + n_miss > len(fixed):
                continue
            inp0, _ = stage(k)
            gone = fixed[k:k + n_miss]
            inp = {**inp0, "missed_visits": {v: nominal[v] for v in gone}}
            last = nominal[gone[-1]]
            t = run(f"M{k}x{n_miss}", f"missed {', '.join(gone)} after attending up to {fixed[k - 1]}", inp,
                    day(last, 1), bases.get(k), nominal[gone[0]])
            if t is None:
                continue
            for v in gone:
                status = (t.get(v) or (None,))[0]
                if status == "done":
                    problems.append(f"M{k}x{n_miss}: {v} was recorded as missed but shows 'done'")
                elif status not in ("missed", "cancelled"):
                    review.append(f"M{k}x{n_miss}: {v} was recorded as missed but shows '{status}'")
            base = bases.get(k) or {}
            if any(t.get(v) != base.get(v) for v in set(t) | set(base) if v.split("#")[0] not in gone):
                missed_change = True

    # events
    limits = []
    for e in brief.get("events") or []:
        own = [kinds[i] for i in e.get("inputs") or []
               if i in kinds and i not in ("actual_visit_dates", "missed_visits")]
        variants, _total = event_variants(own)
        any_change = False
        adds = adds_visit(brief, e)
        added = False
        if not own and set(e.get("inputs") or []) & {"actual_visit_dates", "missed_visits"}:
            any_change = missed_change               # driven by the visit record: tried by the missed-visit patients
        for k in range(len(fixed) + 1):
            inp0, when = stage(k)
            ev_day = day(when, 1)
            for var, values in enumerate(variants):
                answers = {i["id"]: ev_day for i in own if i.get("type") == "date"}
                answers.update(values)
                inp = {**inp0, **answers, "events": [{"id": e["id"], "date": ev_day, **answers}]}
                label = f"{e['id']} on {ev_day} " + (f"after {fixed[k - 1]}" if k else "before the first visit") \
                    + (f", {answers}" if answers else "")
                t = run(f"{e['id']}@{k}.{var}", label, inp, day(ev_day, 1), bases.get(k), ev_day)
                if t is not None and bases.get(k) is not None and t != bases[k]:
                    any_change = True
                if adds and t is not None and bases.get(k) is not None and _shown(t) > _shown(bases[k]):
                    added = True
        if adds and not added:              # a reading of the brief's words, not a broken schedule: to review
            review.append(f"{e['id']} ({e.get('name')}): the brief says it adds a visit ({adds}), but no simulated "
                            f"patient's answer shows an extra visit row after {e['id']} is entered")
        if e.get("changes_dates") and not any_change:
            review.append(f"{e['id']} ({e.get('name')}): the brief says it changes dates, but no simulated patient's visits changed")
        if e.get("changes_dates") is False and any_change:
            review.append(f"{e['id']} ({e.get('name')}): the brief says it leaves dates alone, but simulated visits changed")

    # whole paths: every decision answered in the order of its visit, each answer followed to the end, the way staff
    # would go through one patient. A question is skipped when its visit is not needed or cancelled for this patient,
    # or the template lists its input in `inputs_not_needed`. Checks:
    # - a question still asked although no answer changes anything for this patient (another arm's or path's
    #   question: it must be in inputs_not_needed) -> review;
    # - an answer that removes some visits of a phase but leaves others of that phase shown with no date -> review
    #   (e.g. "1-23 replaces LT1-LT4" applied to LT4 only);
    # every path's visit list goes to the walkthrough for a person to read against the protocol.
    period = {str(v.get("id")): v.get("period") for v in brief.get("visits") or []}
    decs = sorted((d for d in brief.get("decisions") or [] if _driver(brief, d)),
                  key=lambda d: (order.get(str(d.get("at")), len(order)), str(d.get("id"))))
    walk_start = {**start, "events": [], "actual_visit_dates": {}, "missed_visits": {}, "horizon_days": 182}
    walk_today = day(start_day, 1)
    paths: list[dict] = []
    flagged: set[str] = set()
    base0 = bases.get(0) or {}

    def asked_where(d: dict, out: dict) -> str:
        drv = _driver(brief, d)
        moved = (out.get("inputs_at") or {}).get(drv["id"]) if isinstance(out.get("inputs_at"), dict) else None
        return str(moved or d.get("at"))                 # where the app asks it for this patient

    def walk(left: list, inp: dict, answers: list, t: dict, out: dict):
        if not left or (isinstance(out.get("ended"), dict) and out.get("ended")):
            label = ", ".join(f"{a}={_yn(c)}" for a, c in answers) or "no decision answered"
            paths.append({"id": f"W{len(paths) + 1}", "answers": answers, "visits": [[v, *row] for v, row in t.items()]})
            if not must:              # no fixed days: the path's patient follows its schedule visit by visit
                last_out["out"] = out
                pid = paths[-1]["id"]
                paths[-1]["followed"] = follow(pid, f"path {label}, following the schedule", inp, walk_today, t)
            # every fixed-day visit still on this path has a date, or the answer says what it waits for
            asked_for = {str(n).split("#")[0] for p in out.get("pending_inputs") or [] if isinstance(p, dict)
                         for n in p.get("needed_for") or []}
            for v in must:
                row = t.get(v)
                if (row and not row[1] and row[0] not in ("not_applicable", "cancelled", "done", "missed")
                        and v not in asked_for and v not in repeating):
                    key = f"undated:{v}:{row[0]}"
                    if key not in flagged:
                        flagged.add(key)
                        problems.append(f"path {label}: {v} has a fixed day but no date ({row[0]}) and the answer "
                                        f"lists no pending input it waits for")
            gone = {v for v, row in t.items() if row[0] == "not_applicable" and (base0.get(v) or (None,))[0] != "not_applicable"}
            for ph in {period.get(v.split("#")[0]) for v in gone} - {None}:
                left = sorted((v for v, row in t.items() if period.get(v.split("#")[0]) == ph and row[0] not in
                               ("not_applicable", "cancelled", "done", "missed") and not row[1]), key=lambda v: order.get(v.split("#")[0], 0))
                if left:
                    key = f"phase:{ph}:{sorted(v for v in gone if period.get(v.split('#')[0]) == ph)}:{left}"
                    if key not in flagged:
                        flagged.add(key)
                        review.append(f"path {label}: {', '.join(sorted(v for v in gone if period.get(v.split('#')[0]) == ph))} "
                                      f"not needed, but {', '.join(left)} of the same phase still shown with no date - confirm against the protocol")
            return
        # the next question this patient meets: the one asked at the earliest visit (as staff would go through it)
        d = min(left, key=lambda x: (order.get(asked_where(x, out), len(order)), str(x.get("id"))))
        rest = [x for x in left if x is not d]
        drv = _driver(brief, d)
        at = asked_where(d, out)
        status_at = (t.get(at) or (None,))[0]
        if drv["id"] in inp or drv["id"] in (out.get("inputs_not_needed") or []):
            return walk(rest, inp, answers, t, out)
        if status_at in ("not_applicable", "cancelled", "on_hold"):
            # The app will not ask it here. That is only right when no answer changes this patient's schedule: a
            # question whose visit belongs to another schedule (Week 14 response asked at SS1_W14 for an SS2 patient)
            # leaves the patient stuck. The template must say where it is asked for this patient (inputs_at).
            if status_at != "on_hold" and d.get("changes_dates"):
                tried = []
                for c in drv["choices"]:
                    try:
                        o2 = m.generate_schedule({**inp, drv["id"]: c}, walk_today)
                        tried.append(json.dumps(sorted(_tbl(o2).items())))
                    except Exception:  # noqa: BLE001 - crashes are reported by run()
                        pass
                label = ", ".join(f"{a}={_yn(c)}" for a, c in answers) or "start"
                key = f"lost:{drv['id']}:{at}:{label}"
                if len(set(tried)) > 1 and key not in flagged:
                    flagged.add(key)
                    problems.append(f"path {label}: {d['id']} ({drv['id']}) changes this patient's schedule but is asked "
                                    f"at {at}, which is {status_at} on this path - the app never asks it; say where it is "
                                    f"asked for this patient in inputs_at")
            return walk(rest, inp, answers, t, out)
        runs = []
        for c in drv["choices"]:
            nxt = {**inp, drv["id"]: c}
            t2 = run(f"W{len(paths) + 1}.{d['id']}={c}", f"path {answers + [(drv['id'], c)]}", nxt, walk_today)
            if t2 is None:
                continue
            runs.append((c, nxt, t2, last_out["out"]))
        if d.get("changes_dates") and len(runs) > 1 and len({json.dumps(sorted(r[2].items())) for r in runs}) == 1:
            label = ", ".join(f"{a}={_yn(c)}" for a, c in answers) or "start"
            key = f"asked:{drv['id']}:{label}"
            if key not in flagged:
                flagged.add(key)
                review.append(f"path {label}: {d['id']} ({drv['id']}) is still asked at {at} but no answer changes "
                              f"this patient's schedule - another arm's or path's question? list it in inputs_not_needed")
        for c, nxt, t2, out2 in runs:
            walk(rest, nxt, answers + [(drv["id"], c)], t2, out2)

    t0 = run("W0", "path start: enrolled, nothing answered", walk_start, walk_today)
    if t0 is not None and decs:
        walk(decs, walk_start, [], t0, last_out["out"])
    review.extend(limits)

    lines = [f"Simulation {len(scenarios)} made-up patients (routine, missed visits, every decision answer, every "
             f"event at every stage, {len(paths)} whole paths): {len(problems)} problem(s), {len(review)} to review"]
    lines += [f"  PROBLEM {p}" for p in problems[:15]] + ([f"  ... {len(problems) - 15} more"] if len(problems) > 15 else [])
    lines += [f"  REVIEW {r}" for r in review[:15]]
    return not problems, lines, {"patients": len(scenarios), "problems": problems, "review": review,
                                 "scenarios": scenarios, "paths": paths, "limits": limits,
                                 "reached": reached}


def _yn(value) -> str:
    """A made-up answer as staff would say it: yes/no for a yes/no question, else the value."""
    return "yes" if value is True else "no" if value is False else str(value)


def walkthrough_md(sim: dict, brief: dict, rules: dict | None = None) -> str:
    """Every whole path the simulation followed, as a list a person reads against the protocol: the answers given,
    then each visit with its status and date (another arm's visits left out, as the app does)."""
    names = {str(v.get("id")): v.get("name") or v.get("id") for v in brief.get("visits") or []}
    out = ["# Walkthrough: every path, every answer", "",
           "One made-up patient per combination of answers, each question answered in the order of its visit.",
           "Read each path against the protocol: the visits shown, those not needed, the dates. Nothing here is saved.", ""]
    for r in sim.get("review") or []:
        if r.startswith("path "):
            out.append(f"- REVIEW {r}")
    dis = (rules or {}).get("disagreements") or []
    if dis:
        out += ["", "## Where the template follows the text over the brief's JSON (BRIEF_DISAGREEMENTS)", "",
                "| Item | JSON says | Text says | Page | Quote | Used | Quote found |", "|---|---|---|---|---|---|---|"]
        cell = lambda x: str(x if x is not None else "").replace("|", "/").replace("\n", " ")  # noqa: E731
        out += [f"| {cell(d.get('item'))} | {cell(d.get('json_says'))} | {cell(d.get('text_says'))} | {cell(d.get('page'))} "
                f"| {cell(d.get('quote'))} | {cell(d.get('used'))} | {cell(d.get('quote_found'))} |" for d in dis]
    extra = (rules or {}).get("more") or []
    if extra:
        out += ["", "## Logic the brief's JSON fields could not hold (`more`), to read against the template", ""]
        out += [f"- {x['kind']} {x['id']} - {x['what']}: {x['text']} (pages {', '.join(map(str, x['pages']))})" for x in extra]
    for p in sim.get("paths") or []:
        answers = ", ".join(f"{a} = {_yn(c)}" for a, c in p.get("answers") or []) or "nothing answered"
        out += ["", f"## {p['id']}: {answers}", "", "| Visit | Status | Date |", "|---|---|---|"]
        gone = []
        for v, status, target, _dose in p.get("visits") or []:
            if status == "not_applicable":
                gone.append(v)
                continue
            out.append(f"| {v} {names.get(v.split('#')[0], '')} | {status} | {target or ''} |")
        if gone:
            out.append(f"\nNot needed on this path: {', '.join(gone)}")
    return "\n".join(out) + "\n"


_EVERY = re.compile(r"every\s+(\d+)\s*(day|week)s?", re.I)


def brief_repeats(brief: dict) -> dict:
    """Visits whose brief note states a repeat interval: {visit id: interval in days}."""
    out = {}
    for v in brief.get("visits", []):
        m = _EVERY.search(str(v.get("note") or ""))
        if m:
            out[v["id"]] = int(m.group(1)) * (7 if m.group(2).lower() == "week" else 1)
    return out


def _series(out: dict, vid: str) -> list[dict]:
    rows = [e for e in out.get("visits") or [] if isinstance(e, dict)
            and str(e.get("visit") or str(e.get("id") or "").split("#")[0]) == vid and e.get("status") != "cancelled"]
    return sorted(rows, key=lambda e: int(e.get("n") or 1))


def check_repeats(m, brief: dict) -> tuple[bool, list[str]]:
    """Open-ended series: declared with the brief's interval, spaced exactly, bounded by the horizon, counted from
    the planned or actual previous visit as declared. Returns (passed, report lines)."""
    from datetime import timedelta
    declared = getattr(m, "REPEATS", None) or {}
    stated = brief_repeats(brief)
    lines, fail = [], False
    missing = sorted(set(stated) - set(declared))
    wrong = {v: (declared[v].get("every_days"), d) for v, d in stated.items() if v in declared and declared[v].get("every_days") != d}
    if missing:
        lines.append(f"Repeats not declared in REPEATS: {missing}"); fail = True
    if wrong:
        lines.append(f"Repeats with a different interval than the brief (template, brief): {wrong}"); fail = True
    if not declared:
        lines.append("Repeats none" + ("" if not stated else " (but the brief has some)"))
        return not fail, lines
    shared = getattr(m, "REPEAT_EXAMPLE", None)

    def run(inputs: dict) -> dict:
        return m.generate_schedule(inputs, inputs["today"])

    good = 0
    for vid, spec in declared.items():
        every, frm = int(spec.get("every_days") or 0), spec.get("from")
        ex = spec.get("example") if isinstance(spec.get("example"), dict) else shared    # series-specific patient first
        if not isinstance(ex, dict) or not ex.get("today"):
            fail = True
            lines.append(f"  {vid} REPEAT: no example patient (REPEATS[{vid!r}]['example'] or REPEAT_EXAMPLE, with today)")
            continue
        horizon = max(182, 4 * every)            # long intervals (12-weekly follow-up) need a longer look-ahead for 3+
        try:
            base = run({**ex, "horizon_days": horizon})
            longer = run({**ex, "horizon_days": 2 * horizon})
        except Exception as error:  # noqa: BLE001
            fail = True
            lines.append(f"  {vid} REPEAT: CRASH on its example: {error!r}")
            continue
        limit = (date.fromisoformat(str(ex["today"])[:10]) + timedelta(days=horizon)).isoformat()
        occ = [e for e in _series(base, vid) if e.get("target")]
        days = [date.fromisoformat(str(e["target"])[:10]) for e in occ]
        gaps = {(b - a).days for a, b in zip(days, days[1:])}
        problems = []
        fixed_list = every <= 0 and vid not in stated     # "months 1, 3 and 9": no interval to space or shift
        if fixed_list:
            pass                                          # only: runs, within the horizon, never shrinks (below)
        elif len(occ) < 3:
            problems.append(f"only {len(occ)} dated occurrence(s) in its example")
        elif gaps != {every}:
            problems.append(f"gaps {sorted(gaps)} days, declared {every}")
        late = [str(e["target"])[:10] for e in occ if str(e["target"])[:10] > limit]
        if late:
            problems.append(f"dated past today + horizon: {late[:3]}")
        if len([e for e in _series(longer, vid) if e.get("target")]) < len(occ):
            problems.append("a longer horizon shows fewer occurrences")
        if not fixed_list and len(occ) >= 3 and frm in ("actual", "planned"):
            second = occ[1]
            n2 = int(second.get("n") or 2)
            key = vid if n2 == 1 else f"{vid}#{n2}"
            moved = (date.fromisoformat(str(second["target"])[:10]) + timedelta(days=2)).isoformat()
            actual = {**(ex.get("actual_visit_dates") or {}), key: moved}
            try:
                after = [e for e in _series(run({**ex, "horizon_days": horizon, "actual_visit_dates": actual}), vid) if e.get("target")]
            except Exception as error:  # noqa: BLE001
                after, problems = [], problems + [f"CRASH after a late actual visit: {error!r}"]
            nxt = next((e for e in after if int(e.get("n") or 1) == int(occ[2].get("n") or 3)), None)
            if nxt:
                shift = (date.fromisoformat(str(nxt["target"])[:10]) - date.fromisoformat(str(occ[2]["target"])[:10])).days
                want = 2 if frm == "actual" else 0
                if shift != want:
                    problems.append(f"a visit 2 days late moved the next one by {shift} days; '{frm}' needs {want}")
        if problems:
            fail = True
            lines.append(f"  {vid} REPEAT: " + "; ".join(problems))
        else:
            good += 1
    lines.insert(0, f"Repeats {good}/{len(declared)} OK")
    return not fail, lines


def main(argv: list[str]) -> int:
    if len(argv) >= 2 and argv[0] == "check" and len(argv) in (4, 5):
        code = Path(argv[1]).read_text(encoding="utf-8")
        pages = json.loads(Path(argv[4]).read_text(encoding="utf-8")) if len(argv) == 5 else None
        passed, lines, coverage = check_detail(code, Path(argv[2]).read_text(encoding="utf-8"),
                                               json.loads(Path(argv[3]).read_text(encoding="utf-8")), pages)
        print(json.dumps({"passed": passed, "report": lines, "rules": coverage}))
        return 0 if passed else 1
    if len(argv) == 2 and argv[0] == "run":
        req = json.loads(sys.stdin.read() or "{}")
        print(json.dumps(run(Path(argv[1]).read_text(encoding="utf-8"), req.get("inputs") or {}, req.get("today"))))
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
