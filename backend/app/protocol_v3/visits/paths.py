"""Checks over the visit map, and every complete path through it (program only; the AI never writes paths).

**Paths.** Everyone's visits are those no branch option adds. Branches decided at one visit ("decided": {"at": V})
split the routes: the program walks them in time order and, at each, follows every option (and "otherwise") whose
"requires" are met, applying what it adds, removes and ends. A branch whose decision visit is not on a route does
not apply to it. Branches that can happen any time in a span ("decided": {"from", "to"} or an event), and branches
where several options can apply together, are **overlays**: listed on every path they can reach, never multiplied,
so the number of paths stays readable. Paths are built from what links and options change, never from their names.

**Checks.** Each problem has a level:
- ``blocking``: the map cannot be called complete (an unknown reference, a counting cycle, a visit on no path, a path
  with no end, a repeat or anchor the protocol does not state, a number not in its quotation, an unverified
  quotation, a table column or mark not carried, a condition not accounted for, a partial document);
- ``review``: kept and shown to a person (a value two sections state differently, an unplaced finding, a "changes"
  word the program does not read, a branch with one way, a table group not carried);
- ``info``: for the record (a renamed id, no second table reader).
Nothing is fixed by guessing: what the protocol does not state stays an open item.

**The rule book (vi-2)** adds inputs and rules. Its checks: every reference in an input or a rule resolves; every
branch is decided by something the site enters, and every event the schedule depends on is recorded by an input
(otherwise no program can know it happened); a choice lists its choices; every rule has an effect; every number in a
timing's "amounts" or a rule's test is in a quotation. A rule that adds, removes or ends visits and is triggered only
by branch options is part of those options on the paths; any other such rule can happen at any time and is an overlay.
**Questions** for a person are the rule book's own plus the program's: day or week numbering a timing needs but the
protocol does not state, a fraction of a month, a timing part the protocol leaves unclear, and whether visits count
from the planned or the actual date of a visit that can itself be late.
"""

from __future__ import annotations

from collections import defaultdict
import re
from typing import Any, Iterator

from ..checks import normalize as norm_text
from ..conditions.run import _evidence_ids
from .model import TIMING_READ, VISIT_LISTS, active, home_section, stated

#: What a link can change that the program reads. Other words are kept and shown for review, never dropped.
CHANGES = {"when", "whether", "what", "how_many", "how"}
VERIFIED = {"exact", "part_corrected", "page_corrected", "split"}
PATH_LIMIT = 500
#: "decided": {"at": "start"}: decided before the first visit (a cohort or an arm assigned at entry).
START = "start"
BLOCKING, REVIEW, INFO = "blocking", "review", "info"
#: What a reference in an input or a rule may name.
ANY_ITEM = ("visit", "activity", "event", "option", "branch", "input", "rule")
#: A rule's test names an item under one of these keys.
TEST_REFS = {"input": ("input",), "option": ("option",), "event": ("event",), "visit": ("visit", "activity")}
#: An effect's target is checked only when it looks like an id; otherwise it is the protocol's words.
ID_LIKE = re.compile(r"^[VEBILR]\d+(?:[./].+)?$")
#: Input types that need their choices listed.
CHOICE_TYPES = {"choice", "choices", "select", "option", "options", "category", "categorical"}

_UNITS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
          "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
_TENS = {20: "twenty", 30: "thirty", 40: "forty", 50: "fifty", 60: "sixty", 70: "seventy", 80: "eighty", 90: "ninety"}
#: Other ways a protocol writes a number. Generous on purpose: the check is there to catch invented numbers, not to
#: refuse "within two weeks" or "a fortnight".
_ALSO = {0.5: ["half"], 1: ["once", "a", "an", "single", "annual", "annually", "yearly", "weekly", "monthly", "daily",
                            "every"],
         2: ["twice", "biweekly", "fortnight", "fortnightly", "bimonthly", "couple"], 3: ["thrice", "quarterly"],
         6: ["semiannual", "semiannually", "semi annual", "biannual"], 12: ["dozen"], 14: ["fortnight"],
         100: ["hundred"]}


def _norm(text: Any) -> str:
    return norm_text(str(text or "")).strip()


def _tokens(text: Any) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", _norm(text)) if len(t) > 2 or t.isdigit()}


def _seq(visit: dict[str, Any]) -> float:
    try:
        return float(visit.get("seq"))
    except (TypeError, ValueError):
        return float("inf")


def _text(field: Any) -> str:
    """A field's value as text: an F value when stated, a plain value as it is, else empty."""
    if isinstance(field, dict):
        return str(field.get("v") or "") if field.get("s") == "stated" else ""
    return str(field or "")


def _number(value: Any) -> float | None:
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return None


def number_words(value: float) -> list[str]:
    """The ways a protocol may write a number in words ("two", "twenty four", "twice", "half")."""
    words = list(_ALSO.get(value, []))
    if value != int(value):
        return words
    n = int(value)
    if 0 <= n < 20:
        words.append(_UNITS[n])
    elif 20 <= n < 100:
        tens, unit = n - n % 10, n % 10
        words.append(_TENS[tens] if not unit else f"{_TENS[tens]} {_UNITS[unit]}")
    return words


def number_in(quotes: str, value: Any) -> bool:
    """Is the number in the quotations, as digits or in words? ``quotes`` is normalised (lower case)."""
    n = _number(value)
    if n is None:
        return True  # not a number: nothing to check
    digits = str(int(n)) if n == int(n) else str(n)
    if re.search(rf"(?<![\d.]){re.escape(digits)}(?![\d])", quotes):
        return True
    spaced = quotes.replace("-", " ")
    return any(re.search(rf"\b{re.escape(w)}\b", spaced) for w in number_words(abs(n)))


