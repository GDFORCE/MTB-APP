"""The program's own reading of the ruled schedule tables: a second reader, independent of the AI.

The AI reads the whole protocol, tables included, and is the main source. This reader exists so the two can be
compared: a visit column the AI has no visit for, or a mark it did not carry, is a problem for review. It never
overrides the AI and it never decides alone; where they disagree, a person looks.

It reads only tables drawn with lines (kit's reader: ``pdf_input.schedule_tables``, continuation pages linked).
A table laid out with spacing only is not read here and the report says so; the AI's reading then stands alone.

Kept that a plain grid reading loses:
- **group rows**: a row with a name and no marks ("ADDITIONAL PROCEDURES REQUIRED IF A POST-OPERATIVE NEUROLOGICAL
  CHANGE OCCURS") is the heading of the rows under it, often a condition; each row carries it as ``group``;
- **footnote numbers glued to a row name** ("Neurological Evaluation80" with footnote 80 on the page) are split off
  and the footnote text attached, as are footnotes glued to a mark ("✓77").
No list of marks, words or headings is used: what is a mark is decided per table by repetition (kit's rule).
"""

from __future__ import annotations

import re
from typing import Any

ARROWS = ("←", "↑")


def _clean(text: Any) -> str:
    return " ".join(str(text or "").split())


def _resolve(grid: list[list[str]], r: int, c: int, top: int = 0) -> str:
    """The text a merged-cell arrow stands for: follow ← left, ↑ up."""
    seen = 0
    while 0 <= r < len(grid) and 0 <= c < len(grid[r]) and grid[r][c] in ARROWS and seen < 200:
        if grid[r][c] == "←":
            c -= 1
        else:
            r -= 1
            if r < top:
                return ""
        seen += 1
    return grid[r][c] if 0 <= r < len(grid) and 0 <= c < len(grid[r]) and grid[r][c] not in ARROWS else ""


def footnote_text(marker: str, texts: list[str]) -> str | None:
    """The footnote a marker points to: a line of the page (or the next) starting with the marker."""
    if not marker:
        return None
    pattern = re.compile(r"^\s*" + re.escape(marker) + r"[\s.):]+(\S.{3,})$")
    for text in texts:
        lines = (text or "").splitlines()
        for i, line in enumerate(lines):
            m = pattern.match(line)
            if m:
                body = m.group(1).strip()
                # A footnote runs on to the next line only while its sentence is unfinished (PDF text has no blank
                # line between a footnote and the paragraph after it).
                for nxt in lines[i + 1:i + 4]:
                    if body.rstrip().endswith((".", ";", ":", "!", "?")) or not nxt.strip() \
                            or re.match(r"^\s*(\d{1,3}|[a-z]|\*+)[\s.):]", nxt):
                        break
                    body += " " + nxt.strip()
                return body
    return None


def split_glued_marker(name: str, texts: list[str]) -> tuple[str, list[str]]:
    """A row name ending in a footnote number or stars ("Neurological Evaluation80", "Vital signs**"): the name,
    and the markers whose footnote text is found on the page (a number not found as a footnote stays in the name)."""
    markers: list[str] = []
    stars = re.search(r"(\*+)$", name)
    if stars:
        markers.append(stars.group(1))
        name = name[: stars.start()].rstrip()
    digits = re.search(r"(?<=[A-Za-z)\]])(\d{1,3})$", name)
    if digits and footnote_text(digits.group(1), texts):
        markers.append(digits.group(1))
        name = name[: digits.start()].rstrip()
    return name, markers


