"""LlamaParse (Parse v2) JSON  ->  text the LLM reads.

Input: the saved LlamaParse response (runs/<id>/01_parse.json), parsed with
    tier=<agentic>, version=<PINNED DATE, never "latest">,
    expand=["items", "markdown", "text", "metadata"]

What this file does
- Gives every top-level item a stable id while rendering: p<page>_b<n> (n = position on the page).
  Same parse file -> same ids, every time.
- Renders pages as:   === PAGE 53 ===   then  [p53_b8] text ...   (tables as HTML, merged cells kept)
- Never drops text:
    * failed page (success: false) or page with no usable items -> falls back to that page's markdown,
      then plain text, as one block [p<n>_b1]
    * unknown item type -> rendered from its md/value as a plain block, and logged
    * every field read with defaults (anything may be null)
- coverage() compares rendered text with LlamaParse's own page text, so silent loss is visible.

Public API used by the rest of the pipeline:
    load(raw) -> Doc        full_doc(doc)        chunks(doc, size, overlap)
    page_md(doc, page)      tables(doc)          block_index(doc)       coverage(doc)
"""
from __future__ import annotations

import html
import re
from dataclasses import dataclass, field

SKIP_TYPES = {"header", "footer"}          # running page header/footer = boilerplate
KNOWN_TYPES = {"text", "heading", "list", "table", "image", "code", "link"} | SKIP_TYPES
SOA_RE = re.compile(r"schedule\s+of\s+(assessments|activities|events|evaluations|procedures)"
                    r"|time\s+and\s+events|study\s+flow\s*chart|visit\s+schedule", re.I)


@dataclass
class Block:
    id: str
    page: int
    type: str
    text: str                    # plain text (for quote checks / blocks.json)
    rendered: str                # what the LLM sees
    item: dict | None = None     # original LlamaParse item (tables etc.)


@dataclass
class Page:
    number: int
    blocks: list[Block]
    source_text: str             # LlamaParse's own plain text for the page (coverage check)
    boilerplate: str             # header/footer text we skipped
    fallback: bool = False
    confidence: float | None = None
    cost_optimized: bool | None = None


@dataclass
class Doc:
    pages: list[Page]
    parser_version: str | None
    warnings: list[str] = field(default_factory=list)


# ------------------------------------------------------------------ helpers
def _s(x) -> str:
    return x if isinstance(x, str) else ("" if x is None else str(x))


def _by_page(section) -> dict[int, dict]:
    """{'pages': [{page_number: n, ...}]} -> {n: page}; tolerates null/missing."""
    out = {}
    for p in (section or {}).get("pages") or []:
        n = p.get("page_number")
        if isinstance(n, int):
            out[n] = p
    return out


def _list_lines(item: dict, depth: int = 0) -> list[str]:
    lines = []
    for i, sub in enumerate(item.get("items") or [], 1):
        if sub.get("type") == "list":
            lines += _list_lines(sub, depth + 1)
        else:
            bullet = f"{i}." if item.get("ordered") else "-"
            lines.append("  " * depth + f"{bullet} {_s(sub.get('value')) or _s(sub.get('md'))}".rstrip())
    return lines


def _table_plain(item: dict) -> str:
    rows = item.get("rows") or []
    if rows:
        return "\n".join(" | ".join(_s(c) for c in r) for r in rows)
    return _s(item.get("md")) or re.sub(r"<[^>]+>", " ", _s(item.get("html")))


