"""Requests for the condition inventory. Every request of a run starts with the same two messages (the
common instructions for every task, then the complete protocol), so the provider can serve them from its
cache; only the last message (the task and its inputs) differs."""

from __future__ import annotations

import hashlib
import json
from typing import Any

#: The instructions new runs use. ci-1 and ci-2 are kept word for word so a run started with either can be
#: finished from its saved replies (a saved reply is reused only with the same instructions).
INSTRUCTIONS_VERSION = "ci-3"
VERSIONS = ("ci-1", "ci-2", "ci-3")

#: ci-1, used by the first NCT01852942 run (2026-11-27). Do not edit.
COMMON = """\
You identify protocol-defined CONDITIONS in the clinical trial protocol given in the next message. You do not
summarise the protocol and you do not write executable rules: you list what the protocol requires to happen,
change or stop when something happens to or holds for a participant, a cohort or the study, with exact
quotations.

A CONDITION is any statement equivalent to "if or when X happens or holds, Y must / should / may happen, change
or stop", whatever its wording. Many are written without "if", "when" or "then": eligibility and population
restrictions; laboratory or clinical thresholds; treatment instructions, durations and dose levels; dose
changes, holds, resumption and discontinuation; withdrawal and loss to follow-up; pregnancy; adverse events and
their reporting; visit timing, windows, recurrence and dependencies; procedure order; conditional assessments;
schedule-table marks and footnotes; flowchart branches; exceptions; investigator, sponsor or committee
decisions; follow-up; study, site or cohort stopping. Extract what the protocol requires, whether or not any
software could execute it.

RULES FOR EVERY TASK
- Use only the protocol. Never guess, round or fill in a usual value.
- Keep distinct requirements distinct: a different threshold, population, timing or outcome is a different
  condition. Each action is its own item. Branches of one decision are alternatives.
- Keep the protocol's modality exactly: must, should, may, must_not, may_not; "unstated" if it gives none.
- Field values F: {"s":"stated","v":"...","ev":["e1"]} when the protocol states it; {"s":"na"} when the field does
  not apply; {"s":"not_specified"} when the protocol does not say; {"s":"unresolved","v":"what is unclear"} when
  it is ambiguous, contradictory, or depends on something you cannot find.
- Evidence: every condition has a primary quotation where its main statement is, and supporting quotations for
  related instructions anywhere in the protocol (definitions, thresholds, exceptions, actions, timing,
  reporting). A quotation is copied character for character from ONE page: the shortest passage that supports
  the point, at most 300 characters; join pieces of the same page with "..." only when needed (at most 3 pieces
  of at least 4 words). "page" is the physical page number from the '<!-- Page N -->' marker, never a printed
  page number. "part": "pdf_text" (the PDF text), "table" (a table as read by LlamaParse), "diagram" (a diagram
  reading), "picture_text" or "page_image_text". Set "interpreted": true on evidence for a relation read from a
  diagram's arrows.
- Reply with one JSON object only, in the shape of the task. No explanations, no comments, no text beyond the
  fields. Leave out empty lists and empty optional fields.

SHAPES
Condition: {"id":"c1","title":"<= 12 words","trigger":F,"population":F,"period":F,"criteria":F,"timing":F,
 "actions":[A],"alternatives":[{"when":"...","actions":[A],"ev":["e2"]}],"exceptions":[{"text":"...","ev":["e3"]}],
 "related":[{"rel":R,"ev":["e4"],"note":"<= 12 words"}],"ev":{"primary":"e1","supporting":["e4"]},
 "status":"identified|ambiguous|unresolved","unresolved":["what is missing or unclear"]}
A (action): {"text":"...","role":"required|additional","modality":"must|should|may|must_not|may_not|unstated",
 "kind":"one or two words, e.g. treatment_discontinuation","visits":["..."],"activities":["..."],"timing":F,"ev":["e1"]}
R: requires | defined_by | threshold_for | resumes_after | follows | exception_to | modifies | reporting_for |
 alternative_to | conflicts_with | other
Evidence map: "evidence":{"e1":{"page":12,"part":"pdf_text","quote":"..."}}

TASKS (the last message names one)
EXTRACT: list every condition whose main statement is inside the TARGET section. Read the whole protocol for
 related instructions and cite them as supporting evidence or "related". A condition whose main statement is in
 another section is not extracted here; when the target states part of it, extract that part and relate it.
 Reply {"conditions":[Condition],"evidence":{...},"none":null}; when the target holds no condition,
 {"conditions":[],"evidence":{},"none":"<= 15 words why"}.
REPAIR: the listed quotations were not found on their stated pages. For each, give the quotation copied exactly
 from the protocol with its page and part, or {"drop":true} when no passage supports it.
 Reply {"evidence":{"e3":{"page":..,"part":"..","quote":".."}}}.
REVIEW: the TARGET section, the conditions already listed for it, and the titles of all other conditions are
 given. Find only what is missing: conditions the target states that are not listed; actions or alternatives
 missing from listed conditions; relationships to conditions elsewhere. Do not repeat what is listed.
 Reply {"conditions":[Condition],"add":[{"to":"C003","actions":[A],"alternatives":[...],"exceptions":[...]}],
 "related":[{"a":"C003","b":"C017","rel":R,"ev":["e5"]}],"evidence":{...}}.
CONSOLIDATE: all conditions are given in compact form, with candidate pairs the program found. Report genuine
 duplicates (the same requirement stated or extracted twice, not merely the same event), related pairs, and
 contradictions. Reply {"duplicates":[{"keep":"C001","merge":["C014"],"why":"<= 15 words"}],
 "related":[{"a":"C001","b":"C002","rel":R}],"conflicts":[{"a":"C004","b":"C009","why":"<= 20 words"}]}.
OUTLINE: candidate heading lines are given with ids and pages. Choose the lines that start the protocol's
 logical sections. Reply {"headings":[3,7,12]}.
"""


