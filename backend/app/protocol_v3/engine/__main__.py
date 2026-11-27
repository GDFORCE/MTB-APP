"""python -m app.protocol_v3.engine <protocol.v3.json> <participant.json> --as-of 2028-03-10 [--out schedule.json] [--draft]

Prints one participant's schedule. --draft computes it even though the definition is not approved
or still has blocking open items (for review only).
"""

from __future__ import annotations

import argparse
from datetime import date
import json
from pathlib import Path
import sys

from . import DefinitionNotReady, compute_schedule


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.protocol_v3.engine", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("definition", type=Path)
    parser.add_argument("record", type=Path)
    parser.add_argument("--as-of", default=date.today().isoformat())
    parser.add_argument("--out", type=Path)
    parser.add_argument("--draft", action="store_true")
    args = parser.parse_args(argv)
    definition = json.loads(args.definition.read_text(encoding="utf-8"))
    record = json.loads(args.record.read_text(encoding="utf-8"))
    try:
        schedule = compute_schedule(definition, record, args.as_of, require_approved=not args.draft)
    except DefinitionNotReady as error:
        print("Not computed:\n  " + "\n  ".join(error.reasons))
        return 2
    if args.out:
        args.out.write_text(json.dumps(schedule, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{schedule['protocol']} participant {schedule['participant']} as of {schedule['asOf']}: {schedule['summary']}")
    for occ in schedule["occurrences"]:
        when = occ.get("actualStart") or occ.get("target") or (f"{occ.get('earliest', '?')}..{occ.get('latest', '?')}" if occ.get("earliest") or occ.get("latest") else "-")
        window = f" [{occ['earliest']} .. {occ['latest']}]" if occ.get("earliest") and occ.get("latest") and occ.get("target") else ""
        name = occ["label"] + (f" {occ['visit']}" if occ.get("visit") else "") + (f" ({occ['in']})" if occ.get("in") else "")
        notes = occ.get("cancelled") or occ.get("onHold") or "; ".join(occ.get("waitingFor", [])) or "; ".join(occ.get("changedBy", []))
        only = f" only if: {'; '.join(occ['onlyIf'])}" if occ.get("onlyIf") else ""
        print(f"  {occ['status']:<10} {when:<24}{window} {name}{(' - ' + notes) if notes else ''}{only}")
    for title, key in (("Decisions needed", "decisionsNeeded"), ("Upcoming checks", "upcomingChecks"),
                       ("Rules waiting", "rulesWaiting"), ("Problems", "problems")):
        if schedule[key]:
            print(f"{title}:")
            for item in schedule[key]:
                print(f"  {item}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
