"""Quotation check against the step-1 page records (program only).

A quotation counts when, after controlled normalization (whitespace, line breaks, hyphenated line ends,
typographic quotes and dashes, table markup, see ``checks.normalize``), it is inside one source part of one
page. Wording, numbers and order are never normalized away. Deterministic fixes are made here and recorded,
so only real failures go back to the model:

- found in another part of the stated page   -> part corrected
- found on exactly one other page (or nearest) -> page corrected
- split across the stated page and a neighbour -> split into one quotation per page
- "..." joins more than 3 pieces, or pieces under 4 words -> rejected (could stitch distant words)
- found nowhere                                -> not found (sent back once for correction)
"""

from __future__ import annotations

import re
from typing import Any

from .. import checks

PARTS = ("pdf_text", "page_image_text", "table", "diagram", "picture_text")
MAX_PIECES = 3
MIN_PIECE_WORDS = 4
MIN_SPLIT_WORDS = 4


def _variants(text: str) -> tuple[str, ...]:
    """The normalized text, and the same with hyphenated line ends joined."""
    plain = checks.normalize(text)
    joined = checks.normalize(re.sub(r"(\w)-[ \t]*\r?\n[ \t]*(\w)", r"\1\2", text))
    return (plain,) if joined == plain else (plain, joined)


class PageIndex:
    """Normalized text of every source part of every page."""

    def __init__(self, pages_doc: dict[str, Any]):
        self.parts: dict[int, dict[str, list[tuple[str, ...]]]] = {}
        for record in pages_doc["pages"]:
            parts: dict[str, list[tuple[str, ...]]] = {name: [] for name in PARTS}
            if record.get("text", "").strip():
                parts["pdf_text"].append(_variants(record["text"]))
            if record.get("ocrText"):
                parts["page_image_text"].append(_variants(record["ocrText"]))
            for table in record.get("tables") or []:
                parts["table"].append(_variants(table["markdown"]))
            for picture in record.get("pictureText") or []:
                parts["diagram" if picture.get("type") == "diagram" else "picture_text"].append(_variants(picture["text"]))
            self.parts[record["page"]] = parts
        self.pages = sorted(self.parts)

    def where(self, pieces: list[str], page: int) -> str | None:
        """The part of ``page`` holding all pieces in order, or None."""
        for name, texts in self.parts.get(page, {}).items():
            for variants in texts:
                if any(_in_order(pieces, text) for text in variants):
                    return name
        return None

    def page_text(self, page: int) -> tuple[str, ...]:
        return tuple(v for texts in self.parts.get(page, {}).values() for variants in texts for v in variants)


def _in_order(pieces: list[str], text: str) -> bool:
    position = 0
    for piece in pieces:
        found = text.find(piece, position)
        if found < 0:
            return False
        position = found + len(piece)
    return True


def _pieces(quote: str) -> list[str]:
    return [p for p in (checks.normalize(x) for x in re.split(r"\.\.\.|…", quote or "")) if p]


def check(evidence: dict[str, Any], index: PageIndex) -> dict[str, Any]:
    """Result: {"state", "page", "part", "note"?, "split"?}. ``state`` is exact, part_corrected,
    page_corrected, split, bad_pieces, bad_page or not_found."""
    page = evidence.get("page")
    part = evidence.get("part") or "pdf_text"
    pieces = _pieces(evidence.get("quote", ""))
    if not pieces:
        return {"state": "not_found", "page": page, "part": part, "note": "empty quotation"}
    if len(pieces) > 1 and (len(pieces) > MAX_PIECES or any(len(p.split()) < MIN_PIECE_WORDS for p in pieces)):
        return {"state": "bad_pieces", "page": page, "part": part,
                "note": f"'...' may join at most {MAX_PIECES} pieces of at least {MIN_PIECE_WORDS} words"}
    if not isinstance(page, int) or page not in index.parts:
        found = _search_all(pieces, index, None)
        if found:
            return {"state": "page_corrected", "page": found[0], "part": found[1], "note": f"page {page!r} does not exist"}
        return {"state": "bad_page", "page": page, "part": part, "note": f"page {page!r} does not exist"}
    where = index.where(pieces, page)
    if where == part:
        return {"state": "exact", "page": page, "part": part}
    if where:
        return {"state": "part_corrected", "page": page, "part": where, "note": f"stated part {part}"}
    found = _search_all(pieces, index, page)
    if found:
        return {"state": "page_corrected", "page": found[0], "part": found[1], "note": f"stated page {page}"}
    if len(pieces) == 1:
        split = _split(pieces[0], page, index)
        if split:
            return {"state": "split", "page": page, "part": part, "split": split,
                    "note": "the quotation runs over two pages"}
    return {"state": "not_found", "page": page, "part": part}


def _search_all(pieces: list[str], index: PageIndex, stated: int | None) -> tuple[int, str] | None:
    hits = [(p, index.where(pieces, p)) for p in index.pages if p != stated]
    hits = [(p, w) for p, w in hits if w]
    if not hits:
        return None
    if stated is None:
        return hits[0]
    return min(hits, key=lambda hit: abs(hit[0] - stated))


def _split(piece: str, page: int, index: PageIndex) -> list[dict[str, Any]] | None:
    """One quotation per page when it runs from ``page`` into the next page, or from the page before."""
    tokens = piece.split()
    for first, second in ((page, page + 1), (page - 1, page)):
        if first not in index.parts or second not in index.parts:
            continue
        for k in range(len(tokens) - MIN_SPLIT_WORDS, MIN_SPLIT_WORDS - 1, -1):
            left, right = " ".join(tokens[:k]), " ".join(tokens[k:])
            left_part, right_part = index.where([left], first), index.where([right], second)
            if left_part and right_part:
                return [{"page": first, "part": left_part, "quote": left},
                        {"page": second, "part": right_part, "quote": right}]
    return None
