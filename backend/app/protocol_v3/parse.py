"""Step 1: protocol PDF -> one record per physical page -> markdown with page markers.

The PDF's own text is the base of every page and is kept exactly as the PDF holds it. LlamaParse adds
only what that text cannot show:

- the layout of tables (rows and columns),
- text inside pictures (a flowchart or study diagram stored as an image),
- text for pages that have no usable text layer (scanned pages, unreadable font encodings).

The markdown is built from the page records, one section per physical page, so a page LlamaParse
returns empty, or a table it merges into the page before, can never take a page's text away. Every
part LlamaParse adds is labelled as read by LlamaParse, because a reading can be wrong.

``check_delivery`` then confirms that every word of every page record is in that page's section of
the markdown, so a page that does not arrive in full is reported, never passed on silently.

Nothing here depends on a particular protocol: the rules are about page structure only.
"""

from __future__ import annotations

from collections import Counter
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import re
import unicodedata
from typing import Any

PAGE_MARK = re.compile(r"<!--\s*Page\s+(\d+)\s*-->")

#: A page whose text layer has fewer visible characters than this has no usable text layer.
MIN_TEXT_CHARS = 20
#: A LlamaParse reading (of a picture or a page image) is added when it holds at least this many
#: words the page's PDF text does not have; fewer is a re-read of text that is already there.
MIN_NEW_WORDS = 3
#: ... and at least this share of its words: a reading that is mostly words already on the page is a
#: re-read of the page's text (a scanned page that also has a text layer), not new text.
MIN_NEW_SHARE = 0.2
#: Share of a text layer's characters that may be unreadable (U+FFFD, private-use glyphs) before it
#: counts as garbled and LlamaParse's reading of the page is added as well.
GARBLED_SHARE = 0.3
#: A second PDF reader that finds more words than this on a page is reported.
SECOND_READER_EXTRA = 10
#: A LlamaParse item counts as read from a picture when this share of it lies on a picture.
PICTURE_OVERLAP = 0.5
#: A LlamaParse reply belongs to the PDF only when, on pages that have a text layer, its plain text
#: holds at least this share of the PDF's words (median over pages).
REPLY_MATCH_SHARE = 0.5
PICTURE_LABELS = {"image", "figure", "chart", "picture", "diagram", "photo", "drawing"}
LAYOUT_TYPES = {"header", "footer", "table"}

#: Each table stays on its own page (merge_continued_tables False): the page's text is the source
#: of truth either way, and a table kept on its page keeps quotes on the page they come from.
LLAMAPARSE_OPTIONS: dict[str, Any] = {
    "tier": "agentic",
    "version": "latest",
    "processing_options": {"cost_optimizer": {"enable": True}},
    "output_options": {"markdown": {"tables": {"output_tables_as_markdown": True, "merge_continued_tables": False}}},
    "expand": ["markdown", "text", "items", "metadata"],
}
VIEWS = ("markdown", "text", "items", "metadata")


class ParseError(RuntimeError):
    """The PDF or the LlamaParse reply cannot be used."""


# --------------------------------------------------------------------------------------------
# LlamaParse

@lru_cache(maxsize=1)
def _llama():
    from llama_cloud import LlamaCloud

    key = os.getenv("LLAMA_CLOUD_API_KEY")
    if not key:
        raise RuntimeError("LLAMA_CLOUD_API_KEY is not set.")
    return LlamaCloud(api_key=key)


def llamaparse_reply(pdf_path: str | Path) -> dict[str, Any]:
    """LlamaParse's complete reply for the PDF (all views, every page) as plain JSON data."""
    result = _llama().parsing.parse(upload_file=Path(pdf_path), **LLAMAPARSE_OPTIONS)
    return json.loads(result.model_dump_json())


def reply_views(reply: dict[str, Any] | None, page_count: int) -> dict[str, dict[int, dict[str, Any]]]:
    """view name -> physical page number -> that page's part of the reply."""
    views: dict[str, dict[int, dict[str, Any]]] = {}
    if not reply:
        return views
    for name in VIEWS:
        view = reply.get(name)
        if not isinstance(view, dict) or not isinstance(view.get("pages"), list):
            continue
        pages: dict[int, dict[str, Any]] = {}
        for entry in view["pages"]:
            number = entry.get("page_number") if isinstance(entry, dict) else None
            if not isinstance(number, int):
                raise ParseError(f"The LlamaParse reply has a {name} page without a page number.")
            if number in pages:
                raise ParseError(f"The LlamaParse reply has page {number} twice in its {name} view.")
            pages[number] = entry
        extra = sorted(set(pages) - set(range(1, page_count + 1)))
        if extra:
            raise ParseError(f"The LlamaParse reply has page(s) {extra} in its {name} view, but the PDF has "
                             f"{page_count} pages. It was made from a different file.")
        views[name] = pages
    if not views:
        raise ParseError("The LlamaParse reply has none of the views markdown, text or items.")
    return views


