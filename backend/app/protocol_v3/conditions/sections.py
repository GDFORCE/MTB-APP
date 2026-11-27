"""Logical sections of a protocol, from its own structure (program), with an AI outline only when needed.

Heading candidates come from four sources, none trusted alone:
  font      numbered lines (``7``, ``7.2.1``, ``Appendix B``) set in a heading font (bold or larger than the
            page's body text) in the PDF text
  llama     LlamaParse heading items, or markdown ``#`` lines, found as a line on their page
  bookmark  PDF bookmarks whose title is found as a line on their page (or the next one)
  toc       printed contents lines (title ..... page) whose title is found as a line later in the document
A numbered heading must continue the document's numbering (4 -> 5, 4.1, 4.1.1; not back to 1) unless a
printed contents entry or a bookmark confirms it. That keeps numbered criteria and objectives from being
read as headings.

Every character of every page's text (the PDF text, or the page-image text for a page without one) belongs to
exactly one section, and each page's tables and pictures to exactly one section. ``check_ownership`` proves it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re
import unicodedata
from typing import Any, Callable

NUMBERED = re.compile(r"^\s*(?:section\s+)?(\d{1,2}(?:\.\d{1,2}){0,5})\.?\s+(\S.{1,118})$", re.I)
APPENDIX = re.compile(r"^\s*(appendix|annex|attachment)\s+([a-z0-9]{1,4})\b.{0,110}$", re.I)
TOC_LINE = re.compile(r"^\s*(.{3,120}?)\s*(?:\.{3,}|…+|\s{3,})\s*(\d{1,4})\s*$")


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold()
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", text)).strip()


@dataclass
class Heading:
    page: int
    offset: int  # character offset of the heading line in the page's text
    title: str
    level: int
    number: tuple[int, ...] | None
    sources: set[str] = field(default_factory=set)


@dataclass
class Section:
    id: str
    title: str
    headings: list[str]
    spans: list[dict[str, int]]  # {"page", "start", "end"} in the page's text
    extras: list[dict[str, Any]] = field(default_factory=list)  # {"page", "kind", "index"}
    tokens: int = 0
    source: str = "outline"

    @property
    def pages(self) -> list[int]:
        pages = [s["page"] for s in self.spans] + [e["page"] for e in self.extras]
        return [min(pages), max(pages)] if pages else []

    def as_dict(self) -> dict[str, Any]:
        return {"id": self.id, "title": self.title, "headings": self.headings, "pages": self.pages,
                "spans": self.spans, "extras": self.extras, "tokens": self.tokens, "source": self.source}


def page_text(record: dict[str, Any]) -> str:
    """The text sections are cut from: the PDF text, or the page-image text when the page has none."""
    text = record.get("text") or ""
    return text if text.strip() else (record.get("ocrText") or "")


def _line_offsets(text: str) -> list[tuple[int, str]]:
    out, position = [], 0
    for line in text.splitlines(keepends=True):
        out.append((position, line.rstrip("\r\n")))
        position += len(line)
    return out


_LEADING_NUMBER = re.compile(r"^\s*(?:section\s+)?\d{1,2}(?:\.\d{1,2}){0,5}\.?\s+", re.I)


def _norm_title(text: str) -> str:
    """Normalized, without a leading section number (a contents line may omit or repeat it)."""
    return _norm(_LEADING_NUMBER.sub("", text))


def _find_line(text: str, title: str, start: int = 0) -> int | None:
    """Offset (at or after ``start``) of the line whose text equals the title, ignoring case, punctuation and
    a leading section number; a title may run onto the next line."""
    want = _norm_title(title)
    if not want:
        return None
    lines = _line_offsets(text)
    for i, (offset, line) in enumerate(lines):
        if offset < start:
            continue
        got = _norm_title(line)
        if not got:
            continue
        if got == want or (len(want) >= 6 and got.startswith(want) and len(got) <= len(want) + 40):
            return offset
        if (len(got) >= 6 and want.startswith(got) and i + 1 < len(lines)
                and _norm_title(line + " " + lines[i + 1][1]).startswith(want)):
            return offset
    return None


def _number(text: str) -> tuple[int, ...] | None:
    match = NUMBERED.match(text)
    return tuple(int(x) for x in match.group(1).split(".")) if match else None


# --------------------------------------------------------------------------------------------
# Heading candidates

def font_candidates(doc: Any, texts: dict[int, str]) -> list[Heading]:
    """Numbered or appendix lines set in a heading font (bold or larger than the page's body text)."""
    out: list[Heading] = []
    for i in range(doc.page_count):
        number = i + 1
        text = texts.get(number, "")
        if not text.strip():
            continue
        data = doc[i].get_text("dict")
        sizes = [s["size"] for b in data["blocks"] if b.get("type") == 0 for l in b["lines"] for s in l["spans"]
                 if s["text"].strip()]
        if not sizes:
            continue
        body = sorted(sizes)[len(sizes) // 2]
        cursor = 0
        for block in data["blocks"]:
            if block.get("type") != 0:
                continue
            for line in block["lines"]:
                spans = [s for s in line["spans"] if s["text"].strip()]
                if not spans:
                    continue
                line_text = "".join(s["text"] for s in line["spans"]).strip()
                if len(line_text) > 120:
                    continue
                bold = all((s["flags"] & 16) or "bold" in s["font"].lower() for s in spans)
                big = max(s["size"] for s in spans) >= body + 0.9
                num = _number(line_text)
                if not (bold or big) or not (num or APPENDIX.match(line_text)):
                    continue
                found = text.find(line_text, cursor)
                if found < 0:
                    found = text.find(line_text)
                if found < 0:
                    found = _find_line(text, line_text)
                if found is None or found < 0:
                    continue
                cursor = found + len(line_text)
                out.append(Heading(number, found, line_text, len(num) if num else 1, num, {"font"}))
    return out


def llama_candidates(reply: dict[str, Any] | None, texts: dict[int, str]) -> list[Heading]:
    out: list[Heading] = []
    if not reply:
        return out
    items = {p.get("page_number"): p.get("items") or [] for p in (reply.get("items") or {}).get("pages") or []}
    if items:
        for page, entries in items.items():
            for entry in entries:
                if entry.get("type") == "heading" and entry.get("value") and page in texts:
                    offset = _find_line(texts[page], entry["value"])
                    if offset is not None:
                        out.append(Heading(page, offset, entry["value"].strip(), int(entry.get("level") or 1),
                                           _number(entry["value"]), {"llama"}))
        return out
    for p in (reply.get("markdown") or {}).get("pages") or []:
        page = p.get("page_number")
        for line in (p.get("markdown") or "").splitlines():
            match = re.match(r"^(#{1,6})\s+(.+?)\s*#*\s*$", line)
            if match and page in texts:
                title = re.sub(r"[*_`]", "", match.group(2)).strip()
                offset = _find_line(texts[page], title)
                if offset is not None:
                    out.append(Heading(page, offset, title, len(match.group(1)), _number(title), {"llama"}))
    return out


def bookmark_candidates(doc: Any, texts: dict[int, str]) -> list[Heading]:
    out: list[Heading] = []
    for level, title, page, *_ in doc.get_toc(simple=False):
        for candidate in (page, page + 1):
            if candidate in texts:
                offset = _find_line(texts[candidate], title)
                if offset is not None:
                    out.append(Heading(candidate, offset, title.strip(), int(level), _number(title), {"bookmark"}))
                    break
    return out


def toc_candidates(texts: dict[int, str]) -> list[Heading]:
    """Printed contents lines, found after the contents pages **in contents order**: each entry is searched
    from where the previous one was found, so a title repeated earlier (in a synopsis, say) is skipped."""
    out: list[Heading] = []
    entries: list[tuple[int, str]] = []
    for page, text in texts.items():
        lines = [m for m in (TOC_LINE.match(l) for l in text.splitlines()) if m]
        if len(lines) >= 5:
            entries += [(page, m.group(1).strip(" .")) for m in lines]
    last_toc_page = max((p for p, _ in entries), default=0)
    pages = sorted(p for p in texts if p > last_toc_page)
    cursor_page, cursor_offset = (pages[0], 0) if pages else (0, 0)
    for _, title in entries:
        for page in (p for p in pages if p >= cursor_page):
            offset = _find_line(texts[page], title, cursor_offset + 1 if page == cursor_page and out else 0)
            if offset is not None:
                number = _number(title)
                out.append(Heading(page, offset, title, len(number) if number else 1, number, {"toc"}))
                cursor_page, cursor_offset = page, offset
                break
    return out


def _continues(number: tuple[int, ...], last: tuple[int, ...] | None) -> bool:
    if last is None:
        return True
    if number[:len(last)] == last and len(number) > len(last):
        return True  # a child, possibly skipping levels
    for k in range(1, min(len(number), len(last)) + 1):
        if number[:k - 1] == last[:k - 1] and number[k - 1] == last[k - 1] + 1 and all(x == 1 for x in number[k:]):
            return True  # the next sibling at level k, then first children
    return False


def merge_candidates(candidates: list[Heading]) -> list[Heading]:
    """One heading per (page, line). A numbered heading must continue the numbering unless a printed
    contents entry or a bookmark confirms it; LlamaParse alone cannot, since it labels numbered list items
    as headings. When the document has a printed contents list, a top-level numbered heading must be in it.
    An unnumbered heading needs a contents entry, a bookmark or LlamaParse."""
    by_place: dict[tuple[int, int], Heading] = {}
    for c in sorted(candidates, key=lambda h: (h.page, h.offset)):
        key = next((k for k in by_place if k[0] == c.page and abs(k[1] - c.offset) <= 3), (c.page, c.offset))
        if key in by_place:
            kept = by_place[key]
            kept.sources |= c.sources
            kept.number = kept.number or c.number
        else:
            by_place[key] = c
    has_toc = sum(1 for h in by_place.values() if "toc" in h.sources) >= 5
    accepted: list[Heading] = []
    last: tuple[int, ...] | None = None
    for h in sorted(by_place.values(), key=lambda h: (h.page, h.offset)):
        strong = bool(h.sources & {"bookmark", "toc"})
        if h.number:
            if has_toc and len(h.number) == 1 and not strong:
                continue
            if not strong and not _continues(h.number, last):
                continue
            last = h.number
            h.level = len(h.number)
        elif APPENDIX.match(h.title) and (strong or (not has_toc and h.sources & {"font", "llama"})):
            h.level = 1
            last = None  # appendix numbering starts again
        elif strong or "llama" in h.sources:
            # An unnumbered heading sits under the numbered heading before it, unless a bookmark says otherwise.
            if "bookmark" not in h.sources:
                h.level = len(last) + 1 if last else 1
        else:
            continue
        accepted.append(h)
    return accepted


# --------------------------------------------------------------------------------------------
# Segments and sections

@dataclass
class _Segment:
    """The content between one heading and the next: text spans plus that stretch's tables and pictures."""
    heading: Heading | None
    spans: list[dict[str, int]]
    extras: list[dict[str, Any]] = field(default_factory=list)
    tokens: int = 0
    group: int = 0  # number of its top-level heading (0 = front matter)


def _segments(headings: list[Heading], texts: dict[int, str]) -> list[_Segment]:
    pages = sorted(texts)
    marks: list[tuple[int, int, Heading | None]] = [(pages[0], 0, None)]
    marks += [(h.page, h.offset, h) for h in headings]
    out = []
    for i, (page, offset, heading) in enumerate(marks):
        if i + 1 < len(marks):
            end_page, end_offset = marks[i + 1][0], marks[i + 1][1]
        else:
            end_page, end_offset = pages[-1], len(texts[pages[-1]])
        spans = []
        for p in pages:
            if page <= p <= end_page:
                start = offset if p == page else 0
                end = end_offset if p == end_page else len(texts[p])
                if end > start:
                    spans.append({"page": p, "start": start, "end": end})
        out.append(_Segment(heading, spans))
    return out


def _assign_extras(segments: list[_Segment], records: dict[int, dict[str, Any]]) -> None:
    """A page's tables and pictures go to the segment holding most of that page's text; on a page with no
    text of its own, to the segment holding the nearest text before it (or after it)."""
    def owner(page: int) -> _Segment | None:
        best, chosen = 0, None
        for seg in segments:
            share = sum(s["end"] - s["start"] for s in seg.spans if s["page"] == page)
            if share > 0 and share >= best:
                best, chosen = share, seg
        return chosen

    ordered = sorted(records)
    for page in ordered:
        record = records[page]
        seg = owner(page)
        if seg is None:
            near = [owner(p) for p in reversed(ordered) if p < page] + [owner(p) for p in ordered if p > page]
            seg = next((x for x in near if x is not None), segments[0] if segments else None)
        if seg is None:
            continue
        for kind, items in (("table", record.get("tables") or []), ("picture", record.get("pictureText") or [])):
            seg.extras += [{"page": page, "kind": kind, "index": i} for i in range(len(items))]
        if record.get("ocrText") and (record.get("text") or "").strip():
            seg.extras.append({"page": page, "kind": "page_image_text", "index": 0})


def build(pages_doc: dict[str, Any], doc: Any, reply: dict[str, Any] | None, *, count: Callable[[str], int],
          max_tokens: int = 8_000, min_tokens: int = 800,
          outline: Callable[[list[dict[str, Any]]], list[int]] | None = None) -> tuple[list[Section], dict[str, Any]]:
    """Sections and a report of how they were found. ``outline`` is the AI outline call, used only when the
    program's outline is unusable; it gets candidate lines and returns the ids of the heading lines.

    A section is a heading with everything under it, at the deepest level that keeps it within
    ``max_tokens`` (tables included). A stretch still larger with no subheadings is split at page boundaries.
    A piece under ``min_tokens`` is joined to its neighbour inside the same top-level heading."""
    records = {r["page"]: r for r in pages_doc["pages"]}
    texts = {p: page_text(r) for p, r in records.items()}
    candidates = (font_candidates(doc, texts) + llama_candidates(reply, texts) + bookmark_candidates(doc, texts)
                  + toc_candidates(texts))
    headings = merge_candidates(candidates)
    report: dict[str, Any] = {"candidates": len(candidates), "headings": len(headings), "aiOutline": False}
    if len(headings) < max(3, len(texts) // 15):
        if outline is not None:
            lines = _outline_lines(texts)
            picked = outline([{"id": i, "page": l.page, "text": l.title} for i, l in enumerate(lines)])
            headings = [lines[i] for i in sorted(set(picked)) if isinstance(i, int) and 0 <= i < len(lines)]
            for h in headings:
                h.sources.add("ai")
                h.level = len(h.number) if h.number else 1
            report.update(aiOutline=True, headings=len(headings))
        else:
            report["outlineUnusable"] = True

    segments = _segments(headings, texts)
    _assign_extras(segments, records)
    group = 0
    for seg in segments:
        if seg.heading is not None and seg.heading.level <= 1:
            group += 1
        seg.group = group
        seg.tokens = count(_text(seg.spans, seg.extras, records))

    def level(i: int) -> int:
        return segments[i].heading.level if segments[i].heading is not None else 0

    def subtree_end(i: int) -> int:
        j = i + 1
        while j < len(segments) and level(j) > level(i):
            j += 1
        return j

    pieces: list[list[int]] = []

    def select(i: int, end: int) -> None:
        """Cover segments[i:end] (one heading's subtree) with pieces of at most max_tokens where possible."""
        if sum(segments[k].tokens for k in range(i, end)) <= max_tokens or end - i == 1:
            pieces.append(list(range(i, end)))
            return
        pieces.append([i])
        k = i + 1
        while k < end:
            j = min(subtree_end(k), end)
            select(k, j)
            k = j

    i = 0
    if segments and segments[0].heading is None:
        pieces.append([0])
        i = 1
    while i < len(segments):
        j = subtree_end(i)
        select(i, j)
        i = j

    def piece_tokens(piece: list[int]) -> int:
        return sum(segments[k].tokens for k in piece)

    merged: list[list[int]] = []
    for piece in pieces:
        if (merged and segments[merged[-1][0]].group == segments[piece[0]].group
                and (piece_tokens(piece) < min_tokens or piece_tokens(merged[-1]) < min_tokens)
                and piece_tokens(merged[-1]) + piece_tokens(piece) <= max_tokens):
            merged[-1] = merged[-1] + piece
        else:
            merged.append(piece)

    sections: list[Section] = []
    source = "ai_outline" if report["aiOutline"] else "outline"
    for piece in merged:
        spans = [s for k in piece for s in segments[k].spans]
        extras = [e for k in piece for e in segments[k].extras]
        titles = [segments[k].heading.title if segments[k].heading is not None else "Front matter" for k in piece]
        if not spans and not extras:
            continue
        title = "; ".join(titles[:3]) + (f" (+{len(titles) - 3} more)" if len(titles) > 3 else "")
        if piece_tokens(piece) <= max_tokens or len(spans) < 2:
            sections.append(Section("", title, titles, spans, extras, source=source))
            continue
        # No subheadings left: split at page boundaries; each extra goes with the part holding its page
        # (or the nearest earlier page).
        parts: list[list[dict[str, int]]] = [[]]
        for s in spans:
            trial = parts[-1] + [s]
            if parts[-1] and count(_text(trial, _extras_for(trial, extras), records)) > max_tokens:
                parts.append([])
            parts[-1].append(s)
        part_extras: list[list[dict[str, Any]]] = [[] for _ in parts]
        for extra in extras:
            index = max((n for n, part in enumerate(parts) if part[0]["page"] <= extra["page"]), default=0)
            part_extras[index].append(extra)
        for n, (part, part_extra) in enumerate(zip(parts, part_extras), start=1):
            sections.append(Section("", f"{titles[0]} (part {n} of {len(parts)})", titles, part, part_extra,
                                    source="page_split"))
    for n, sec in enumerate(sections, start=1):
        sec.id = f"S{n:02d}"
        sec.tokens = count(target_text(sec, records))
    report["sections"] = len(sections)
    return sections, report


def _extras_for(spans: list[dict[str, int]], extras: list[dict[str, Any]]) -> list[dict[str, Any]]:
    pages = {s["page"] for s in spans}
    return [e for e in extras if e["page"] in pages]


def _text(spans: list[dict[str, int]], extras: list[dict[str, Any]], records: dict[int, dict[str, Any]]) -> str:
    return target_text(Section("", "", [], spans, extras), records)


def _outline_lines(texts: dict[int, str], limit: int = 600) -> list[Heading]:
    """Short lines that could be headings (numbering, appendix or capitals), for the AI outline."""
    out: list[Heading] = []
    for page, text in texts.items():
        for offset, line in _line_offsets(text):
            stripped = line.strip()
            if 2 < len(stripped) <= 100 and (NUMBERED.match(stripped) or APPENDIX.match(stripped)
                                              or (stripped.isupper() and len(stripped.split()) <= 10)):
                out.append(Heading(page, offset + (len(line) - len(line.lstrip())), stripped, 1, _number(stripped), set()))
    return out[:limit]


def target_text(section: Section, records: dict[int, dict[str, Any]]) -> str:
    """The section's own content with page labels: its text spans, then its tables and pictures."""
    parts = []
    for s in section.spans:
        parts.append(f"[Page {s['page']}, PDF text]\n{page_text(records[s['page']])[s['start']:s['end']].strip()}")
    for extra in section.extras:
        record = records[extra["page"]]
        if extra["kind"] == "table":
            parts.append(f"[Page {extra['page']}, table as read by LlamaParse]\n{record['tables'][extra['index']]['markdown']}")
        elif extra["kind"] == "picture":
            picture = record["pictureText"][extra["index"]]
            label = "diagram as read by LlamaParse" if picture.get("type") == "diagram" else "text read from a picture"
            parts.append(f"[Page {extra['page']}, {label}]\n{picture['text']}")
        else:
            parts.append(f"[Page {extra['page']}, text read from the page image]\n{record['ocrText']}")
    return "\n\n".join(parts)


def check_ownership(sections: list[Section], pages_doc: dict[str, Any]) -> list[str]:
    """Problems if any character or table/picture has no owner or two owners."""
    problems = []
    for record in pages_doc["pages"]:
        page = record["page"]
        length = len(page_text(record))
        spans = sorted((s["start"], s["end"]) for sec in sections for s in sec.spans if s["page"] == page)
        position = 0
        for start, end in spans:
            if start != position:
                problems.append(f"page {page}: characters {min(start, position)}-{max(start, position)} "
                                f"{'have two owners' if start < position else 'have no owner'}")
            position = max(position, end)
        if position != length:
            problems.append(f"page {page}: characters {position}-{length} have no owner")
        extras = [(e["kind"], e["index"]) for sec in sections for e in sec.extras if e["page"] == page]
        expected = ([("table", i) for i in range(len(record.get("tables") or []))]
                    + [("picture", i) for i in range(len(record.get("pictureText") or []))]
                    + ([("page_image_text", 0)] if record.get("ocrText") and (record.get("text") or "").strip() else []))
        if sorted(extras) != sorted(expected):
            problems.append(f"page {page}: tables/pictures owned {sorted(extras)}, expected {sorted(expected)}")
    return problems