def table_from_grid(grid: list[list[str]], page: int, texts: list[str]) -> dict[str, Any] | None:
    from ...kit.pdf_input import mark_word, merge_letter_footnotes, table_marks

    grid = [[_clean(c) for c in row] for row in grid if row]
    if len(grid) < 2 or max(len(r) for r in grid) < 3:
        return None
    width = max(len(r) for r in grid)
    grid = [row + [""] * (width - len(row)) for row in grid]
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
    columns = [col for col in columns if col["codes"]]
    counts: dict[str, int] = {}
    for col in columns:
        for part in set(col["context"]):
            counts[part] = counts.get(part, 0) + 1
    shared = {part for part, n in counts.items() if n > len(columns) / 2}
    for n, col in enumerate(columns, 1):
        col["label"] = " · ".join([x for x in col.pop("context") if x not in shared] + col["codes"])
        col["id"] = f"c{n}"
    # A row between the column headings and the first marked row that has text only in its first cell is a group
    # heading ("GENERAL", "ADDITIONAL PROCEDURES REQUIRED IF ..."), not part of the column headings.
    label_rows = [r for r in range(top) if any(grid[r][col["index"]] not in ("",) + ARROWS for col in columns)]
    group = None
    for r in range((label_rows[-1] + 1) if label_rows else top, top):
        if grid[r][0] and grid[r][0] not in ARROWS:
            group = grid[r][0]
    rows: list[dict[str, Any]] = []
    for r in range(top, len(grid)):
        raw = grid[r][0] if grid[r][0] not in ARROWS else _resolve(grid, r, 0, top)
        if not raw:
            continue
        cells: dict[str, dict[str, Any]] = {}
        for col in columns:
            value = grid[r][col["index"]]
            value = value if value not in ARROWS else _resolve(grid, r, col["index"], top)
            word = mark_word(value)
            if word is None:
                continue
            as_mark = merge_letter_footnotes([word, *used]).get(word, word)
            if as_mark not in marks:
                continue
            extra = value[len(as_mark):].strip(" ,") if value.startswith(as_mark) else ""
            cell_markers = [m for m in re.split(r"[,\s]+", extra) if m]
            notes = [n for n in (footnote_text(m, texts) for m in cell_markers) if n]
            cells[col["id"]] = {"mark": as_mark, **({"footnotes": cell_markers} if cell_markers else {}),
                                **({"notes": notes} if notes else {})}
        if not cells:
            # A named row with no mark in any visit column heads the rows below it (a group, often a condition).
            # A row whose other cells hold text (not marks) is kept as a row with text only, never dropped.
            texts_in_row = [grid[r][col["index"]] for col in columns if grid[r][col["index"]] not in ("",) + ARROWS]
            if texts_in_row:
                rows.append({"name": raw, "group": group, "textOnly": texts_in_row})
            else:
                group = raw
            continue
        name, markers = split_glued_marker(raw, texts)
        notes = [n for n in (footnote_text(m, texts) for m in markers) if n]
        rows.append({"name": name, "group": group, "marks": cells,
                     **({"footnotes": markers} if markers else {}), **({"notes": notes} if notes else {})})
    if not any(r.get("marks") for r in rows):
        return None
    return {"page": page, "columns": [{"id": c["id"], "label": c["label"]} for c in columns], "rows": rows}


def read_tables(pdf_bytes: bytes) -> dict[str, Any]:
    """{"tables": [{"id", "pages", "columns", "rows"}], "note"}; continuation pages with the same columns are one
    table (its rows in page order)."""
    from ...kit.pdf_input import link_continued_tables, open_pdf, schedule_tables

    try:
        doc = open_pdf(pdf_bytes)
    except Exception as error:  # noqa: BLE001 - an unreadable PDF leaves the AI's reading alone, and says so
        return {"tables": [], "note": f"The program could not open the PDF to read its tables: {error}"}
    with doc:
        found: dict[int, list[dict[str, Any]]] = {}
        for i, page in enumerate(doc):
            tables = schedule_tables(page)
            if tables:
                found[i] = tables
        found = link_continued_tables(doc, found)
        pieces = []
        for i in sorted(found):
            texts = [doc[i].get_text("text")] + ([doc[i + 1].get_text("text")] if i + 1 < len(doc) else [])
            for t in sorted(found[i], key=lambda t: t["bbox"][1]):
                table = table_from_grid(t["grid"], i + 1, texts)
                if table:
                    pieces.append(table)
    tables: list[dict[str, Any]] = []
    for piece in pieces:
        last = tables[-1] if tables else None
        labels = [c["label"] for c in piece["columns"]]
        if last and last["pages"][-1] in (piece["page"] - 1, piece["page"]) and \
                [c["label"] for c in last["columns"]] == labels:
            last["pages"].append(piece["page"]) if piece["page"] not in last["pages"] else None
            last["rows"] += [{**row, "page": piece["page"]} for row in piece["rows"]]
            continue
        tables.append({"id": f"T{len(tables) + 1}", "pages": [piece["page"]], "columns": piece["columns"],
                       "rows": [{**row, "page": piece["page"]} for row in piece["rows"]]})
    note = (f"{len(tables)} ruled schedule table(s) read by the program." if tables else
            "The program found no ruled schedule table (a table laid out with spacing only is not read by it); "
            "the AI's reading of the tables has no second reader.")
    return {"tables": tables, "note": note}


def tables_text(reading: dict[str, Any]) -> str:
    """The reading in a compact form for the AI (it is a check, the protocol pages are the source)."""
    lines = ["PROGRAM READING OF THE RULED SCHEDULE TABLES (a second reader for checking; the protocol pages are the "
             "source and are right where this differs):", reading.get("note") or ""]
    for t in reading.get("tables") or []:
        lines.append(f"{t['id']} (pages {', '.join(map(str, t['pages']))}) columns: "
                     + " | ".join(f"[{c['id']}] {c['label']}" for c in t["columns"]))
        group: Any = object()
        for row in t["rows"]:
            if row.get("group") != group:
                group = row.get("group")
                lines.append(f"  group: {group}" if group else "  (no group heading)")
            marks = " ".join(f"{cid}{'(' + ','.join(cell['footnotes']) + ')' if cell.get('footnotes') else ''}"
                             for cid, cell in (row.get("marks") or {}).items())
            notes = "; ".join(row.get("notes") or [])
            text = f" text: {row['textOnly']}" if row.get("textOnly") else ""
            lines.append(f"  - {row['name']}{' [' + notes + ']' if notes else ''}: {marks}{text}")
    return "\n".join(lines)
