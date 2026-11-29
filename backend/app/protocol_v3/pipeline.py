"""Step 2: protocol markdown -> schema v3 document.

Four model calls, each checked before the next starts:
  frame       protocol, calendars, conventions, tracks, anchors, facts
  activities  visits, procedures, samples, doses given, triggered activities
  rules       "if this happens" rules, dose ladders, precedence, external calculations
  coverage    the topic checklist, and open items for anything still not held

Every reply is checked against the schema, ids must resolve, and every quote must be on its page.
Problems go back to the model (up to ``max_repairs`` times). What still does not fit is left out of
the document and replaced by a blocking open item, and kept in the report, so nothing disappears
silently.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
from typing import Any, Callable, Protocol

from . import checks
from .parse import split_pages
from .prompts import ORDER, STAGES, stage_prompt

DOCUMENT_ID = "protocol_pdf"
ID_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,79}$")
#: Collections a stage may refer to before they exist, because a later stage defines them.
DEFINED_LATER = {
    "frame": {"anchors", "activities", "rules", "doses", "calculations"},  # Day 1 = first dose comes in stage 2
    "activities": {"rules", "doses", "calculations"},
    "rules": set(),
    "coverage": set(),
}
#: Collections an open item may point at.
AFFECTABLE = {"protocol", "evidence", "coverage", "facts", "anchors", "tracks", "activities", "doses", "rules",
              "precedence", "calculations", "calendars", "conventions"}


class JsonClient(Protocol):
    def json(self, prompt: str) -> Any: ...


class Problem:
    def __init__(self, collection: str | None, item: str | None, message: str, fatal: bool = True):
        self.collection, self.item, self.message, self.fatal = collection, item, message, fatal

    def text(self) -> str:
        where = f"{self.collection}.{self.item}: " if self.item and self.item != self.collection else (
            f"{self.collection}: " if self.collection else "")
        return where + self.message


def new_document(name: str, data: bytes, media_type: str, pages: int) -> dict[str, Any]:
    return {
        "schemaVersion": "3.0",
        "protocol": {"title": None, "identifier": None, "versionLabel": None, "primaryDocument": DOCUMENT_ID},
        "revision": {"number": 1, "state": "draft"},
        "documents": {DOCUMENT_ID: {"sha256": hashlib.sha256(data).hexdigest(), "name": name,
                                    "mediaType": media_type, "physicalPages": max(pages, 1)}},
        "evidence": {}, "coverage": [], "calendars": {}, "conventions": {}, "facts": {}, "anchors": {},
        "tracks": {}, "activities": {}, "doses": {}, "rules": {}, "precedence": [], "calculations": {},
        "openItems": {},
    }


def add_page_open_items(document: dict[str, Any], page_summary: dict[str, Any]) -> None:
    """A blocking open item for every PDF page that could not be read or did not reach the markdown."""
    incomplete = {entry["page"]: entry for entry in page_summary.get("delivery", {}).get("incomplete", [])}
    for page in sorted(set(page_summary.get("unreadable") or []) | set(incomplete)):
        if page in incomplete:
            why = (f"{incomplete[page]['missingWords']} words of this page's text did not reach the text the model "
                   "reads")
        else:
            why = "it has no text layer and no text could be read from its image"
        document["openItems"][f"oi_pdf_page_{page}_unreadable"] = {
            "reason": "unreadable",
            "description": (f"PDF page {page} could not be read in full ({why}). Anything it says about the schedule "
                            "is missing from this definition; read the page in the PDF and add what it says."),
            "affects": [{"collection": "protocol", "id": "protocol"}],
            "blocking": True,
        }


class Pipeline:
    def __init__(self, client: JsonClient, *, calls_dir: Path | None = None, max_repairs: int = 2,
                 on_status: Callable[[str], None] | None = None):
        self.client = client
        self.calls_dir = calls_dir
        self.max_repairs = max_repairs
        self.on_status = on_status or (lambda message: None)
        self._call = 0
        self._checked: set[str] = set()

    # ----------------------------------------------------------------------------------------
    def run(self, markdown: str, *, source_name: str, source_bytes: bytes | None = None,
            page_summary: dict[str, Any] | None = None) -> tuple[dict, dict]:
        """``page_summary`` is ``parse.page_summary`` for the PDF the markdown was built from: its
        page count is used, it is kept in the report, and every page that could not be read becomes
        a blocking open item, so a missing page is never mistaken for a page with nothing on it."""
        pages = split_pages(markdown)
        media = "application/pdf" if source_bytes is not None else "text/plain"
        physical = page_summary["pages"] if page_summary else len(pages)
        document = new_document(source_name, source_bytes if source_bytes is not None else markdown.encode("utf-8"),
                                media, physical)
        report: dict[str, Any] = {
            "source": {"name": source_name, "sha256": document["documents"][DOCUMENT_ID]["sha256"],
                       "pages": physical, "markdownCharacters": len(markdown)},
            "model": getattr(self.client, "model", None),
            "stages": [], "quotes": {"checked": 0, "found": 0, "pageCorrected": [], "notFound": []},
            "dropped": [],
        }
        if page_summary:
            report["pages"] = page_summary
            add_page_open_items(document, page_summary)
        schema_json = checks.schema()
        for stage in ORDER:
            self._run_stage(stage, document, pages, markdown, schema_json, report)
        self._finish(document, report)
        return document, report

    # ----------------------------------------------------------------------------------------
    def _run_stage(self, stage: str, document: dict, pages: dict[int, str], markdown: str,
                   schema_json: dict, report: dict) -> None:
        entry: dict[str, Any] = {"stage": stage, "attempts": [], "added": {}, "rejected": []}
        report["stages"].append(entry)
        previous: Any = None
        problems: list[Problem] = []
        reply: Any = {}
        for attempt in range(self.max_repairs + 1):
            self.on_status(f"{stage}: asking the model" + (f" again ({attempt} of {self.max_repairs})" if attempt else ""))
            prompt = stage_prompt(stage, markdown, schema_json, document, self._still_to_define(document, stage),
                                  previous, [p.text() for p in problems] if previous is not None else None)
            raw = self.client.json(prompt)
            self._save_call(stage, attempt, prompt, markdown, raw)
            reply = raw if isinstance(raw, dict) else {}
            problems = self._check(stage, raw, document, pages)
            entry["attempts"].append({"fatal": sum(p.fatal for p in problems),
                                      "warnings": sum(not p.fatal for p in problems),
                                      "problems": [p.text() for p in problems]})
            if not problems:
                break
            previous = raw
        self._merge(stage, document, reply, problems, pages, entry, report)

    def _still_to_define(self, document: dict, stage: str) -> list[str]:
        owned = set(STAGES[stage]["keys"])
        return sorted({f"{targets[0]}: {ref}" for _, _, ref, targets in checks.missing_references(document)
                       if set(targets) & owned})

    # ----------------------------------------------------------------------------------------
    def _check(self, stage: str, raw: Any, document: dict, pages: dict[int, str]) -> list[Problem]:
        keys = STAGES[stage]["keys"]
        if not isinstance(raw, dict):
            return [Problem(None, None, f"The reply must be one JSON object with the keys {', '.join(keys)}.")]
        problems = [Problem(None, None, f"Unexpected key '{key}'. Allowed keys: {', '.join(keys)}.")
                    for key in raw if key not in keys]
        tentative = json.loads(json.dumps(document))
        new_items: set[tuple[str, str]] = set()
        for key in keys:
            if key not in raw or raw[key] is None:
                continue
            value = raw[key]
            if key in checks.OBJECTS:
                if not isinstance(value, dict):
                    problems.append(Problem(key, key, "must be a JSON object."))
                    continue
                value = self._prepare(key, value)
                error = checks.item_error(checks.OBJECTS[key], value)
                if error:
                    problems.append(Problem(key, key, error))
                tentative[key] = value
                new_items.add((key, key))
            elif key in checks.MAP_COLLECTIONS:
                if not isinstance(value, dict):
                    problems.append(Problem(key, None, "must be a JSON object keyed by id."))
                    continue
                for item_id, item in value.items():
                    if not ID_PATTERN.match(item_id):
                        problems.append(Problem(key, item_id, "this id is not allowed: start with a letter; use letters, digits, '_', '.', '-'; at most 80 characters."))
                        continue
                    existing = document[key].get(item_id)
                    item = self._prepare(key, item)
                    if existing is not None and existing != item:
                        problems.append(Problem(key, item_id, f"this id already exists in {key}. Use a new id, or refer to the existing one without repeating it."))
                        continue
                    error = checks.item_error(checks.MAP_COLLECTIONS[key], item)
                    if error:
                        problems.append(Problem(key, item_id, error))
                    tentative[key][item_id] = item
                    new_items.add((key, item_id))
                    if key == "evidence" and isinstance(item, dict) and isinstance(item.get("quote"), str):
                        found = checks.locate_quote(item["quote"], item.get("page") or 0, pages)
                        if found is None:
                            problems.append(Problem(key, item_id, f"the quote is not on page {item.get('page')} or any other page. Copy it exactly from the text, or choose a shorter passage.", fatal=False))
            elif key in checks.LIST_COLLECTIONS:
                if not isinstance(value, list):
                    problems.append(Problem(key, None, "must be a JSON list."))
                    continue
                start = len(tentative[key])
                for i, item in enumerate(value):
                    item_id = f"{key}[{start + i}]"
                    error = checks.item_error(checks.LIST_COLLECTIONS[key], item)
                    if error:
                        problems.append(Problem(key, f"{key}[{i}]", error))
                    tentative[key].append(item)
                    new_items.add((key, item_id))
        later = DEFINED_LATER[stage]
        for collection, item_id, ref, targets in checks.missing_references(tentative):
            if (collection, item_id) not in new_items or set(targets) & later:
                continue
            shown = item_id if not item_id.startswith(f"{collection}[") else f"{collection}[{int(item_id.split('[')[1][:-1]) - len(document[collection])}]"
            problems.append(Problem(collection, shown, f"refers to '{ref}', which is not defined in {' or '.join(targets)}. Define it, or use an id that exists."))
        return problems

    def _prepare(self, key: str, value: Any) -> Any:
        """Add the fields the program owns."""
        if not isinstance(value, dict):
            return value
        if key == "evidence":
            value = {**value, "document": DOCUMENT_ID, "verification": value.get("verification") or "awaiting_review"}
        if key == "protocol":
            value = {**value, "primaryDocument": DOCUMENT_ID}
        return value

    # ----------------------------------------------------------------------------------------
    def _merge(self, stage: str, document: dict, reply: dict, problems: list[Problem], pages: dict[int, str],
               entry: dict, report: dict) -> None:
        fatal: dict[tuple[str, str], list[str]] = {}
        for problem in problems:
            if problem.fatal and problem.collection and problem.item:
                fatal.setdefault((problem.collection, problem.item), []).append(problem.message)
        rejected: list[tuple[str, str, Any, list[str]]] = []
        for key in STAGES[stage]["keys"]:
            value = reply.get(key)
            if value is None:
                continue
            if key in checks.OBJECTS:
                if not isinstance(value, dict):
                    continue
                if (key, key) in fatal:
                    rejected.append((key, key, value, fatal[(key, key)]))
                else:
                    document[key] = self._prepare(key, value)
                    entry["added"][key] = 1
            elif key in checks.MAP_COLLECTIONS and isinstance(value, dict):
                added = 0
                for item_id, item in value.items():
                    item = self._prepare(key, item)
                    if not ID_PATTERN.match(item_id) or (key, item_id) in fatal:
                        rejected.append((key, item_id, item, fatal.get((key, item_id), ["id not allowed"])))
                        continue
                    if item_id in document[key]:
                        continue
                    document[key][item_id] = item
                    added += 1
                entry["added"][key] = added
            elif key in checks.LIST_COLLECTIONS and isinstance(value, list):
                kept = 0
                for i, item in enumerate(value):
                    if (key, f"{key}[{i}]") in fatal:
                        rejected.append((key, f"{key}[{i}]", item, fatal[(key, f"{key}[{i}]")]))
                        continue
                    document[key].append(item)
                    kept += 1
                entry["added"][key] = kept
        for key, item_id, item, messages in rejected:
            entry["rejected"].append({"collection": key, "id": item_id, "problems": messages, "value": item})
            self._open_item_for(document, stage, key, item_id, item, "; ".join(messages), "unsupported")
        unplaced = [p.text() for p in problems if p.fatal and not (p.collection and p.item)]
        if unplaced:
            entry["unplacedProblems"] = unplaced
            if not any(entry["added"].values()):
                self._open_item_for(document, stage, "protocol", f"stage_{stage}", None,
                                    "the reply for this stage could not be used: " + "; ".join(unplaced), "unreadable")
        self._verify_quotes(document, pages, report)

    def _open_item_for(self, document: dict, stage: str, collection: str, item_id: str, item: Any,
                       why: str, reason: str) -> None:
        if collection == "openItems":
            return
        base = re.sub(r"[^A-Za-z0-9_.-]", "_", f"oi_not_saved_{collection}_{item_id}")[:76]
        oid, n = base, 2
        while oid in document["openItems"]:
            oid, n = f"{base}_{n}", n + 1
        open_item: dict[str, Any] = {
            "reason": reason,
            "description": (f"Stage {stage}: the {collection} entry '{item_id}' was read from the protocol but could not "
                            f"be saved ({why[:600]}). The model's version is in report.json. Review it by hand."),
            "affects": [{"collection": collection if collection in AFFECTABLE else "protocol", "id": item_id.split("[")[0]}],
            "blocking": True,
        }
        source = item.get("source") if isinstance(item, dict) else None
        if isinstance(source, list):
            kept = [s for s in source if isinstance(s, str) and s in document["evidence"]]
            if kept:
                open_item["source"] = kept
        document["openItems"][oid] = open_item

    def _verify_quotes(self, document: dict, pages: dict[int, str], report: dict) -> None:
        quotes = report["quotes"]
        for evidence_id, evidence in document["evidence"].items():
            if evidence_id in self._checked:
                continue
            quotes["checked"] += 1
            stated = evidence.get("page") or 0
            found = checks.locate_quote(evidence.get("quote", ""), stated, pages)
            if found is None:
                evidence["verification"] = "awaiting_review"
                quotes["notFound"].append({"evidence": evidence_id, "page": stated, "quote": evidence.get("quote")})
            else:
                quotes["found"] += 1
                evidence["verification"] = "exact_text"
                if found != stated:
                    evidence["page"] = found
                    quotes["pageCorrected"].append({"evidence": evidence_id, "from": stated, "to": found})
            self._checked.add(evidence_id)

    # ----------------------------------------------------------------------------------------
    def _finish(self, document: dict, report: dict) -> None:
        # Ids still not defined at the end: prune dead evidence links, otherwise take the item out.
        # One at a time, because taking an item out can change what else is missing.
        for _ in range(1000):
            missing = checks.missing_references(document)
            if not missing:
                break
            self._resolve_missing(document, *missing[0], report)
        # Every topic once; a topic the model did not report stays visibly unreviewed.
        seen: set[str] = set()
        coverage = []
        for item in document["coverage"]:
            if item.get("topic") not in seen:
                seen.add(item.get("topic"))
                coverage.append(item)
        for topic in checks.topics():
            if topic not in seen:
                coverage.append({"topic": topic, "state": "unreviewed", "note": "Not reported by the extraction."})
        document["coverage"] = coverage
        errors = checks.document_errors(document)
        report["valid"] = not errors and not checks.missing_references(document)
        report["errors"] = errors[:50]
        report["counts"] = {key: len(document[key]) for key in (*checks.MAP_COLLECTIONS, *checks.LIST_COLLECTIONS)}
        report["coverageStates"] = {}
        for item in document["coverage"]:
            report["coverageStates"][item["state"]] = report["coverageStates"].get(item["state"], 0) + 1
        report["blockingOpenItems"] = sum(1 for item in document["openItems"].values() if item.get("blocking"))

    def _resolve_missing(self, document: dict, collection: str, item_id: str, ref: str,
                         targets: tuple[str, ...], report: dict) -> None:
        if targets == ("evidence",):
            holder = self._holder(document, collection, item_id)
            if holder is not None:
                self._prune_source(holder, ref)
                if checks.item_error(self._definition(collection), holder) is None:
                    return
        if collection == "protocol":
            design = document["protocol"].get("design") or {}
            if design.get("allocationCalculation") == ref:
                design.pop("allocationCalculation")
                return
            self._prune_source(document["protocol"], ref)
            return
        if collection == "conventions":
            conventions = document["conventions"]
            if conventions.get("defaultCalendar") == ref:
                conventions.pop("defaultCalendar")
            conventions["dayNumbering"] = [d for d in conventions.get("dayNumbering", [])
                                           if d.get("anchor") != ref and ref not in d.get("source", [])]
            return
        item = self._holder(document, collection, item_id)
        report["dropped"].append({"collection": collection, "id": item_id, "missing": ref, "value": item})
        if collection in checks.LIST_COLLECTIONS:
            index = int(item_id.split("[")[1][:-1])
            document[collection][index] = None
            document[collection] = [x for x in document[collection] if x is not None]
        else:
            document[collection].pop(item_id, None)
        self._open_item_for(document, "final check", collection, item_id, item,
                            f"it refers to '{ref}', which no stage defined", "missing_reference")

    @staticmethod
    def _holder(document: dict, collection: str, item_id: str) -> Any:
        if collection in checks.OBJECTS:
            return document.get(collection)
        if collection in checks.LIST_COLLECTIONS:
            index = int(item_id.split("[")[1][:-1])
            return document[collection][index] if index < len(document[collection]) else None
        return document.get(collection, {}).get(item_id)

    @staticmethod
    def _definition(collection: str) -> str:
        return checks.MAP_COLLECTIONS.get(collection) or checks.LIST_COLLECTIONS.get(collection) or checks.OBJECTS[collection]

    @staticmethod
    def _prune_source(node: Any, ref: str) -> None:
        if isinstance(node, dict):
            if isinstance(node.get("source"), list) and ref in node["source"]:
                node["source"] = [s for s in node["source"] if s != ref]
                if not node["source"]:
                    node.pop("source")
            for inner in node.values():
                Pipeline._prune_source(inner, ref)
        elif isinstance(node, list):
            for inner in node:
                Pipeline._prune_source(inner, ref)

    # ----------------------------------------------------------------------------------------
    def _save_call(self, stage: str, attempt: int, prompt: str, markdown: str, reply: Any) -> None:
        self._call += 1
        if self.calls_dir is None:
            return
        self.calls_dir.mkdir(parents=True, exist_ok=True)
        stem = f"{self._call:02d}-{stage}-{attempt}"
        shown = prompt.replace(markdown, f"[protocol markdown: {len(markdown)} characters]", 1)
        (self.calls_dir / f"{stem}.prompt.txt").write_text(shown, encoding="utf-8")
        (self.calls_dir / f"{stem}.reply.json").write_text(json.dumps(reply, ensure_ascii=False, indent=1), encoding="utf-8")


class ReplayClient:
    """Answers with saved replies (calls/NN-stage-attempt.reply.json). No model, no cost.

    Each prompt is matched to its stage and attempt. When the checks now need fewer attempts than the
    recorded run, the extra replies are skipped; when they need more, the stage's last reply is reused.
    """

    model = "replay"

    def __init__(self, calls_dir: Path):
        self.calls_dir = Path(calls_dir)
        self.attempts: dict[str, int] = {}

    def json(self, prompt: str) -> Any:
        stage = next((name for name in ORDER if STAGES[name]["task"].splitlines()[0] in prompt), None)
        if stage is None:
            raise RuntimeError("Could not tell which stage this prompt is for.")
        attempt = self.attempts.get(stage, 0)
        self.attempts[stage] = attempt + 1
        saved = sorted(self.calls_dir.glob(f"*-{stage}-*.reply.json"), key=lambda p: int(p.stem.split("-")[-1].split(".")[0]))
        if not saved:
            raise RuntimeError(f"No saved reply for stage {stage}.")
        exact = [p for p in saved if p.name.endswith(f"-{stage}-{attempt}.reply.json")]
        return json.loads((exact[0] if exact else saved[-1]).read_text(encoding="utf-8"))
