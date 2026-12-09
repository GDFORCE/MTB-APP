"""Is the PDF the whole document? Read from the document's own printed page numbers (program only, no AI).

A protocol prints "Page 51 of 200" (or "51 of 200", "Page 51/200") in its header or footer. When the physical pages
of the PDF carry printed numbers that do not start at 1 or stop before the stated total, the PDF holds only part of
the document, and nothing extracted from it can be complete. NCT02365467's registry PDF was printed pages 51-100 of
200 and no stage noticed (2026-12-01).

``printed_pages(pages_doc)`` -> {"numbered": n, "total": M, "first", "last", "missing": [[a, b], ...], "partial": bool,
"note"}. A document without printed "N of M" numbers is reported as not numbered; nothing is assumed.
"""

from __future__ import annotations

from collections import Counter
import re
from typing import Any

_N_OF_M = re.compile(r"\b(?:page\s*)?(\d{1,4})\s*(?:of|/)\s*(\d{1,4})\b", re.I)
_PAGE_WORD = re.compile(r"\bpage\s*(\d{1,4})\s*(?:of|/)\s*(\d{1,4})\b", re.I)


def _numbers(text: str) -> list[tuple[int, int]]:
    """Every "N of M" on the page, those written with the word "page" first (they are the page number)."""
    found = [(int(a), int(b)) for a, b in _PAGE_WORD.findall(text or "")]
    if found:
        return found
    return [(int(a), int(b)) for a, b in _N_OF_M.findall(text or "") if 0 < int(a) <= int(b)]


def printed_pages(pages_doc: dict[str, Any]) -> dict[str, Any]:
    records = pages_doc.get("pages") or []
    candidates: dict[int, list[tuple[int, int]]] = {}
    for record in records:
        text = record.get("text") or record.get("ocrText") or ""
        nums = [(n, m) for n, m in _numbers(text) if 0 < n <= m]
        if nums:
            candidates[record["page"]] = nums
    totals = Counter(m for nums in candidates.values() for _, m in nums)
    if not totals:
        return {"numbered": 0, "pages": len(records), "partial": False,
                "note": "The document prints no 'page N of M' numbers; whether it is complete cannot be read from it."}
    total, _ = totals.most_common(1)[0]
    printed: dict[int, int] = {}
    for page, nums in candidates.items():
        same = [n for n, m in nums if m == total]
        if same:
            printed[page] = same[0]
    if len(printed) < max(2, len(records) // 2):
        return {"numbered": len(printed), "pages": len(records), "total": total, "partial": False,
                "note": f"Only {len(printed)} of {len(records)} pages print a number 'of {total}'; too few to judge."}
    values = sorted(set(printed.values()))
    missing: list[list[int]] = []
    expected = 1
    for n in values:
        if n > expected:
            missing.append([expected, n - 1])
        expected = n + 1
    if expected <= total:
        missing.append([expected, total])
    # Partial only when the PDF has fewer pages than the document says. A number not read on a page that is there
    # (a scanned page, a picture) is not a missing page: NCT02365467 has 50 pages of 200; CRD-09 has 69 of 69 with
    # one scanned page (2026-12-01).
    partial = len(records) < total and bool(missing)
    if partial:
        note = (f"The PDF holds printed pages {values[0]}-{values[-1]} of {total}; missing: "
                + ", ".join(f"{a}-{b}" if a != b else f"{a}" for a, b in missing)
                + ". Nothing extracted from it can be complete.")
    elif missing:
        note = (f"The PDF has all {total} pages; the printed number could not be read on "
                f"{sum(b - a + 1 for a, b in missing)} of them (no readable text, e.g. a scanned page).")
    else:
        note = f"Printed pages 1-{total} are all present."
    return {"numbered": len(printed), "pages": len(records), "total": total, "first": values[0], "last": values[-1],
            "missing": missing, "partial": partial, "note": note}
