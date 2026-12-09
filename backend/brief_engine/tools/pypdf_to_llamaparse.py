"""DEV ONLY: fake a LlamaParse v2 response with pypdf (headings/text/lists, no table HTML),
so render.py and the pipeline can be tested without a LlamaParse key.

    python -I tools/pypdf_to_llamaparse.py protocol.pdf runs/bp11_301/01_parse.json
"""
import json
import re
import sys
from pathlib import Path

from pypdf import PdfReader

HEAD = re.compile(r"^(\d+(?:\.\d+){0,4})\s+([A-Z][^\n]{2,90})$")
BOILER = re.compile(r"(Protocol BP11-301|Version 2\.1 Final|This document is confidential|Page \d+ of \d+|^CuraTeQ)")


def page_items(lines):
    items, buf = [], []

    def flush():
        if not buf:
            return
        bullets = [b for b in buf if b.startswith("•")]
        if len(bullets) >= 2:
            items.append({"type": "list", "ordered": False, "md": "\n".join(buf), "bbox": None,
                          "items": [{"type": "text", "value": b.lstrip("• ").strip(), "md": b, "bbox": None} for b in buf]})
        else:
            v = " ".join(buf)
            items.append({"type": "text", "value": v, "md": v, "bbox": None})
        buf.clear()

    for ln in lines:
        m = HEAD.match(ln)
        if m and "...." not in ln:
            flush()
            items.append({"type": "heading", "level": m.group(1).count(".") + 1, "value": ln, "md": "#" + " " + ln, "bbox": None})
        elif ln.startswith("•") and buf and not buf[-1].startswith("•"):
            flush(); buf.append(ln)
        else:
            buf.append(ln)
            if ln.endswith((".", ":")) and not ln.startswith("•") and len(" ".join(buf)) > 300:
                flush()
    flush()
    return items


def main(pdf, out):
    r = PdfReader(pdf)
    items_pages, text_pages, md_pages, meta_pages = [], [], [], []
    for i, p in enumerate(r.pages, 1):
        raw = p.extract_text() or ""
        lines = [ln.strip() for ln in raw.splitlines()]
        body = [ln for ln in lines if ln and not BOILER.search(ln)]
        boiler = [ln for ln in lines if ln and BOILER.search(ln)]
        its = ([{"type": "header", "md": " ".join(boiler), "items": [], "bbox": None}] if boiler else []) + page_items(body)
        items_pages.append({"page_number": i, "success": True, "items": its, "page_width": 612.0, "page_height": 792.0})
        text_pages.append({"page_number": i, "text": raw})
        md_pages.append({"page_number": i, "success": True, "markdown": "\n\n".join(body)})
        meta_pages.append({"page_number": i, "confidence": None, "cost_optimized": None})
    resp = {"job": {"id": "dev", "status": "COMPLETED"}, "items": {"pages": items_pages},
            "text": {"pages": text_pages}, "markdown": {"pages": md_pages},
            "metadata": {"pages": meta_pages, "version": "dev-pypdf"}}
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(json.dumps(resp, ensure_ascii=False), encoding="utf-8")
    print(f"{len(items_pages)} pages -> {out}")


if __name__ == "__main__":
    main(*sys.argv[1:3])