def _render_item(item: dict, bid: str, page: int, doc_warn: list[str]) -> Block | None:
    t = _s(item.get("type")) or "unknown"
    if t in SKIP_TYPES:
        return None
    if t == "heading":
        v = _s(item.get("value")) or _s(item.get("md")).lstrip("# ")
        lvl = item.get("level") if isinstance(item.get("level"), int) else 2
        return Block(bid, page, t, v, "#" * max(1, min(lvl, 6)) + f" {v}  [{bid}]", item)
    if t == "text":
        v = _s(item.get("value")) or _s(item.get("md"))
        return Block(bid, page, t, v, f"[{bid}] {v}", item) if v.strip() else None
    if t == "list":
        lines = _list_lines(item)
        if not lines and _s(item.get("md")).strip():
            lines = [_s(item.get("md"))]
        return Block(bid, page, t, "\n".join(lines), "\n".join([f"[{bid}]"] + lines), item) if lines else None
    if t == "table":
        into = item.get("merged_into_page")
        if isinstance(into, int):     # this fragment's content lives in the table on page `into`
            return Block(bid, page, t, "", f"[{bid}] (table continues; merged into the table on page {into})", item)
        pages = item.get("merged_from_pages") or []
        span = sorted({page, *[p for p in pages if isinstance(p, int)]})
        body = _s(item.get("html")) or _s(item.get("md")) or _table_plain(item)
        out = [f"=== TABLE [{bid}] (pages {span[0]}-{span[-1]}) ===", body]
        for c in item.get("parse_concerns") or []:
            out.append(f"(parser concern: {_s(c.get('type'))}: {_s(c.get('details'))})")
        out.append(f"=== END TABLE [{bid}] ===")
        return Block(bid, page, t, _table_plain(item), "\n".join(out), item)
    if t == "image":
        cap = _s(item.get("caption"))
        return Block(bid, page, t, cap, f"[{bid}] [image] {cap}".rstrip(), item) if cap else None
    if t == "code":
        v = _s(item.get("value"))
        return Block(bid, page, t, v, f"[{bid}]\n{v}", item) if v.strip() else None
    if t == "link":
        v = _s(item.get("text"))
        return Block(bid, page, t, v, f"[{bid}] {v} ({_s(item.get('url'))})", item) if v.strip() else None
    # unknown type: never drop it
    v = _s(item.get("md")) or _s(item.get("value")) or _s(item.get("text"))
    doc_warn.append(f"p{page}: unknown item type '{t}' rendered as text")
    return Block(bid, page, t, v, f"[{bid}] {v}", item) if v.strip() else None


# ------------------------------------------------------------------ load
def load(raw: dict) -> Doc:
    items_p, md_p = _by_page(raw.get("items")), _by_page(raw.get("markdown"))
    text_p, meta_p = _by_page(raw.get("text")), _by_page(raw.get("metadata"))
    numbers = sorted(set(items_p) | set(md_p) | set(text_p) | set(meta_p))
    md_meta, job = raw.get("metadata") or {}, raw.get("job") or {}
    version = ((raw.get("_request") or {}).get("version")          # written by parse_pdf.py
               or (raw.get("raw_parameters") or {}).get("version")
               or md_meta.get("version") or job.get("version") or raw.get("version"))
    doc = Doc(pages=[], parser_version=version)
    if version in (None, "latest"):
        doc.warnings.append("parser version not pinned/recorded: pin a dated version for reproducible output")

    for n in numbers:
        ip, meta = items_p.get(n) or {}, meta_p.get(n) or {}
        source = html.unescape(_s((text_p.get(n) or {}).get("text")))
        blocks, boiler, k = [], [], 0
        ok = ip.get("success", True) is not False and isinstance(ip.get("items"), list)
        if ok:
            for item in ip["items"]:
                if not isinstance(item, dict):
                    continue
                if item.get("type") in SKIP_TYPES:
                    boiler.append(html.unescape(_s(item.get("md"))))
                    continue
                k += 1
                b = _render_item(item, f"p{n}_b{k}", n, doc.warnings)
                if b:
                    # LlamaParse writes some characters as HTML codes ("ANC &#x3C; 1.5" for "ANC < 1.5"): give the
                    # model and the word check the characters themselves (PICN: 266 "<" signs, 3 false repairs)
                    b.text, b.rendered = html.unescape(b.text), html.unescape(b.rendered)
                    blocks.append(b)
                else:
                    k -= 1                                   # keep ids dense
        page = Page(n, blocks, source, "\n".join(boiler),
                    confidence=meta.get("confidence"), cost_optimized=meta.get("cost_optimized"))
        if not blocks:                                       # failed / empty items -> fallback
            md = html.unescape(_s((md_p.get(n) or {}).get("markdown")))
            fb, src_name = (md, "markdown") if md.strip() else (source, "text")
            if fb.strip():
                why = ip.get("error") or ("items failed" if ip.get("success") is False else "no usable items")
                doc.warnings.append(f"p{n}: fallback to page {src_name} ({why})")
                page.blocks = [Block(f"p{n}_b1", n, "page_fallback", fb, f"[p{n}_b1] {fb}")]
                page.fallback = True
        doc.pages.append(page)
    return doc


# ------------------------------------------------------------------ rendering
def page_md(doc: Doc, page: Page) -> str:
    return "\n".join([f"=== PAGE {page.number} ==="] + [b.rendered for b in page.blocks])


def full_doc(doc: Doc) -> str:
    return "\n\n".join(page_md(doc, p) for p in doc.pages)


def chunks(doc: Doc, size: int = 4, overlap: int = 1) -> list[tuple[list[int], str]]:
    pages, step, out = doc.pages, max(1, size - overlap), []
    for i in range(0, len(pages), step):
        group = pages[i:i + size]
        out.append(([p.number for p in group], "\n\n".join(page_md(doc, p) for p in group)))
        if i + size >= len(pages):
            break
    return out