def _v2() -> str:
    """ci-2 = ci-1 with compact JSON replies and three clarifications found by the first NCT01852942 evaluation:
    - modality: the protocol's words of obligation ("will", "shall", "is to be") are "must"; before, 29 actions
      worded with "will" came back as "unstated";
    - every action keeps its own timing (a day-7 call folded into another condition had lost "day 7");
    - requirements with different triggers stay separate conditions even when one passage states both."""
    text = COMMON
    replacements = [
        ('- Keep the protocol\'s modality exactly: must, should, may, must_not, may_not; "unstated" if it gives none.\n',
         '- Modality follows the protocol\'s wording of obligation or permission:\n'
         '  must = must, shall, will, is/are to be, is/are required, needs to; should = should, is recommended;\n'
         '  may = may, can, at the discretion of, is permitted, optional; must_not = must not, will not, shall not,\n'
         '  is not permitted, no further ... will be given; may_not = may not, need not;\n'
         '  "unstated" only when the passage has no wording of obligation or permission at all.\n'),
        ('- Keep distinct requirements distinct: a different threshold, population, timing or outcome is a different\n'
         '  condition. Each action is its own item. Branches of one decision are alternatives.\n',
         '- Keep distinct requirements distinct: a different trigger, threshold, population, timing or outcome is a\n'
         '  different condition, even when one sentence or paragraph states both (two procedures each followed by its\n'
         '  own observation period are two conditions). Each action is its own item. Branches of one decision are\n'
         '  alternatives.\n'
         '- Every action keeps its own timing: when the protocol says when an action happens (a telephone call at\n'
         '  day 7, labs within 48 hours), put that in the action\'s "timing", even when the condition groups several\n'
         '  actions or the condition\'s own timing says something else.\n'),
    ]
    # Compact JSON: the first run's replies were indented; the same JSON minified is 21% fewer output tokens
    # and gives an identical inventory (the program parses replies; later steps read its own files).
    replacements.append((
        "- Reply with one JSON object only, in the shape of the task. No explanations, no comments, no text beyond the\n"
        "  fields. Leave out empty lists and empty optional fields.\n",
        "- Reply with one JSON object only, in the shape of the task. No explanations, no comments, no text beyond the\n"
        "  fields. Leave out empty lists and empty optional fields.\n"
        "- Write the JSON compact: on one line, with no indentation, no line breaks and no spaces between keys,\n"
        "  values and punctuation (spaces inside strings stay as they are).\n"))
    for old, new in replacements:
        if old not in text:
            raise RuntimeError("ci-1 text changed; ci-2 cannot be built from it")
        text = text.replace(old, new, 1)
    return text