# --------------------------------------------------------------------------------------------
# Words, used to compare readings of a page

def words(text: str | None) -> Counter:
    return Counter(re.findall(r"\w+", unicodedata.normalize("NFKC", text or "").casefold()))


def _visible(text: str | None) -> int:
    return len(re.sub(r"\s+", "", text or ""))


def _garbled_share(text: str) -> float:
    shown = [ch for ch in text if not ch.isspace()]
    if not shown:
        return 0.0
    bad = sum(1 for ch in shown if ch == "�" or 0xE000 <= ord(ch) <= 0xF8FF or 0xF0000 <= ord(ch) <= 0x10FFFD)
    return bad / len(shown)


#: Share of a page's characters on lines whose characters are shifted by a font with no text mapping (each character
#: offset by a fixed number: "Selinexor" reads "6HOLQH[RU", a space reads "\x03", digits read as control characters).
SHIFTED_SHARE = 0.05


def _shifted_share(text: str) -> float:
    """NCT02088541 pages 11, 55 and 124 (part of the schedule table) were passed as readable text this way."""
    shown = sum(1 for ch in text if not ch.isspace())
    if not shown:
        return 0.0
    shifted = 0
    for line in text.splitlines():
        controls = sum(1 for ch in line if ord(ch) < 32 and ch not in "\t\r\n\x0b\x0c")
        if controls >= 3:
            shifted += sum(1 for ch in line if not ch.isspace())
    return shifted / shown


def _new_words(text: str | None, known: Counter) -> int:
    return sum((words(text) - known).values())


# --------------------------------------------------------------------------------------------
# Page records

def _second_reader(pdf_bytes: bytes) -> dict[int, str] | None:
    """Every page's text read by pdfium, a second, independent PDF reader (None if not installed)."""
    try:
        import pypdfium2 as pdfium
    except ImportError:
        return None
    out: dict[int, str] = {}
    document = pdfium.PdfDocument(pdf_bytes)
    try:
        for i in range(len(document)):
            page = document[i]
            textpage = page.get_textpage()
            out[i + 1] = textpage.get_text_bounded()
            textpage.close()
            page.close()
    finally:
        document.close()
    return out


def _boxes(entry: dict[str, Any]) -> list[dict[str, Any]]:
    boxes = entry.get("bbox")
    return [b for b in boxes if isinstance(b, dict)] if isinstance(boxes, list) else []


def _on_pictures(entry: dict[str, Any], pictures: list[Any], scale: tuple[float, float]) -> bool:
    import fitz

    area = covered = 0.0
    for box in _boxes(entry):
        try:
            rect = fitz.Rect(box["x"] * scale[0], box["y"] * scale[1],
                             (box["x"] + box["w"]) * scale[0], (box["y"] + box["h"]) * scale[1])
        except (KeyError, TypeError):
            continue
        if rect.is_empty:
            continue
        area += rect.get_area()
        covered += sum((rect & picture).get_area() for picture in pictures)
    return area > 0 and covered / area >= PICTURE_OVERLAP


def _is_picture_item(entry: dict[str, Any], pictures: list[Any], scale: tuple[float, float]) -> bool:
    if str(entry.get("type") or "").lower() in PICTURE_LABELS:
        return True
    if any(str(b.get("label") or "").lower() in PICTURE_LABELS for b in _boxes(entry)):
        return True
    return bool(pictures) and _on_pictures(entry, pictures, scale)


#: Diagram languages LlamaParse writes a flowchart or other drawing in.
DIAGRAM_LANGUAGES = {"mermaid", "graphviz", "dot", "plantuml"}


