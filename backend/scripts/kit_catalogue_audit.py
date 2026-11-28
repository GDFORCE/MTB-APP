"""Inventory the shared schedule catalogue and map each entry to kit capabilities."""

import argparse
from collections import Counter
import csv
from dataclasses import dataclass
from datetime import date, timedelta
import hashlib
import html
import json
from pathlib import Path
import re
import subprocess


ROW = re.compile(r"^\|\s*\**(G[1-7]\.\d{2}\.\d{2,3})\**\s*\|")
SHARE_COUNTS = (16, 20, 24, 25, 35, 33, 39)

# Each Level 2 family is mapped to its first mechanism to investigate. Additional
# requirements are classified from the individual row and can override this lead.
FAMILIES = (
    "date date month date repeat date anchor anchor anchor window window window window procedure date event",
    "repeat repeat repeat repeat repeat procedure repeat repeat repeat repeat repeat repeat event repeat anchor anchor window repeat pause parallel",
    "phase phase phase arm arm arm phase phase window decision phase phase phase dose decision phase phase phase phase phase phase event decision restart",
    "date arm arm arm arm arm decision decision decision decision arm dose decision phase event restart dose dose decision arm phase arm arm arm parallel",
    "decision decision measure measure measure decision event pause dose dose pause visit_status dose history event event event decision decision decision event event event event event decision procedure decision decision decision repeat decision pause event restart",
    "anchor anchor anchor last_dose anchor anchor procedure event event timepoint event event event event event event event event event event event window window parallel date_selection date_selection repeat restart event event timepoint timepoint timepoint",
    "window window decision event parallel decision event arm decision event phase arm measure dose pause pause adaptive allocation study dose arm arm study study parallel parallel parallel phase decision parallel anchor window repeat restart restart arm event interaction discovery",
)

# A candidate points to a mechanism and its evidence. It does not assert that a
# particular protocol interpretation or combination has been tested.
MECHANISMS = {
    "date": ("Anchor and offset_days", "timing.from and offset"),
    "month": ("CALENDAR_MONTHS; month convention must be stated", "Span and Align; month convention must be stated"),
    "repeat": ("repeat, stages, overrides, and stop rules", "Repeat, overrides, and stop_at"),
    "anchor": ("start, relative, ask, or set_by_visit", "Anchor and DateRef"),
    "window": ("Visit day window and limited minimum-gap checks", "Window and timing.constraints"),
    "procedure": ("KitProcedure conditions, instructions, and timepoints", "ProcedureUse and Timepoint"),
    "event": ("Logged events, rules, and event visits", "Event, Trigger, and Effect"),
    "pause": ("Visit checks and shift/skip pause", "Check, pause, reschedule, and Effect.scope"),
    "parallel": ("Independent visit definitions and anchors", "Independent Visit and Repeat definitions"),
    "phase": ("Phase facts, visit conditions, and event transitions", "Phase, Condition, and Rule"),
    "arm": ("Recorded arm or cohort answer and include_if", "Design, recorded answers, and Condition"),
    "decision": ("KitCondition, answers, and pending fact evaluation", "Condition, Trigger.answer, and Rule"),
    "dose": ("Dose levels, visit checks, and dose changes", "Dose, Check, and dose_change"),
    "restart": ("No general native restart or re-enrolment operation", "Effect.restart; attempt state and assignment require review"),
    "measure": ("Measured values, limits, and visit checks", "Measure, Limit, Condition.measure, and Trigger.measure"),
    "history": ("Visit, event, and adaptive history have bounded uses", "Condition.count and visit streaks; wider history requires review"),
    "visit_status": ("Visit status predicate; limited event-triggered changes", "Trigger.visit and Condition.visit"),
    "last_dose": ("last_visit; may fall back to a planned occurrence", "last_visit and DateRef; strict actual semantics need review"),
    "timepoint": ("Dose/check-in clock and relative sampling; day-based visit engine", "Timepoint, Span, and DateRef; timestamp facts need review"),
    "date_selection": ("No native composite reference; calc v1 can compare known date facts", "DateRef has no composite selection operator"),
    "adaptive": ("History-based interval steps and recorded staff recommendations", "Repeat.adaptive and runtime observations"),
    "allocation": ("Recorded assignments and staff decisions", "Descriptive allocation and recorded decisions"),
    "study": ("Manually confirmed study effects and phase matching", "StudyEvent and Phase; manual confirmation"),
    "interaction": ("Compose visit, condition, event, and repeat mechanisms", "Compose Timing, Condition, Trigger, Scope, and Effect"),
    "discovery": ("Pattern blocker or review point", "PatternRule or OpenPoint"),
}