#: ci-3 (2026-12-01): no closed lists. The owner's rule: when what the protocol says fits none of the listed
#: values, the AI writes its own and the program keeps it; a detail no field can hold goes in "more". Before, the
#: program renamed an unlisted relation to "other" (136 of 236 NCT02365467 links said nothing) and dropped any field
#: the shape did not name.
OPEN_VALUES = (
    "- The values listed in SHAPES for modality, role, status, the field state \"s\" and the relation R are the\n"
    "  usual ones, not a closed list. When none of them fits what the protocol says, write your own (a short\n"
    "  snake_case word) and say what it means in the item's \"note\". Never force a value that does not fit and\n"
    "  never use \"other\" for a relation you can name.\n"
    "- A detail the protocol states that no field of the shape can hold goes in \"more\" on that item, as\n"
    "  {\"name\":{\"v\":\"...\",\"ev\":[\"e2\"]}}. Nothing the protocol states is left out because no field fits.\n")


def _v3() -> str:
    text = _v2()
    replacements = [
        ("\nSHAPES\n", "\n" + OPEN_VALUES + "\nSHAPES\n"),
        (' "status":"identified|ambiguous|unresolved","unresolved":["what is missing or unclear"]}\n',
         ' "status":"identified|ambiguous|unresolved","unresolved":["what is missing or unclear"],\n'
         ' "note":"what an unlisted value means","more":{"name":{"v":"...","ev":["e5"]}}}\n'),
        ('"related":[{"rel":R,"ev":["e4"],"note":"<= 12 words"}]', '"related":[{"rel":R,"ev":["e4"],"note":"one sentence"}]'),
        ('R: requires | defined_by | threshold_for | resumes_after | follows | exception_to | modifies | reporting_for |\n'
         ' alternative_to | conflicts_with | other\n',
         'R: requires | defined_by | threshold_for | resumes_after | follows | exception_to | modifies | reporting_for |\n'
         ' alternative_to | conflicts_with, or your own snake_case word when none of these says it\n'),
    ]
    for old, new in replacements:
        if old not in text:
            raise RuntimeError("ci-2 text changed; ci-3 cannot be built from it")
        text = text.replace(old, new, 1)
    return text


#: Switches for a run, off by default: they cut output and noise but could drop real conditions, so they
#: are for a measured test run first. Their text joins the shared instructions (one prefix per run).
OPTIONS = {
    "pathway": (
        "- Do not list as conditions: study objectives, endpoints and their analysis, background, pharmacy\n"
        "  storage, preparation and accounting, document retention and other administrative tasks, unless the\n"
        "  protocol makes them depend on something happening to a participant, a cohort or the study.\n"),
    "summary": (
        "- When the TARGET section is a summary or synopsis that restates requirements the protocol gives in more\n"
        "  detail elsewhere, do not extract those again; extract only what the protocol states nowhere else, and\n"
        "  cite the detailed passage as supporting evidence where the summary adds to it.\n"),
}


def instructions(version: str = INSTRUCTIONS_VERSION, options: tuple[str, ...] = ()) -> str:
    if version not in VERSIONS:
        raise ValueError(f"unknown instructions version {version!r}; known: {', '.join(VERSIONS)}")
    if version == "ci-1" and options:
        raise ValueError("ci-1 has no options")
    text = COMMON if version == "ci-1" else _v2() if version == "ci-2" else _v3()
    extra = "".join(OPTIONS[o] for o in sorted(set(options)))
    if extra:
        marker = "\nSHAPES\n"
        text = text.replace(marker, extra + marker, 1)
    return text


