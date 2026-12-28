"""The protocol's own words behind each visit and event (2026-12-28, owner; no. 239): the passages the reading noted as the
source, taken from the parsed pages. Never written or shortened by an AI. For a table only the heading of the visit's own
column is taken, and only when exactly one column fits; where nothing can be shown for certain the app opens the page."""
from __future__ import annotations

import html
import json
import re
from pathlib import Path

LONGEST, MOST = 700, 4


def _clean(text: str) -> str:
    text = re.sub(r"<br\s*/?>|\n", " ", text)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"</?[a-zA-Z][^>]*>", "", text))).replace("**", "").strip()


def _marks(visit: dict) -> list[re.Pattern]:
    """How a column heading may name this visit, the surest first."""
    minus, out = r"[-\u2212\u2013\u2010\u2011]\s*", []

    def number(n: int) -> str:
        return (minus if n < 0 else r"(?<![-\u2212\u2013\d])") + str(abs(n)) + r"(?![\d.])"
    a, b, day, week = visit.get("day_from"), visit.get("day_to"), visit.get("day"), str(visit.get("week") if visit.get("week") is not None else "")
    if a is not None and b is not None and a != b:
        out.append(re.compile(rf"\b(?:days?|d)\s*{number(a)}\s*(?:to|{minus}|/)\s*(?:day\s*)?(?:{minus})?{abs(b)}(?![\d.])", re.I))
    if day is not None:
        out.append(re.compile(rf"\b(?:days?|d)\s*{number(day)}", re.I))
    if re.fullmatch(r"-?\d+", week):
        out.append(re.compile(rf"\b(?:weeks?|wks?|w)\s*{number(int(week))}", re.I))
    m = re.search(r"\bvisit\s*(\d+[a-z]?)\b", str(visit.get("name") or ""), re.I)
    if m:
        out.append(re.compile(rf"\bvisit\s*{m.group(1)}\b", re.I))
    return out


def column_heading(text: str, visit: dict) -> str | None:
    """``text``: a table as lines of cells. The heading of the one column that names this visit."""
    rows = [[c.strip() for c in line.split(" | ")] for line in text.split("\n")]
    head: list[list[str]] = []
    for row in rows[:5]:
        if head and sum(1 for c in row[1:] if re.fullmatch(r"(?:<sup>.*?</sup>)?[X\u00d7\u2713\u2714\u25cf\u2022]\W*(?:<sup>.*?</sup>)?[a-z0-9,]{0,4}", c.strip(), re.I)):
            break
        head.append(row)
    width = max((len(r) for r in head), default=0)
    columns = [_clean(" ".join(dict.fromkeys(r[i] for r in head if i < len(r) and r[i]))) for i in range(1, width)]
    for mark in _marks(visit):
        fits = {c for c in columns if mark.search(c)}
        if len(fits) == 1:
            found = fits.pop()
            return found if len(found) <= 200 else None
        if fits:
            return None
    return None


def passages(record: dict, idx: dict, visit: bool) -> list[dict]:
    out: list[dict] = []
    blocks = [idx[b] for b in (record.get("src") or {}).get("blocks") or [] if b in idx]
    prose = [b for b in blocks if b["type"] not in ("table", "image")]
    for b in [x for x in blocks if x["type"] == "table"]:
        words = column_heading(b["text"], record) if visit else None
        if words:
            out.append({"page": b["page"], "text": words, "table": True})
    for b in [x for x in prose if x["type"] != "heading"] or prose:
        words = _clean(b["text"])
        if words:
            out.append({"page": b["page"], "text": words if len(words) <= LONGEST else words[:LONGEST].rsplit(" ", 1)[0] + " \u2026"})
    return list({(p["page"], p["text"]): p for p in out}.values())[:MOST]


def of_run(run: Path, brief: dict) -> dict[str, list[dict]]:
    """{visit or event id: [{page, text, table?}]}; ids without words are left out."""
    from render import block_index, load
    parsed = run / "01_parse.json"
    if not parsed.exists():
        return {}
    idx = block_index(load(json.loads(parsed.read_text(encoding="utf-8"))))
    found = {r["id"]: passages(r, idx, visit) for kind, visit in (("visits", True), ("events", False)) for r in brief.get(kind) or [] if r.get("id")}
    return {k: v for k, v in found.items() if v}