@dataclass(frozen=True)
class Requirement:
    label: str
    expression: re.Pattern
    current: str
    proposed: str


def flag(label, expression, current="review", proposed="review"):
    return Requirement(label, re.compile(expression, re.IGNORECASE), current, proposed)


# These are evidence-backed signposts, not a statistical coverage classifier.
# Require an explicit phrase before assigning a specific gap to a row.
REQUIREMENTS = (
    flag("Strict actual reference", r"\blast actual dose\b|\bfinal received dose\b|\bactual[- ]only\b|\buntil (?:the )?actual (?:date|dose|visit|time) (?:is |becomes )?known\b", "gap", "gap"),
    flag("Sub-day visit or deadline", r"\b(?:second|minute|hour)[- ]based (?:visit|window|interval|repetition|deadline|offset)\b|\b(?:within|at least) \d+(?:[–-]\d+)? hours?\b|\b\d+(?:[–-]\d+)? hours? (?:after|before|from)\b", "review", "candidate"),
    flag("Elapsed-time washout", r"[- ]hour washout|washout of \d+ elapsed hours", "gap", "candidate"),
    flag("Second-level timing", r"\bsecond[- ]based\b|\bseconds? (?:after|before|from|apart)\b|\bwithin \d+ seconds?\b", "gap", "gap"),
    flag("Time zone or clock transition", r"time[- ]zones?|daylight saving|\bDST\b|local clock change|UTC offset", "gap", "gap"),
    flag("Calendar month convention", r"calendar[- ]months?|month[- ]end|original day restoration|leap[- ]year monthly", "candidate", "candidate"),
    flag("Business day or weekday convention", r"business[- ]days?|working[- ]days?|non[- ]working|weekday", "candidate", "candidate"),
    flag("Holiday calendar", r"\bholidays?\b", "gap", "candidate"),
    flag("Ordinal weekday in month", r"ordinal weekday|(?:first|second|third|fourth|last) (?:monday|tuesday|wednesday|thursday|friday|saturday|sunday) (?:of|in) (?:every |each |the )?(?:calendar )?month", "gap", "gap"),
    flag("Procedure or infusion timestamp", r"(?:procedure|infusion) (?:start|end|completion) (?:timestamp|time)|date[- ]time anchor|missing timestamp precision|same[- ]day multi(?:ple)? (?:visits|sessions)", "review", "review"),
    flag("Visit or dose window outside the day grid", r"(?:hour|minute)[- ]based (?:symmetrical |asymmetrical |event )?window|\b(?:bounded|pre[- ]event) (?:minute|hour)[- ]based window\b", "review", "candidate"),
    flag("Exclusive, infeasible, or targetless window", r"exclusive (?:lower|upper) boundary|no feasible date|no nominal target|targetless window", "review", "review"),
    flag("Single occurrence effect", r"only (?:the |this )?(?:next|current|triggering|affected) (?:visit|cycle|occurrence|dose)|\b(?:this|next) (?:visit|cycle|occurrence|dose) only\b|\bone[- ]occurrence effect\b", "review", "candidate"),
    flag("Missed-visit streak", r"consecutive missed visits|successive (?:encounters|visits) are missed|missed[- ]visit streak", "gap", "candidate"),
    flag("Missed-dose streak", r"consecutive missed[- ]doses?|consecutive miss threshold|successive missed doses|missed[- ]dose streak", "gap", "gap"),
    flag("History count or cumulative threshold", r"cumulative (?:exposure|dose|delay|duration|count|number|toxicity|treatment|holds?)|rolling (?:average|window|count)|consecutive (?:qualifying|normal|abnormal) (?:results|assessments|values)", "review", "review"),
    flag("Earliest or latest reference input", r"\b(?:earlier|later|earliest|latest) of (?:two|three|multiple|all|several|[A-Z] (?:or|and) [A-Z])\b|whichever (?:qualifies|occurs|happens) (?:first|last)", "review", "review"),
    flag("Window referenced to another fact", r"window (?:anchored to|measured from|counts from|calculated from) (?:another|different|two|the previous|actual)|multiple (?:competing|overlapping) (?:timing |window )?constraints|window intersection", "review", "candidate"),
    flag("Independent or concurrent schedules", r"independent (?:continuing |parallel |routine )?(?:assessments?|imaging|follow[- ]up|schedule|repetition)|parallel (?:schedules?|pathways?)|unaffected (?:schedules?|activities|visits)", "candidate", "candidate"),
    flag("Collision or competing effects", r"coalesc|priority order|rule precedence|conflicting (?:rules|effects|constraints)|collision|competing (?:rules|actions|effects)", "review", "review"),
    flag("Study or cohort decision", r"study[- ]wide|cohort[- ]level|site[- ]level|committee decision|medical monitor decision", "review", "review"),
    flag("Automatic study or cohort detection", r"automatic(?:ally)? (?:detect|infer|derive|trigger|close|confirm).{0,65}(?:study|cohort|site)|(?:study|cohort|site).{0,65}automatic(?:ally)? (?:detect|infer|derive|trigger|close|confirm)", "gap", "gap"),
    flag("Allocation algorithm", r"adapt(?:ive|s|ation) (?:randomization|randomisation)|allocation (?:ratio|probabilit(?:y|ies)|algorithm) changes?|randomization (?:probabilit(?:y|ies)|algorithm)|randomisation (?:probabilit(?:y|ies)|algorithm)", "external", "external"),
    flag("Human authorization", r"\b(?:authorized|authorised|investigator|committee|medical monitor|sponsor) (?:decision|approval|authorization|authorisation)\b|pending (?:clinical )?authorization", "review", "review"),
    flag("Re-screening or re-entry", r"re[- ]screen|re[- ]entry|re[- ]enrol|re[- ]randomi[sz]", "review", "review"),
    flag("Amendment or version routing", r"protocol amendment|amendment[- ]specific|protocol version|version migration|version[- ]specific", "review", "review"),
    flag("Lifecycle or historical trace", r"complete (?:[\w-]+ ){0,7}(?:history|lifecycle|audit|traceability)\b|audit trail|correction history|historical preservation", "review", "review"),
    flag("Obligation or reporting deadline", r"reporting (?:deadline|window)|report within|notification deadline|notify within", "gap", "candidate"),
    flag("Protocol-specific formula or convention", r"protocol[- ]specific (?:formula|calculation|algorithm|calendar|rule|dependency graph|propagation scope)|custom (?:formula|algorithm|calculation|calendar)", "review", "review"),
    flag("Blinding or access boundary", r"unblind|blinded roles?|role[- ]based (?:access|visibility)|masked (?:result|assignment)", "review", "review"),
)

