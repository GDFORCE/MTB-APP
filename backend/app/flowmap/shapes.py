"""What the program reads in a flow map, stated once and used in three places.

- `SHAPES_TEXT` goes into the drawer's instructions (draw/prompts.py), so the model writes the fields the program
  reads. The first real drawing (NCT02365467, 30 November 2026) had keyword names but no fields to go on, and the
  model invented its own:
  - a step's "from", "onlyIf" and "atVisit";
  - an ask's "role" and "name";
  - an ANSWER condition's "value";
  - "values" for a choice list;
  - conditions written as sentences.
  The checker found 569 problems, and the follower crashed on the sentences.
- `canonical()` runs when a reply is merged (draw/merge.py). It moves what the model wrote under another name to the
  name the program reads, for example an ask's "role": "investigator" to "roles": ["pi"]. It never fills in a value
  the model did not write.
- `READ_KEYS` is every field name the program reads anywhere. The checker reports any other field as field_not_read,
  because nothing would act on it.
"""

from __future__ import annotations

import copy
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

# Who enters something in the app. A participant's record is written by "pi" and "crc" (flowmap_patient_routes
# RECORD_ROLES); the trial's study-level record also by "sponsor" and "cro" (STUDY_ROLES).
PARTICIPANT_ROLES = ("pi", "crc")
STUDY_ROLES = ("sponsor", "cro", "pi", "crc")

VALUE_TYPES = ("boolean", "choice", "number", "quantity", "date", "time", "text", "event")

_ROLE_NAMES = {
    "pi": "pi", "principal investigator": "pi", "investigator": "pi", "site investigator": "pi",
    "study investigator": "pi", "treating investigator": "pi",
    "crc": "crc", "coordinator": "crc", "study coordinator": "crc", "clinical research coordinator": "crc",
    "research coordinator": "crc", "site coordinator": "crc",
    "sponsor": "sponsor", "cro": "cro",
}
_VALUE_TYPE_NAMES = {
    "enum": "choice", "category": "choice", "categorical": "choice", "select": "choice", "options": "choice",
    "bool": "boolean", "yes no": "boolean", "yesno": "boolean",
    "integer": "number", "int": "number", "float": "number", "numeric": "number", "decimal": "number",
    "string": "text", "free text": "text", "datetime": "time",
}
_CHOICE_LISTS = ("choices", "options", "values", "answers")

# Fields the model wrote that the program does not read, with where the meaning goes instead (shown by the checker).
FIELD_HINTS = {
    "onlyIf": 'Who an item applies to goes in "appliesTo", as a condition object.',
    "atVisit": 'A step done at a visit counts from it: "timing": {"anchor": {"kind": "ANCHOR-PLANNED", "step": '
               '"<visit>"}}, in that visit\'s lane.',
    "atVisits": "What is done at each visit is read from the schedule table. A step done only at some visits is "
                "one step per visit, each counting from its visit.",
    "answerType": 'An ask\'s answer is "answer": {"valueType": ...}.',
    "relativeTo": 'A period counts from "from" (forward with "within") or back from "before".',
    "records": 'An END step ends lanes ("ends", "keeps"). participation_ended is recorded by staff, never by a step.',
}

