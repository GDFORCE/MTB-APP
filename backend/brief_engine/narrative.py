"""Build the coding brief in resumable batches from the final protocol data."""
from __future__ import annotations

import asyncio
import os
import hashlib
import json
import re
from pathlib import Path

from pydantic import BaseModel

from fileio import has_content, write_atomic
from llm import STRONG, prompt
from output import to_yaml_dict
from schema import Brief


class BatchItem(BaseModel):
    ref: str
    lines: list[str]


class BatchReply(BaseModel):
    items: list[BatchItem]


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _source(record: BaseModel) -> dict:
    facts = record.model_dump(exclude_none=True)
    if src := facts.pop("src", None):
        facts["pages"] = src["pages"]     # pages only: block and sweep-rule ids mean nothing to the coder
    return facts


MUST = "must_name"   # added to each assigned record: the ids and values its rules have to name


def _named(term: str, text: str) -> bool:
    words = " ".join(term.split())
    return bool(re.search(rf"(?<![A-Za-z0-9_]){re.escape(words)}(?![A-Za-z0-9_])", text, re.I))


def _needs(brief: Brief, sources: dict[str, dict]) -> None:
    """Add to every record what its rules must name, so the document carries every branch:
    its own id, each decision value, each event case, each arm, and every input that drives it.
    An input that drives nothing gets a record of its own, so it is still explained."""
    def add(ref, *terms):
        need = sources[ref].setdefault(MUST, [])
        need += [t for t in terms if t and t not in need]

    owner = {}
    for kind in ("schedules", "periods", "visits", "arms", "decisions", "events"):
        for index, record in enumerate(getattr(brief, kind), 1):
            ref = f"{kind}/{index}"
            owner.setdefault(record.id, ref)
            add(ref, None if record.id == "main" else record.id)
    for index, arm in enumerate(brief.arms, 1):
        add(f"arms/{index}", *arm.arms)
    for index, decision in enumerate(brief.decisions, 1):
        add(f"decisions/{index}", *decision.values)
    for index, event in enumerate(brief.events, 1):
        add(f"events/{index}", *(c.case for c in event.effects), *event.inputs)
    for index, conflict in enumerate(brief.conflicts, 1):
        add(f"conflicts/{index}", conflict.id)
    for index, field in enumerate(brief.inputs, 1):
        driven = [owner[t] for t in field.triggers if t in owner]
        for ref in driven:
            add(ref, field.id)
        if not driven:
            sources[f"inputs/{index}"] = {**field.model_dump(exclude_none=True), MUST: [field.id]}


def _rule_problems(fact: dict, lines: list[str]) -> list[str]:
    if not lines:
        return ["no rule was written"]
    ids = covered_only(lines)
    if ids is not None:                    # checked against the owners' rules once every batch is written
        wrong = [i for i in ids if i not in (fact.get(COVERED) or [])]
        return [f"`covered:` may name only this record's covered_by ids, not {', '.join(wrong)}"] if wrong or not ids else []
    if any(_COVERED_LINE.match(line) for line in lines):
        return ["`covered:` must be the record's only line"]
    text = "\n".join(lines)
    return [f"does not name `{t}`" for t in fact.get(MUST, []) if not _named(t, text)]


def rule_sources(brief: Brief) -> dict[str, dict]:
    sources = {"time_convention": _source(brief.time_convention), "dosing": _source(brief.dosing)}
    for kind in ("schedules", "periods", "visits", "relations", "arms", "decisions", "events"):
        for index, record in enumerate(getattr(brief, kind), 1):
            sources[f"{kind}/{index}"] = _source(record)
    for index, activity in enumerate(brief.activities, 1):
        if activity.condition or activity.note:
            sources[f"activities/{index}"] = _source(activity)
    for index, conflict in enumerate(brief.conflicts, 1):
        sources[f"conflicts/{index}"] = {
            "id": conflict.id, "question": conflict.question, "resolution": conflict.answer or conflict.assumption,
            "pages": sorted({page for side in (conflict.side_a, conflict.side_b) if side for page in side.src.pages}),
        }
    _needs(brief, sources)
    _covered_by(brief, sources)
    return sources