def _is_diagram(entry: dict[str, Any]) -> bool:
    """LlamaParse's reading of a drawing as boxes and arrows (a mermaid code block, for example)."""
    if str(entry.get("type") or "").lower() != "code":
        return False
    language = str(entry.get("language") or "").lower()
    md = str(entry.get("md") or "").lstrip().lower()
    return language in DIAGRAM_LANGUAGES or any(md.startswith("```" + name) for name in DIAGRAM_LANGUAGES)


def _item_text(entry: dict[str, Any]) -> str:
    for key in ("md", "value", "caption"):
        value = entry.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


_MD_TABLE = re.compile(r"(?:^[ \t]*\|.*\|[ \t]*\n?){2,}", re.M)


def _problem(record: dict[str, Any], level: str, message: str) -> None:
    record["problems"].append({"level": level, "message": message})


def _page_record(page: Any, number: int, views: dict[str, dict[int, dict[str, Any]]], hidden: dict | None,
                 second_text: str | None, image_dir: Path | None, use_pdf_grids: bool) -> dict[str, Any]:
    import fitz

    text = page.get_text("text")
    rect = page.rect
    pictures = []
    for info in page.get_image_info():
        try:
            box = fitz.Rect(info["bbox"]) & rect
        except (KeyError, TypeError, ValueError):
            continue
        if not box.is_empty and box.get_area() > 0:
            pictures.append(box)
    share = min(1.0, sum(p.get_area() for p in pictures) / max(rect.get_area(), 1.0))
    record: dict[str, Any] = {
        "page": number, "text": text, "textSource": "pdf_text_layer", "pictureShare": round(share, 3),
        "ocrText": None, "tables": [], "pictureText": [], "tableMovedTo": None, "image": None,
        "hiddenByCrop": hidden, "secondReaderExtraWords": None, "status": "ok", "problems": [],
    }
    md_page = views.get("markdown", {}).get(number) or {}
    text_page = views.get("text", {}).get(number) or {}
    items_page = views.get("items", {}).get(number) or {}
    reply_text = text_page.get("text") or ""
    if views and any(isinstance(view.get(number), dict) and view[number].get("success") is False for view in views.values()):
        _problem(record, "warning", "LlamaParse reported that it could not read this page.")
    if hidden:
        _problem(record, "warning", f"The PDF crops this page; the hidden part ({hidden.get('text_chars', 0)} characters"
                                    f"{' and part of a picture' if hidden.get('image') else ''}) was read as well.")

    known = words(text)
    has_text = _visible(text) >= MIN_TEXT_CHARS
    needs_image = False
    if not has_text:
        if _new_words(reply_text, known) >= MIN_NEW_WORDS:
            record["ocrText"] = reply_text
            record["textSource"] = "llamaparse_page_image"
            needs_image = True
            _problem(record, "warning", "This page has no usable text layer (a scanned page). Its text was read from "
                                        "the page image by LlamaParse and may contain reading errors.")
        elif pictures or page.get_drawings():
            record["textSource"] = None
            record["status"] = "error"
            needs_image = True
            _problem(record, "error", "This page has no text layer and no text could be read from its image"
                                      + ("" if views else " (no LlamaParse reply was used)") + ".")
        else:
            record["textSource"] = None if not _visible(text) else "pdf_text_layer"
            if not _visible(text):
                _problem(record, "note", "Blank page.")
    elif _garbled_share(text) >= GARBLED_SHARE or _shifted_share(text) >= SHIFTED_SHARE:
        if _new_words(reply_text, known) >= MIN_NEW_WORDS:
            record["ocrText"] = reply_text
            _problem(record, "warning", "Much of this page's PDF text uses an unreadable font encoding. LlamaParse's "
                                        "reading of the page was added and may contain reading errors.")
        elif _shifted_share(text) >= SHIFTED_SHARE:
            # Scrambled letters look like text, so the model would read and quote nonsense: unreadable, not a warning.
            record["status"] = "error"
            needs_image = True
            _problem(record, "error", "This page's PDF text is scrambled by a font with no text mapping (letters "
                                      "shifted, e.g. '6HOLQH[RU' for 'Selinexor'); it cannot be used"
                                      + ("" if views else " and no LlamaParse reply was used") + ".")
        else:
            _problem(record, "warning", "Much of this page's PDF text uses an unreadable font encoding"
                                        + ("" if views else " and no LlamaParse reply was used") + ".")
    if record["ocrText"]:
        known = known + words(record["ocrText"])

    # Tables and pictures, as LlamaParse read them.
    items = items_page.get("items") if isinstance(items_page.get("items"), list) else None
    width, height = items_page.get("page_width"), items_page.get("page_height")
    scale = (rect.width / width if width else 1.0, rect.height / height if height else 1.0)
    if items is not None:
        for entry in items:
            if not isinstance(entry, dict):
                continue
            kind = str(entry.get("type") or "").lower()
            if kind == "table":
                markdown = (entry.get("md") or "").strip()
                if markdown:
                    record["tables"].append({"source": "llamaparse", "markdown": markdown,
                                             "mergedFromPages": entry.get("merged_from_pages") or None,
                                             "concerns": entry.get("parse_concerns") or None})
                elif isinstance(entry.get("merged_into_page"), int):
                    record["tableMovedTo"] = entry["merged_into_page"]
                continue
            if kind in LAYOUT_TYPES:
                continue
            reading = _item_text(entry)
            if _is_diagram(entry):
                # A diagram's boxes may all be in the PDF text, but which box leads to which is not:
                # kept like a table's layout, whatever words it adds.
                record["pictureText"].append({"source": "llamaparse", "type": "diagram", "text": reading,
                                              "newWords": _new_words(reading, known)})
                continue
            if not _is_picture_item(entry, pictures, scale):
                continue
            added = _new_words(reading, known)
            if added >= MIN_NEW_WORDS and added >= MIN_NEW_SHARE * sum(words(reading).values()):
                record["pictureText"].append({"source": "llamaparse", "type": kind or None, "text": reading,
                                              "newWords": added})
                known = known + words(reading)
    elif md_page:
        page_md = md_page.get("markdown") or ""
        record["tables"] = [{"source": "llamaparse_markdown", "markdown": m.group(0).strip(), "mergedFromPages": None,
                             "concerns": None} for m in _MD_TABLE.finditer(page_md)]
        added = _new_words(page_md, known)
        if pictures and added >= MIN_NEW_WORDS:
            record["pictureText"].append({"source": "llamaparse_markdown", "type": "page", "text": page_md.strip(),
                                          "newWords": added})
    if use_pdf_grids:
        from ..kit.pdf_input import grid_text, schedule_tables

        record["tables"] = [{"source": "pdf_cells", "markdown": grid_text(table["grid"]), "mergedFromPages": None,
                             "concerns": None} for table in schedule_tables(page)]
    if record["pictureText"]:
        needs_image = True
    elif pictures and share >= 0.1 and has_text and not views:
        _problem(record, "warning", "This page has a picture; text inside it was not read (no LlamaParse reply was used).")

    if second_text is not None:
        extra = sum((words(second_text) - words(text)).values())
        record["secondReaderExtraWords"] = extra
        if extra > SECOND_READER_EXTRA:
            _problem(record, "warning", f"A second PDF reader found {extra} words on this page that the main reader "
                                        "did not return.")
    for part in (text, record["ocrText"], *(t["markdown"] for t in record["tables"]), *(p["text"] for p in record["pictureText"])):
        if part and PAGE_MARK.search(part):
            _problem(record, "note", "Text on this page looks like a page marker; it was escaped in the markdown.")
            break

    if needs_image and image_dir is not None:
        image_dir.mkdir(parents=True, exist_ok=True)
        name = f"page-{number}.png"
        page.get_pixmap(dpi=150, alpha=False).save(image_dir / name)
        record["image"] = f"{image_dir.name}/{name}"
    if record["status"] != "error" and any(p["level"] == "warning" for p in record["problems"]):
        record["status"] = "warning"
    return record


