"""python -m app.protocol_v3.conditions <step-1 folder> [--out <folder>] [--plan] [options]

Builds a Protocol Condition Inventory from a step-1 folder (pages.json, protocol.md, source.pdf, and
llamaparse.json when LlamaParse was used): one model request per logical section, each carrying the complete
protocol as a cached shared prefix with the section task last; then a per-section completeness review,
consolidation and programmatic quotation checks. Writes to <out> (default <step-1 folder>/conditions):
  plan.json                         every planned call, locally counted input tokens, estimated cost
  calls/                            every request's task and reply (reused by later runs)
  inventory.json, inventory.md      the consolidated inventory
  reports/usage.json                estimated and actual usage and cost, per call and in total
  reports/quotes.json, coverage.json, duplicates-conflicts.json, unresolved.json

--plan builds the sections and prints the estimate without calling the model.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from . import requests as rq
from .run import Run, Settings, StopRun

BACKEND = Path(__file__).resolve().parents[3]


def main(argv: list[str] | None = None, client=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.protocol_v3.conditions", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("step1", type=Path, help="folder written by python -m app.protocol_v3 <pdf> --pages-only")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--plan", action="store_true", help="build the sections and print the estimate; no model calls")
    parser.add_argument("--no-calls", action="store_true",
                        help="build the inventory and reports from saved replies only; never call the model")
    parser.add_argument("--model")
    parser.add_argument("--reasoning-effort", default="medium")
    parser.add_argument("--cache-ttl", choices=["30m", "12h"], default="12h")
    parser.add_argument("--parallel", type=int, default=4)
    parser.add_argument("--per-minute", type=int, default=10)
    parser.add_argument("--full-text-max-tokens", type=int, default=255_000)
    parser.add_argument("--allow-long-context", action="store_true")
    parser.add_argument("--no-target-copy", action="store_true")
    parser.add_argument("--max-section-tokens", type=int, default=8_000)
    parser.add_argument("--min-section-tokens", type=int, default=800)
    parser.add_argument("--instructions", choices=list(rq.VERSIONS), default=rq.INSTRUCTIONS_VERSION,
                        help="instructions version; ci-1 finishes a run started with it from its saved replies")
    parser.add_argument("--option", action="append", choices=sorted(rq.OPTIONS), default=[],
                        help="test switch, off by default: 'pathway' leaves out objectives, endpoints and logistics; "
                             "'summary' stops summary sections repeating the body (each needs a measured test run)")
    parser.add_argument("--cache-mode", choices=["explicit", "implicit"], default="explicit",
                        help="explicit: breakpoints after the shared blocks, tasks billed as ordinary input")
    args = parser.parse_args(argv)

    try:
        from dotenv import load_dotenv

        load_dotenv(BACKEND / ".env")
    except ImportError:
        pass
    import os

    model = args.model or os.getenv("PROTOCOL_V3_MODEL") or os.getenv("KIT_EXTRACTION_MODEL") or "gpt-6-sol"
    settings = Settings(model=model, reasoning_effort=args.reasoning_effort or None, cache_ttl=args.cache_ttl,
                        parallel=args.parallel, per_minute=args.per_minute, full_text_max_tokens=args.full_text_max_tokens,
                        allow_long_context=args.allow_long_context, target_copy=not args.no_target_copy,
                        max_section_tokens=args.max_section_tokens, min_section_tokens=args.min_section_tokens,
                        instructions=args.instructions, options=tuple(sorted(set(args.option))),
                        cache_mode=args.cache_mode)
    if client is None and not args.plan and not args.no_calls:
        from .client import ResponsesClient

        client = ResponsesClient(model=model, reasoning_effort=settings.reasoning_effort, cache_ttl=settings.cache_ttl,
                                 cache_mode=settings.cache_mode, on_status=lambda m: print(f"  {m}"))
    out = args.out or (args.step1 / "conditions")
    run = Run(args.step1, out, client, settings)
    run.no_calls = args.no_calls
    try:
        if args.plan:
            run.check_size()
            run.build_sections(allow_ai_outline=False)
            plan = run.plan()
            (out / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
            (out / "sections.json").write_text(json.dumps({"report": run.section_report,
                                                            "sections": [s.as_dict() for s in run.sections]},
                                                           ensure_ascii=False, indent=1), encoding="utf-8")
            t, c = plan["totals"], plan["cost"]
            print(f"Sections: {plan['sections']} (outline {run.section_report})")
            print(f"Planned calls: {t['calls']} + prewarm; prefix {plan['prefixTokens']:,} tokens ({plan['tokenCounter']})")
            print(f"Estimated tokens: cache write {t['cacheWriteTokens']:,}, cached {t['cachedTokens']:,}, "
                  f"uncached {t['uncachedTokens']:,}, output {t['outputTokens']:,} (reasoning not included)")
            if c:
                print(f"Estimated cost USD: total {c['total']} (write {c['cacheWrite']}, cached {c['cached']}, "
                      f"uncached {c['uncached']}, output {c['output']}); without caching {c['withoutCaching']}; "
                      f"if reasoning doubles output {c['outputIfReasoningDoublesIt']}")
            print(f"Wrote {out / 'plan.json'} and {out / 'sections.json'}")
            return 0
        result = run.execute()
    except StopRun as error:
        print(f"Stopped: {error}")
        return 2
    u, e = result["usage"], result["estimate"] or {}
    if not result["complete"]:
        print("INCOMPLETE RUN: these calls failed and their parts are missing (reports say so):")
        for failure in result["failedCalls"]:
            print(f"  {failure['key']}: {failure['error'][:300]}")
    print(f"Sections {result['sections']}; conditions {result['conditions']} (+{result['merged']} merged as duplicates); "
          f"added by review {result['reviewAdded']}; unresolved items {result['unresolved']}")
    print(f"Quotations: {result['quoteStates']}")
    print(f"ESTIMATED: {e.get('total')} USD (excluding reasoning tokens)")
    a = result["usageAllInvocations"]
    print(f"ACTUAL, every saved call: {a['calls']} calls, tokens {a['tokens']}, cost {a['cost']}, "
          f"cache hit rate {a['cacheHitRate']}, cache writes {a['cacheWrites']}"
          + (" (BELOW FLOOR)" if a["cacheHitRateBelowFloor"] else ""))
    print(f"This invocation: {u['calls']} new calls, {u['reusedSavedReplies']} saved replies reused, "
          f"cost {u['cost']['total']}")
    print(f"Wrote {result['out']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