@dataclass(frozen=True)
class Entry:
    code: str
    title: str
    description: str
    example: str
    batch: int
    line: int


def read_messages(path):
    text = path.read_text(encoding="utf-8-sig")
    if text.lstrip().startswith("["):
        return json.loads(text)
    stream = re.search(r'streamController\.enqueue\(("(?:\\.|[^"\\])*")\)', text)
    if stream is None:
        raise ValueError("Could not find the shared conversation stream")
    data = json.loads(json.loads(stream[1]).split("\n", 1)[0])

    def obj(index):
        return {data[int(key[1:])]: value for key, value in data[index].items()}

    conversation_index = data.index("linear_conversation")
    conversation = next(value[f"_{conversation_index}"] for value in data
                        if isinstance(value, dict) and f"_{conversation_index}" in value)
    messages = []
    for index in data[conversation]:
        node = obj(index)
        if node.get("message", -1) < 0:
            continue
        message = obj(node["message"])
        author = data[obj(message["author"])["role"]]
        content = obj(message["content"])
        if author == "assistant" and data[message["recipient"]] == "all" and data[content["content_type"]] == "text":
            meta = obj(message["metadata"]) if message.get("metadata", -1) >= 0 else {}
            hidden = meta.get("is_visually_hidden_from_conversation", -1)
            if hidden < 0 or data[hidden] is not True:
                messages.append((author, "\n".join(data[i] for i in data[content["parts"]] if isinstance(data[i], str))))
    return messages