SHAPES_TEXT = """ITEM SHAPES. The program reads ONLY these fields. A field it does not read is ignored, so the rule written in
it is lost (the checker reports it). Never invent fields such as "onlyIf", "atVisit", "role" or "answerType".

ROLES (who enters it in the app): "pi" (the investigator: medical judgments, eligibility, relatedness) and "crc" (the
coordinator and site staff: dates, visits, routine data). A study-level input ("scope": "study") may also be recorded
by "sponsor" or "cro". A committee, core lab, specialist or sponsor who decides about one participant is named in the
ask's text, and their decision is entered by "pi" or "crc".

INPUT (something that happens or is measured, recorded by staff):
- event: {"id", "kind": "INPUT-EVENT", "name", "dates": ["onset"] (its date names: "effective", "onset", "awareness",
  ...), "recordedBy": ["crc"], "repeatable": true|false, "fields": {"<field>": {"valueType": ..., "choices": [...]}},
  "source"}
- value: {"id", "kind": "INPUT-VALUE", "name", "valueType": "boolean"|"choice"|"number"|"quantity"|"text",
  "choices": [...] (choice only), "unit" (quantity), "dates": ["effective"], "recordedBy": ["pi"], "repeatable",
  "source"}
ASK (a judgment a named role gives): {"id", "kind": "ASK-JUDGMENT"|"ASK-CLASSIFY"|"ASK-CONFIRM"|"ASK-PARTICIPANT"|
  "ASK-COMMITTEE", "text": "<the question>", "roles": ["pi"], "answer": {"valueType": "boolean"|"choice"|"number"|
  "text", "choices": [...]}, "source"}. Never a date or time answer.

CONDITION (on an arrow's "condition", a step's or lane's "appliesTo", a CHECK's "condition", a "where"): always an
object with a "kind", never a sentence:
- an answer: {"kind": "ANSWER", "ask": "<ask id>", "equals": <value>} or {"kind": "ANSWER", "ask": ..., "in": [...]}
- a recorded value: {"kind": "COMPARE", "input": "<input id>", "field": "value"|"<field>", "op": "=="|"!="|"<"|"<="|
  ">"|">="|"in", "value": <value>}; add "which": "latest"|"any"|"all" when the input is repeatable
- a step's status: {"kind": "STEP-STATUS", "step": "<step id>", "occurrence": 1, "is": "done"|"missed"|"not_done"}
- recent enough: {"kind": "LOOKBACK", "input": "<input id>", "within": <span>, "before": <anchor>, "where": <condition>}
- combined: {"kind": "ALL"|"ANY", "of": [<condition>, ...]}, {"kind": "NOT", "of": <condition>}
- not stated by the protocol: {"pending": "Q<n>"}

SPANS: {"kind": "OFFSET-DAYS", "days": N} (or "weeks"), {"kind": "OFFSET-MONTHS", "months": N} (or "years"),
{"kind": "OFFSET-ELAPSED", "hours": N, "minutes": N}, {"kind": "OFFSET-BUSINESS", "days": N}, {"kind": "STUDY-DAY",
"day": N}. WINDOW: {"kind": "WINDOW", "before": {"days": N}, "after": {"days": N}}. REPEAT: {"kind": "REPEAT-EVERY",
"every": <span>, "count": N | "until": {"input": "<input id>"}}.

STEP (a dated thing done for or with the participant): {"id", "kind": "VISIT"|"PROCEDURE"|"SAMPLE"|"CONTACT"|"TASK"|
"NOTIFY"|"DOSE"|"DISPENSE"|"DECISION", "name", "timing", "lane"?, "activation"?, "appliesTo"?, "source"}. Its date
comes from exactly one of:
- its lane: "lane": "<lane id>", "timing": {"anchor": {"kind": "ANCHOR-LANE-START", "lane": "<lane id>"}, "offset":
  <span>, "window": <window>, "repeat": <repeat>}
- each time an input is recorded: "timing": {"anchor": {"kind": "ANCHOR-EVENT", "input": "<input id>", "date":
  "<one of its dates>", "occurrence": "each"}, "offset": <span>} (no lane)
- an arrow: "activation": "arrow", "timing": {"anchor": {"kind": "ANCHOR-TRIGGER"}, "offset": <span>}, and an ADD
  arrow with "to": {"step": "<this id>"}
- another visit: "timing": {"anchor": {"kind": "ANCHOR-PLANNED", "step": "<visit id>"}} in that visit's lane (done at
  that visit)
Who a step or lane is for goes in "appliesTo" (a condition); "condition" and "when" are not read on a step.
- CHECK (something that must hold before a step): {"id", "kind": "CHECK", "guards": "<step id>", "condition":
  <condition>, "onFail": "block"|"warn", "text", "source"}
- END (participation ends early): started by an event (ANCHOR-EVENT, "occurrence": "each") or by an arrow
  ("activation": "arrow", ANCHOR-TRIGGER), with "ends": "all" or [lane ids] and "keeps": [lane ids]. The input
  participation_ended is built in: never draw it.

LANE: {"id", "kind": "PERIOD"|"ARM"|"CYCLE"|"COHORT"|"PARALLEL"|"SUBSTUDY"|"SEQUENCE", "name", "start": <anchor>,
"appliesTo"?, "repeat"?, "source"}. EPISODE (one run per recorded event, e.g. each SAE): {"kind": "EPISODE",
"startEach": {"input": "<input id>"}}.

ARROW: {"id", "kind", "from": {"input": id} | {"ask": id} | {"step": id, "status": "missed"|"done"|"not_done"},
"condition": <condition>, "to": {"step": id} | {"lane": id}, "source"}, plus by kind:
- MOVE: "by": <span>
- SUBSTITUTE: "with": {"step": id}
- CHANGE-INTERVAL: "every", "extendBy" or "shortenBy" (spans)
- PAUSE: "resumeWhen", "onResume": "delay"|"skip", "maxPause", "onExceed"
- SET-ANCHOR: "anchor"
- BRANCH: "branches": [{"id", "condition", "then": {"kind": "ADD"|"STOP"|..., "to": ...}}], "otherwise": {...}
"from" is read on arrows only. What a base visit counts from is its own timing, never a MOVE arrow.

NOT DRAWN (disposition "not_scheduling", with why): filing and version control of documents, record keeping,
monitoring, data-analysis rules (which image is the baseline), device accountability and shipping, and sponsor, IRB
or regulatory duties that give no participant a date. A report due by a stated time after a participant's event IS
drawn: a TASK step started by that event, with the deadline as its offset."""


