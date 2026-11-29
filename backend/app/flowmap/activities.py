"""What to do at each visit, read from the protocol's own schedule tables, with no AI, plus the protocol rules the
drawn map links to each visit.

- **Tables.** Every ruled schedule table is read: kit's reader, with headers carried onto continuation pages. Its
  header rows give the visit columns ("T1", "F1 · w8", "Day 14", "Months 3, 6, 9"). Its first column gives the
  activities, and its marks ("X", "X*", "Xa") give which activity is done at which visit. A mark's footnote is added
  as a note when the footnote's text is found on the page or the next one.
- **Columns to visits.** A step can name its column (`"table": {"page": 22, "column": "F1"}`, or a list of them).
  Otherwise a column is linked to the one step whose name or id holds the column's own code ("T1", "F10", "Day 14",
  "Screening"). A column that fits no step, or more than one, is left unlinked and reported (`scheduleTables`), so
  the checker can say which visits of the table have no step.
- **Rules.** The requirements that traceability says a step implements are listed on it (`requirements`), apart from
  the activities: a scheduling rule is not a task.

`attach(fmap, tables, trace)` returns a copy of the map with `steps[].activities`, `steps[].requirements` and
`scheduleTables`. Command line: `python -m app.flowmap.activities <step-1 folder>` updates `<folder>/flowmap/map.json`.
"""

from __future__ import annotations

import copy
import json
import re
import sys
from pathlib import Path
from typing import Any

ARROWS = ("←", "↑")
#: Header words that name no particular visit, so they never link a column to a step on their own.
GENERIC = {"visit", "visits", "day", "days", "week", "weeks", "month", "months", "year", "study", "phase", "period",
           "number", "evaluation", "assessment", "assessments", "treatment", "follow",
           "up", "follow-up", "x", "and", "or", "the", "of", "to"}


def _clean(text: Any) -> str:
    return " ".join(str(text or "").split())


_SINGULAR = {"days": "day", "weeks": "week", "months": "month", "years": "year", "visits": "visit", "mo": "month",
             "wk": "week", "wks": "week", "yr": "year", "yrs": "year", "fu": "follow up", "f u": "follow up"}


def _norm(text: str) -> str:
    """Lower case, words only, singular units ("6 Months" and "6-month" are the same)."""
    return " ".join(_SINGULAR.get(w, w) for w in re.sub(r"[^0-9a-z]+", " ", text.lower()).split())


# ----- reading the tables -----

def _resolve(grid: list[list[str]], r: int, c: int, top: int = 0) -> str:
    """A merged position's text: "←" takes the cell to its left, "↑" the cell above (not above `top`)."""
    for _ in range(len(grid) + len(grid[0]) if grid else 0):
        cell = grid[r][c] if c < len(grid[r]) else ""
        if cell == "←" and c > 0:
            c -= 1
        elif cell == "↑" and r > top:
            r -= 1
        else:
            return "" if cell in ARROWS else cell
    return ""


def _footnote(marker: str, texts: list[str]) -> str | None:
    if not marker:
        return None
    tail = r"(?!\*)" if marker.strip("*") == "" else ""
    pattern = re.compile(rf"(?:^|\s){re.escape(marker)}{tail}[.):]?\s+(.{{5,220}}?)(?=\s(?:\*+|[a-z]\.|\d+\.)\s|$)",
                         re.S | re.M)
    for text in texts:
        for m in pattern.finditer(" ".join(text.split())):
            found = m.group(1).strip()
            # The marker also stands after a row's label inside the table ("Drug Compliance **** X X X"); a footnote
            # is words, not the table's marks.
            if not re.match(r"^(?:\S{1,2}\s+){2}", found) or re.search(r"[a-z]{4,}", found[:12]):
                return found
    return None


