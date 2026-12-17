"""The ONE quote check of the brief pipeline (2026-12-16): protocol tests, the protocol checker, BRIEF_DISAGREEMENTS,
coder changes and reviewer question checks all ask `on_page`. Before this, specmethod/reader.quote_problem refused
"a ... b" quotes that template_runner.quote_on_page accepted (and stripped table markup differently), so a test quote
the disagreement check took was set aside by the test check (NCT02728752 hand run).

Comparison: block ids, HTML tags and entities gone, curly quotes and dashes made plain, lower case, every other
character a space, whole words only ("week 1" is not found in "week 14"). A quote may skip text with "..." (or "…"):
every part must be on the page. Standard library only."""
from __future__ import annotations

import html
import re

_ELLIPSIS = re.compile(r"\.\.\.|…")


def norm(text: object) -> str:
    s = re.sub(r"\[p\d+_b\d+\]", " ", str(text or ""))
    s = html.unescape(re.sub(r"<[^>]+>", " ", s))
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"').replace("–", "-").replace("—", "-")
    return " ".join(re.sub(r"[^0-9a-z]+", " ", s.lower()).split())


def parts(quote: object) -> list[str]:
    return [p for p in (norm(x) for x in _ELLIPSIS.split(str(quote or ""))) if p]


def words(quote: object) -> int:
    return sum(len(p.split()) for p in parts(quote))


def page_texts(page: dict | str | None) -> list[str]:
    if not page:
        return []
    if isinstance(page, dict):
        return [t for t in (page.get("md", ""), page.get("text") or "") if t]
    return [page]


def on_page(quote: object, page: dict | str | None) -> bool:
    """Every part of the quote is on the page (the pipeline's reading or LlamaParse's text)."""
    ps = parts(quote)
    return bool(ps) and any(all(f" {p} " in f" {norm(t)} " for p in ps) for t in page_texts(page))


def numbers(text: object) -> set[str]:
    """Whole numbers written in digits, as compared for "every number in an expected date is in the quote"."""
    return {str(int(n)) for n in re.findall(r"\d+", str(text or ""))}
