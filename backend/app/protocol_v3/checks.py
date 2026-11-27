"""Checks on a schema v3 document: schema validity, ids that resolve, quotes found in the text."""

from __future__ import annotations

from functools import lru_cache
import json
import os
from pathlib import Path
import re
import unicodedata
from typing import Any, Iterator

from jsonschema import Draft202012Validator
from jsonschema.exceptions import best_match
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parents[3]
SCHEMA_PATH = Path(os.getenv("PROTOCOL_V3_SCHEMA") or ROOT / "docs/schemas/kit-protocol-schedule-v3.schema.json")

#: Collections keyed by id, and the schema definition each item must match.
MAP_COLLECTIONS = {
    "evidence": "Evidence", "calendars": "Calendar", "facts": "Fact", "anchors": "Anchor", "tracks": "Track",
    "activities": "Activity", "doses": "Dose", "rules": "Rule", "calculations": "Calculation", "openItems": "OpenItem",
}
#: Collections that are lists.
LIST_COLLECTIONS = {"coverage": "Coverage", "precedence": "Precedence"}
#: Single objects.
OBJECTS = {"protocol": "Protocol", "conventions": "Conventions"}

# Keys whose string value names an item of a collection. "parent" may name a track or an activity.
REF_KEYS = {
    "fact": ("facts",), "anchor": ("anchors",), "track": ("tracks",), "activity": ("activities",), "dose": ("doses",),
    "calendar": ("calendars",), "defaultCalendar": ("calendars",), "issue": ("openItems",), "document": ("documents",),
    "sequenceFact": ("facts",), "decisionFact": ("facts",), "bookingFact": ("facts",), "completionFact": ("facts",),
    "withActivity": ("activities",), "allocationCalculation": ("calculations",), "derivedBy": ("calculations",),
    "component": ("tracks",), "parent": ("tracks", "activities"), "template": ("tracks", "activities"),
    "onExhausted": ("rules", "activities"), "from": ("tracks",),
}
REF_LIST_KEYS = {
    "source": ("evidence",), "components": ("tracks",), "keep": ("activities",), "accepts": ("activities",),
    "with": ("activities",), "decides": ("facts",), "inputs": ("facts",), "pattern": ("tracks", "activities"),
}
#: Keys never walked for references (free programs, open-item targets that may name a removed item).
SKIP_KEYS = {"program", "tests", "affects", "fields", "choices", "registryIds"}


@lru_cache(maxsize=1)
def schema() -> dict[str, Any]:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


@lru_cache(maxsize=None)
def _validator(definition: str) -> Draft202012Validator:
    root = schema()
    registry = Registry().with_resource(root["$id"], Resource.from_contents(root))
    return Draft202012Validator({"$ref": f"{root['$id']}#/$defs/{definition}"}, registry=registry,
                                format_checker=Draft202012Validator.FORMAT_CHECKER)


def topics() -> list[str]:
    return list(schema()["$defs"]["Topic"]["enum"])


def item_error(definition: str, value: Any) -> str | None:
    """The most useful schema error for one item, or None when it is valid."""
    errors = list(_validator(definition).iter_errors(value))
    if not errors:
        return None
    error = best_match(errors)
    path = "/".join(str(p) for p in error.absolute_path) or "(the item itself)"
    shown = json.dumps(error.instance, ensure_ascii=False)
    if len(shown) > 160:
        shown = shown[:157] + "..."
    return f"at {path}: {error.message[:300]} (value: {shown})"


def document_errors(document: dict[str, Any]) -> list[str]:
    validator = Draft202012Validator(schema(), format_checker=Draft202012Validator.FORMAT_CHECKER)
    return [f"{'/'.join(str(p) for p in e.absolute_path)}: {e.message[:300]}" for e in validator.iter_errors(document)]


def items(document: dict[str, Any]) -> Iterator[tuple[str, str, Any]]:
    """Every top-level item as (collection, id, value); list items get ids like 'coverage[3]'."""
    for key in OBJECTS:
        if key in document:
            yield key, key, document[key]
    for key in MAP_COLLECTIONS:
        for item_id, value in (document.get(key) or {}).items():
            yield key, item_id, value
    for key in LIST_COLLECTIONS:
        for i, value in enumerate(document.get(key) or []):
            yield key, f"{key}[{i}]", value


