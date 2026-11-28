"""Design-space representation tests on public ClinicalTrials.gov protocols. NO provider requests.

Same runner, checks and release blocks as the eleven supplied protocols (corpus/run.py); only the
case folder, the source folder and the output folder differ.

    python designspace/run.py                 # every case in designspace/manifest.json, in order
    python designspace/run.py --only ds01-factorial

Sources: .tmp/cbs-designspace/sources (fetched by designspace/fetch.py, never stored in Git).
Results: .tmp/cbs-designspace/<case>/report.json, sample-schedule.json, trace.mmd and summary.json.
"""

from pathlib import Path
import argparse
import json
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "corpus"))

import run as corpus_run  # noqa: E402  (sets CBS_OFFLINE_ONLY and removes provider keys on import)

OUT = HERE.parents[2] / ".tmp/cbs-designspace"
SOURCES = OUT / "sources"
MANIFEST = json.loads((HERE / "manifest.json").read_text(encoding="utf-8"))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    p = argparse.ArgumentParser()
    p.add_argument("--only")
    args = p.parse_args()
    for case in MANIFEST:
        if args.only and case["id"] != args.only:
            continue
        corpus_run.run(case, root=HERE, sources=SOURCES, out=OUT)