def table_from_grid(grid: list[list[str]], page: int, notes_text: list[str] | None = None) -> dict[str, Any] | None:
    """One schedule table: its visit columns and, row by row, the visits each activity is marked at."""
    from ..kit.pdf_input import mark_word, merge_letter_footnotes, table_marks

    grid = [[_clean(c) for c in row] for row in grid if row]
    if len(grid) < 2 or max(len(r) for r in grid) < 3:
        return None
    width = max(len(r) for r in grid)
    grid = [row + [""] * (width - len(row)) for row in grid]
    # Merged-cell arrows are not marks: counted as one, they outnumber the real "✓" and the header ends at the title.
    blank = [["" if c in ARROWS else c for c in row] for row in grid]
    used = table_marks(blank, min_cols=1)
    if not used:
        return None
    marks = set(merge_letter_footnotes(list(used)).values())
    main = max(used, key=lambda w: used[w])
    top = next((r for r in range(min(len(grid), 8)) if any(mark_word(c) == main for c in blank[r][1:])), 1) or 1
    columns = []
    for c in range(1, width):
        context, codes = [], []
        for r in range(top):
            own = grid[r][c]
            text = own if own not in ARROWS else _resolve(grid, r, c)
            if text and text not in context and text not in codes:
                (codes if own not in ARROWS else context).append(text)
        columns.append({"index": c, "context": context, "codes": codes})
    # A column with no header text of its own is part of the merged visit to its left (its marks are read through
    # "←"); a header over most columns is a title or a phase ("Table 9-1: Overview of …"), not a visit.
    columns = [col for col in columns if col["codes"]]
    counts: dict[str, int] = {}
    for col in columns:
        for part in set(col["context"]):
            counts[part] = counts.get(part, 0) + 1
    shared = {part for part, n in counts.items() if n > len(columns) / 2}
    for col in columns:
        col["label"] = " · ".join([x for x in col.pop("context") if x not in shared] + col["codes"])
    rows = []
    texts = notes_text or []
    for r in range(top, len(grid)):
        name = grid[r][0] if grid[r][0] not in ARROWS else _resolve(grid, r, 0, top)
        if not name:
            continue
        row_marker = (re.search(r"(\*+)$", name) or [None, ""])[1] if name.endswith("*") else ""
        cells: dict[int, str | None] = {}
        for col in columns:
            raw = grid[r][col["index"]]
            value = raw if raw not in ARROWS else _resolve(grid, r, col["index"], top)
            word = mark_word(value)
            if word is None:
                continue
            as_mark = merge_letter_footnotes([word, *used]).get(word, word)
            if as_mark not in marks:
                continue
            extra = value[len(as_mark):].strip(" ,") if value.startswith(as_mark) else ""
            markers = [m for m in re.split(r"[,\s]+", extra) if m] + ([row_marker] if row_marker else [])
            notes = [n for n in (_footnote(m, texts) for m in markers) if n]
            cells[col["index"]] = "; ".join(dict.fromkeys(notes)) or None
        if cells:
            rows.append({"name": name.rstrip("*").strip(), "cells": cells})
    if not rows:
        return None
    return {"page": page, "columns": columns, "rows": rows}


def read_tables(pdf: Path) -> list[dict[str, Any]]:
    """Every ruled schedule table in the PDF, continuation pages carrying their header."""
    from ..kit.pdf_input import link_continued_tables, open_pdf, schedule_tables

    doc = open_pdf(Path(pdf).read_bytes())
    found = {}
    for i, page in enumerate(doc):
        tables = schedule_tables(page)
        if tables:
            found[i] = tables
    found = link_continued_tables(doc, found)
    out = []
    for i in sorted(found):
        texts = [doc[i].get_text("text")] + ([doc[i + 1].get_text("text")] if i + 1 < len(doc) else [])
        for t in sorted(found[i], key=lambda t: t["bbox"][1]):
            table = table_from_grid(t["grid"], i + 1, texts)
            if table:
                out.append(table)
    return out


# ----- linking columns to steps -----

def _code_matches(code: str, step_text: str, step_tokens: list[str]) -> bool:
    norm = _norm(re.sub(r"[*†‡§]+", " ", code))
    words = [w for w in norm.split() if w not in GENERIC]
    if not words:
        return False
    if re.search(rf"(?:^| ){re.escape(norm)}(?: |$)", step_text):
        return True
    if len(words) == 1 and words[0].isalpha() and len(words[0]) >= 5:  # "Screen" -> "Screening"
        return any(t.startswith(words[0]) or words[0].startswith(t) and len(t) >= 5 for t in step_tokens)
    return False


def _explicit(step: dict[str, Any]) -> list[dict[str, Any]]:
    ref = step.get("table")
    return [r for r in (ref if isinstance(ref, list) else [ref]) if isinstance(r, dict)]