class Checker:
    def __init__(self, store: dict[str, Any], inventory: dict[str, Any] | None, tables: dict[str, Any] | None,
                 document: dict[str, Any] | None, page_sections: dict[int, str] | None = None,
                 rule_book: bool = False):
        """``rule_book``: a vi-2 map, whose branches and events must be entered through inputs and whose questions
        include the program's own. A vi-1 map is checked exactly as before."""
        self.store, self.inventory, self.tables, self.document = store, inventory or {}, tables or {}, document or {}
        self.page_sections = page_sections or {}
        self.rule_book = rule_book
        self.visits = active(store, "visits")
        self.events = active(store, "events")
        self.branches = active(store, "branches")
        self.links = active(store, "links")
        self.inputs = {k: v for k, v in (store.get("inputs") or {}).items() if not v.get("removed")}
        self.rules = {k: v for k, v in (store.get("rules") or {}).items() if not v.get("removed")}
        self.options: dict[str, tuple[str, dict[str, Any]]] = {}
        for bid, b in self.branches.items():
            for o in b.get("options") or []:
                self.options[f"{bid}.{o['id']}"] = (bid, o)
            if isinstance(b.get("otherwise"), dict):
                self.options[f"{bid}.otherwise"] = (bid, b["otherwise"])
        # A rule that adds, removes or ends visits and is triggered only by branch options is part of those options'
        # effect on the paths. Any other such rule (triggered by an event, an input or a value) can happen at any
        # time: it is an overlay. A rule that changes no visit (a dose, an activity) is not on the paths at all.
        self.folded: dict[str, list[str]] = defaultdict(list)
        self.rule_overlays: list[str] = []
        for rid, r in self.rules.items():
            then = r.get("then") or {}
            if not (any(then.get(k) for k in VISIT_LISTS) or then.get("ends")):
                continue
            on = (r.get("when") or {}).get("on") or []
            if on and all(ref in self.options for ref in on):
                for oid in dict.fromkeys(on):
                    self.folded[oid].append(rid)
            else:
                self.rule_overlays.append(rid)
        self.problems: list[dict[str, Any]] = []

    # ---------------------------------------------------------------------------------------------
    def add(self, code: str, level: str, where: str | None, message: str, section: str | None = None) -> None:
        if section is None and where:
            head = where.split(".")[0].split("/")[0]
            for kind in ("visits", "events", "branches", "links", "inputs", "rules"):
                if head in (self.store.get(kind) or {}):
                    section = home_section(self.store[kind][head], self.store["evidence"], self.page_sections)
                    break
        self.problems.append({"code": code, "level": level, "where": where, "section": section, "message": message})

    def option_then(self, oid: str) -> dict[str, Any]:
        """What an option does to the visits: its own "then" and that of every rule triggered only by options."""
        then = dict(self.options[oid][1].get("then") or {})
        for rid in self.folded.get(oid, []):
            extra = self.rules[rid].get("then") or {}
            for key in VISIT_LISTS:
                if extra.get(key):
                    then[key] = list(dict.fromkeys((then.get(key) or []) + extra[key]))
            if extra.get("ends"):
                then["ends"] = True
        return then

    def kind_of(self, ref: Any) -> str | None:
        if not isinstance(ref, str) or not ref:
            return None
        head = ref.split("/")[0]
        if head in self.visits:
            return "activity" if "/" in ref else "visit"
        if head in self.events:
            return "event"
        if ref in self.options:
            return "option"
        if head in self.branches:
            return "branch"
        if head in self.links:
            return "link"
        if head in self.inputs:
            return "input"
        if head in self.rules:
            return "rule"
        return None

    def iter_refs(self) -> Iterator[tuple[str, str, str, tuple[str, ...]]]:
        """Every reference the rule book's own fields hold: (owner, field, reference, what it may name). A vi-1 map
        has none of these fields."""
        for vid, v in self.visits.items():
            for a in v.get("activities") or []:
                for ref in a.get("on") or []:
                    yield f"{vid}/{a.get('name')}", "on", ref, ANY_ITEM
        for oid, (_, o) in self.options.items():
            for ref in o.get("on") or []:
                yield oid, "on", ref, ANY_ITEM
        for lid, link in self.links.items():
            if isinstance(link.get("if"), dict):
                for ref in link["if"].get("on") or []:
                    yield lid, "if.on", ref, ANY_ITEM
        for iid, i in self.inputs.items():
            if i.get("records"):
                yield iid, "records", str(i["records"]), ("event",)
            if i.get("decides"):
                yield iid, "decides", str(i["decides"]), ("branch",)
            when = i.get("when") if isinstance(i.get("when"), dict) else {}
            for key in ("at", "from", "to"):
                if isinstance(when.get(key), str) and when[key] != START:
                    yield iid, f"when.{key}", when[key], ("visit", "event")
        for rid, r in self.rules.items():
            when = r.get("when") or {}
            for ref in when.get("on") or []:
                yield rid, "when.on", ref, ANY_ITEM
            for test in when.get("test") or []:
                for key, kinds in TEST_REFS.items():
                    if isinstance(test.get(key), str):
                        yield rid, f"when.test.{key}", test[key], kinds
            for ref in (r.get("for") or {}).get("on") or []:
                yield rid, "for.on", ref, ANY_ITEM
            for exception in r.get("exceptions") or []:
                for ref in exception.get("on") or []:
                    yield rid, "exceptions.on", ref, ANY_ITEM
            for part in ("then", "else"):
                then = r.get(part) or {}
                for key in VISIT_LISTS:
                    for ref in then.get(key) or []:
                        yield rid, f"{part}.{key}", ref, ("visit",)
                for effect in then.get("effects") or []:
                    target = effect.get("target")
                    for t in target if isinstance(target, list) else [target]:
                        if isinstance(t, str) and ID_LIKE.match(t):
                            yield rid, f"{part}.effects.target", t, ANY_ITEM
                    source = (effect.get("timing") or {}).get("from")
                    if stated(source):
                        yield rid, f"{part}.effects.timing.from", str(source["v"]), ("visit", "event", "input")

    # ---------------------------------------------------------------------------------------------
    def run(self) -> dict[str, Any]:
        self.check_document()
        self.check_references()
        self.check_timing()
        self.check_evidence()
        self.check_branches_and_links()
        self.check_inputs()
        self.check_rules()
        table = self.check_tables()
        coverage = self.check_conditions()
        paths = self.build_paths()
        for i, item in enumerate(self.store["unplaced"]):
            self.add("unplaced_finding", REVIEW, f"unplaced[{i}]",
                     f"No item could hold this: {item.get('text')} (why: {item.get('why')})", item.get("section"))
        for c in self.store["conflicts"]:
            self.add("values_differ", REVIEW, c["where"], f"{c['where']}: one place states {c['kept']!r}, "
                     f"section {c['section']} states {c['also']!r}; both are kept.")
        for r in self.store["renamed"]:
            self.add("id_renamed", INFO, r["as"], f"The AI wrote the unknown id {r['given']}; it was taken as new: {r['as']}.")
        order = {BLOCKING: 0, REVIEW: 1, INFO: 2}
        self.problems.sort(key=lambda p: (order[p["level"]], p["code"], str(p["where"])))
        for n, p in enumerate(self.problems, 1):
            p["id"] = f"P{n:03d}"
        return {"problems": self.problems, "paths": paths, "tableCheck": table, "conditionCoverage": coverage,
                "labels": self.labels(), "questions": self.questions()}

    # ---------------------------------------------------------------------------------------------
    def check_document(self) -> None:
        if self.document.get("partial"):
            self.add("document_is_partial", BLOCKING, None, self.document.get("note") or "The PDF is part of a document.")

    def check_references(self) -> None:
        known_conditions = set((self.inventory.get("conditions") or {}))

        def conditions(owner: str, ids: Any) -> None:
            for cid in ids or []:
                if known_conditions and cid not in known_conditions:
                    self.add("condition_unknown", REVIEW, owner, f"{owner} names condition {cid}, which is not in the list.")

        for vid, v in self.visits.items():
            conditions(vid, v.get("conditions"))
            for a in v.get("activities") or []:
                conditions(f"{vid}/{a.get('name')}", a.get("conditions"))
        for eid, e in self.events.items():
            conditions(eid, e.get("conditions"))
            span = e.get("canHappen")
            if isinstance(span, dict) and "s" not in span:
                for key in ("at", "from", "to"):
                    if span.get(key) and self.kind_of(span[key]) not in ("visit", "event"):
                        self.add("reference_unknown", BLOCKING, eid, f"{eid}.canHappen.{key} names {span[key]!r}, "
                                 "which is not a visit or event of the map.")
        for bid, b in self.branches.items():
            conditions(bid, b.get("conditions"))
            decided = b.get("decided") if isinstance(b.get("decided"), dict) else {}
            for key in ("at", "from", "to", "event"):
                if key == "at" and decided.get(key) == START:
                    continue
                if decided.get(key) and self.kind_of(decided[key]) not in ("visit", "event"):
                    self.add("reference_unknown", BLOCKING, bid, f"{bid}.decided.{key} names {decided[key]!r}, "
                             "which is not a visit or event of the map.")
        for oid, (bid, o) in self.options.items():
            conditions(oid, o.get("conditions"))
            for key in ("adds", "removes", "keeps"):
                for ref in (o.get("then") or {}).get(key) or []:
                    if self.kind_of(ref) != "visit":
                        self.add("reference_unknown", BLOCKING, oid, f"{oid}.then.{key} names {ref!r}, which is not a "
                                 "visit of the map.", self.branches[bid].get("section"))
            for field in ("requires", "requiresAny"):
                for ref in o.get(field) or []:
                    if ref not in self.options:
                        self.add("reference_unknown", BLOCKING, oid, f"{oid}.{field} names {ref!r}, which is not a "
                                 "branch option of the map.", self.branches[bid].get("section"))
        for lid, link in self.links.items():
            conditions(lid, link.get("conditions"))
            for key in ("from", "to"):
                if not self.kind_of(link.get(key)):
                    self.add("reference_unknown", BLOCKING, lid, f"{lid}.{key} is {link.get(key)!r}: links join items "
                             "of the map by id (add the item if it is missing).")
            for ref in ((link.get("if") or {}).get("options") or []) if isinstance(link.get("if"), dict) else []:
                if ref not in self.options:
                    self.add("reference_unknown", BLOCKING, lid, f"{lid}.if.options names {ref!r}, which is not a "
                             "branch option of the map.")
        for owner, field, ref, kinds in self.iter_refs():
            if self.kind_of(ref) not in kinds:
                what = " or ".join(dict.fromkeys(k for k in kinds))
                self.add("reference_unknown", BLOCKING, owner, f"{owner}.{field} names {ref!r}, which is no {what} "
                         "of the rule book (refer to items by id; add the item if it is missing).")

    def check_timing(self) -> None:
        anchors: dict[str, str] = {}
        for vid, v in self.visits.items():
            timing = v.get("timing") or {}
            source = timing.get("from")
            dated = any(stated(timing.get(k)) for k in ("offset", "window", "repeat"))
            if stated(source):
                ref = str(source["v"])
                if self.kind_of(ref) not in ("visit", "event", "input"):
                    self.add("anchor_not_an_item", BLOCKING, vid, f"{vid} is counted from {ref!r}; that must be the id "
                             "of a visit, event or input of the map.")
                else:
                    anchors[vid] = ref.split("/")[0]
            elif dated and not v.get("entry"):
                what = (source or {}).get("s") or "not given"
                detail = f" ({source.get('v')})" if isinstance(source, dict) and source.get("v") else ""
                self.add("anchor_not_stated", BLOCKING, vid, f"{vid} ({v.get('name')}) has timing but what it is "
                         f"counted from is {what}{detail}; the protocol must say, or this stays an open item.")
            if stated(timing.get("repeat")) and not stated(timing.get("until")):
                until = timing.get("until") or {}
                self.add("repeat_end_not_stated", BLOCKING, vid, f"{vid} ({v.get('name')}) repeats "
                         f"({timing['repeat'].get('v')}) but what ends it is {until.get('s') or 'not given'}"
                         f"{' (' + str(until.get('v')) + ')' if until.get('v') else ''}.")
        for start in anchors:  # counting cycles
            seen, node = [], start
            while node in anchors and node not in seen:
                seen.append(node)
                node = anchors[node]
            if node in seen and node == start:
                self.add("anchor_cycle", BLOCKING, start, "Counted in a circle: " + " → ".join(seen + [node]) + ".")

    def _quotes(self, ids: list[str]) -> str:
        return " ".join(_norm(self.store["evidence"].get(e, {}).get("quote")) for e in ids)

    def _item_ev(self, item: dict[str, Any]) -> list[str]:
        ev = item.get("ev") or {}
        ids = [ev.get("primary"), *(ev.get("supporting") or [])] if isinstance(ev, dict) else list(ev)
        return [e for e in ids if e]

    def _check_amounts(self, owner: str, amounts: Any, ids: list[str], where: str) -> None:
        """Every amount's number must be in a quotation of its item (as digits or in words)."""
        for a in amounts if isinstance(amounts, list) else []:
            if not isinstance(a, dict) or a.get("value") in (None, ""):
                continue
            quotes = self._quotes(ids + [e for e in (a.get("ev") or []) if isinstance(e, str)])
            if not number_in(quotes, a["value"]):
                self.add("number_not_in_quote", BLOCKING, owner, f"{where} gives {a.get('value')} {a.get('unit') or ''} "
                         f"({a.get('means') or 'no meaning given'}), which is in none of its quotations.")

    def check_evidence(self) -> None:
        for kind, items in (("inputs", self.inputs), ("rules", self.rules)):
            for iid, item in items.items():
                ev = item.get("ev") or {}
                primary = ev.get("primary") if isinstance(ev, dict) else None
                if not primary or primary not in self.store["evidence"]:
                    self.add("no_evidence", BLOCKING, iid, f"{iid} has no primary quotation.")
                elif (self.store["evidence"][primary].get("check") or {}).get("state") not in VERIFIED:
                    self.add("quote_not_verified", BLOCKING, iid, f"{iid}'s primary quotation was not found on its page "
                             f"({(self.store['evidence'][primary].get('check') or {}).get('state')}).")
        for vid, v in self.visits.items():
            timing = v.get("timing") or {}
            ids = self._item_ev(v) + [e for f in timing.values() if isinstance(f, dict) for e in f.get("ev") or []]
            self._check_amounts(vid, timing.get("amounts"), ids, f"{vid}.timing.amounts")
        for rid, r in self.rules.items():
            ids = [e for e in _evidence_ids(r) if isinstance(e, str)]
            for part in ("then", "else"):
                for n, effect in enumerate((r.get(part) or {}).get("effects") or []):
                    self._check_amounts(rid, (effect.get("timing") or {}).get("amounts"), ids,
                                        f"{rid}.{part}.effects[{n}].timing.amounts")
            quotes = self._quotes(ids)
            for test in (r.get("when") or {}).get("test") or []:
                value = test.get("value") if isinstance(test, dict) else None
                if value not in (None, "") and not isinstance(value, bool) and not number_in(quotes, value):
                    self.add("number_not_in_quote", BLOCKING, rid, f"{rid}.when.test gives the value {value!r}, which "
                             "is in none of its quotations.")
        for kind in ("visits", "events", "branches", "links"):
            for iid, item in active(self.store, kind).items():
                ev = item.get("ev") or {}
                primary = ev.get("primary") if isinstance(ev, dict) else None
                if not primary or primary not in self.store["evidence"]:
                    self.add("no_evidence", BLOCKING, iid, f"{iid} has no primary quotation.")
                    continue
                state = (self.store["evidence"][primary].get("check") or {}).get("state")
                if state not in VERIFIED:
                    self.add("quote_not_verified", BLOCKING, iid, f"{iid}'s primary quotation was not found on its page "
                             f"({state}).")
        # Every number the map states must be in a quotation of its item.
        for vid, v in self.visits.items():
            ids = self._item_ev(v)
            for part, field in (v.get("timing") or {}).items():
                # "from" and any part naming an item hold references (V02), not numbers the protocol states.
                if part in ("more", "from") or not stated(field) or self.kind_of(str(field["v"])):
                    continue
                quotes = self._quotes(ids + list(field.get("ev") or []))
                for number in re.findall(r"\d+(?:\.\d+)?", str(field["v"])):
                    if not re.search(rf"(?<![\d.]){re.escape(number)}(?![\d])", quotes):
                        self.add("number_not_in_quote", BLOCKING, vid, f"{vid}.timing.{part} says {field['v']!r}; "
                                 f"{number} is in none of its quotations.")
                        break
        for lid, link in self.links.items():
            quotes = self._quotes(self._item_ev(link))
            for n in link.get("numbers") or []:
                value = str(n.get("value") if isinstance(n, dict) else n)
                for number in re.findall(r"\d+(?:\.\d+)?", value):
                    if not re.search(rf"(?<![\d.]){re.escape(number)}(?![\d])", quotes):
                        self.add("number_not_in_quote", BLOCKING, lid, f"{lid} gives the number {value!r}, which is in "
                                 "none of its quotations.")
                        break

    def check_branches_and_links(self) -> None:
        added_by = self.added_by()
        if self.visits and not any(v.get("entry") for v in self.visits.values()):
            self.add("no_entry", BLOCKING, None, "No visit is marked as where participants enter the study.")
        for vid, v in self.visits.items():
            if v.get("forEveryone") is False and vid not in added_by:
                self.add("restricted_visit_not_placed", BLOCKING, vid, f"{vid} ({v.get('name')}) is only for some "
                         "participants, but no branch option adds it, so no path can include it.")
            if v.get("forEveryone") is True and vid in added_by:
                self.add("everyone_visit_added_by_option", REVIEW, vid, f"{vid} is marked for everyone but "
                         f"{', '.join(added_by[vid])} adds it.")
        for bid, b in self.branches.items():
            ways = len(b.get("options") or []) + (1 if isinstance(b.get("otherwise"), dict) else 0)
            if ways < 2:
                self.add("one_way_branch", REVIEW, bid, f"{bid} ({b.get('name')}) has {ways} way(s): what happens "
                         "otherwise is not drawn (an 'otherwise' with no change is enough when nothing changes).")
            if not self.decision_visit(b) and not self.span(b):
                self.add("branch_timing_not_placed", REVIEW, bid, f"{bid}: when it is decided is not a visit, span or "
                         "event of the map; it is shown as an overlay on every path.")
        placed = {lid for o in (x for _, x in self.options.values()) for lid in o.get("links") or []}
        moved = {ref for oid in self.options for k in VISIT_LISTS for ref in self.option_then(oid).get(k) or []}
        moved |= {ref for r in self.rules.values() for k in VISIT_LISTS for ref in (r.get("then") or {}).get(k) or []}
        for lid, link in self.links.items():
            changes = link.get("changes") or []
            if not changes:
                self.add("changes_not_stated", REVIEW, lid, f"{lid} ({link.get('name')}) does not say what it changes.")
            for word in changes:
                if word not in CHANGES:
                    self.add("changes_not_understood", REVIEW, lid, f"{lid} changes {word!r} ({link.get('plain')}); "
                             "the program reads when/whether/what/how_many/how, so this is kept for a person to read.")
            if "whether" in changes:
                target = str(link.get("to") or "").split("/")[0]
                gated = isinstance(link.get("if"), dict) and (link["if"].get("options") or link["if"].get("on"))
                if lid not in placed and target not in moved and not gated:
                    self.add("whether_link_not_on_a_branch", BLOCKING, lid, f"{lid} decides whether {link.get('to')} "
                             "happens, but no branch option adds, removes or keeps it, so no path shows it.")
        used = set()
        for v in self.visits.values():
            used.add(str((v.get("timing") or {}).get("from", {}).get("v") or "").split("/")[0])
        for b in self.branches.values():
            used.update(str(x) for x in (b.get("decided") or {}).values()) if isinstance(b.get("decided"), dict) else None
        for link in self.links.values():
            used.update(str(link.get(k) or "").split("/")[0] for k in ("from", "to"))
        for e in self.events.values():
            if isinstance(e.get("canHappen"), dict):
                used.update(str(x) for x in e["canHappen"].values() if isinstance(x, str))
        for owner, _, ref, _ in self.iter_refs():  # the rule book's inputs and rules
            if owner.split("/")[0] in self.rules or owner in self.inputs:
                used.add(ref.split("/")[0])
        for eid, e in self.events.items():
            if eid not in used:
                self.add("event_not_used", REVIEW, eid, f"{eid} ({e.get('name')}) is not used by any timing, branch, "
                         "link, input or rule.")

    # ---------------------------------------------------------------------------------------------
    # The rule book (vi-2): inputs and rules

    def check_inputs(self) -> None:
        """What the site enters must be enough to decide every route and know every event the schedule uses."""
        if not self.rule_book:
            return
        decides: dict[str, list[str]] = defaultdict(list)
        records: dict[str, list[str]] = defaultdict(list)
        for iid, i in self.inputs.items():
            if str(i.get("type") or "").strip().lower() in CHOICE_TYPES and not i.get("choices"):
                self.add("choice_without_choices", BLOCKING, iid, f"{iid} ({i.get('name')}) is a choice but lists no "
                         "choices, so no program can test its value.")
            if i.get("decides"):
                decides[str(i["decides"])].append(iid)
            if i.get("records"):
                records[str(i["records"])].append(iid)
        for bid, b in self.branches.items():
            decided = b.get("decided") if isinstance(b.get("decided"), dict) else {}
            options = (b.get("options") or []) + ([b["otherwise"]] if isinstance(b.get("otherwise"), dict) else [])
            picked = (bid in decides or decided.get("event") in records
                      or any(self.kind_of(ref) == "input" for o in options for ref in o.get("on") or []))
            if not picked:
                self.add("decision_not_entered", BLOCKING, bid, f"{bid} ({b.get('name')}) is decided by nothing the site "
                         f"enters: add the input that records the decision (\"decides\": \"{bid}\") or name it in the "
                         "options' \"on\".")
        needed: dict[str, str] = {}
        for vid, v in self.visits.items():
            source = (v.get("timing") or {}).get("from")
            ref = str(source["v"]).split("/")[0] if stated(source) else ""
            if ref in self.events:
                needed.setdefault(ref, f"{vid}'s timing")
        for bid, b in self.branches.items():
            event = (b.get("decided") or {}).get("event") if isinstance(b.get("decided"), dict) else None
            if event in self.events:
                needed.setdefault(event, f"{bid}'s decision")
        for owner, field, ref, _ in self.iter_refs():
            if owner in self.rules and field in ("when.on", "when.test.event") and ref in self.events:
                needed.setdefault(ref, f"{owner}'s trigger")
        for eid, where in needed.items():
            if eid not in records:
                self.add("event_not_entered", BLOCKING, eid, f"{eid} ({self.events[eid].get('name')}) is used by {where}, "
                         "but no input records it, so no program can know when it happened.")
        referenced = {ref.split("/")[0] for owner, _, ref, _ in self.iter_refs() if owner not in self.inputs}
        referenced |= {str(v["timing"]["from"]["v"]) for v in self.visits.values()
                       if stated((v.get("timing") or {}).get("from"))}
        for iid, i in self.inputs.items():
            if not i.get("records") and not i.get("decides") and iid not in referenced:
                self.add("input_not_used", REVIEW, iid, f"{iid} ({i.get('name')}) records no event, decides no branch, "
                         "and no timing, option, activity or rule reads it.")

    def check_rules(self) -> None:
        for rid, r in self.rules.items():
            then = r.get("then") or {}
            effects = [e for e in then.get("effects") or [] if e.get("do") or e.get("text")]
            if not (any(then.get(k) for k in VISIT_LISTS) or then.get("ends") or effects):
                self.add("rule_without_effect", BLOCKING, rid, f"{rid} ({r.get('name')}) says what triggers it but "
                         "not what it changes: give its effects.")
            when = r.get("when") or {}
            if not when.get("on") and not when.get("test"):
                self.add("rule_trigger_not_linked", REVIEW, rid, f"{rid} ({r.get('name')}): its trigger "
                         f"({when.get('text') or 'not given'}) names no item, so a program cannot tell when it applies.")

    # ---------------------------------------------------------------------------------------------
    def check_tables(self) -> dict[str, Any]:
        tables = (self.tables or {}).get("tables") or []
        result: dict[str, Any] = {"note": (self.tables or {}).get("note"), "tables": []}
        if not tables:
            self.add("no_second_reader", INFO, None, (self.tables or {}).get("note") or "No ruled table was read.")
            return result
        for t in tables:
            section = self.page_sections.get(t["pages"][0])
            columns: dict[str, list[str]] = {}
            for col in t["columns"]:
                columns[col["id"]] = self.visits_for_column(t, col)
                if not columns[col["id"]]:
                    self.add("table_column_without_visit", BLOCKING, f"{t['id']}.{col['id']}", f"Table {t['id']} "
                             f"(page {t['pages'][0]}) column {col['label']!r} matches no visit of the map.", section)
            marks_total = carried = 0
            for row in t["rows"]:
                for cid in row.get("marks") or {}:
                    marks_total += 1
                    owners = columns.get(cid) or []
                    found = [(vid, a) for vid in owners for a in self.visits[vid].get("activities") or []
                             if self.activity_matches(a, row)]
                    if found:
                        carried += 1
                        if row.get("group") and not any(a.get("if") or (a.get("table") or {}).get("group")
                                                        for _, a in found):
                            self.add("table_group_not_carried", REVIEW, found[0][0], f"Row {row['name']!r} sits under "
                                     f"{row['group']!r}; its activity at {found[0][0]} says neither the group nor a "
                                     "condition.", section)
                    elif owners:
                        label = next(c["label"] for c in t["columns"] if c["id"] == cid)
                        self.add("table_mark_not_carried", BLOCKING, owners[0], f"Table {t['id']} marks {row['name']!r} "
                                 f"at {label!r} (page {row.get('page')}); {', '.join(owners)} has no such activity.",
                                 section)
            # Activities the AI took from this table at a visit whose column the program does not mark.
            for vid, v in self.visits.items():
                mine = [cid for cid, owners in columns.items() if vid in owners]
                for a in v.get("activities") or []:
                    at = a.get("table") or {}
                    if not mine or not at or at.get("page") not in t["pages"]:
                        continue
                    rows = [r for r in t["rows"] if self.activity_matches(a, r)]
                    if rows and not any(cid in (r.get("marks") or {}) for r in rows for cid in mine):
                        self.add("activity_not_marked_in_table", REVIEW, vid, f"{vid} has {a.get('name')!r} from table "
                                 f"{t['id']}, but the program reads no mark for it in {vid}'s column.", section)
            result["tables"].append({"id": t["id"], "pages": t["pages"], "columns": columns,
                                     "marks": marks_total, "marksCarried": carried})
        return result

    def visits_for_column(self, table: dict[str, Any], col: dict[str, Any]) -> list[str]:
        label = _norm(col["label"])
        label_bits = {_norm(p) for p in col["label"].split("·")}
        out = []
        for vid, v in self.visits.items():
            for ref in v.get("table") or []:
                if ref.get("page") in table["pages"] or ref.get("page") is None:
                    given = _norm(ref.get("column"))
                    if given and (given == label or given in label or label in given
                                  or any(b and (b == given or b in given) for b in label_bits)):
                        out.append(vid)
                        break
            else:
                names = [_norm(v.get("name"))] + [_norm(a) for a in v.get("aliases") or []]
                if any(n and (n == label or n in label_bits) for n in names):
                    out.append(vid)
        return out

    @staticmethod
    def activity_matches(activity: dict[str, Any], row: dict[str, Any]) -> bool:
        at = activity.get("table") or {}
        if at.get("row") and (_norm(at["row"]) == _norm(row["name"]) or _norm(row["name"]) in _norm(at["row"])
                              or _norm(at["row"]) in _norm(row["name"])):
            return True
        a, b = _tokens(activity.get("name")), _tokens(row["name"])
        return bool(a and b) and len(a & b) / min(len(a), len(b)) >= 0.6

    # ---------------------------------------------------------------------------------------------
    def check_conditions(self) -> dict[str, Any]:
        conditions = {cid: c for cid, c in (self.inventory.get("conditions") or {}).items() if not c.get("mergedInto")}
        cited: dict[str, list[str]] = defaultdict(list)
        for kind in ("visits", "events", "branches", "links"):
            for iid, item in active(self.store, kind).items():
                for cid in item.get("conditions") or []:
                    cited[cid].append(iid)
                for a in item.get("activities") or []:
                    for cid in a.get("conditions") or []:
                        cited[cid].append(f"{iid}/{a.get('name')}")
        for oid, (_, o) in self.options.items():
            for cid in o.get("conditions") or []:
                cited[cid].append(oid)
        for i, u in enumerate(self.store["unplaced"]):
            for cid in u.get("conditions") or []:
                cited[cid].append(f"unplaced[{i}]")
        accounted, not_schedule, missing = [], [], []
        for cid, c in conditions.items():
            account = self.store["accounts"].get(cid) or {}
            items = [i for i in account.get("items") or [] if self.kind_of(i) or i.startswith("unplaced")]
            if cited.get(cid) or items:
                accounted.append(cid)
            elif account.get("none"):
                not_schedule.append(cid)
            else:
                missing.append(cid)
                self.add("condition_not_accounted", BLOCKING, cid, f"{cid} ({c.get('title')}) is neither on an item "
                         "of the map nor said to be outside visits, timing and routes.", c.get("section"))
        return {"conditions": len(conditions), "onTheMap": len(accounted), "notAboutVisits": len(not_schedule),
                "notAccounted": missing,
                "notAboutVisitsWhy": {cid: self.store["accounts"][cid]["none"] for cid in not_schedule}}

    # ---------------------------------------------------------------------------------------------
    def added_by(self) -> dict[str, list[str]]:
        """For each visit, the options (and any-time rules) that add it."""
        out: dict[str, list[str]] = defaultdict(list)
        for oid in self.options:
            for vid in self.option_then(oid).get("adds") or []:
                out[vid].append(oid)
        for rid in self.rule_overlays:
            for vid in (self.rules[rid].get("then") or {}).get("adds") or []:
                out[vid].append(rid)
        return out

    def rule_span(self, refs: list[str]) -> dict[str, Any]:
        """When an any-time rule can happen: the span of the first event, input or visit its trigger names."""
        for ref in refs:
            head = ref.split("/")[0]
            happen = (self.events.get(head) or {}).get("canHappen")
            if isinstance(happen, dict) and "s" not in happen:
                return {k: v for k, v in happen.items() if k in ("at", "from", "to")}
            when = (self.inputs.get(head) or {}).get("when")
            if isinstance(when, dict) and any(k in when for k in ("at", "from", "to")):
                return {k: v for k, v in when.items() if k in ("at", "from", "to")}
            if head in self.visits:
                return {"at": head}
        return {}

    def decision_visit(self, branch: dict[str, Any]) -> str | None:
        """The visit a branch is decided at, or START for a decision made before the first visit (a cohort or an arm
        assigned at entry)."""
        decided = branch.get("decided") if isinstance(branch.get("decided"), dict) else {}
        at = decided.get("at")
        if decided.get("from") or not isinstance(at, str):
            return None
        if at == START:
            return START
        return at if at in self.visits else None

    def requirements_met(self, option: dict[str, Any], chosen: list[str], overlay_options: set[str]) -> bool:
        """"requires": every one of them; "requiresAny": at least one. An option of an overlay can always happen."""
        def met(r: str) -> bool:
            return r in chosen or r in overlay_options
        needs = option.get("requires") or []
        any_of = option.get("requiresAny") or []
        return all(met(r) for r in needs) and (not any_of or any(met(r) for r in any_of))

    def span(self, branch: dict[str, Any]) -> dict[str, Any] | None:
        decided = branch.get("decided") if isinstance(branch.get("decided"), dict) else {}
        if decided.get("from") or decided.get("to") or decided.get("event"):
            return decided
        return None

    def build_paths(self) -> dict[str, Any]:
        visits = self.visits
        if not visits:
            return {"paths": [], "overlays": [], "truncated": False}
        added_by = self.added_by()
        # Everyone's visits: those no option adds, except a visit marked as only for some participants.
        base = {vid for vid, v in visits.items() if vid not in added_by and v.get("forEveryone") is not False}
        point = [bid for bid, b in self.branches.items()
                 if self.decision_visit(b) and b.get("exclusive") is not False]

        def when(bid: str) -> float:
            at = self.decision_visit(self.branches[bid])
            return float("-inf") if at == START else _seq(visits[at])  # type: ignore[index]

        point.sort(key=lambda bid: (when(bid), bid))
        overlay_ids = [bid for bid in self.branches if bid not in point]
        overlay_options = {oid for oid, (bid, _) in self.options.items() if bid in overlay_ids}
        paths: list[dict[str, Any]] = []
        truncated = False

        def ways(bid: str) -> list[str]:
            b = self.branches[bid]
            out = [f"{bid}.{o['id']}" for o in b.get("options") or []]
            return out + ([f"{bid}.otherwise"] if isinstance(b.get("otherwise"), dict) else [])

        def apply(current: set[str], oid: str, at: str) -> set[str]:
            then = self.option_then(oid)
            result = (current | set(then.get("adds") or [])) - set(then.get("removes") or [])
            if then.get("ends"):
                cut = float("-inf") if at == START else _seq(visits[at])
                result = {v for v in result if _seq(visits[v]) <= cut} | set(then.get("keeps") or []) | \
                    set(then.get("adds") or [])
            return {v for v in result if v in visits}

        def ending(oid: str) -> bool:
            return bool(self.option_then(oid).get("ends"))

        def walk(i: int, chosen: list[str], current: set[str]) -> None:
            nonlocal truncated
            if len(paths) >= PATH_LIMIT:
                truncated = True
                return
            if i == len(point):
                paths.append({"choices": list(chosen), "visits": set(current)})
                return
            bid = point[i]
            at = self.decision_visit(self.branches[bid])
            # A branch does not apply when its decision visit is not on this route, or when participation has already
            # ended on it (a screen failure takes no later decision).
            if (at != START and at not in current) or any(ending(c) for c in chosen):
                walk(i + 1, chosen, current)
                return
            for oid in ways(bid):
                if self.requirements_met(self.options[oid][1], chosen, overlay_options):
                    walk(i + 1, chosen + [oid], apply(current, oid, at))  # type: ignore[arg-type]

        walk(0, [], base)
        # Routes with the same visits and the same end are one path with several ways to it (the arm of a blinded
        # randomisation, a sub-study that adds only activities): readable, and nothing is lost.
        merged: dict[tuple[Any, ...], dict[str, Any]] = {}
        for p in paths:
            ordered = tuple(sorted(p["visits"], key=lambda v: (_seq(visits[v]), v)))
            end = self.path_end(p["choices"], list(ordered))
            key = (ordered, end.get("how"), end.get("option") and self.options[end["option"]][0])
            merged.setdefault(key, {"visits": list(ordered), "end": end, "ways": []})["ways"].append(p["choices"])
        overlays = []
        for bid in overlay_ids:
            b = self.branches[bid]
            span = self.span(b) or ({"at": (b.get("decided") or {}).get("at")} if isinstance(b.get("decided"), dict) else {})
            for oid in ways(bid):
                o = self.options[oid][1]
                overlays.append({"option": oid, "branch": bid, "name": b.get("name"), "label": o.get("label"),
                                 "if": o.get("if"), "then": self.option_then(oid), "span": span})
        # Any-time rules that add, remove or end visits (the rule book). "needs": the decided-at-a-point options the
        # rule also names, so it reaches only the paths that chose one of them.
        point_options = {oid for oid, (bid, _) in self.options.items() if bid in point}
        for rid in self.rule_overlays:
            r = self.rules[rid]
            then, on = r.get("then") or {}, (r.get("when") or {}).get("on") or []
            overlays.append({"option": rid, "rule": rid, "branch": None, "name": r.get("name"),
                             "label": r.get("text") or r.get("name"), "if": (r.get("when") or {}).get("text"),
                             "then": {k: then[k] for k in (*VISIT_LISTS, "ends") if then.get(k)},
                             "span": self.rule_span(on), "needs": [o for o in on if o in point_options]})
        out_paths = []
        chosen_anywhere: set[str] = set()
        on_a_path: set[str] = set()

        def described(choices: list[str]) -> list[dict[str, Any]]:
            return [{"option": oid, "branch": self.options[oid][0], "label": self.options[oid][1].get("label")}
                    for oid in choices]

        for n, p in enumerate(merged.values(), 1):
            ordered, end, all_ways = p["visits"], p["end"], p["ways"]
            for way in all_ways:
                chosen_anywhere.update(way)
            on_a_path.update(ordered)
            reach = []
            for ov in overlays:
                needs = ov.get("needs") or []
                if needs and not any(o in way for way in all_ways for o in needs):
                    continue
                span = ov["span"] or {}
                ends = [span.get(k) for k in ("from", "to", "at") if isinstance(span.get(k), str) and span.get(k) in visits]
                if not ends or any(v in ordered for v in ends):
                    reach.append(ov["option"])
            assumes = sorted({r for way in all_ways for oid in way
                              for r in (self.options[oid][1].get("requires") or []) + (self.options[oid][1].get("requiresAny") or [])
                              if r in overlay_options})
            path = {"id": f"P{n:02d}", "choices": described(all_ways[0]), "visits": ordered, "end": end,
                    "overlays": reach, **({"assumes": assumes} if assumes else {}),
                    **({"ways": [described(w) for w in all_ways]} if len(all_ways) > 1 else {})}
            out_paths.append(path)
            if end.get("after"):
                self.add("visits_after_the_end", REVIEW, end["visit"], f"Path {path['id']} ({self.describe(path)}) ends "
                         f"at {end['visit']}, but {', '.join(end['after'])} come(s) after it in time order (seq): check "
                         "their order or the end.")
            if end["how"] == "no_end":
                self.add("path_without_end", BLOCKING, ordered[-1] if ordered else None,
                         f"Path {path['id']} ({self.describe(path)}) stops at {ordered[-1] if ordered else 'nothing'} "
                         "with no end: that visit is not marked as the end, no option ends it, and it does not repeat "
                         "until something stated.")
        if truncated:
            self.add("too_many_paths", REVIEW, None, f"More than {PATH_LIMIT} combinations of decisions: the paths shown "
                     "are the first ones only, and coverage could not be checked.")
        else:
            reachable_by_overlay = {v for ov in overlays for v in (ov.get("then") or {}).get("adds") or []}
            for vid, v in visits.items():
                if vid not in on_a_path and vid not in reachable_by_overlay:
                    self.add("visit_on_no_path", BLOCKING, vid, f"{vid} ({v.get('name')}) is on no path: no route "
                             "reaches it.")
            for bid in point:
                for oid in ways(bid):
                    if oid not in chosen_anywhere:
                        self.add("option_on_no_path", BLOCKING, oid, f"{oid} ({self.options[oid][1].get('label')}) is "
                                 "on no path: its decision visit is never reached or its 'requires' never met.",
                                 self.branches[bid].get("section"))
        return {"paths": out_paths, "overlays": overlays, "truncated": truncated}

    def path_end(self, choices: list[str], ordered: list[str]) -> dict[str, Any]:
        for oid in choices:
            if self.option_then(oid).get("ends"):
                return {"how": "ended_by_option", "option": oid}
        if not ordered:
            return {"how": "no_end"}
        last = self.visits[ordered[-1]]
        if last.get("end"):
            return {"how": "end_visit", "visit": ordered[-1]}
        marked = [v for v in ordered if self.visits[v].get("end")]
        if marked:  # an end visit with visits ordered after it: an order problem for review, not a path without end
            return {"how": "end_visit", "visit": marked[-1], "after": ordered[ordered.index(marked[-1]) + 1:]}
        timing = last.get("timing") or {}
        if stated(timing.get("repeat")) and stated(timing.get("until")):
            return {"how": "repeats_until", "visit": ordered[-1], "until": timing["until"].get("v")}
        return {"how": "no_end"}

    def describe(self, path: dict[str, Any]) -> str:
        return ", ".join(c.get("label") or c["option"] for c in path["choices"]) or "everyone"

    # ---------------------------------------------------------------------------------------------
    def labels(self) -> dict[str, Any]:
        """Every label and name the AI used, counted: new ones are visible, none is rejected."""
        counts: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
        read = {"visits": {"id", "name", "aliases", "label", "seq", "forEveryone", "entry", "end", "timing", "mode",
                           "table", "activities", "conditions", "ev", "unresolved", "note", "more", "section",
                           "sections", "provenance", "removed"},
                "events": {"id", "name", "label", "canHappen", "recorded", "conditions", "ev", "more", "note", "section",
                           "sections", "provenance", "removed", "aliases", "unresolved"},
                "branches": {"id", "name", "label", "decided", "exclusive", "options", "otherwise", "conditions", "ev",
                             "more", "note", "section", "sections", "provenance", "removed", "unresolved"},
                "links": {"id", "name", "from", "to", "changes", "rule", "plain", "numbers", "if", "conditions", "ev",
                          "more", "note", "section", "sections", "provenance", "removed", "unresolved"},
                "inputs": {"id", "name", "label", "type", "choices", "unit", "records", "decides", "when", "by",
                           "repeats", "ev", "more", "note", "section", "sections", "provenance", "removed",
                           "unresolved", "aliases"},
                "rules": {"id", "name", "label", "text", "when", "for", "then", "else", "exceptions", "ev", "more",
                          "note", "section", "sections", "provenance", "removed", "unresolved"}}
        # The rule book's own words: input types, what effects do, what amounts mean.
        for item in self.inputs.values():
            counts["inputs.type"][str(item.get("type"))] += 1
        for item in self.rules.values():
            for part in ("then", "else"):
                for effect in (item.get(part) or {}).get("effects") or []:
                    counts["rules.effects.do"][str(effect.get("do"))] += 1
        for v in self.visits.values():
            for a in (v.get("timing") or {}).get("amounts") or []:
                if isinstance(a, dict):
                    counts["timing.amounts.means"][str(a.get("means"))] += 1
        for kind, label_key in (("visits", "label"), ("events", "label"), ("branches", "label"), ("links", "name"),
                                ("inputs", "name"), ("rules", "name")):
            items = self.inputs if kind == "inputs" else self.rules if kind == "rules" else active(self.store, kind)
            if kind in ("inputs", "rules"):
                for item in items.values():
                    for key in item:
                        if key not in read[kind]:
                            counts[f"{kind}.ownFields"][key] += 1
                    for key in item.get("more") or {}:
                        counts[f"{kind}.more"][key] += 1
                continue
            for item in items.values():
                counts[f"{kind}.{label_key}"][str(item.get(label_key))] += 1
                for key in item:
                    if key not in read[kind]:
                        counts[f"{kind}.ownFields"][key] += 1
                for key in item.get("more") or {}:
                    counts[f"{kind}.more"][key] += 1
                if kind == "visits":
                    for part in item.get("timing") or {}:
                        if part not in TIMING_READ and part != "more":
                            counts["visits.timingOwnParts"][part] += 1
        for link in self.links.values():
            for word in link.get("changes") or []:
                counts["links.changes"][word] += 1
        return {k: dict(sorted(v.items(), key=lambda kv: -kv[1])) for k, v in sorted(counts.items())}

    # ---------------------------------------------------------------------------------------------
    # Questions for a person (the short list): the rule book's own, then the program's

    def names_day(self, ref: str) -> bool:
        """Is the item a timing counts from named "Day 0" or "Day 1"? Its day numbering is then stated by its name."""
        item = self.visits.get(ref) or self.events.get(ref) or self.inputs.get(ref) or {}
        names = " ".join([str(item.get("name") or "")] + [str(a) for a in item.get("aliases") or []])
        return bool(re.search(r"\bday\s*[01]\b", _norm(names)))

    def questions(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for q in self.store.get("questions") or []:
            out.append({"question": q.get("question") or q.get("text"), "about": q.get("about") or [],
                        "why": q.get("why"), "from": "rule book", "section": q.get("section"), "ev": q.get("ev") or []})
        if self.rule_book:
            out += self.program_questions()
        for n, q in enumerate(out, 1):
            q["id"] = f"ASK{n:02d}"
        return out

    def program_questions(self) -> list[dict[str, Any]]:
        """What a program needs to date the visits that the protocol does not state. Never answered by guessing."""
        conv = self.store.get("conventions") or {}
        day, week, fraction, unclear = [], [], [], []
        basis: dict[str, list[str]] = defaultdict(list)
        for vid, v in sorted(self.visits.items(), key=lambda kv: (_seq(kv[1]), kv[0])):
            timing = v.get("timing") or {}
            amounts = [a for a in timing.get("amounts") or [] if isinstance(a, dict)]
            means = {_norm(a.get("means")) for a in amounts}
            words = _norm(" ".join(_text(timing.get(k)) for k in ("offset", "asWritten")))
            source = timing.get("from")
            anchor = str(source["v"]).split("/")[0] if stated(source) else ""
            if ("day_number" in means or re.search(r"\bday\s*-?\d", words)) \
                    and not stated(conv.get("day_numbering")) and not self.names_day(anchor):
                day.append(vid)
            if ("week_number" in means or re.search(r"\bweeks?\s*\d", words)) and not stated(conv.get("week")):
                week.append(vid)
            if any(_norm(a.get("unit")).startswith("month") and (n := _number(a.get("value"))) is not None and n != int(n)
                   for a in amounts) and not stated(conv.get("month")):
                fraction.append(vid)
            for part, field in timing.items():
                if isinstance(field, dict) and field.get("s") == "unresolved":
                    unclear.append((vid, part, field.get("v")))
            scheduled_anchor = stated(((self.visits.get(anchor) or {}).get("timing") or {}).get("from"))
            if scheduled_anchor and not stated(timing.get("basis")) and not stated(conv.get("visit_dates_from")):
                basis[anchor].append(vid)

        def name(vid: str) -> str:
            return f"{vid} ({(self.visits.get(vid) or {}).get('name')})"

        out: list[dict[str, Any]] = []
        if day:
            out.append({"question": "Is the first day of the study counted as Day 0 or Day 1?",
                        "about": day, "why": f"The dates of {', '.join(name(v) for v in day)} depend on it and the "
                        "protocol does not state it.", "from": "program", "code": "day_numbering"})
        if week:
            out.append({"question": "Which day does a numbered week mean (for example, is Week 2 Day 8 or Day 15)?",
                        "about": week, "why": f"The dates of {', '.join(name(v) for v in week)} depend on it and the "
                        "protocol does not state it.", "from": "program", "code": "week_numbering"})
        if fraction:
            out.append({"question": "How many days is a fraction of a month (for example, Month 29.5)?",
                        "about": fraction, "why": f"{', '.join(name(v) for v in fraction)} fall on part of a month, "
                        "and the protocol does not define a month in days.", "from": "program", "code": "month_fraction"})
        for vid, part, value in unclear:
            out.append({"question": f"{name(vid)}: what is its {part}?", "about": [vid],
                        "why": f"The protocol leaves it unclear: {value or 'no detail given'}.", "from": "program",
                        "code": "timing_unclear"})
        for anchor, vids in basis.items():
            out.append({"question": f"If {name(anchor)} happens late, are {', '.join(name(v) for v in vids)} counted "
                                    "from its actual date or from its planned date?",
                        "about": [anchor, *vids], "why": f"{name(anchor)} is itself scheduled, so its actual date can "
                        "differ from its planned date, and the protocol does not say which one counts.",
                        "from": "program", "code": "planned_or_actual"})
        return out