def _after(page: Page, i: int, limit: int) -> list[Block]:
    """Blocks right after position i on a page, up to the next heading/table (footnotes, notes)."""
    out = []
    for b in page.blocks[i + 1:]:
        if b.type in ("heading", "table") or len(out) >= limit:
            break
        out.append(b)
    return out


_TABLE_CAP = re.compile(r"^(?:appendix)?table([a-z]?\d+(?:[a-z]|\d)*?)(?=[a-z]{3,}|$)")   # squashed text


def _squash(t: str) -> str:
    """lowercase, no tags, no spaces/punctuation: 'T a ble 2:' == 'Table 2'."""
    return re.sub(r"[^a-z0-9]", "", re.sub(r"<[^>]+>", "", t.lower()))


def _header(b: Block) -> str:
    rows = (b.item or {}).get("rows") or []
    return _squash(" ".join(str(c) for c in rows[0])) if rows else ""


def _table_no(text: str) -> str:
    """'Table 29: Schedule ...' -> '29'; 'Table 3 (continued)' -> '3'; 'Appendix Table A1' -> 'a1'; else ''."""
    m = _TABLE_CAP.match(_squash(text))
    return m.group(1) if m else ""


def _caption(page: Page, i: int) -> str:
    """Table number of the nearest 'Table N...' heading/text above block i on the same page, or ''."""
    for x in reversed(page.blocks[max(0, i - 4):i]):
        if n := _table_no(x.text):
            return n
    return ""


def _similar(a: str, b: str) -> bool:
    from difflib import SequenceMatcher
    return bool(a and b) and (a == b or SequenceMatcher(None, a, b).ratio() >= 0.85)


def _continuation(doc: Doc, page: Page, i: int, start: int) -> list[tuple[Page, Block]]:
    """Tables at the top of the pages after `start` that continue the table at page.blocks[i]
    but were not merged by the parser. A next-page table counts as a continuation when, after
    skipping a repeated caption and short stamp/boilerplate lines, it is the first block AND
    (its caption repeats ours, or its header row is the same/very similar).
    Real cases: BP11-301 Table 3 (p49->p50, identical header); APD334-202 Table 29 / 32
    (caption repeated + header-only table + footnotes on p166-167, p182-183)."""
    by_num, out = {p.number: p for p in doc.pages}, []
    cap, head = _caption(page, i), _header(page.blocks[i])
    cur = start
    while (nxt := by_num.get(cur + 1)) and nxt.blocks:
        repeated_cap, found = False, None
        for x in nxt.blocks[:6]:
            no = _table_no(x.text) if x.type != "table" else ""
            if cap and no == cap:          # same table number repeated ("Table 3 (continued)" too)
                repeated_cap = True
                continue
            if x.type == "table":
                found = x
                break
            if no or x.type == "heading" or len(x.text) > 160:
                break                      # another table's caption / real content -> not a continuation
        if (found and found.item and not found.item.get("merged_into_page")
                and (repeated_cap or _similar(_header(found), head))):
            out.append((nxt, found))
            span = [n for n in (found.item.get("merged_from_pages") or []) if isinstance(n, int)]
            cur = max([nxt.number] + span)
        else:
            break
    return out


_MARK = re.compile(r"^\s*\(?\s*(x|✓|✔|√|●|•|■|y|yes)\s*\)?\s*[a-z0-9*†‡§¹²³⁴⁵⁶⁷⁸⁹⁰,\s]{0,8}$", re.I)
_VISITY = re.compile(r"\b(visit|week|wk|day|cycle|c\d+d\d+|screening|baseline|eos|eot|follow)", re.I)


def _looks_like_schedule(caption: str, parts) -> bool:
    """A schedule table = many check marks in a grid, plus a schedule caption or visit-like header cells.
    Keeps lists of tables / lab panels (which only *mention* 'Schedule of Assessments') out."""
    rows = [r for _, t in parts for r in ((t.item or {}).get("rows") or [])]
    marks = sum(1 for r in rows for c in r[1:] if _MARK.match(str(c or "")))
    header = " ".join(str(c) for r in rows[:4] for c in r)
    return marks >= 10 and (bool(SOA_RE.search(caption)) or len(_VISITY.findall(header)) >= 4)