COVERED = "covered_by"   # decisions/events a record mentions: their branches and effects are written by them only
_COVERED_LINE = re.compile(r"^\s*covered:\s*(.+)$", re.I)
OWNED_KINDS = ("decisions", "events")
MISSING = "missing_from_owner_rules"
_SKIP_KEYS = {"id", "name", "pages", "src", "frm", "to", MUST, COVERED, MISSING}
_WORD = re.compile(r"[A-Za-z][A-Za-z-]*")
_KEEP_SHORT = {"no", "not", "nor"}          # a lost "not" flips a rule
_STOP = set("""a an and are as at be been before being both but by can could did do does each either for from had has
have if in into is it its may might more most must of on or other same shall should so such than that the their them
then there these they this those through to under upon was were what when where whether which while who will with
within would also any all per via up out over after again only one two three""".split()) - {"only", "after", "before",
                                                                                            "within"}


_NEGATION = {"no", "not", "nor", "never", "none", "without", "cannot"}   # one negation written another way is the same


def _stem(word: str) -> str:
    w = word.lower().strip("-")
    if w in _NEGATION:
        return "not"
    for end in ("ing", "ies", "ed", "es", "s", "ly"):
        if len(w) > len(end) + 3 and w.endswith(end):
            return w[: -len(end)]
    return w


def _strings(value, key=None):
    if key in _SKIP_KEYS:
        return
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for k, v in value.items():
            yield from _strings(v, k)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v, key)


def _words(text: str) -> set[str]:
    return {_stem(w) for w in _WORD.findall(text)
            if (len(w) >= 4 or w.lower() in _KEEP_SHORT) and w.lower() not in _STOP} | (
        {"not"} if re.search(r"n't\b", text, re.I) else set())


def _not_in(record: dict, text: str, only: dict | None = None) -> dict[str, list[str]]:
    """What a record states that `text` lacks: ids it must name, numbers (days, windows, doses, counts) and words
    (2026-12-11, owner: nothing may be lost when a record answers `covered:`; a plain-word detail such as "by
    telephone", "onsite" or "not at T5" counts as much as a number). `only` limits the check to an earlier result."""
    own = " ".join(_strings(record))
    have_words = _words(text)
    named_ids = list(dict.fromkeys([*record.get(MUST, []), *_ID.findall(own)]))
    gaps = {"ids": [t for t in named_ids if not _named(t, text)],
            "numbers": sorted(set(_NUMBER.findall(own)) - set(_NUMBER.findall(text)), key=lambda n: float(n)),
            "words": sorted(_words(own) - have_words)}
    if only is not None:
        gaps = {k: [x for x in v if x in (only.get(k) or [])] for k, v in gaps.items()}
    return {k: v for k, v in gaps.items() if v}


_ID = re.compile(r"(?<![A-Za-z0-9_])[A-Z]{1,5}\d+[A-Za-z]?(?:_[A-Z0-9]+)*(?![A-Za-z0-9_])")    # T5, E25, CYC_D8_15-style ids
_NUMBER = re.compile(r"(?<![A-Za-z0-9_.])\d+(?:\.\d+)?(?![A-Za-z0-9_])")


def _covered_by(brief: Brief, sources: dict[str, dict]) -> None:
    """Duplicate rules (2026-12-11, owner): CG03's 930 rules restated one fact up to 6 times (decision D3's
    'failed' branch was written again by a relation, an event, two activities and a visit), because every record's
    batch wrote every rule it touched. A decision's branches and an event's effects now belong to that decision or
    event record; every other record mentioning it gets `covered_by` and writes only what it adds itself."""
    owners = {r.id for kind in OWNED_KINDS for r in getattr(brief, kind)}
    for ref, record in sources.items():
        if ref.split("/")[0] in OWNED_KINDS:
            continue
        text = _json({k: v for k, v in record.items() if k not in (MUST, COVERED)})
        named = [i for i in sorted(owners) if _named(i, text)]
        if named:
            record[COVERED] = named


def owner_refs(brief: Brief) -> dict[str, str]:
    return {r.id: f"{kind}/{n}" for kind in OWNED_KINDS for n, r in enumerate(getattr(brief, kind), 1)}


def covered_only(lines: list[str]) -> list[str] | None:
    """The ids of a record answered `covered: D3, E25` (nothing of its own to add), else None."""
    if len(lines) == 1 and (m := _COVERED_LINE.match(lines[0])):
        return [t for t in re.split(r"[,\s]+", m.group(1)) if t]
    return None


def batches(sources: dict[str, dict], max_items: int = 12, max_chars: int = 7_000):
    """Preserve order and ownership while sizing each batch from the actual records."""
    batch = {}
    chars = 0
    for ref, record in sources.items():
        size = len(_json({ref: record}))
        if batch and (len(batch) >= max_items or chars + size > max_chars):
            yield batch
            batch, chars = {}, 0
        batch[ref] = record
        chars += size
    if batch:
        yield batch


