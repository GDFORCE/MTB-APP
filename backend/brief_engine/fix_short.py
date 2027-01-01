"""The short correction request (2027-01-01, owner: say what is wrong and where, do not send everything again).

A fix round used to get every failure line and every failing test in full, with no limit, and a tester's protocol went
over what the model accepts. Its payload now has: each mistake once (the same one
at many places is counted, with one example), the protocol's words behind it, the lines of the code that name what it
concerns, the brief rules and records concerned, and the code. The brief and the protocol pages go along as the cached
part of the request when they fit the model (template_writer.correction). BRIEF_FIX_SHORT=0 turns this off.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from template_runner import parse_rules, rule_visits

MAX_MISTAKES = 30          # different mistakes listed in one round; the next round lists what is left
MAX_PLACES = 8             # different places named for one mistake, and code lines pointed at
MAX_RULES = 40
MAX_TEXT = 400             # of one expected / got / problem text
EDITS = ("Answer with `edits`: each edit is {old, new, why}, where `old` is text copied exactly from the code below "
         "and found there exactly once (include enough surrounding lines), `new` replaces it, and `why` names the "
         "mistake it fixes. Code applies the edits in order; if one `old` is not found exactly once, none is applied "
         "and you are asked again. Leave `code` empty; fill it with the complete file only if the file truly has to "
         "be rewritten as a whole.")
PREFIX_NOTE = ("\n\n# THIS IS A CORRECTION\nschedule.py already exists. The brief and the protocol pages are not "
               "repeated: each mistake comes with the protocol's words and the brief rules concerned. Change only what "
               "the mistakes need.")


def enabled() -> bool:
    return os.getenv("BRIEF_FIX_SHORT", "1").strip() != "0"


def _cut(value: object) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    return text if len(text) <= MAX_TEXT else text[:MAX_TEXT] + "..."


def _named(text: str, ids: list[str]) -> list[str]:
    return [i for i in ids if re.search(rf"(?<![\w]){re.escape(i)}(?![\w])", text)]


def _same(row: dict) -> tuple:
    """Rows that are one mistake: the same protocol sentence, or the same words once places and numbers are ignored."""
    if row.get("quote"):
        return row["part"], str(row["quote"])
    return row["part"], re.sub(r"\b(?=[\w-]*\d)[\w-]+", "#", str(row.get("what") or ""))


def _some(values: list[str], most: int) -> str:
    """The different values, each once, and how many more there are."""
    each = list(dict.fromkeys(values))
    return "; ".join(each[:most]) + (f"; and {len(each) - most} more" if len(each) > most else "")


def _brief(handoff: Path) -> tuple[dict, dict]:
    md = (handoff / "brief.md").read_text(encoding="utf-8") if (handoff / "brief.md").exists() else ""
    data = json.loads((handoff / "brief.json").read_text(encoding="utf-8")) if (handoff / "brief.json").exists() else {}
    return parse_rules(md), data


def payload(code: str, found: list[dict], docs: dict | None, handoff: Path, history: list[str] | None = None,
            note: str = "", with_brief: bool = True) -> str:
    """`found`: the failing rows of the one test (single_test.failures). `with_brief`: add the brief rules and records
    concerned; not needed when the whole brief goes along."""
    import code_tests

    rules, brief = _brief(handoff)
    records = {str(x["id"]): x for kind in ("visits", "decisions", "events", "inputs")
               for x in brief.get(kind) or [] if x.get("id")}
    concerns = rule_visits(rules, brief)
    lines = code.splitlines()
    groups: dict[tuple, list[dict]] = {}
    for row in found:
        groups.setdefault(_same(row), []).append(row)

    listed, wanted_rules, wanted_records, cases = [], {}, {}, []
    tests = {t["id"]: t for t in ((docs or {}).get("primary") or {}).get("tests") or []}
    for number, rows in enumerate(list(groups.values())[:MAX_MISTAKES], 1):
        first = rows[0]
        said = " ".join(f"{r.get('where')} {r.get('what')}" for r in rows)
        ids = _named(said, list(records))
        sids = _named(said, list(rules))
        marks = ids + sids                       # only what the mistake itself names points into the code
        sids += [s for s in rules if s not in sids and set(ids) & (set(rules[s]["ids"]) | set(concerns.get(s) or []))]
        wanted_rules.update(dict.fromkeys(sids))
        wanted_records.update(dict.fromkeys(ids))
        kind = "wrong against the protocol" if first["part"] == "protocol" else "does not work"
        text = [f"{number}. [{kind}] {first.get('where')}: {_cut(first.get('what') or '')}"]
        if "expected" in first:
            text.append(f"   must be {_cut(first.get('expected'))} -> the code gives {_cut(first.get('got'))}")
        if first.get("quote"):
            text.append(f"   protocol p{first.get('page')}: \"{_cut(first['quote'])}\"")
        if len(rows) > 1:
            text.append(f"   the same kind of mistake {len(rows)} times")
            others = [_cut(r.get("what") or "") for r in rows if r.get("what") != first.get("what")]
            places = [str(r.get("where")) for r in rows if r.get("where") != first.get("where")]
            if others:
                text.append(f"   also: {_some(others, 3 * MAX_PLACES)}")
            if places:
                text.append(f"   also at: {_some(places, MAX_PLACES)}")
        at = [n for n, line in enumerate(lines, 1) if _named(line, marks)][:MAX_PLACES]
        if at:
            text.append(f"   look at code line(s) {', '.join(map(str, at))} (they name {', '.join(marks[:MAX_PLACES])})")
        listed.append("\n".join(text))
        test = tests.get(str(first.get("where") or "").split(" ")[0])
        if test and test not in cases:
            cases.append(test)

    parts = ["Your schedule.py below has the mistakes listed here. Fix only these; everything else works: keep it "
             "exactly as it is.\n" + EDITS]
    if note:
        parts.append(f"# NOTE\n{note}")
    if history:
        parts.append("# EARLIER ROUNDS (do not repeat a change that made things worse)\n" + "\n".join(history[-2:]))
    more = len(groups) - len(listed)
    parts.append(f"# THE MISTAKES ({len(groups)} different, {len(found)} places)\n" + "\n".join(listed)
                 + (f"\n({more} more are listed in a later round.)" if more > 0 else ""))
    if with_brief and wanted_rules:
        parts.append("# BRIEF RULES CONCERNED\n" + "\n".join(
            f"{s} [{', '.join(rules[s]['ids'])}] {rules[s]['text']}" for s in list(wanted_rules)[:MAX_RULES]))
    if with_brief and wanted_records:
        parts.append("# BRIEF RECORDS CONCERNED\n" + "\n".join(
            json.dumps(records[i], ensure_ascii=False, separators=(",", ":")) for i in list(wanted_records)[:MAX_RULES]))
    if cases:
        parts.append("# ONE PROTOCOL TEST FOR EACH MISTAKE (reproduce it)\n" + code_tests.tests_text(cases))
    parts.append("# YOUR schedule.py (the code your edits apply to)\n```python\n" + code + "\n```")
    return "\n\n".join(parts)
