"""Private full-text cache and page lookup. Never calls a model or stores protocol PDFs in Git."""

from pathlib import Path
import argparse
import hashlib
import json
import sys

BASE = Path(__file__).resolve().parents[3]
SOURCES = Path(
    r"D:/Patient Visit Schedules-20260429T140317Z-3-001/Patient Visit Schedules/full_protocol/Protocols"
)
OUT = BASE / ".tmp/cbs-corpus"
MANIFEST = json.loads(
    (Path(__file__).parent / "manifest.json").read_text(encoding="utf-8")
)


def cache(case):
    import fitz

    folder = OUT / case["id"]
    folder.mkdir(parents=True, exist_ok=True)
    path = SOURCES / case["file"]
    raw = path.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    target = folder / "source.json"
    if target.exists():
        result = json.loads(target.read_text(encoding="utf-8"))
        if (
            result["sha256"] == sha
            and result.get("extraction") == "pymupdf-content-order-v1"
        ):
            return result
    with fitz.open(stream=raw, filetype="pdf") as doc:
        pages = []
        for page in doc:
            page.set_cropbox(page.mediabox)
            pages.append(page.get_text())
    result = {
        "id": case["id"],
        "path": str(path),
        "sha256": sha,
        "extraction": "pymupdf-content-order-v1",
        "pages": pages,
        "characters": sum(map(len, pages)),
    }
    target.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    return result


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser()
    p.add_argument("case")
    p.add_argument("--pages")
    p.add_argument("--find", nargs="+")
    args = p.parse_args()
    cases = (
        MANIFEST
        if args.case == "all"
        else [next(x for x in MANIFEST if x["id"] == args.case)]
    )
    for case in cases:
        result = cache(case)
        if args.pages:
            nums = []
            for span in args.pages.split(","):
                parts = list(map(int, span.split("-")))
                nums.extend(range(parts[0], parts[-1] + 1))
            for n in nums:
                print(f"\n--- PDF PAGE {n} ---\n" + result["pages"][n - 1])
        elif args.find:
            for n, text in enumerate(result["pages"], 1):
                if any(term.lower() in text.lower() for term in args.find):
                    snippets = [
                        line.strip()
                        for line in text.splitlines()
                        if any(term.lower() in line.lower() for term in args.find)
                    ]
                    print(n, " | ".join(snippets)[:900])
        else:
            print(
                case["id"],
                len(result["pages"]),
                result["characters"],
                result["sha256"][:12],
            )
