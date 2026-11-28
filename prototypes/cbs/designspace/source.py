"""Print pages of a fetched design-space protocol exactly as the offline reader stores them.

    python designspace/source.py NCT04070833 --pages 1-3,7
    python designspace/source.py NCT04070833 --find "week" "visit"
    python designspace/source.py NCT04070833 --check 4 "exact words to cite"

No model is called. --check tells whether a quote sits inside one source unit of that page, which is
what a citation needs.
"""

from pathlib import Path
import argparse
import re
import sys

SOURCES = Path(__file__).resolve().parents[3] / ".tmp/cbs-designspace/sources"


def pages_of(prefix):
    import fitz

    path = next(SOURCES.glob(prefix + "*"))
    with fitz.open(path) as doc:
        out = []
        for page in doc:
            page.set_cropbox(page.mediabox)
            out.append(str(page.get_text()))
    return out


def main():
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    p = argparse.ArgumentParser()
    p.add_argument("source")
    p.add_argument("--pages")
    p.add_argument("--find", nargs="+")
    p.add_argument("--check", nargs=2, action="append", metavar=("PAGE", "QUOTE"))
    args = p.parse_args()
    pages = pages_of(args.source)
    norm = lambda x: re.sub(r"\s+", " ", x).strip()
    if args.check:
        for page, quote in args.check:
            units = re.split(r"\n\s*\n", pages[int(page) - 1].strip())
            print("ok " if any(norm(quote) in norm(u) for u in units) else "NOT FOUND ", page, quote[:70])
    elif args.pages:
        for span in args.pages.split(","):
            a, _, b = span.partition("-")
            for n in range(int(a), int(b or a) + 1):
                print(f"\n--- PDF PAGE {n} ---\n" + pages[n - 1])
    elif args.find:
        for n, text in enumerate(pages, 1):
            hits = [line.strip() for line in text.splitlines() if any(t.lower() in line.lower() for t in args.find)]
            if hits:
                print(n, " | ".join(hits)[:900])
    else:
        print(len(pages), "pages,", sum(map(len, pages)), "characters")


if __name__ == "__main__":
    main()
