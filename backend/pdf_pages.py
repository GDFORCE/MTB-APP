"""The foot of every page of every PDF the app makes (2026-12-28, owner; screen 313): the trial, the hospital with its number,
who printed it, when and what for, and the page. A new kind of PDF goes through ``stamp`` too."""
from __future__ import annotations

import html
from typing import Any, List, Optional

import local_day

#: Points kept free at the bottom of a page. A PDF that will be stamped leaves at least this much.
ROOM = 48
MOST_NAMED = 3


def _several(names: List[str], what: str) -> str:
    names = list(dict.fromkeys(n for n in names if n))
    return ", ".join(names) if len(names) <= MOST_NAMED else f"{len(names)} {what}"


def when() -> str:
    at = local_day.now()
    return f"{at.day} {at:%b %Y, %H:%M} ({at:%Z})"


def foot(user: Optional[dict], trials: List[str], hospitals: Any = (), reason: str = "") -> str:
    """``hospitals``: [{number, name}] of the patients in the file; none for a file without patients."""
    places = sorted({(h["number"], h["name"]) for h in hospitals})
    where = f"Hospital {places[0][0]}, {places[0][1]}" if len(places) == 1 else _several([f"{n} {name}" for n, name in places], "hospitals")
    where = f"Hospitals {where}" if 1 < len(places) <= MOST_NAMED else where
    by = f" by {user.get('full_name') or 'MTB'}" if user else ""
    return " · ".join(x for x in (_several(trials, "trials"), where, f"printed {when()}{by}{f' {reason}' if reason else ''}") if x)


def stamp(data: bytes, text: str) -> bytes:
    """``data`` with the foot on every page. Any script can stand in it (names in Hindi or Telugu)."""
    import fitz

    with fitz.open(stream=data, filetype="pdf") as doc:
        for i, page in enumerate(doc, 1):
            box = page.rect
            page.draw_line((box.x0 + 34, box.y1 - 38), (box.x1 - 34, box.y1 - 38), color=(0.87, 0.89, 0.92), width=0.6)
            page.insert_htmlbox((box.x0 + 34, box.y1 - 34, box.x1 - 34, box.y1 - 8),
                                f'<div style="font-family:sans-serif;font-size:7.5pt;line-height:1.25;color:#556275">'
                                f"{html.escape(text)} · page {i} of {len(doc)}</div>", scale_low=0)
        doc.subset_fonts()
        return doc.tobytes(garbage=4, deflate=True)
