"""python -m app.protocol_v3.schedule <step-1 folder> [--out <folder>] [--plan | --no-calls | --check | --record r.json]

Writes the protocol's program from its schedule rule book (<step-1>/visits/visits.json, step 2 with instructions vi-2)
and checks it against tests written independently from the protocol. Writes to <out> (default <step-1>/schedule):
schedule.py, settings.json, tests.json, report.json, report.md, plan.json, calls/.

--plan     the estimate, no call
--no-calls rebuild from saved replies, no call
--check    rerun every saved test on the saved program with the answers in settings.json (no AI): after a person
           answers a setting
--record   one participant's dates from the saved program (no AI)
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from ..conditions.run import StopRun
from . import requests as srq
from .run import ScheduleRun, ScheduleSettings, check_saved, dates_for

BACKEND = Path(__file__).resolve().parents[3]


def main(argv: list[str] | None = None, client=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.protocol_v3.schedule", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("step1", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--visits", type=Path, help="the rule book (default <step-1>/visits/visits.json)")
    parser.add_argument("--plan", action="store_true")
    parser.add_argument("--no-calls", action="store_true")
    parser.add_argument("--check", action="store_true", help="rerun the saved tests with the current answers; no AI")
    parser.add_argument("--record", type=Path, help="a participant's record: print their dates (no AI)")
    parser.add_argument("--rounds", type=int, default=3, help="fix rounds after the first program (default 3)")
    parser.add_argument("--model")
    parser.add_argument("--reasoning-effort", default="medium")
    parser.add_argument("--cache-ttl", choices=["30m", "12h"], default="12h")
    parser.add_argument("--cache-mode", choices=["explicit", "implicit"], default="explicit")
    parser.add_argument("--instructions", choices=list(srq.VERSIONS), default=srq.INSTRUCTIONS_VERSION)
    args = parser.parse_args(argv)
    out = args.out or (args.step1 / "schedule")

    if args.record:
        result = dates_for(args.step1, json.loads(args.record.read_text(encoding="utf-8")), out)
        print(json.dumps(result, ensure_ascii=False, indent=1))
        return 0 if result.get("ok") else 1
    if args.check:
        result = check_saved(args.step1, out)
        print(f"Tests passing: {result['passed']} of {result['of']} (hidden {result['hidden']['passed']} of "
              f"{result['hidden']['of']}); rules no result cites: {', '.join(result['rulesNotExercised']) or 'none'}")
        for failure in result["failures"][:20]:
            print(f"  - {failure}")
        return 0 if not result["failures"] else 1

    try:
        from dotenv import load_dotenv

        load_dotenv(BACKEND / ".env")
    except ImportError:
        pass
    import os

    model = args.model or os.getenv("PROTOCOL_V3_MODEL") or os.getenv("KIT_EXTRACTION_MODEL") or "gpt-6-sol"
    settings = ScheduleSettings(model=model, reasoning_effort=args.reasoning_effort or None, cache_ttl=args.cache_ttl,
                                cache_mode=args.cache_mode, instructions=args.instructions, max_rounds=args.rounds)
    if client is None and not args.plan and not args.no_calls:
        from ..conditions.client import ResponsesClient

        client = ResponsesClient(model=model, reasoning_effort=settings.reasoning_effort, cache_ttl=settings.cache_ttl,
                                 cache_mode=settings.cache_mode, on_status=lambda m: print(f"  {m}"))
    try:
        run = ScheduleRun(args.step1, out, client, settings, visits_path=args.visits)
        run.no_calls = args.no_calls
        if args.plan:
            run.check_size()
            plan = run.plan()
            (out / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"Planned calls {plan['totals']['calls']}; rule book {plan['ruleBookTokens']:,} tokens; estimated "
                  f"cost USD {(plan['cost'] or {}).get('total')} (if reasoning doubles output "
                  f"{(plan['cost'] or {}).get('outputIfReasoningDoublesIt')}); sizes not measured yet")
            print(f"Wrote {out / 'plan.json'}")
            return 0
        result = run.execute()
    except StopRun as error:
        print(f"Stopped: {error}")
        return 2
    t = result["tests"]
    print(f"Tests passing: {t['passed']} of {t['of']} (hidden {t['hidden']['passed']} of {t['hidden']['of']}); "
          f"written {t['written']}, unusable {t['unusable']}, rejected by the judge {t['rejected']}, on hold "
          f"{t['onHold']}. {'COMPLETE' if result['complete'] else 'NOT COMPLETE'}; "
          f"{'ready for use' if result['readyForUse'] else 'not ready for use'}.")
    for failure in result["failuresLeft"][:10]:
        print(f"  - {failure}")
    if result["questions"]:
        print(f"Questions for a person: {len(result['questions'])} (report.md)")
    print(f"Wrote {result['out']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
