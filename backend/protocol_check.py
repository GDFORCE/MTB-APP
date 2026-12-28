"""Is this PDF a study protocol? Looked at on our own server, before anything goes to LlamaParse or an AI (2026-12-28, owner;
no. 238). Only a file that clearly is none, or that holds a list of people, is stopped. In doubt it goes on: a real protocol
is never refused. A scan has no text to look at, so it goes on as before."""
from __future__ import annotations

import re
from typing import Optional

PEOPLE = "This does not look like a study protocol. It seems to hold names and phone numbers. Nothing was sent."
OTHER = "This does not look like a study protocol. Nothing was sent."

#: Words of a study plan. A real one has many of them, also a one-page outline.
STUDY = [re.compile(p, re.I) for p in (
    r"\bprotocol", r"\bstud(y|ies)\b", r"\btrials?\b", r"\binclusion\b", r"\bexclusion\b", r"\beligib", r"\binvestigators?\b", r"\binvestigational\b",
    r"\brandomi[sz]", r"\binformed consent\b", r"\bend ?-?points?\b", r"\bsponsor", r"\bsubjects?\b", r"\bparticipants?\b", r"\badverse events?\b",
    r"\bplacebo\b", r"\bscreening\b", r"\bfollow-? ?up\b", r"\bbaseline\b", r"\bdos(e|es|ing|age)\b", r"\bvisits?\b", r"\btreatment\b", r"\befficacy\b",
    r"\bsafety\b", r"\bobjectives?\b", r"\bprimary\b", r"\bcohort", r"\bstatistic")]
ENOUGH = 5                  # this many different ones: it may be a protocol, whatever else it holds
PHONE = re.compile(r"(?<![\d.])(?:\+?91[\s-]?|0)?[6-9]\d{4}[\s-]?\d{5}(?![\d.])|\+\d{1,3}[\s-]?\d{3,5}[\s-]?\d{3,5}[\s-]?\d{0,4}(?!\d)")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
DATE = re.compile(r"(?<!\d)\d{1,2}[/.-]\d{1,2}[/.-](?:19|20)\d{2}(?!\d)")
LIST_HEAD = re.compile(r"\b(patient'?s?|full|first|sur|last)?\s*name\b", re.I)
BORN = re.compile(r"\b(d\.?o\.?b\.?|date of birth|birth date|age|gender|sex)\b", re.I)
ENGLISH = re.compile(r"\b(the|and|of|to|in|for|is|with|name|date|total|amount|no)\b", re.I)
LEAST_TEXT = 400            # fewer letters than this: a scan, or a cover over scanned pages


def problem_in(text: str) -> Optional[str]:
    """Why this text is no protocol, in words for the person who chose the file; None = go on."""
    letters = sum(c.isalpha() for c in text)
    words = len(text.split())
    contacts = len(set(PHONE.findall(text))) + len(set(EMAIL.findall(text)))
    if contacts >= 8 and words < 40 * contacts:                    # hardly anything beside the phone numbers
        return PEOPLE
    found = sum(1 for p in STUDY if p.search(text))
    if found >= ENOUGH:
        return None
    if contacts >= 4 and words < 80 * contacts:
        return PEOPLE
    if LIST_HEAD.search(text) and BORN.search(text) and len(DATE.findall(text)) + contacts >= 5 and words < 60 * max(1, len(DATE.findall(text)) + contacts):
        return PEOPLE
    # Another language, or pages whose text cannot be read: not for us to judge.
    if letters < LEAST_TEXT or letters < 0.4 * len(re.sub(r"\s", "", text)) or len(ENGLISH.findall(text)) < words / 40:
        return None
    return OTHER if found <= 2 else None


def problem(data: bytes) -> Optional[str]:
    """The same for the PDF itself. A file that cannot be opened here is left to the reading, which says so."""
    import fitz
    try:
        with fitz.open(stream=data, filetype="pdf") as doc:
            if doc.needs_pass:
                return None
            pages = [doc[i].get_text() for i in range(min(len(doc), 60))]
            # Scanned pages behind a page with text: what they hold is not known.
            if sum(1 for i, t in enumerate(pages) if len(t.strip()) < 30 and doc[i].get_images()) > len(pages) / 3:
                return None
    except Exception:  # noqa: BLE001
        return None
    return problem_in("\n".join(pages))
