"""python -m app.protocol_v3.visits <step-1 folder> [--out <folder>] [--plan | --no-calls] [--instructions vi-1|vi-2]

Builds the schedule rule book (vi-2, the default) from a step-1 folder (pages.json, protocol.md, source.pdf): every
visit, event, branch, input, rule and link, with quotations; the conventions the protocol states; questions for a
person; the requirements left out and why; then every complete path, computed by the program. No condition list is
needed. With --instructions vi-1 it builds the older visit map, which needs the finished condition list (default
<step-1>/conditions/inventory.json, or --conditions). Writes to <out> (default <step-1 folder>/visits):
  plan.json                 every planned call, locally counted input tokens, estimated cost
  calls/                    every request's task and reply (reused by later runs)
  visits.json, visits.md    the rule book: visits, events, branches, inputs, rules, links, paths, overlays,
                            conventions, questions, excluded, checks, open items
  reports/                  problems, open-items, questions, tables (the program's own table reading), coverage,
                            labels, quotes, usage (estimated and actual)

--plan reads the tables and prints the estimate without calling the model; --no-calls rebuilds from saved replies.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from ..conditions.run import StopRun
from . import requests as vrq
from .run import VisitRun, VisitSettings

BACKEND = Path(__file__).resolve().parents[3]


def main(argv: list[str] | None = None, client=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.protocol_v3.visits", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("step1", type=Path, help="folder written by python -m app.protocol_v3 <pdf> --pages-only")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--conditions", type=Path, help="vi-1 only: the condition list (default "
                                                        "<step-1>/conditions/inventory.json)")
    parser.add_argument("--plan", action="store_true", help="read the tables and print the estimate; no model calls")
    parser.add_argument("--no-calls", action="store_true", help="rebuild from saved replies only; never call the model")
    parser.add_argument("--model")
    parser.add_argument("--reasoning-effort", default="medium")
    parser.add_argument("--cache-ttl", choices=["30m", "12h"], default="12h")
    parser.add_argument("--cache-mode", choices=["explicit", "implicit"], default="explicit")
    parser.add_argument("--parallel", type=int, default=4)
    parser.add_argument("--per-minute", type=int, default=10)
    parser.add_argument("--full-text-max-tokens", type=int, default=255_000)
    parser.add_argument("--allow-long-context", action="store_true")
    parser.add_argument("--instructions", choices=list(vrq.VERSIONS), default=vrq.INSTRUCTIONS_VERSION)
    args = parser.parse_args(argv)

    try:
        from dotenv import load_dotenv

        load_dotenv(BACKEND / ".env")
    except ImportError:
        pass
    import os

    model = args.model or os.getenv("PROTOCOL_V3_MODEL") or os.getenv("KIT_EXTRACTION_MODEL") or "gpt-6-sol"
    settings = VisitSettings(model=model, reasoning_effort=args.reasoning_effort or None, cache_ttl=args.cache_ttl,
                             cache_mode=args.cache_mode, parallel=args.parallel, per_minute=args.per_minute,
                             full_text_max_tokens=args.full_text_max_tokens, allow_long_context=args.allow_long_context,
                             instructions=args.instructions)
    if client is None and not args.plan and not args.no_calls:
        from ..conditions.client import ResponsesClient

        client = ResponsesClient(model=model, reasoning_effort=settings.reasoning_effort, cache_ttl=settings.cache_ttl,
                                 cache_mode=settings.cache_mode, on_status=lambda m: print(f"  {m}"))
    out = args.out or (args.step1 / "visits")
    try:
        run = VisitRun(args.step1, out, client, settings, conditions_path=args.conditions, plan_only=args.plan)
        run.no_calls = args.no_calls
        if args.plan:
            run.check_size()
            run.read_inputs()
            plan = run.plan()
            (out / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
            (out / "reports" / "tables.json").write_text(json.dumps(run.tables, ensure_ascii=False, indent=1),
                                                         encoding="utf-8")
            t, c = plan["totals"], plan["cost"] or {}
            if run.plan_note:
                print(f"Estimate made before the condition list: {run.plan_note} (its titles are not counted; a run "
                      "needs the finished list)")
            print(f"Document: {run.document.get('note')}")
            print(f"Tables read by the program: {run.tables.get('note')}")
            print(f"Sections: {plan['sections']}; planned calls: {t['calls']} + prewarm; prefix {plan['prefixTokens']:,} tokens")
            print(f"Estimated cost USD: total {c.get('total')} (write {c.get('cacheWrite')}, cached {c.get('cached')}, "
                  f"uncached {c.get('uncached')}, output {c.get('output')}); if reasoning doubles output "
                  f"{c.get('outputIfReasoningDoublesIt')}. Output sizes are not measured yet.")
            print(f"Wrote {out / 'plan.json'}")
            return 0
        result = run.execute()
    except StopRun as error:
        print(f"Stopped: {error}")
        return 2
    counts = result["counts"]
    if result["document"].get("partial"):
        print(f"WARNING: {result['document']['note']}")
    if not result["callsComplete"]:
        print("INCOMPLETE RUN: these calls failed and their parts are missing (reports say so):")
        for failure in result["failedCalls"]:
            print(f"  {failure['key']}: {str(failure.get('error'))[:300]}")
    print(f"Visits {counts['visits']}, events {counts['events']}, branches {counts['branches']}, links {counts['links']}; "
          f"paths {counts['paths']}, overlays {counts['overlays']}; unplaced {counts['unplaced']}")
    if "rules" in counts:
        print(f"Inputs {counts['inputs']}, rules {counts['rules']}, conventions {counts['conventions']}; "
              f"questions for a person {counts['questions']}; requirements left out {counts['excluded']}")
    print(f"Open items: {counts['blocking']} blocking (before the review {counts['blockingBeforeReview']}), "
          f"{counts['review']} for review. {'COMPLETE' if result['complete'] else 'NOT COMPLETE'}")
    print(f"Quotations: {result['quoteStates']}")
    a = result["usageAllInvocations"]
    print(f"ESTIMATED: {(result['estimate'] or {}).get('total')} USD; ACTUAL, every saved call: {a['calls']} calls, "
          f"cost {a['cost']}, cache hit rate {a['cacheHitRate']}")
    print(f"Wrote {result['out']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