def _norm(text: Any) -> str:
    return re.sub(r"[\s_\-]+", " ", str(text).strip().lower())


def _roles(value: Any) -> list[str] | None:
    """A role list with known names translated ("investigator" -> "pi"). Unknown names are kept so the checker can
    say they are not app roles."""
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return None
    out: list[str] = []
    for r in value:
        name = _ROLE_NAMES.get(_norm(r), r) if isinstance(r, str) else r
        if name not in out:
            out.append(name)
    return out


def _spec(spec: dict, where: str, notes: list[str]) -> None:
    """A value spec in place: the value type's name, and the choice list under "choices"."""
    vt = spec.get("valueType")
    if isinstance(vt, str) and vt not in VALUE_TYPES and _norm(vt) in _VALUE_TYPE_NAMES:
        spec["valueType"] = _VALUE_TYPE_NAMES[_norm(vt)]
        notes.append(f"{where}: valueType {vt!r} -> {spec['valueType']!r}")
    if spec.get("valueType") == "choice" and not spec.get("choices"):
        for key in _CHOICE_LISTS[1:]:
            if isinstance(spec.get(key), list) and all(isinstance(v, str) for v in spec[key]):
                spec["choices"] = spec.pop(key)
                notes.append(f"{where}: {key} -> choices")
                break


def _conditions(node: Any, where: str, notes: list[str], ask_from: str | None) -> None:
    """ANSWER conditions in place: "value" -> "equals"; the ask filled in only from the arrow it fires on."""
    if isinstance(node, list):
        for x in node:
            _conditions(x, where, notes, ask_from)
        return
    if not isinstance(node, dict):
        return
    if node.get("kind") == "ANSWER":
        if "equals" not in node and "in" not in node and "value" in node:
            node["equals"] = node.pop("value")
            notes.append(f"{where}: ANSWER value -> equals")
        if not node.get("ask") and ask_from:
            node["ask"] = ask_from
            notes.append(f"{where}: ANSWER ask -> {ask_from} (the ask the arrow fires on)")
    for key, value in node.items():
        if key != "source":
            _conditions(value, where, notes, ask_from)