def inventory(messages):
    entries = {}
    references = []
    batches = [message for author, message in messages if author == "assistant" and "LEVEL 3" in message[:300].upper()]
    if len(batches) != 19:
        raise ValueError(f"Expected 19 catalogue batches, found {len(batches)}")
    for batch, message in enumerate(batches, 1):
        for line_number, line in enumerate(message.splitlines(), 1):
            match = ROW.match(line)
            if match is None:
                continue
            fields = [html.unescape(part.strip()) for part in line.strip("|").split("|")]
            code = match[1]
            if len(fields) == 2:
                references.append((code, fields[1], batch, line_number))
                continue
            if len(fields) != 4 or code in entries or any(not part for part in fields):
                raise ValueError(f"Unexpected or duplicate definition of {code} at batch {batch}, line {line_number}")
            entries[code] = Entry(code, *fields[1:], batch, line_number)
    for code, title, batch, line in references:
        if code not in entries or title.casefold() != entries[code].title.casefold():
            raise ValueError(f"Unmatched catalogue reference {code} at batch {batch}, line {line}")
    groups = Counter(code.rsplit(".", 1)[0] for code in entries)
    expected_groups = {f"G{n}.{g:02}" for n, count in enumerate(SHARE_COUNTS, 1) for g in range(1, count + 1)}
    expected_codes = {f"{group}.{i:02}" for group, count in groups.items() for i in range(1, count + 1)}
    if len(entries) != 10942 or groups.keys() != expected_groups or entries.keys() != expected_codes:
        raise ValueError("Catalogue totals, family IDs, or within-family sequences differ from the shared snapshot")
    return list(entries.values()), len(references)


def audit(entry, observed):
    family = int(entry.code[1]) - 1
    subcategory = int(entry.code.split(".")[1]) - 1
    mechanism = FAMILIES[family].split()[subcategory]
    current_ref, proposal_ref = MECHANISMS[mechanism]
    text = f"{entry.title} | {entry.description} | {entry.example}"
    requirements = [requirement for requirement in REQUIREMENTS if requirement.expression.search(text)]
    current_flags = {requirement.current for requirement in requirements}
    proposal_flags = {requirement.proposed for requirement in requirements}
    current = proposal = "Mechanism candidate"
    diagram = "Rule or dependency view"
    if mechanism in {"parallel", "interaction", "adaptive", "timepoint", "history"}:
        diagram = "Linked rule detail"
    review_mechanisms = {"date_selection", "restart", "history", "study", "interaction", "last_dose", "timepoint"}
    if mechanism in review_mechanisms or "review" in current_flags:
        current = "Needs semantic review"
    if mechanism in review_mechanisms or "review" in proposal_flags:
        proposal = "Needs semantic review"
    if "gap" in current_flags:
        current = "Engine gap indicated"
    if "gap" in proposal_flags or mechanism == "date_selection":
        proposal = "Schema extension indicated"
    if "external" in current_flags or mechanism == "allocation":
        current = proposal = "External workflow"
        diagram = "External decision or fact"
    if mechanism == "discovery":
        current = proposal = "Open discovery"
        diagram = "Blocked or review node"
    if observed is not None:
        label = {"pass": "Verified behavior", "gap": "Verified engine gap"}
        current = label[observed["result"]]
        current_ref = observed["detail"]
    return {
        "catalogue_id": entry.code,
        "title": entry.title,
        "subcategory": entry.code.rsplit(".", 1)[0],
        "candidate_mechanism": mechanism,
        "row_requirements": " | ".join(requirement.label for requirement in requirements),
        "flowchart_view": diagram,
        "current_engine_assessment": current,
        "current_engine_reference": current_ref,
        "runtime_fixture": "frontend/tests/kit-catalogue-probes.mjs" if observed is not None else "",
        "proposed_schema_assessment": proposal,
        "proposed_schema_reference": proposal_ref,
        "source_batch": entry.batch,
        "source_line": entry.line,
    }


