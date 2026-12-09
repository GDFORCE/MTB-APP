"""Step 1: parse a protocol PDF with LlamaParse and save the full response for render.py.

    pip install "llama-cloud>=2.8"
    export LLAMA_CLOUD_API_KEY="llx-..."
    python parse_pdf.py protocol.pdf runs/bp11_301        # -> runs/bp11_301/01_parse.json

Follows the LlamaParse docs (Parse v2, Python SDK `llama_cloud`):
  upload -> client.files.create(file=..., purpose="parse")
  parse  -> client.parsing.parse(file_id=..., tier=..., version=..., expand=[...])
"""
import hashlib
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from llama_cloud import LlamaCloud

from fileio import has_content, write_atomic

TIER = "agentic"
VERSION = "latest"   # fine while testing. Once happy, set the dated version you tested with (e.g. "2026-07-24")
                     # so every protocol is parsed the same way.


def parse(pdf: Path, run_dir: Path) -> Path:
    out = run_dir / "01_parse.json"
    if has_content(out):                               # never pay twice for the same protocol
        print(f"already parsed: {out}  (delete it to re-parse)")
        return out
    run_dir.mkdir(parents=True, exist_ok=True)

    # reads LLAMA_CLOUD_API_KEY. The SDK's default 60 s per request is too short to upload a large PDF (a 16 MB,
    # 75-page protocol failed with "Client Closed Request"), and its 300 s wait too short for an agentic parse of one.
    client = LlamaCloud(timeout=600, max_retries=2)
    file = client.files.create(file=pdf, purpose="parse")
    result = client.parsing.parse(
        timeout=3600,
        file_id=file.id,
        tier=TIER,
        version=VERSION,
        expand=["items", "markdown", "text", "metadata"],
        processing_options={"cost_optimizer": {"enable": True}},          # simple pages -> cheaper tier
        output_options={"markdown": {"tables": {
            "merge_continued_tables": True,       # a table spanning pages 49-50 comes back as one table
            "output_tables_as_markdown": False,   # HTML tables keep merged cells
        }}},
    )
    if result.job.status != "COMPLETED":
        raise RuntimeError(f"parse {result.job.status}: {result.job.error_message}")

    data = result.model_dump(mode="json")
    data["_request"] = {                                # the response doesn't say which version ran: record it
        "pdf": pdf.name, "sha256": hashlib.sha256(pdf.read_bytes()).hexdigest(),
        "tier": TIER, "version": VERSION, "cost_optimizer": True,
        "parsed_at": datetime.now(timezone.utc).isoformat(), "job_id": result.job.id,
    }
    write_atomic(out, json.dumps(data, ensure_ascii=False))   # UTF-8 + atomic: no empty file on a crash
    return out


def summary(path: Path) -> None:
    """Quick look at what came back: failed pages, routing, confidence, tables."""
    d = json.loads(path.read_text(encoding="utf-8"))
    items = (d.get("items") or {}).get("pages") or []
    meta = (d.get("metadata") or {}).get("pages") or []
    failed = [p.get("page_number") for p in items if p.get("success") is False]
    types = Counter(i.get("type") for p in items for i in (p.get("items") or []) if isinstance(i, dict))
    tables = [(p.get("page_number"), i) for p in items for i in (p.get("items") or [])
              if isinstance(i, dict) and i.get("type") == "table"]
    optimized = [m.get("page_number") for m in meta if m.get("cost_optimized")]
    low_conf = [(m.get("page_number"), m.get("confidence")) for m in meta
                if isinstance(m.get("confidence"), (int, float)) and m["confidence"] < 0.8]

    print(f"pages: {len(items)}   failed: {failed or 'none'}")
    print(f"item types: {dict(types)}")
    print(f"cost-optimized (cheap tier) pages: {len(optimized)} of {len(meta)}")
    print(f"low-confidence pages (<0.8): {low_conf or 'none'}")
    print(f"tables: {len(tables)}")
    for page, t in tables:
        if t.get("merged_into_page"):
            continue
        tag = ""
        if page in optimized:
            tag += "  <- page sent to CHEAP tier"
        if t.get("parse_concerns"):
            tag += f"  <- concerns: {[c.get('type') for c in t['parse_concerns']]}"
        print(f"  p{page}  rows={len(t.get('rows') or [])}  pages={t.get('merged_from_pages') or [page]}{tag}")


if __name__ == "__main__":
    pdf, run_dir = Path(sys.argv[1]), Path(sys.argv[2])
    summary(parse(pdf, run_dir))