def canonical(coll: str, item: Any) -> tuple[Any, list[str]]:
    """(the item with fields under the names the program reads, what was moved). Nothing is inferred."""
    if not isinstance(item, dict):
        return item, []
    item = copy.deepcopy(item)
    notes: list[str] = []
    where = f"{coll}.{item.get('id')}"
    if coll == "inputs":
        if "recordedBy" in item:
            fixed = _roles(item["recordedBy"])
            if fixed is not None and fixed != item["recordedBy"]:
                notes.append(f"{where}: recordedBy {item['recordedBy']!r} -> {fixed!r}")
                item["recordedBy"] = fixed
        _spec(item, where, notes)
        for name, spec in (item.get("fields") or {}).items() if isinstance(item.get("fields"), dict) else []:
            if isinstance(spec, dict):
                _spec(spec, f"{where}.fields.{name}", notes)
    elif coll == "asks":
        if not item.get("roles"):
            for key in ("role", "answeredBy", "answerer"):
                if key in item:
                    fixed = _roles(item.pop(key))
                    if fixed:
                        item["roles"] = fixed
                        notes.append(f"{where}: {key} -> roles {fixed!r}")
                    break
        elif _roles(item["roles"]) != item["roles"]:
            fixed = _roles(item["roles"])
            notes.append(f"{where}: roles {item['roles']!r} -> {fixed!r}")
            item["roles"] = fixed
        if not str(item.get("text") or "").strip():
            if str(item.get("question") or "").strip():
                item["text"] = item.pop("question")
                notes.append(f"{where}: question -> text")
            elif str(item.get("name") or "").strip():
                item["text"] = item["name"]
                notes.append(f"{where}: name -> text")
        answer = item.get("answer") if isinstance(item.get("answer"), dict) else {}
        for key in ("answerType", "valueType"):
            if key in item and not answer.get("valueType"):
                answer["valueType"] = item.pop(key)
                notes.append(f"{where}: {key} -> answer.valueType")
        for key in _CHOICE_LISTS:
            if isinstance(item.get(key), list) and not answer.get("choices"):
                answer["choices"] = item.pop(key)
                notes.append(f"{where}: {key} -> answer.choices")
                break
        if answer:
            _spec(answer, f"{where}.answer", notes)
            item["answer"] = answer
    ask_from = None
    if coll == "arrows" and isinstance(item.get("from"), dict) and isinstance(item["from"].get("ask"), str):
        ask_from = item["from"]["ask"]
    _conditions(item, where, notes, ask_from)
    return item, notes


def canonical_convention(name: str, value: Any) -> tuple[Any, list[str]]:
    """A pending marker written inside "value" ({"value": {"pending": "Q1"}}) is the pending convention itself."""
    if isinstance(value, dict) and "pending" not in value and isinstance(value.get("value"), dict) \
            and "pending" in value["value"]:
        return {"pending": value["value"]["pending"]}, [f"conventions.{name}: value.pending -> pending"]
    return value, []


# ----- every field name the program reads -----

_READERS = ("follow.py", "conditions.py", "timing.py", "check.py", "graph.py", "record.py", "library.py",
            "participation.py", "pieces.py", "sandbox.py", "draw/merge.py", "draw/run.py")
_LITERAL = re.compile(r"""["']([A-Za-z][A-Za-z0-9_]*)["']""")


@lru_cache(maxsize=1)
def read_keys() -> frozenset[str]:
    """Every identifier-like string literal in the modules that read maps, plus the app's flow-map screens. Generous
    on purpose: a field is reported as not read only when its name appears nowhere in that code."""
    here = Path(__file__).resolve().parent
    sources = [here / name for name in _READERS]
    screens = here.parents[2] / "frontend" / "src" / "features" / "flowmap"
    if screens.is_dir():
        sources += sorted(screens.glob("*.ts")) + sorted(screens.glob("*.tsx"))
    keys: set[str] = set()
    for path in sources:
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        keys |= set(_LITERAL.findall(text))
        if path.suffix in (".ts", ".tsx"):  # property reads: spec.choices, ask.roles
            keys |= set(re.findall(r"\.([A-Za-z][A-Za-z0-9_]*)\b", text))
    for hint in FIELD_HINTS:
        keys.discard(hint)
    return frozenset(keys)
