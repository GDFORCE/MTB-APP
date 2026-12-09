# Part 4. Stage 2b begins: the package, and the program's own table reading

## What the visits package holds — `app/protocol_v3/visits/__init__.py`

{{code app/protocol_v3/visits/__init__.py::doc}}

The six files of stage 2b and their jobs. The order of Parts 4 to 9 follows them.

## The program's own reading of schedule tables — `app/protocol_v3/visits/tables.py`

The AI reads the whole protocol, tables included, and is the main source. This file is a **second reader**: the
program reads the ruled tables itself, with no AI, so the two readings can be compared. A visit column the AI has no
visit for, or a ✓ it did not carry, becomes a problem for a person to check. Neither reading overrides the other.

{{code app/protocol_v3/visits/tables.py::doc}}

{{code app/protocol_v3/visits/tables.py::imports}}

{{code app/protocol_v3/visits/tables.py::ARROWS}}

When the PDF reader finds a merged cell (one cell spanning several columns or rows), it fills the covered cells with
an arrow: `←` means "same as the cell to the left", `↑` means "same as the cell above".

### `_clean` and `_resolve`

{{code app/protocol_v3/visits/tables.py::_clean}}

Turns any cell into one line of text with single spaces.

{{code app/protocol_v3/visits/tables.py::_resolve}}

**What it does:** finds the real text behind an arrow by walking left (`←`) or up (`↑`) until it reaches a cell with
text. `seen < 200` stops a broken table from looping forever. `if r < top: return ""`: when walking up, it does not go
into the column headings.

### `footnote_text`: the text a footnote marker points to

{{code app/protocol_v3/visits/tables.py::footnote_text}}

**What it does:** given a marker like `"80"`, finds the line on the page (or the next page) that starts with `80`
followed by text, for example `80 Refer to section 9.4 for neurological evaluation testing...`.

**Line by line:**
- `pattern = ... re.escape(marker) + r"[\s.):]+(\S.{3,})$"`: the line starts with the marker, then a space, dot,
  bracket or colon, then at least 4 characters of text.
- The inner loop adds the next lines to the footnote **only while its sentence is unfinished**. `if
  body.rstrip().endswith((".", ";", ":", "!", "?"))`: a finished sentence stops it. This was a real bug found by a
  test: PDF text has no empty line between a footnote and the next paragraph, so the old version glued the next
  paragraph and the page footer onto the footnote.
- It also stops at an empty line or at the next marker (`1.`, `a)`, `**`).

### `split_glued_marker`: "Neurological Evaluation80"

{{code app/protocol_v3/visits/tables.py::split_glued_marker}}

**What it does:** in PDF text, a small raised footnote number is often stuck to the end of a row name:
"Neurological Evaluation80". This splits it into the name ("Neurological Evaluation") and the marker ("80").

**Line by line:**
- `stars = re.search(r"(\*+)$", name)`: stars at the end ("Vital signs**") are always markers.
- `digits = re.search(r"(?<=[A-Za-z)\]])(\d{1,3})$", name)`: 1 to 3 digits right after a letter or bracket.
- `if digits and footnote_text(digits.group(1), texts)`: the digits are a marker **only if a footnote with that
  number exists on the page**. Otherwise they stay in the name, so "Day 14" or "Cohort 2" are never cut.

### `table_from_grid`: one table, read cell by cell

{{code app/protocol_v3/visits/tables.py::table_from_grid}}

**What it does:** turns the grid of cells the PDF reader found into visit columns and activity rows, and records
which activity is marked at which visit.

**Line by line:**
- `from ...kit.pdf_input import mark_word, merge_letter_footnotes, table_marks`: kit's rules for what counts as a
  mark. There is no list of allowed marks: a short symbol that repeats over rows and columns is a mark ("X", "✓",
  "●", anything).
- `used = table_marks(blank, min_cols=1)`: the marks of this table and how often each appears. No marks: not a
  schedule table, `return None`.
- `main = max(used, ...)`: the most common mark.
- `top = next(...)`: the first row that holds the main mark. Everything above it is column headings.
- The loop `for c in range(1, width)`: builds each column's label from its heading rows. `codes` is text written in
  the column itself ("Month 1", "±15 days"); `context` is text reached through an arrow (a heading spanning several
  columns, such as "Follow-up").
- `shared = {... if n > len(columns) / 2}`: a heading over most columns (the table's title) is left out of the labels.
- `col["label"] = " · ".join(...)`, `col["id"] = f"c{n}"`: the column's readable label, for example
  "6-Month FU · -30 /+56 days", and a short id (`c5`).
- `label_rows = ...` and the loop after it: **group headings just under the column headings.** A row with text only
  in its first cell, between the headings and the first marked row (for example "GENERAL" or "ADDITIONAL PROCEDURES
  REQUIRED IF A POST-OPERATIVE NEUROLOGICAL CHANGE OCCURS"), is a group heading. Without this fix (found when the
  reader was first tried on NCT02365467's Table 9-1), it was read as part of the column headings and lost.
- The loop `for r in range(top, len(grid))`: each body row.
  - For each column, `mark_word(value)` reads a mark; `as_mark` merges a footnote letter stuck to a mark ("Xa" is "X"
    with footnote "a").
  - `extra = value[len(as_mark):]`: what follows the mark in the cell ("✓77" gives "77"); `footnote_text` finds its
    text.
  - `if not cells:` a named row with no mark anywhere: if other cells hold text, it is kept as a text-only row; if
    not, it is a **group heading** for the rows under it (`group = raw`). Every marked row carries its group, so a
    condition like "IF A NEUROLOGICAL CHANGE OCCURS" is not lost.
  - `split_glued_marker(raw, texts)`: the row's real name and its footnotes.
- `if not any(r.get("marks") ...): return None`: a grid with no marked row is not a schedule table.

### `read_tables`: every ruled schedule table in the PDF

{{code app/protocol_v3/visits/tables.py::read_tables}}

**What it does:** opens the PDF, finds the ruled tables on each page, reads each one, and joins a table that runs on
to the next page.

**Line by line:**
- `doc = open_pdf(pdf_bytes)`: kit's PDF opener. It also resets cropped pages, so text hidden by a crop is read.
- `schedule_tables(page)`: kit's finder of ruled tables (tables drawn with lines) that hold marks.
- `link_continued_tables(doc, found)`: a table continuing on the next page without its headings gets the headings of
  the page before.
- `texts = [doc[i].get_text("text")] + [next page]`: footnotes are looked for on the table's page and the next one.
- The loop over `pieces`: a table on the next page (or the same page) with exactly the same column labels is the
  same table; its rows are added to it. Each row remembers its `page`.
- `note`: says how many tables were read, or that none was found. **A table laid out with spaces only (no lines) is
  not read here**, and the note says so: then the AI's reading has no second reader.

### `tables_text`: the reading in a short form for the AI

{{code app/protocol_v3/visits/tables.py::tables_text}}

**What it does:** writes the reading as short lines, for example:

```
T1 (pages 10, 11) columns: [c1] Screening/ · Baseline | [c2] Procedure | ...
  group: GENERAL
  - Informed Consent: c1
  - Laboratory Tests ...: c1(77) c3(78) c4(78)
  group: ADDITIONAL PROCEDURES REQUIRED IF A POST-OPERATIVE NEUROLOGICAL CHANGE OCCURS
  - Neurological Evaluation [Refer to section 9.4 ...]: c3 c4 c5 c6 c7
```

The first line tells the AI this is a second reader for checking, and that **the protocol pages are right where they
differ**. This text goes into the shared block of every visits request.