def example_cases(entries):
    """Use only catalogue examples with a complete numeric form for this check."""
    day = re.compile(r"Day (\d+)(?:\s*(?:±\s*(\d+)|-(\d+)/\+(\d+)))?(?: days?)?")
    event_day = re.compile(r"(?:Event )?\+(\d+)(?: days?)?\s*(?:±\s*(\d+)|-(\d+)/\+(\d+))(?: days?)?")
    day_list = re.compile(r"Day ((?:\d+,\s*){1,11}\d+)")
    numbers = {name: n for n, name in enumerate("one two three four five six seven eight nine ten eleven twelve".split(), 1)}
    baseline = date(2028, 1, 1)
    event_date = date(2028, 2, 23)

    def occurrence(anchor_date, offset, early=0, late=0):
        target = anchor_date + timedelta(days=offset)
        dates = [target, target - timedelta(days=early), target + timedelta(days=late)]
        return {"offset": offset, "early": early, "late": late, "expected": [d.isoformat() for d in dates]}

    def window(match):
        offset, symmetric, early, late = match.groups()
        return int(offset), int(symmetric or early or 0), int(symmetric or late or 0)

    for entry in entries:
        group = entry.code.rsplit(".", 1)[0]
        example = entry.example.replace("−", "-")
        if group in {"G1.01", "G1.10", "G1.11", "G1.12", "G1.13", "G7.01"}:
            parts = [part.strip() for part in example.split(";")]
            matches = [day.fullmatch(part) for part in parts]
            if all(matches):
                values = [window(match) for match in matches]
                if all(n > 0 for n, _, _ in values):
                    yield {"id": entry.code, "kind": "fixed", "anchor": baseline.isoformat(),
                           "visits": [occurrence(baseline, n - 1, a, b) for n, a, b in values]}
            elif group == "G1.01" and (listed := day_list.fullmatch(example)):
                values = [int(n) for n in listed[1].split(",")]
                if all(n > 0 for n in values):
                    yield {"id": entry.code, "kind": "fixed", "anchor": baseline.isoformat(),
                           "visits": [occurrence(baseline, n - 1) for n in values]}
        if group in {"G2.01", "G2.03"}:
            fixed_span = re.fullmatch(r"Each cycle lasts (\d+) days", entry.description)
            fixed_count = re.fullmatch(r"([a-z]+) (\d+)-day cycles?", example.lower())
            if group == "G2.01" and fixed_span:
                count, interval = 3, int(fixed_span[1])
            elif fixed_count and fixed_count[1] in numbers:
                count, interval = numbers[fixed_count[1]], int(fixed_count[2])
            else:
                continue
            yield {"id": entry.code, "kind": "repeat", "anchor": baseline.isoformat(), "interval": interval,
                   "visits": [occurrence(baseline, n * interval) for n in range(count)]}
        if group == "G6.21" and (offset := re.fullmatch(r"Event \+(\d+) (days?|weeks?)", example)):
            days = int(offset[1]) * (7 if offset[2].startswith("week") else 1)
            yield {"id": entry.code, "kind": "event", "anchor": event_date.isoformat(), "visits": [occurrence(event_date, days)]}
        if group == "G6.22" and (bounds := event_day.fullmatch(example)):
            yield {"id": entry.code, "kind": "event", "anchor": event_date.isoformat(),
                   "visits": [occurrence(event_date, *window(bounds))]}


def run_probes(entries):
    frontend = Path(__file__).resolve().parents[2] / "frontend"
    command = ["node", "--experimental-strip-types", "--import", "./tests/kit-resolve-hook.mjs", "./tests/kit-catalogue-probes.mjs", "--catalogue-examples"]
    result = subprocess.run(command, cwd=frontend, check=True, input=json.dumps(list(example_cases(entries))),
                            stdout=subprocess.PIPE, text=True, encoding="utf-8")
    return json.loads(result.stdout)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="saved shared-chat HTML or extracted role/text message JSON")
    parser.add_argument("output", type=Path, help="CSV audit path")
    args = parser.parse_args()
    if tuple(len(group.split()) for group in FAMILIES) != SHARE_COUNTS:
        raise ValueError("Check the group lengths in the capability crosswalk")
    entries, references = inventory(read_messages(args.source))
    probes = run_probes(entries)
    if missing := probes.keys() - {entry.code for entry in entries}:
        raise ValueError(f"Unknown catalogue IDs in runtime probes: {sorted(missing)}")
    rows = [audit(entry, probes.get(entry.code)) for entry in entries]
    with args.output.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    fingerprint = hashlib.sha256(json.dumps([e.__dict__ for e in entries], ensure_ascii=False).encode()).hexdigest()
    summary = {
        "entries": len(entries), "source_sha256": fingerprint, "repeated_references": references,
        "current": Counter(row["current_engine_assessment"] for row in rows),
        "proposed": Counter(row["proposed_schema_assessment"] for row in rows),
        "groups": {f"G{i}": Counter(row["current_engine_assessment"] for row in rows if row["catalogue_id"].startswith(f"G{i}."))
                   for i in range(1, 8)},
        "requirement_matches": Counter(requirement for row in rows for requirement in row["row_requirements"].split(" | ") if requirement),
    }
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
