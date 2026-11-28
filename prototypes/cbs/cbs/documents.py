from __future__ import annotations

import hashlib
import re

from .contracts import CBSError, Document, Unit

MAX_FILE = 25 * 1024 * 1024
MAX_TEXT = 120000  # Explicit context limit, never truncation or keyword-based omission.
MAX_REVIEW_TEXT = (
    5_000_000  # Offline source storage is separate from a model request's context.
)


def from_pages(
    pages: list[str],
    title: str,
    source: bytes | None = None,
    warnings=None,
    *,
    max_text=MAX_TEXT,
) -> Document:
    if not pages or len(pages) > 500 or sum(map(len, pages)) > max_text:
        raise CBSError(
            "document_limit",
            "Document exceeds the CBS prototype context limit; no pages were discarded",
        )
    units = []
    for n, text in enumerate(pages, 1):
        # Every nonempty paragraph is represented. Tables and footnotes are not selected by vocabulary.
        chunks = re.split(r"\n\s*\n", text.strip())
        for part in chunks:
            if not part.strip():
                continue
            if len(part) > 16000:
                raise CBSError(
                    "unit_limit",
                    "A source paragraph is too large; review document segmentation",
                )
            units.append(Unit(id=f"p{n}.u{len(units)+1}", page=n, text=part.strip()))
    if not units:
        raise CBSError(
            "unreadable",
            "No readable source text; OCR/manual transcription is required",
        )
    raw = source if source is not None else "\f".join(pages).encode()
    return Document(
        sha256=hashlib.sha256(raw).hexdigest(),
        title=title,
        pages=pages,
        units=units,
        warnings=warnings or [],
    )


def read_for_review(
    data: bytes, filename: str, visual_transcriptions: dict[int, str] | None = None
) -> Document:
    """Explicit assistant/offline authoring path. No model request or claim of independent review.

    Blank image pages need an explicit visual transcription (including a declared blank/admin page).
    Every original page stays in the stored source. Coverage not actually reviewed stays not_reviewed.
    """
    if len(data) > MAX_FILE or not data.startswith(b"%PDF-"):
        raise CBSError("file_limit", "Supply a permitted PDF within 25 MiB")
    import fitz

    pages = []
    warnings = [
        "Offline assistant source review; not an automated or independent extraction"
    ]
    with fitz.open(stream=data, filetype="pdf") as doc:
        if doc.needs_pass or len(doc) > 500:
            raise CBSError("document_limit", "Unsupported offline source")
        for n, page in enumerate(doc, 1):
            page.set_cropbox(page.mediabox)
            text = page.get_text()
            if not text.strip():
                text = (visual_transcriptions or {}).get(n, "")
                if not text.strip():
                    raise CBSError(
                        "visual_review_required",
                        f"Page {n} needs visual review before an offline source can be created",
                    )
                warnings.append(
                    f"Page {n}: assistant visual transcription/administrative-page review, requiring independent verification"
                )
            pages.append(text)
    # Preserve all words while splitting unusually dense extraction into bounded, cited source units.
    document = from_pages(["placeholder"], filename, data, max_text=MAX_REVIEW_TEXT)
    if sum(map(len, pages)) > MAX_REVIEW_TEXT:
        raise CBSError("document_limit", "Offline source exceeds 5 million characters")
    units = []
    for n, text in enumerate(pages, 1):
        for paragraph in re.split(r"\n\s*\n", text.strip()):
            while len(paragraph) > 16000:
                cut = paragraph.rfind("\n", 0, 15000)
                if cut < 1:
                    cut = paragraph.rfind(" ", 0, 15000)
                if cut < 1:
                    cut = 15000
                units.append(
                    Unit(id=f"p{n}.u{len(units)+1}", page=n, text=paragraph[:cut])
                )
                paragraph = paragraph[cut:]
            if paragraph.strip():
                units.append(
                    Unit(id=f"p{n}.u{len(units)+1}", page=n, text=paragraph.strip())
                )
    return document.model_copy(
        update={"pages": pages, "units": units, "warnings": warnings}
    )


def read(data: bytes, filename: str) -> Document:
    if len(data) > MAX_FILE:
        raise CBSError("file_limit", "Maximum upload size is 25 MiB")
    if filename.lower().endswith(".txt"):
        try:
            text = data.decode("utf-8-sig")
        except UnicodeError as e:
            raise CBSError("encoding", "Text must be UTF-8") from e
        return from_pages(text.split("\f"), filename, data)
    if not filename.lower().endswith(".pdf") or not data.startswith(b"%PDF-"):
        raise CBSError("file_type", "Supply a PDF or UTF-8 text document")
    import fitz

    pages, warnings = [], []
    try:
        with fitz.open(stream=data, filetype="pdf") as doc:
            if doc.needs_pass or doc.page_count > 500:
                raise CBSError("document_limit", "Encrypted or oversized PDF")
            for n, page in enumerate(doc, 1):
                if page.cropbox != page.mediabox:
                    page.set_cropbox(page.mediabox)
                    warnings.append(
                        f"Page {n}: full media box read, including content outside the crop"
                    )
                text = page.get_text(sort=True)
                if not text.strip():
                    raise CBSError(
                        "ocr_required",
                        f"Page {n} has no readable text; no partial analysis was produced",
                    )
                pages.append(text)
    except CBSError:
        raise
    except Exception as e:
        raise CBSError("invalid_pdf", "The PDF could not be read") from e
    return from_pages(pages, filename, data, warnings)
