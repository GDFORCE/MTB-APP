"""Download public ClinicalTrials.gov protocol documents into the ignored private cache.

    python designspace/fetch.py NCT04070833/Prot_SAP_000.pdf [more ...]

Files go to .tmp/cbs-designspace/sources/<NCT>__<file>. Nothing is copied into the repository and
no model is called. Prints pages, characters, pages without text and the SHA-256 of each file.
"""

from pathlib import Path
import hashlib
import sys
import urllib.request

SOURCES = Path(__file__).resolve().parents[3] / ".tmp/cbs-designspace/sources"


def url(nct, name):
    return f"https://cdn.clinicaltrials.gov/large-docs/{nct[-2:]}/{nct}/{name}"


def fetch(spec):
    import fitz

    nct, name = spec.split("/")
    SOURCES.mkdir(parents=True, exist_ok=True)
    target = SOURCES / f"{nct}__{name}"
    if not target.exists():
        request = urllib.request.Request(url(nct, name), headers={"User-Agent": "registry-design-census/1.0"})
        with urllib.request.urlopen(request, timeout=120) as response:
            target.write_bytes(response.read())
    raw = target.read_bytes()
    with fitz.open(stream=raw, filetype="pdf") as doc:
        texts = [page.get_text() for page in doc]
    blank = [n for n, text in enumerate(texts, 1) if not text.strip()]
    print(f"{target.name}: {len(texts)} pages, {sum(map(len, texts))} characters, "
          f"{len(blank)} pages without text, sha256 {hashlib.sha256(raw).hexdigest()[:16]}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    for item in sys.argv[1:]:
        try:
            fetch(item)
        except Exception as error:  # noqa: BLE001 - report and continue with the next file
            print(f"{item}: could not be fetched or read ({error})")