ATTEMPTS = 3
# Batches of one narrative step written at once (2026-12-11: was 3; CG03's 25 rule batches took ~11 min of wall
# time at 3). The client's own MAX_PARALLEL still caps all calls together; retries cover rate limits.
PARALLEL = max(1, int(os.getenv("BRIEF_NARRATIVE_PARALLEL", "8")))


async def _write_batch(llm, folder: Path, stage: str, common: str, task: str, sources: dict[str, dict],
                       problems_of) -> dict[str, list[str]]:
    """Write one batch. An entry is kept only when `problems_of(ref, fact, lines)` finds nothing;
    the rest are asked again with what was wrong. Kept entries are saved at once, so a rerun
    after a timeout or a failed check asks only for what is still missing."""
    system = prompt("system")
    fingerprint = hashlib.sha256(_json([system, STRONG, common, task, sources]).encode()).hexdigest()
    checkpoint = folder / f"{stage}-{fingerprint}.json"
    written = json.loads(checkpoint.read_text(encoding="utf-8")) if has_content(checkpoint) else {}
    feedback: dict[str, list[str]] = {}
    for _ in range(ATTEMPTS):
        missing = {ref: fact for ref, fact in sources.items() if ref not in written}
        if not missing:
            break
        payload = f"{task}\n\nASSIGNED RECORDS:\n{_json(missing)}"
        if feedback:
            payload += "\n\nYOUR LAST REPLY WAS INCOMPLETE. Fix these and return every assigned ref again:\n" + "\n".join(
                f"- {ref}: {'; '.join(why)}" for ref, why in feedback.items())
        reply: BatchReply = await llm.call(stage=stage, model=STRONG, system=system, prefix=common,
                                           payload=payload, out=BatchReply)
        received: dict[str, list[str]] = {}
        for item in reply.items:
            if item.ref in missing:
                received.setdefault(item.ref, []).extend(" ".join(line.split()) for line in item.lines if line.strip())
        feedback = {}
        for ref, fact in missing.items():
            problems = ["no entry was returned"] if ref not in received else problems_of(ref, fact, received[ref])
            if problems:
                feedback[ref] = problems
            else:
                written[ref] = received[ref]
        if written:
            write_atomic(checkpoint, _json(written))
    if feedback or sources.keys() - written.keys():
        raise ValueError(f"{stage}: the document would be incomplete after {ATTEMPTS} tries: " + "; ".join(
            f"{ref} {', '.join(why)}" for ref, why in feedback.items()))
    return {ref: written[ref] for ref in sources}


async def _write_batches(llm, folder: Path, stage: str, common: str, task: str, sources: dict[str, dict],
                         problems_of) -> dict[str, list[str]]:
    parallel = asyncio.Semaphore(PARALLEL)

    async def write(batch):
        async with parallel:
            return await _write_batch(llm, folder, stage, common, task, batch, problems_of)

    results = await asyncio.gather(*(write(batch) for batch in batches(sources)), return_exceptions=True)
    written = {}
    for result in results:
        if isinstance(result, BaseException):
            raise result
        written.update(result)
    return written


def _facts(brief: Brief) -> str:
    facts = to_yaml_dict(brief)
    facts.pop("activities")  # Detailed activities remain in Part B. Conditional ones also get rule records.
    facts["conflicts"] = [
        {"id": c.id, "question": c.question, "resolution": c.answer or c.assumption} for c in brief.conflicts
    ]
    return _json(facts)


def _overview(brief: Brief) -> list[str]:
    time = brief.time_convention
    return [
        "### 0. How time works in this protocol", "",
        f"- Anchor visit: {time.anchor_visit}",
        f"- Day 0: {'present' if time.day_zero_exists else 'absent'}",
        f"- Week-to-day convention: {time.week_to_day}",
        f"- Target dates: {time.target_date} ({time.targets_from})", "",
        "### Schedules and study periods", "",
        *(f"- {s.id} — {s.name}: {s.who}" for s in brief.schedules),
        *(f"- {p.id} — {p.name}: {p.from_visit} to {p.to_visit}" for p in brief.periods), "",
    ]