def _check_reply_matches(texts: dict[int, str], views: dict[str, dict[int, dict[str, Any]]]) -> None:
    """Refuse a reply made from another file. Uses LlamaParse's plain text, or its markdown when the
    reply has no text view (a reply saved as markdown only)."""
    view_name, field = ("text", "text") if views.get("text") else ("markdown", "markdown")
    text_view = views.get(view_name) or {}
    shares = []
    for number, text in texts.items():
        ours = words(text)
        total = sum(ours.values())
        if _visible(text) < MIN_TEXT_CHARS or number not in text_view or total < 20:
            continue
        theirs = words(text_view[number].get(field))
        shares.append(sum(min(n, theirs.get(w, 0)) for w, n in ours.items()) / total)
    if shares:
        shares.sort()
        median = shares[len(shares) // 2]
        if median < REPLY_MATCH_SHARE:
            raise ParseError(f"The LlamaParse reply does not match this PDF: on its text pages it holds a median "
                             f"{median:.0%} of the PDF's words. It was made from a different file.")


def read_pages(pdf_bytes: bytes, reply: dict[str, Any] | None = None, *, image_dir: Path | None = None) -> dict[str, Any]:
    """One record per physical page. ``reply`` is LlamaParse's reply for the same PDF, or None to use
    the PDF alone (tables then come from ruled cell lines, and text inside pictures is not read)."""
    import fitz

    from ..kit.pdf_input import uncrop_pages

    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    except Exception as error:  # noqa: BLE001 - any failure to open means it is not a usable PDF
        raise ParseError("This file could not be read as a PDF.") from error
    with doc:
        if doc.page_count == 0:
            raise ParseError("This PDF has no pages.")
        hidden = {h["page"]: h for h in uncrop_pages(doc)}
        views = reply_views(reply, doc.page_count)
        if views:
            _check_reply_matches({i + 1: str(doc[i].get_text("text")) for i in range(doc.page_count)}, views)
        second = _second_reader(pdf_bytes)
        problems = [] if second is not None else ["pypdfium2 is not installed, so pages were not cross-read."]
        missing = {name: sorted(set(range(1, doc.page_count + 1)) - set(view)) for name, view in views.items()}
        for name, pages in missing.items():
            if pages:
                problems.append(f"The LlamaParse {name} view has no entry for page(s) {pages}.")
        records = [_page_record(doc[i], i + 1, views, hidden.get(i + 1), (second or {}).get(i + 1), image_dir,
                                use_pdf_grids=not views)
                   for i in range(doc.page_count)]
    return {
        "sourceSha256": hashlib.sha256(pdf_bytes).hexdigest(), "pageCount": len(records),
        "llamaparse": bool(views), "problems": problems, "pages": records,
    }


# --------------------------------------------------------------------------------------------
# Markdown

def _safe(text: str) -> str:
    """Text that looks like a page marker would split the page; break the marker, keep the words."""
    return PAGE_MARK.sub(lambda m: m.group(0).replace("<!--", "<!- -", 1), text)


def _fenced(text: str) -> str:
    longest = max((len(run) for run in re.findall(r"~+", text)), default=0)
    fence = "~" * max(3, longest + 1)
    body = _safe(text)
    return f"{fence}text\n{body}{'' if body.endswith(chr(10)) else chr(10)}{fence}"


def _merged_note(table: dict[str, Any]) -> str:
    merged = table.get("mergedFromPages")
    if isinstance(merged, list):
        merged = [n for n in merged if isinstance(n, int)]
    if merged:
        pages = ", ".join(str(n) for n in merged)
        return f" LlamaParse joined it with its continuation on page {pages}; that page's own text is in its own section."
    return ""


def render_markdown(pages: dict[str, Any]) -> str:
    """The protocol text sent to the model, built from the page records only."""
    blocks = []
    for record in pages["pages"]:
        parts = [f"<!-- Page {record['page']} -->"]
        if _visible(record["text"]):
            parts.append("PDF text (exact):\n" + _fenced(record["text"]))
        if record["ocrText"]:
            why = ("This page has no usable PDF text." if record["textSource"] == "llamaparse_page_image"
                   else "Much of this page's PDF text is unreadable.")
            parts.append(f"{why} Text read from the page image by LlamaParse (may contain reading errors):\n"
                         + _fenced(record["ocrText"]))
        for table in record["tables"]:
            if table["source"] == "pdf_cells":
                parts.append("Schedule table on this page, cell by cell from the PDF's ruled lines:\n"
                             + _safe(table["markdown"]))
                continue
            concern = f" LlamaParse noted: {json.dumps(table['concerns'], ensure_ascii=False)}." if table.get("concerns") else ""
            parts.append("Table on this page as laid out by LlamaParse (layout help only; where it differs from the "
                         f"PDF text, the PDF text is right).{_merged_note(table)}{concern}\n" + _safe(table["markdown"]))
        if record["tableMovedTo"]:
            parts.append(f"(LlamaParse moved a table on this page into page {record['tableMovedTo']}. "
                         "This page's own text is above.)")
        for picture in record["pictureText"]:
            if picture["type"] == "diagram":
                parts.append("Diagram on this page as read by LlamaParse, boxes and arrows (may contain reading "
                             "errors; where a box's text differs from the PDF text, the PDF text is right):\n"
                             + _fenced(picture["text"]))
                continue
            parts.append("Text read from a picture on this page by LlamaParse (may contain reading errors):\n"
                         + _fenced(picture["text"]))
        if record["status"] == "error":
            parts.append("[This page could not be read. Anything it says is missing from this text.]")
        elif record["textSource"] is None and not _visible(record["text"]):
            parts.append("[Blank page.]")
        blocks.append("\n\n".join(parts))
    return "\n\n".join(blocks) + "\n"


def split_pages(markdown: str) -> dict[int, str]:
    """Page number -> that page's markdown. Text without any page marker is page 1."""
    marks = list(PAGE_MARK.finditer(markdown))
    if not marks:
        return {1: markdown.strip()}
    pages: dict[int, str] = {}
    for i, mark in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(markdown)
        pages[int(mark[1])] = markdown[mark.end():end].strip()
    return pages


# --------------------------------------------------------------------------------------------
# Delivery check and summary

def check_delivery(pages: dict[str, Any], markdown: str) -> dict[str, Any]:
    """Every word of every page record must be in that page's section of ``markdown``, and the page
    markers must be exactly 1..N in order."""
    numbers = [int(n) for n in PAGE_MARK.findall(markdown)]
    expected_numbers = [record["page"] for record in pages["pages"]]
    marker_problems = []
    if numbers != expected_numbers:
        marker_problems.append(f"The markdown has page markers {numbers[:10]}{'...' if len(numbers) > 10 else ''} for a "
                               f"{len(expected_numbers)}-page PDF.")
    sections = split_pages(markdown)
    incomplete = []
    for record in pages["pages"]:
        expected = words(record["text"]) + words(record["ocrText"])
        for picture in record["pictureText"]:
            expected += words(picture["text"])
        missing = expected - words(sections.get(record["page"], ""))
        if missing:
            incomplete.append({"page": record["page"], "missingWords": sum(missing.values()),
                               "examples": sorted(missing)[:12]})
    return {
        "pages": len(expected_numbers), "deliveredInFull": len(expected_numbers) - len(incomplete),
        "incomplete": incomplete, "markerProblems": marker_problems, "ok": not incomplete and not marker_problems,
    }


def page_summary(pages: dict[str, Any], delivery: dict[str, Any]) -> dict[str, Any]:
    """What report.json and the command line say about the pages."""
    records = pages["pages"]
    return {
        "pages": pages["pageCount"], "deliveredInFull": delivery["deliveredInFull"], "delivery": delivery,
        "llamaparse": pages["llamaparse"],
        "textFromPdf": sum(1 for r in records if r["textSource"] == "pdf_text_layer"),
        "textFromPageImage": [r["page"] for r in records if r["textSource"] == "llamaparse_page_image"],
        "unreadable": [r["page"] for r in records if r["status"] == "error"],
        "blank": [r["page"] for r in records if r["textSource"] is None and r["status"] != "error"],
        "pictureText": [r["page"] for r in records if any(p["type"] != "diagram" for p in r["pictureText"])],
        "diagrams": [r["page"] for r in records if any(p["type"] == "diagram" for p in r["pictureText"])],
        "tables": [r["page"] for r in records if r["tables"]],
        "hiddenByCrop": [r["page"] for r in records if r["hiddenByCrop"]],
        "warnings": [{"page": r["page"], "message": p["message"]} for r in records for p in r["problems"]
                     if p["level"] in ("warning", "error")],
        "problems": pages["problems"],
    }


def build(pdf_bytes: bytes, reply: dict[str, Any] | None = None, *,
          image_dir: Path | None = None) -> tuple[dict[str, Any], str, dict[str, Any]]:
    """(page records, markdown, summary) for one PDF."""
    pages = read_pages(pdf_bytes, reply, image_dir=image_dir)
    markdown = render_markdown(pages)
    return pages, markdown, page_summary(pages, check_delivery(pages, markdown))


def pdf_to_markdown(pdf_path: str | Path) -> str:
    """LlamaParse the PDF and build the page-preserving markdown (no files written)."""
    path = Path(pdf_path)
    _, markdown, summary = build(path.read_bytes(), llamaparse_reply(path))
    if not summary["delivery"]["ok"]:
        raise ParseError(f"Pages not delivered in full: {summary['delivery']}")
    return markdown
