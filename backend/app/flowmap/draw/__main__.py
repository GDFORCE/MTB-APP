"""python -m app.flowmap.draw <step-1 folder> [--inventory <inventory.json>] [--out <dir>] [options]

Draws the protocol's flow map from its Condition Inventory:
1. one frame request;
2. one request per group of conditions;
3. independent tests for code tools;
4. the checker;
5. at most --max-rounds correction rounds.

It writes to <out> (default <step-1 folder>/flowmap):
- map.json: the flow map;
- traceability.json/.md: requirement id → the map items that carry it, or its disposition;
- report.md and reports/proof.json: the proof numbers;
- reports/problems-initial.json, problems-final.json, corrections.json, groups.json, merge-log.json, usage.json;
- calls/: every request's task and reply, reused by later runs.

Options:
- --plan prints the estimate without calling the model;
- --no-calls rebuilds from saved replies only;
- --participants <dir> checks test participants: each *.json is {name, record, asOf, site?, study?, expect:
  {occurrence key: {field: value}}}.

No paid call is made with --plan or --no-calls. A live run needs a finished inventory and an API key with credit.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

BACKEND = Path(__file__).resolve().parents[3]


def main(argv: list[str] | None = None, client=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.flowmap.draw", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("step1", type=Path, help="step-1 folder (protocol.md)")
    parser.add_argument("--inventory", type=Path, help="default <step-1 folder>/conditions/inventory.json")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--plan", action="store_true", help="print the estimate; no model calls")
    parser.add_argument("--no-calls", action="store_true", help="use saved replies only; never call the model")
    parser.add_argument("--participants", type=Path, help="folder of test participants with expected dates")
    parser.add_argument("--model")
    parser.add_argument("--reasoning-effort", default="medium")
    parser.add_argument("--cache-ttl", choices=["30m", "12h"], default="12h")
    parser.add_argument("--per-minute", type=int, default=10)
    parser.add_argument("--group-target", type=int, default=15)
    parser.add_argument("--group-max", type=int, default=25)
    parser.add_argument("--max-rounds", type=int, default=2)
    args = parser.parse_args(argv)

    try:
        from dotenv import load_dotenv

        load_dotenv(BACKEND / ".env")
    except ImportError:
        pass
    from .run import Drawer, InventoryIncomplete, Settings

    model = args.model or os.getenv("PROTOCOL_V3_MODEL") or os.getenv("KIT_EXTRACTION_MODEL") or "gpt-6-sol"
    settings = Settings(model=model, reasoning_effort=args.reasoning_effort or None, cache_ttl=args.cache_ttl,
                        per_minute=args.per_minute, group_target=args.group_target, group_max=args.group_max,
                        max_rounds=args.max_rounds)
    if client is None and not args.plan and not args.no_calls:
        from ...protocol_v3.conditions.client import ResponsesClient

        client = ResponsesClient(model=model, reasoning_effort=settings.reasoning_effort, cache_ttl=settings.cache_ttl,
                                 cache_mode="explicit", on_status=lambda m: print(f"  {m}"))
    inventory = args.inventory or (args.step1 / "conditions" / "inventory.json")
    out = args.out or (args.step1 / "flowmap")
    drawer = Drawer(args.step1, inventory, out, client, settings, participants=args.participants)
    if args.plan:
        plan = drawer.plan()
        (out / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
        t, c = plan["totals"], plan["cost"] or {}
        print(f"Groups: {plan['groups']} for {plan['conditions']} conditions, {plan['requirementIds']} requirement ids")
        print(f"Planned calls: {t['calls']} + prewarm; shared prefix {t['prefixTokens']:,} tokens ({plan['tokenCounter']})")
        print(f"Estimated tokens: cache write {t['cacheWriteTokens']:,}, cached {t['cachedTokens']:,}, uncached "
              f"{t['uncachedTokens']:,}, output {t['outputTokens']:,}, reasoning {t['reasoningTokens']:,}")
        print(f"Estimated cost USD: {c.get('total')} ({c.get('includes')})")
        print(f"Wrote {out / 'plan.json'}")
        return 0
    drawer.no_calls = args.no_calls
    try:
        result = drawer.execute()
    except InventoryIncomplete as error:
        print(f"Stopped before any call: {error}")
        return 2
    for failure in result["failedCalls"]:
        print(f"  failed: {failure['key']}: {failure['error'][:300]}")
    print(f"Proof: {json.dumps(result['proof'])}")
    print(f"Blocking problems left: {result['remainingBlocking']} after {result['rounds']} round(s); "
          f"approvable: {result['approvable']}")
    print(f"Wrote {result['out']}")
    return 0 if result["approvable"] else 1


if __name__ == "__main__":
    sys.exit(main())