RULE_TASK = """Write the scheduling rules for the assigned records only. Use the shared brief for dependencies across records.
Return one item for each assigned ref, in order. Each line must express one rule in this form:
[affected brief IDs] WHEN condition -> exact effect | inputs: input IDs | if input missing: behavior | source: page or reviewer ID
Omit S-numbers. Keep all formulas, numbers, windows, visit effects, branches, and boundaries stated in the record.
Every id and value in a record's must_name list must appear, spelled exactly, in that record's lines:
write a separate rule for each decision value, each event case and each arm, and name in `inputs:` every input it reads.
When a record only describes a reporting step or states no schedule change, say so in one line without adding a visit or date.
Reviewer resolutions are authoritative. Account for cross-period effects and stated precedence where applicable.
Use the record's actual IDs and source pages. Leave unspecified behavior pending.
Write what the programmer needs to compute dates and choose branches: no background, no block ids, no activity lists
unless an activity changes a date or a branch. Logic that applies differently per schedule, arm, substudy or path gets
one rule per case, naming it. Every `more` item of a record is logic: write it as rules in full, never shortened.
WRITE EACH RULE ONCE. A decision's branches and an event's effects are written by that decision or event record only.
A record with a `covered_by` list mentions those decisions/events: do not restate their branches, thresholds or effects.
Write only what this record itself adds (its own day, window, anchor, look-back, activity condition, precedence or
exception), naming the decision/event id in the condition, e.g. `[T3] WHEN D4 is ready -> T3 is site-dated, no offset`.
If the record adds nothing beyond its covered_by records, return exactly one line `covered: <ids>` (e.g.
`covered: D3, E25`); it is then checked that those records' rules name everything in this record's must_name."""

RULE_TASK_UNCOVERED = (RULE_TASK.split("WRITE EACH RULE ONCE.")[0] + """Some of these records answered `covered:` but the
decision/event rules do not hold everything the record states: its `missing_from_owner_rules` lists the ids, numbers
and words they lack. Write this record's own rules now (no `covered:` line) stating each of those in full, with its
condition and effect; still do not restate branches or effects the covered_by records already give.""")

PATH_TASK = """Describe the patient paths for the assigned scenarios only. Return one item for each assigned ref.
Give each distinct path as one concise line with its trigger, ordered visit IDs, dates or timing rules, end condition,
and relevant S-rule IDs. Omit P-numbers. Keep the routine path in its routine scenario. For a linked branch, describe it
under the event, decision, or arm that initiates it. Return an empty lines list if the branch leaves the path unchanged.
Describe waiting or unresolved behavior from the reviewed brief without inventing timing or combinations of events.
Only paths the protocol allows: never a path for a case it rules out (e.g. cycles not starting after T5 when it says
they start there)."""


WHERE_TASK = """For every assigned record write where and when it applies on EACH schedule, arm or path, in full:
- an input (`kind: input`): at which visit or moment it is asked or entered on each schedule/arm/path where it is asked
  (enrolment, a visit id, with an event, whenever it happens), and on which ones it is never asked;
- a visit (`kind: visit`): what dates it (the anchor, visit, event or entry it is counted from, the day/week formula
  and window, or that the site enters it within a stated window), and on which schedules/arms/paths it happens;
- an event (`kind: event`): what it changes on each schedule/arm/path (visits added, removed, moved, the end of
  participation) and from which date.
Each line names the record's id spelled exactly and every id in its must_name list. With several schedules, name every
schedule id the record concerns, or say it is the same on every schedule. Quote or cite the page for anything the JSON
fields do not hold (`more` items included). Never invent timing; write "not stated" where the protocol is silent."""

_SAME_EVERYWHERE = re.compile(r"\b(every|all|each) (schedules?|substud(?:y|ies)|arms?|paths?)\b", re.I)


def where_sources(brief: Brief) -> tuple[dict[str, dict], list[str]]:
    """One record per input, visit and event for WHERE_TASK (each must name its own id), and the schedule ids every
    input/event line must account for when the protocol has several schedules."""
    multi = [x.id for x in brief.schedules if x.id != "main"]
    out: dict[str, dict] = {}
    for kind, records in (("input", [i for i in brief.inputs if i.id != "actual_visit_dates"]),
                          ("visit", brief.visits), ("event", brief.events)):
        for record in records:
            out[f"where/{kind}/{record.id}"] = {"kind": kind, **_source(record), MUST: [record.id]}
    return out, multi


