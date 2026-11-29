"""python -m app.flowmap check <map.json>
python -m app.flowmap inputs <map.json>
python -m app.flowmap follow <map.json> <record.json> --as-of YYYY-MM-DD [--site site.json] [--study study.json]

The whole pipeline (PDF → map): python -m app.flowmap.pipeline <protocol.pdf> --out <dir> [--live]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .check import check_map, required_inputs
from .follow import follow


def _load(path: str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.flowmap")
    sub = parser.add_subparsers(dest="command", required=True)
    c = sub.add_parser("check", help="check a map before approval")
    c.add_argument("map")
    i = sub.add_parser("inputs", help="list what the app must let people record")
    i.add_argument("map")
    f = sub.add_parser("follow", help="one participant's schedule on a date")
    f.add_argument("map")
    f.add_argument("record")
    f.add_argument("--as-of", required=True)
    f.add_argument("--site", help="site settings JSON: timezone, workingDays, holidays")
    f.add_argument("--study", help="study-level record JSON: entries of inputs with scope 'study'")
    args = parser.parse_args(argv)

    fmap = _load(args.map)
    if args.command == "check":
        problems = [p.as_dict() for p in check_map(fmap)]
        print(json.dumps({"blocking": sum(p["blocking"] for p in problems), "problems": problems}, indent=2))
        return 1 if any(p["blocking"] for p in problems) else 0
    if args.command == "inputs":
        print(json.dumps(required_inputs(fmap), indent=2))
        return 0
    site = _load(args.site) if args.site else None
    study = _load(args.study) if args.study else None
    print(json.dumps(follow(fmap, _load(args.record), args.as_of, site, study), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