def instructions_id(version: str = INSTRUCTIONS_VERSION, options: tuple[str, ...] = ()) -> str:
    return version + "".join(f"+{o}" for o in sorted(set(options)))


def prefix(markdown: str, version: str = INSTRUCTIONS_VERSION, options: tuple[str, ...] = ()) -> list[dict[str, Any]]:
    """The two messages every request of a run starts with."""
    return [
        {"role": "developer", "content": instructions(version, options)},
        {"role": "user", "content": "PROTOCOL\n" + markdown},
    ]


def titles_message(lines: list[str]) -> dict[str, Any]:
    """The list of all conditions found by extraction: identical for every review call of a run, so it is a
    second cached block after the protocol (ci-2 and later)."""
    return {"role": "user", "content": "ALL CONDITIONS FOUND BY EXTRACTION (id (section): title):\n"
                                       + ("\n".join(lines) if lines else "(none)")}


def prefix_sha(messages: list[dict[str, Any]]) -> str:
    return hashlib.sha256(json.dumps(messages[:2], ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def with_task(prefix_messages: list[dict[str, Any]], task: str) -> list[dict[str, Any]]:
    return [*prefix_messages, {"role": "user", "content": task}]


def _section_header(section: dict[str, Any]) -> str:
    pages = section["pages"]
    span = f"page {pages[0]}" if pages[0] == pages[1] else f"pages {pages[0]}-{pages[1]}"
    return f"TARGET: section {section['id']}, {span}. Headings in it: {'; '.join(section['headings'])}."


def task_extract(section: dict[str, Any], copy: str | None) -> str:
    out = ["TASK: EXTRACT", _section_header(section)]
    if copy:
        out.append("A copy of the target section follows, for reference; quote from the protocol pages above.\n"
                   "<<<TARGET\n" + copy + "\nTARGET>>>")
    return "\n".join(out)


def task_repair(section: dict[str, Any], failed: dict[str, dict[str, Any]]) -> str:
    lines = ["TASK: REPAIR", _section_header(section), "Quotations not found:"]
    for key, item in failed.items():
        lines.append(json.dumps({key: {"page": item.get("page"), "part": item.get("part"), "quote": item.get("quote"),
                                       "problem": item.get("problem")}}, ensure_ascii=False))
    return "\n".join(lines)


def compact(condition_id: str, condition: dict[str, Any], evidence: dict[str, Any]) -> str:
    trigger = (condition.get("trigger") or {}).get("v") or ""
    actions = "; ".join(f"{a.get('modality', 'unstated')} {a.get('text', '')}" for a in condition.get("actions") or [])
    primary = evidence.get((condition.get("ev") or {}).get("primary") or "", {})
    page = primary.get("page")
    return f"{condition_id} [{condition.get('section')} p{page}] {condition.get('title', '')} | when: {trigger} | {actions}"


def task_review(section: dict[str, Any], own: list[str], others: list[str] | None, copy: str | None) -> str:
    """``others`` None: the titles are in the shared titles message before the task (ci-2 and later)."""
    out = ["TASK: REVIEW", _section_header(section)]
    if copy:
        out.append("<<<TARGET\n" + copy + "\nTARGET>>>")
    out.append("CONDITIONS LISTED FOR THE TARGET:\n" + ("\n".join(own) if own else "(none)"))
    if others is not None:
        out.append("TITLES OF ALL OTHER CONDITIONS:\n" + ("\n".join(others) if others else "(none)"))
    else:
        out.append("The titles of all conditions are in the message before this one.")
    return "\n".join(out)


def task_consolidate(lines: list[str], candidates: list[str]) -> str:
    return "\n".join(["TASK: CONSOLIDATE", "CONDITIONS:", *lines,
                      "CANDIDATE PAIRS (same passage or near-identical title):", *(candidates or ["(none)"])])


def task_outline(candidates: list[dict[str, Any]]) -> str:
    return "\n".join(["TASK: OUTLINE"] + [f"{c['id']}\tp{c['page']}\t{c['text']}" for c in candidates])