def known_ids(document: dict[str, Any]) -> dict[str, set[str]]:
    ids = {key: set(document.get(key) or {}) for key in MAP_COLLECTIONS}
    ids["documents"] = set(document.get("documents") or {})
    return ids


def references(value: Any) -> Iterator[tuple[tuple[str, ...], str]]:
    """(collections the id may belong to, id) for every reference inside one item."""
    if isinstance(value, dict):
        for key, inner in value.items():
            if key in SKIP_KEYS:
                continue
            if key in REF_KEYS and isinstance(inner, str):
                yield REF_KEYS[key], inner
            elif key in REF_LIST_KEYS and isinstance(inner, list):
                for entry in inner:
                    if isinstance(entry, str):
                        yield REF_LIST_KEYS[key], entry
            elif key in ("higher", "lower", "preferBound") and isinstance(inner, str):
                yield ("rules", "bounds"), inner
            else:
                yield from references(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from references(inner)


def bound_ids(document: dict[str, Any]) -> set[str]:
    found: set[str] = set()

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if node.get("side") in ("earliest", "latest") and isinstance(node.get("id"), str):
                found.add(node["id"])
            for inner in node.values():
                walk(inner)
        elif isinstance(node, list):
            for inner in node:
                walk(inner)

    walk(document)
    return found


def missing_references(document: dict[str, Any]) -> list[tuple[str, str, str, tuple[str, ...]]]:
    """(collection, item id, missing id, collections it could be in) for every id that does not resolve."""
    ids = known_ids(document)
    ids["bounds"] = bound_ids(document)
    out = []
    for collection, item_id, value in items(document):
        for targets, ref in references(value):
            if collection == "tracks" and targets == ("tracks",) and ref == item_id:
                continue
            if not any(ref in ids.get(target, set()) for target in targets):
                out.append((collection, item_id, ref, targets))
    return out


# --------------------------------------------------------------------------------------------
# Quotes
_SWAPS = {"–": "-", "—": "-", "−": "-", "‐": "-", "‑": "-", "‘": "'", "’": "'", "“": '"', "”": '"',
          "≥": ">=", "≤": "<=", "±": "+/-", "µ": "u", "×": "x", " ": " ", "…": "..."}


def normalize(text: str) -> str:
    """Lower case, one space between words, and no markdown markup, so a quote matches its page."""
    text = unicodedata.normalize("NFKC", text)
    for a, b in _SWAPS.items():
        text = text.replace(a, b)
    text = re.sub(r"<br\s*/?>", " ", text, flags=re.I)
    text = re.sub(r"</?[A-Za-z][^<>]*>", " ", text)  # real tags only: "< 110 ... > 3" is text
    text = re.sub(r"\\([\\`*_{}\[\]()#+\-.!|<>])", r"\1", text)
    text = re.sub(r"[|*_#`]+", " ", text)
    text = re.sub(r":?-{3,}:?", " ", text)
    return re.sub(r"\s+", " ", text).strip().lower()


def quote_found(quote: str, page_text: str) -> bool:
    """Every piece of the quote (pieces joined by '...') appears on the page, in order."""
    page = normalize(page_text)
    position = 0
    pieces = [normalize(piece) for piece in re.split(r"\.\.\.|…", quote)]
    pieces = [piece for piece in pieces if piece]
    if not pieces:
        return False
    for piece in pieces:
        found = page.find(piece, position)
        if found < 0:
            return False
        position = found + len(piece)
    return True


def locate_quote(quote: str, page: int, pages: dict[int, str]) -> int | None:
    """The page that holds the quote: the stated page first, then the others."""
    if page in pages and quote_found(quote, pages[page]):
        return page
    for number in sorted(pages, key=lambda n: abs(n - page)):
        if number != page and quote_found(quote, pages[number]):
            return number
    return None