def _where_problems(multi: list[str]):
    def problems(ref, fact, lines):
        if not lines:
            return ["nothing was written"]
        text = "\n".join(lines)
        out = [f"does not name `{t}`" for t in fact.get(MUST, []) if not _named(t, text)]
        if len(multi) > 1 and fact.get("kind") in ("input", "event") and not _SAME_EVERYWHERE.search(text):
            out += [f"does not say what happens on schedule `{x}` (name it, or say it is the same on every schedule)"
                    for x in multi if not _named(x, text)]
        return out
    return problems


def _input_line(field) -> str:
    line = f"- `{field.id}` ({field.type}, entered at {field.stage})"
    if field.choices:
        line += " — choices: " + " | ".join(field.choices)
    if field.triggers:
        line += " — drives: " + ", ".join(field.triggers)
    return line + (f" — {field.note}" if field.note else "")


async def write_narrative(run: Path, llm, brief: Brief) -> str:
    folder = run / "narrative_parts"
    folder.mkdir(exist_ok=True)
    common = prompt("narrative") + "\n\nREVIEWED BRIEF FACTS:\n" + _facts(brief)
    sources = rule_sources(brief)
    by_source = await _write_batches(llm, folder, "narrative_rules", common, RULE_TASK, sources,
                                     lambda ref, fact, lines: _rule_problems(fact, lines))
    owner = owner_refs(brief)
    redo = {}
    for ref, lines in by_source.items():
        ids = covered_only(lines)
        if ids is None:
            continue
        text = "\n".join(line for i in ids for line in by_source.get(owner.get(i, ""), []))
        gaps = _not_in(sources[ref], text)
        if gaps:
            redo[ref] = {**sources[ref], MISSING: gaps}
    if redo:
        def own_rules(ref, fact, lines):
            if covered_only(lines) is not None:
                return ["write this record's own rules, not `covered:`"]
            still = _not_in({k: v for k, v in fact.items() if k != MISSING}, "\n".join(lines),
                            only=fact.get(MISSING))
            return _rule_problems(fact, lines) + [f"does not state: {', '.join(still[k])}" for k in still]
        by_source.update(await _write_batches(llm, folder, "narrative_rules", common, RULE_TASK_UNCOVERED, redo,
                                              own_rules))
    ruled = list(dict.fromkeys(line for lines in by_source.values() for line in lines
                               if not _COVERED_LINE.match(line)))
    rules = [f"S{n} {line}" for n, line in enumerate(ruled, 1)]

    def path_problems(ref, fact, lines):
        out = ["the routine path is missing"] if ref.startswith("routine/") and not lines else []
        cited = {int(n) for line in lines for n in re.findall(r"(?<![A-Za-z0-9_])S(\d+)(?![A-Za-z0-9_])", line)}
        out += [f"cites S{n}, which does not exist (rules are S1-S{len(rules)})"
                for n in sorted(cited) if not 1 <= n <= len(rules)]
        return out

    routine = {f"routine/{index}": _source(s) for index, s in enumerate(brief.schedules, 1)} or {"routine/main": {}}
    scenarios = {**routine, **{ref: {k: v for k, v in record.items() if k != MUST} for ref, record in sources.items()
                               if ref.startswith(("decisions/", "events/", "arms/"))}}
    where, multi = where_sources(brief)
    numbered = common + "\n\nNUMBERED RULES:\n" + "\n".join(rules)

    async def no_where():
        return {}
    # paths and where both read only the numbered rules, never each other: written together (2026-12-11)
    by_scenario, by_record = await asyncio.gather(
        _write_batches(llm, folder, "narrative_paths", numbered, PATH_TASK, scenarios, path_problems),
        _write_batches(llm, folder, "narrative_where", numbered, WHERE_TASK, where, _where_problems(multi))
        if where else no_where())
    paths = list(dict.fromkeys(line for lines in by_scenario.values() for line in lines))
    where_md: list[str] = []
    for title, kind in (("Inputs", "input"), ("Visits", "visit"), ("Events", "event")):
        rows = [(ref.split("/", 2)[2], lines) for ref, lines in by_record.items() if ref.startswith(f"where/{kind}/")]
        if rows:
            where_md += [f"#### {title}", "", *(f"- `{rid}`: " + " ".join(lines) for rid, lines in rows), ""]
    return "\n".join([
        *_overview(brief),
        "### Scheduling rules for the programmer", "", *rules, "",
        "### All patient paths", "", *(f"P{n} {line}" for n, line in enumerate(paths, 1)), "",
        "### Where each question is asked, what dates each visit, what each event changes", "", *where_md,
        "### Inputs the user must supply", "",
        *(_input_line(i) for i in brief.inputs),
    ])
