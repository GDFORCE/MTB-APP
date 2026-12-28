"""Which protocol, version and date a file is (2026-12-27): one small, cheap reading of the first pages, before the long
one, so the app can tell whether this protocol is already read. Saved in identity.json (never paid twice for a file)."""
from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path
from typing import Optional

from pydantic import BaseModel

import render
from fileio import has_content, write_atomic

FILE = "identity.json"
PAGES, MAX_CHARS = 5, 24000


class Identity(BaseModel):
    id: Optional[str]
    title: Optional[str]
    sponsor: Optional[str]
    version: Optional[str]
    version_date: Optional[str]
    phase: Optional[str]


def first_pages(doc) -> str:
    """The text of the first pages, with their headers and footers: that is often where the version and date stand."""
    parts = []
    for page in doc.pages[:PAGES]:
        parts.append(render.page_md(doc, page))
        if page.boilerplate.strip():
            parts.append("HEADER AND FOOTER: " + page.boilerplate)
    return "\n".join(parts)[:MAX_CHARS]


def _words(text: str) -> set[str]:
    return set(re.findall(r"\w+", (text or "").casefold()))


def printed(got: Identity, text: str) -> dict:
    """Only what is really printed on the pages: a value with a word that is not there was made up, and is dropped."""
    there = _words(text)
    out = got.model_dump()
    for key, value in out.items():
        value = " ".join(str(value or "").split())
        out[key] = value if value and _words(value) and _words(value) <= there else None
    return out


def read(run: Path, llm) -> dict:
    if has_content(run / FILE):
        return json.loads((run / FILE).read_text(encoding="utf-8"))
    from llm import CHEAP, prompt
    text = first_pages(render.load(json.loads((run / "01_parse.json").read_text(encoding="utf-8"))))
    got = asyncio.run(llm.call(stage="identity", model=CHEAP, system=prompt("system"), prefix="",
                               payload=prompt("identity") + "\n\nFIRST PAGES:\n" + text, out=Identity))
    out = printed(got, text)
    write_atomic(run / FILE, json.dumps(out, ensure_ascii=False, indent=1))
    return out
