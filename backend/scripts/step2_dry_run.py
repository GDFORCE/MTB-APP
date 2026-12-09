"""Dry run of steps 1 and 2 over a folder of protocol PDFs. No paid call is ever made.

python scripts/step2_dry_run.py <folder of PDFs> --out <folder>

For each distinct PDF (identical files, by SHA-256, are run once): the one-command pipeline without --live, so
- pages: the PDF's own text; a LlamaParse reply saved earlier for the same file (any llamaparse.json under the repo's
  .tmp with the same SHA-256) is reused, otherwise LlamaParse is not used (never called);
- the condition list and the visits-and-paths stage are only estimated (calls, tokens, cost);
plus what the program finds by itself: whether the PDF is the whole document (printed "page N of M"), its ruled
schedule tables (visit columns, marks, group rows), unreadable pages, and the sections. Writes <out>/<name>/ for each
protocol, and <out>/dry-run.json and <out>/dry-run.md for all of them.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import time
from typing import Any

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent
sys.path.insert(0, str(BACKEND))

from app.flowmap.pipeline import run_pipeline  # noqa: E402
from app.protocol_v3.document import printed_pages  # noqa: E402


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def saved_replies() -> dict[str, Path]:
    """SHA-256 -> a LlamaParse reply saved by an earlier run (free to reuse)."""
    found: dict[str, Path] = {}
    for path in (REPO / ".tmp").rglob("llamaparse.json"):
        try:
            with path.open(encoding="utf-8") as handle:
                head = handle.read(200)
            m = re.search(r'"sourceSha256"\s*:\s*"([0-9a-f]{64})"', head)
            if m:
                found.setdefault(m.group(1), path)
        except OSError:
            continue
    return found


def slug(name: str, digest: str) -> str:
    base = re.sub(r"[^A-Za-z0-9]+", "-", Path(name).stem).strip("-")[:40]
    return f"{base}-{digest[:8]}"


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def summarize(name: str, digest: str, out: Path, result: dict[str, Any], seconds: float, llama: str) -> dict[str, Any]:
    step1 = out / "step1"
    pages = load(step1 / "pages.json") or {}
    records = pages.get("pages") or []
    tables = load(step1 / "visits" / "reports" / "tables.json") or {}
    cplan = load(step1 / "conditions" / "plan.json") or {}
    vplan = load(step1 / "visits" / "plan.json") or {}
    stages = {s["stage"]: s for s in result.get("stages") or []}
    doc = printed_pages(pages) if records else {}
    unread = [r["page"] for r in records if not (r.get("text") or "").strip() and not (r.get("ocrText") or "").strip()]
    flagged = [r["page"] for r in records if r.get("status") not in (None, "ok")]
    table_rows = []
    for t in tables.get("tables") or []:
        marks = sum(len(r.get("marks") or {}) for r in t["rows"])
        groups = sorted({r["group"] for r in t["rows"] if r.get("group")})
        table_rows.append({"id": t["id"], "pages": t["pages"], "visitColumns": [c["label"] for c in t["columns"]],
                           "rows": len(t["rows"]), "marks": marks, "groupRows": groups})
    return {
        "file": name, "sha256": digest, "folder": str(out), "seconds": round(seconds, 1), "llamaparse": llama,
        "pages": len(records), "unreadablePages": unread, "pagesFlagged": flagged,
        "document": {k: doc.get(k) for k in ("partial", "first", "last", "total", "note")},
        "tables": table_rows, "tablesNote": tables.get("note"),
        "sections": cplan.get("sections") or vplan.get("sections"),
        "estimateUsd": {"conditions": (cplan.get("cost") or {}).get("total"), "visits": (vplan.get("cost") or {}).get("total")},
        "calls": {"conditions": (cplan.get("totals") or {}).get("calls"), "visits": (vplan.get("totals") or {}).get("calls")},
        "stages": {k: {"status": v["status"], "detail": str(v.get("detail"))[:300]} for k, v in stages.items()},
    }


def report(rows: list[dict[str, Any]], duplicates: list[tuple[str, str]], started: str) -> str:
    lines = ["# Step 1 + step 2 dry run (no paid call)", "",
             f"Started {started}. Pages are the PDF's own text unless a LlamaParse reply saved earlier for the same file "
             "was reused. The condition list and the visits-and-paths stage are estimates only (Flex prices; output sizes "
             "of the visits stage are not measured yet).", "",
             "| Protocol | Pages | Read with | Unreadable pages | Whole document? | Schedule tables (program) | Visit columns | Marks | Sections | Est. conditions $ | Est. visits $ |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    total_c = total_v = 0.0
    for r in rows:
        doc = r["document"]
        whole = ("**NO** — " + str(doc.get("note"))) if doc.get("partial") else \
            ("yes (printed 1-%s)" % doc["total"] if doc.get("total") else "not numbered 'N of M'")
        if r["stages"].get("pages", {}).get("status") not in ("done", "reused"):
            lines.append(f"| {r['file']} | {r['pages']} | {r['llamaparse']} | — | — | — | — | — | — | — | — |")
            continue
        cols = sum(len(t["visitColumns"]) for t in r["tables"])
        marks = sum(t["marks"] for t in r["tables"])
        c, v = r["estimateUsd"]["conditions"], r["estimateUsd"]["visits"]
        total_c += c or 0
        total_v += v or 0
        unread = f"{len(r['unreadablePages'])}" + (f" ({', '.join(map(str, r['unreadablePages'][:8]))}{'…' if len(r['unreadablePages']) > 8 else ''})" if r["unreadablePages"] else "")
        lines.append(f"| {r['file']} | {r['pages']} | {r['llamaparse']} | {unread} | {whole} | {len(r['tables'])} | {cols} | {marks} | "
                     f"{r['sections']} | {c} | {v} |")
    lines += ["", f"**Estimated total if all were run live:** condition lists ${total_c:.2f} + visits and paths ${total_v:.2f} "
                  f"= ${total_c + total_v:.2f} (Flex; reasoning tokens not included).", ""]
    if duplicates:
        lines += ["Identical files run once: " + "; ".join(f"{a} = {b}" for a, b in duplicates), ""]
    lines += ["## Per protocol", ""]
    for r in rows:
        lines += [f"### {r['file']}", "", f"- Folder: `{r['folder']}` ({r['seconds']} s)"]
        for name, s in r["stages"].items():
            lines.append(f"- Stage **{name}**: {s['status']} — {s['detail']}")
        if r["document"].get("partial"):
            lines.append(f"- **Partial document:** {r['document']['note']}")
        if r["unreadablePages"]:
            lines.append(f"- Pages with no readable text (scanned or pictures; LlamaParse would read them): {r['unreadablePages']}")
        for t in r["tables"]:
            lines.append(f"- Table {t['id']} (pages {', '.join(map(str, t['pages']))}): {len(t['visitColumns'])} visit columns "
                         f"({'; '.join(t['visitColumns'][:12])}{'…' if len(t['visitColumns']) > 12 else ''}), {t['rows']} rows, "
                         f"{t['marks']} marks" + (f"; group rows: {'; '.join(t['groupRows'][:6])}" if t["groupRows"] else ""))
        if not r["tables"]:
            lines.append(f"- No ruled schedule table read by the program: {r['tablesNote']}")
        lines.append("")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--report-only", action="store_true",
                        help="rebuild dry-run.md/json from the folders already in --out; run nothing")
    args = parser.parse_args(argv)
    started = time.strftime("%Y-%m-%dT%H:%M:%S")
    replies = saved_replies()
    seen: dict[str, str] = {}
    duplicates: list[tuple[str, str]] = []
    rows = []
    for pdf in sorted(args.folder.glob("*.pdf"), key=lambda p: p.name.lower()):
        digest = sha256(pdf)
        if digest in seen:
            duplicates.append((pdf.name, seen[digest]))
            continue
        seen[digest] = pdf.name
        out = args.out / slug(pdf.name, digest)
        saved = replies.get(digest)
        llama = "PDF text + saved LlamaParse reply" if saved else "PDF text only"
        if args.report_only:
            done = load(out / "pipeline.json")
            if done:
                rows.append(summarize(pdf.name, digest, out, done, 0.0, llama))
            continue
        print(f"{pdf.name}: {llama} ...", flush=True)
        t0 = time.monotonic()
        try:
            result = run_pipeline(pdf, out, live=False, no_llamaparse=saved is None, llamaparse_json=saved,
                                  log=lambda m: None)
        except Exception as error:  # noqa: BLE001 - one protocol's failure is reported, the others still run
            result = {"stages": [{"stage": "pipeline", "status": "failed", "detail": f"{type(error).__name__}: {error}"}]}
        row = summarize(pdf.name, digest, out, result, time.monotonic() - t0, llama)
        rows.append(row)
        print(f"  {row['pages']} pages; tables {len(row['tables'])}; whole document: "
              f"{'NO' if row['document'].get('partial') else 'yes/unknown'}; estimates {row['estimateUsd']}; "
              f"{ {k: v['status'] for k, v in row['stages'].items()} }", flush=True)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "dry-run.json").write_text(json.dumps({"started": started, "protocols": rows, "duplicates": duplicates},
                                                      ensure_ascii=False, indent=1), encoding="utf-8")
    (args.out / "dry-run.md").write_text(report(rows, duplicates, started), encoding="utf-8")
    print(f"Wrote {args.out / 'dry-run.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
