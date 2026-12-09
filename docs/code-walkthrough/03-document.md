# Part 3. Is the PDF the whole document? — `app/protocol_v3/document.py`

A PDF from a registry is sometimes only part of a protocol. NCT02365467's PDF was printed pages 51–100 of 200, and no
stage noticed. Nothing found in half a protocol can be complete, so this check runs first in the visits stage. It
needs no AI: it reads the page numbers the protocol prints in its headers or footers.

{{code app/protocol_v3/document.py::doc}}

{{code app/protocol_v3/document.py::imports}}

## The two patterns

{{code app/protocol_v3/document.py::_N_OF_M}}

{{code app/protocol_v3/document.py::_PAGE_WORD}}

- `_PAGE_WORD` finds "Page 51 of 200" or "page 51/200" (the word "page" first).
- `_N_OF_M` also finds "51 of 200" without the word "page". It is only used on a page where `_PAGE_WORD` found
  nothing, because "3 of 5" can appear in normal text ("3 of 5 subjects").

## `_numbers`: the "N of M" on one page

{{code app/protocol_v3/document.py::_numbers}}

Returns every (N, M) pair on the page. Pairs with the word "page" win. Without them, only pairs where N is between 1
and M are kept.

## `printed_pages`: the whole check

{{code app/protocol_v3/document.py::printed_pages}}

**What it does:** works out how many pages the document says it has, which printed pages are in the PDF, and whether
some are missing.

**Line by line:**
1. For each physical page, keep its "N of M" pairs (`candidates`).
2. `totals = Counter(...)` and `total, _ = totals.most_common(1)[0]`: the total M is the one printed most often (a
   page can also print "Table 3 of 4", so the most common M is the page total).
3. `printed[page] = same[0]`: for each physical page, its printed number N with that total.
4. `if len(printed) < max(2, len(records) // 2)`: if fewer than half the pages print a number, it cannot judge, and
   says so. It never guesses.
5. The loop over `values` finds gaps: printed numbers that never appear. Example: pages print 51…100 of 200, so 1–50
   and 101–200 are missing.
6. `partial = len(records) < total and bool(missing)`: **partial only when the PDF has fewer physical pages than the
   document says.** This line was fixed during the dry run: a scanned page has no readable text, so its printed number
   cannot be read. That is a gap in the numbers, not a missing page. CRD-09 has 69 physical pages, prints "of 69",
   and has one scanned page: it is whole.
7. The note says it in words:
   - partial: "The PDF holds printed pages 51-100 of 200; missing: 1-50, 101-200. Nothing extracted from it can be
     complete." The visits stage makes this a blocking problem.
   - whole but a number not read: "The PDF has all 69 pages; the printed number could not be read on 1 of them".
   - whole: "Printed pages 1-69 are all present."