def link_columns(fmap: dict[str, Any], tables: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """[{page, index, label, steps, candidates}] for every column of every table. Steps that name a column all get it
    ("2 - 5 Year FU" for the 24- to 60-month visits); a column found by its code gets the one step that fits."""
    steps = [s for s in fmap.get("steps", []) if s.get("kind") not in ("CHECK", "DECISION", "END")]
    texts = {s["id"]: _norm(f"{s.get('name') or ''} {s['id'].replace('_', ' ')}") for s in steps}
    links = []
    for table in tables:
        for col in table["columns"]:
            named = [s["id"] for s in steps for ref in _explicit(s)
                     if ref.get("page") == table["page"] and _norm(str(ref.get("column", ""))) in
                     {_norm(col["label"]), *(_norm(c) for c in col["codes"])}]
            candidates = named
            if not candidates:
                # The most specific code first (bottom header row), so "F1" decides before a phase name.
                for code in reversed(col["codes"]):
                    hits = [sid for sid, text in texts.items() if _code_matches(code, text, text.split())]
                    if len(hits) > 1:
                        # "F10" names the step called F10, not "Survival call 6 months after F10".
                        code_norm = _norm(re.sub(r"[*†‡§]+", " ", code))
                        named_by = [sid for sid in hits if _norm(sid) == code_norm or texts[sid].startswith(code_norm + " ")]
                        hits = named_by if len(named_by) == 1 else hits
                    if hits:
                        candidates = hits
                        break
            unique = sorted(set(candidates))
            linked = sorted(set(named)) if named else (unique if len(unique) == 1 else [])
            links.append({"page": table["page"], "index": col["index"], "label": col["label"], "steps": linked,
                          "candidates": unique if not linked and len(unique) > 1 else []})
    return links


def attach(fmap: dict[str, Any], tables: list[dict[str, Any]], trace: list[dict[str, Any]] | None = None
           ) -> dict[str, Any]:
    out = copy.deepcopy(fmap)
    links = link_columns(out, tables)
    by_column = {(lk["page"], lk["index"]): lk["steps"] for lk in links if lk["steps"]}
    acts: dict[str, list[dict[str, Any]]] = {}
    for table in tables:
        label = {c["index"]: c["label"] for c in table["columns"]}
        for row in table["rows"]:
            for index, note in row["cells"].items():
                for sid in by_column.get((table["page"], index), []):
                    items = acts.setdefault(sid, [])
                    same = next((a for a in items if a["name"] == row["name"]), None)
                    if same is None:
                        items.append({"name": row["name"], "note": note, "page": table["page"],
                                      "column": label[index]})
                    elif note and not same.get("note"):
                        same["note"] = note
    rules: dict[str, list[dict[str, Any]]] = {}
    for entry in trace or []:
        if entry.get("status") != "implemented" or not entry.get("text"):
            continue
        for ref in entry.get("by") or []:
            if str(ref).startswith("steps."):
                rules.setdefault(ref[6:], []).append({"id": entry.get("requirement"), "text": entry["text"]})
    for step in out.get("steps", []):
        step["activities"] = acts.get(step["id"], [])
        step["requirements"] = rules.get(step["id"], [])
    out["scheduleTables"] = [{k: lk[k] for k in ("page", "label", "steps", "candidates")} for lk in links]
    return out


def attach_to_folder(step1: Path, log=print) -> dict[str, Any] | None:
    """Update `<step-1 folder>/flowmap/map.json` from `<step-1 folder>/source.pdf` and the map's traceability."""
    step1 = Path(step1)
    folder = step1 / "flowmap"
    pdf = step1 / "source.pdf"
    if not (folder / "map.json").is_file() or not pdf.is_file():
        log(f"activities: skipped (needs {folder / 'map.json'} and {pdf})")
        return None
    fmap = json.loads((folder / "map.json").read_text(encoding="utf-8"))
    trace_path = folder / "traceability.json"
    trace = json.loads(trace_path.read_text(encoding="utf-8")) if trace_path.is_file() else []
    out = attach(fmap, read_tables(pdf), trace)
    (folder / "map.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    linked = sum(1 for c in out["scheduleTables"] if c["steps"])
    with_acts = sum(1 for s in out.get("steps", []) if s["activities"])
    log(f"activities: {linked} of {len(out['scheduleTables'])} schedule-table columns linked to a visit; "
        f"{with_acts} visits have activities")
    return out


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage: python -m app.flowmap.activities <step-1 folder>")
        return 2
    return 0 if attach_to_folder(Path(args[0])) is not None else 1


if __name__ == "__main__":
    raise SystemExit(main())