def tables(doc: Doc, after_limit: int = 20) -> list[dict]:
    """Every table with: caption (blocks before), its continuation parts (parser-merged pages and
    header-repeat pages), the text after its last part (footnotes/notes live there: LlamaParse has no
    footnote type), and a schedule-table guess."""
    by_num = {p.number: p for p in doc.pages}
    consumed: set[str] = set()
    out = []
    for p in doc.pages:
        for i, b in enumerate(p.blocks):
            if (b.type != "table" or not b.item or b.id in consumed
                    or isinstance(b.item.get("merged_into_page"), int)):
                continue
            own_span = [x for x in (b.item.get("merged_from_pages") or []) if isinstance(x, int)]
            parts = [(p, b)] + _continuation(doc, p, i, max([p.number] + own_span))
            consumed.update(x.id for _, x in parts)
            span = sorted({pg.number for pg, _ in parts}
                          | {x for _, t in parts for x in (t.item.get("merged_from_pages") or []) if isinstance(x, int)})
            before = " ".join(x.text for x in p.blocks[max(0, i - 2):i])[-300:]
            part_pages = {pg.number for pg, _ in parts}
            trailing = []
            for n in span:                                   # text after each part / parser fragment
                pg = by_num.get(n)
                for j, x in enumerate(pg.blocks if pg else []):
                    if any(x is t for _, t in parts) or (
                            x.type == "table" and x.item and x.item.get("merged_into_page") in part_pages):
                        trailing += [y for y in _after(pg, j, after_limit) if y not in trailing]
            body = "\n".join(t.rendered for _, t in parts)
            if trailing:
                body += "\nTEXT AFTER THE TABLE (footnotes / notes are usually here):\n" + "\n".join(x.rendered for x in trailing)
            out.append({"id": b.id, "page": p.number, "pages": span, "parts": [t.id for _, t in parts],
                        "caption": before, "text": body, "is_soa": _looks_like_schedule(before, parts)})
    return out


def block_index(doc: Doc) -> dict[str, dict]:
    """block id -> {page, type, text}. Used to drop invented ids and to quote-check."""
    return {b.id: {"page": b.page, "type": b.type, "text": b.text} for p in doc.pages for b in p.blocks}


# ------------------------------------------------------------------ safety check
_IGNORE = {"table", "tbody", "thead", "colspan", "rowspan", "sup", "sub", "br", "td", "tr", "th", "div", "span"}
_HEXISH = re.compile(r"[0-9a-f]{12,}|\d+")       # document-system stamps, bare numbers


def coverage(doc: Doc, threshold: float = 0.97) -> list[dict]:
    """Per page: share of the words in LlamaParse's own page text that occur in our rendered blocks
    (+ skipped header/footer, + table text merged in from this page). Each source word is looked up
    inside our text with all spaces/punctuation removed, so word order (tables) and letter-spaced
    source text ('Cli nical St u d y') don't cause false alarms. Below threshold -> likely text loss."""
    merged_text: dict[int, str] = {}
    for p in doc.pages:
        for b in p.blocks:
            for n in ((b.item or {}).get("merged_from_pages") or []) if b.type == "table" else []:
                if isinstance(n, int) and n != p.number:
                    merged_text[n] = merged_text.get(n, "") + " " + b.text
    report = []
    for p in doc.pages:
        words = [w for w in re.findall(r"[a-z0-9]+", p.source_text.lower())
                 if len(w) >= 3 and w not in _IGNORE and not _HEXISH.fullmatch(w)]
        if len(words) < 10:
            continue
        mine = re.sub(r"[^a-z0-9]", "", (" ".join(b.text for b in p.blocks) + " " + p.boilerplate
                                         + merged_text.get(p.number, "")).lower())
        missing = [w for w in words if w not in mine]
        cov = 1 - len(missing) / len(words)
        if cov < threshold:
            report.append({"page": p.number, "coverage": round(cov, 3), "missing_sample": sorted(set(missing))[:15]})
    return report


def repair(doc: Doc, threshold: float = 0.90) -> list[dict]:
    """Pages where the parser clearly dropped text (coverage < threshold): append LlamaParse's own
    plain page text as an extra block [p<n>_raw] so the sweep still reads it. Duplicated text is
    harmless (rules are de-duplicated later); lost text is not. Returns the coverage report."""
    report = coverage(doc)
    by_num = {p.number: p for p in doc.pages}
    for r in report:
        pg = by_num[r["page"]]
        if r["coverage"] < threshold and not pg.fallback and pg.source_text.strip():
            pg.blocks.append(Block(f"p{pg.number}_raw", pg.number, "page_text_fallback", pg.source_text,
                                   f"[p{pg.number}_raw] (parser may have dropped text on this page; full page text:)\n"
                                   + pg.source_text))
            r["repaired"] = True
            doc.warnings.append(f"p{pg.number}: coverage {r['coverage']} -> appended full page text as [p{pg.number}_raw]")
    return report
