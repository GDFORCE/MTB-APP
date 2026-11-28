"""python -m app.protocol_v3.rulegen <step-1 folder> --base <definition.json> [--inventory <inventory.json>] [options]
python -m app.protocol_v3.rulegen --check <definition.json>

Turns a Protocol Condition Inventory into dynamic inputs and executable rules on a base schema v3 definition
(its frame and activities are kept; its rules are regenerated): one model request per group of related
conditions, in order, then program checks over the whole definition and at most --max-rounds targeted
correction rounds (no calls when nothing is wrong). Writes to <out> (default <step-1 folder>/rulegen):
  definition.json            the v3 definition (frame + activities + generated inputs, activities and rules)
  inputs.json                every input a rule reads: type, who records it, when, requesting conditions
  traceability.json/.md      quotation -> condition -> input -> branch/action -> rule -> affected item
  reports/coverage.json, problems-initial.json, problems-final.json, corrections.json, unresolved.json,
          unsupported.json, schedule-reconciliation.json, usage.json (generation and correction apart)
  calls/                     every request's task and reply (reused by later runs)

--plan prints the estimate without calling the model; --no-calls rebuilds from saved replies only;
--check runs the program checks on an existing definition (no inventory needed, no calls).
"""

from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import sys

BACKEND = Path(__file__).resolve().parents[3]


def check_only(path: Path) -> int:
    from . import checks as rc

    doc = json.loads(path.read_text(encoding="utf-8"))
    problems = (rc.schema_problems(doc, {}) + rc.reference_problems(doc, {}) + rc.pending_problems(doc, {})
                + rc.type_problems(doc, {}) + rc.recordability_problems(doc, {}) + rc.trigger_problems(doc, {}))
    if not any(p.category in ("invalid_object", "invalid_reference") for p in problems):
        problems += rc.engine_problems(doc) + rc.record_problems(doc)
    counts = Counter(p.category for p in problems)
    print(f"{path}: {len(problems)} problems {dict(counts)}")
    for p in problems:
        print(f"  [{'critical' if p.critical else 'note'}] {p.category}: {p.object} - {p.message}")
    return 1 if any(p.critical for p in problems) else 0


def main(argv: list[str] | None = None, client=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.protocol_v3.rulegen", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("step1", type=Path, nargs="?", help="step-1 folder (protocol.md, pages.json)")
    parser.add_argument("--base", type=Path, help="schema v3 definition whose frame and activities are kept")
    parser.add_argument("--inventory", type=Path, help="default <step-1 folder>/conditions/inventory.json")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--check", type=Path, help="only run the program checks on this definition")
    parser.add_argument("--plan", action="store_true", help="print the estimate; no model calls")
    parser.add_argument("--no-calls", action="store_true", help="use saved replies only; never call the model")
    parser.add_argument("--model")
    parser.add_argument("--reasoning-effort", default="medium")
    parser.add_argument("--cache-ttl", choices=["30m", "12h"], default="12h")
    parser.add_argument("--per-minute", type=int, default=10)
    parser.add_argument("--group-target", type=int, default=15, help="conditions per group (a guideline)")
    parser.add_argument("--group-max", type=int, default=25)
    parser.add_argument("--max-rounds", type=int, default=2, help="correction rounds at most")
    args = parser.parse_args(argv)

    if args.check:
        return check_only(args.check)
    if not args.step1 or not args.base:
        parser.error("give the step-1 folder and --base (or --check <definition>)")

    try:
        from dotenv import load_dotenv

        load_dotenv(BACKEND / ".env")
    except ImportError:
        pass
    import os

    from .run import RuleGen, Settings

    model = args.model or os.getenv("PROTOCOL_V3_MODEL") or os.getenv("KIT_EXTRACTION_MODEL") or "gpt-6-sol"
    settings = Settings(model=model, reasoning_effort=args.reasoning_effort or None, cache_ttl=args.cache_ttl,
                        per_minute=args.per_minute, group_target=args.group_target, group_max=args.group_max,
                        max_rounds=args.max_rounds)
    if client is None and not args.plan and not args.no_calls:
        from ..conditions.client import ResponsesClient

        client = ResponsesClient(model=model, reasoning_effort=settings.reasoning_effort, cache_ttl=settings.cache_ttl,
                                 cache_mode="explicit", on_status=lambda m: print(f"  {m}"))
    inventory = args.inventory or (args.step1 / "conditions" / "inventory.json")
    out = args.out or (args.step1 / "rulegen")
    gen = RuleGen(args.step1, inventory, args.base, out, client, settings)
    if args.plan:
        plan = gen.plan()
        (out / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
        (out / "groups.json").write_text(json.dumps([g.as_dict() for g in gen.groups], ensure_ascii=False, indent=1),
                                         encoding="utf-8")
        t, c = plan["totals"], plan["cost"] or {}
        print(f"Groups: {plan['groups']} for {plan['conditions']} conditions, {plan['requirementIds']} requirement ids")
        print(f"Planned calls: {t['calls']} (corrections assumed for {plan['assumptions']['correctionShare']:.0%} of "
              f"groups) + prewarm; shared prefix {t['prefixTokens']:,} tokens ({plan['tokenCounter']})")
        print(f"Estimated tokens: cache write {t['cacheWriteTokens']:,}, cached {t['cachedTokens']:,}, "
              f"uncached {t['uncachedTokens']:,}, output {t['outputTokens']:,}, reasoning {t['reasoningTokens']:,}")
        print(f"Estimated cost USD: generation {c.get('generation')}, corrections {c.get('corrections')}, "
              f"total {c.get('total')} ({c.get('includes')})")
        print(f"Wrote {out / 'plan.json'} and {out / 'groups.json'}")
        return 0
    gen.no_calls = args.no_calls
    from .run import InventoryIncomplete

    try:
        result = gen.execute()
    except InventoryIncomplete as error:
        print(f"Stopped before any call: {error}")
        return 2
    if result["failedCalls"]:
        print("INCOMPLETE RUN: these calls failed (their requirements are reported as missing):")
        for failure in result["failedCalls"]:
            print(f"  {failure['key']}: {failure['error'][:300]}")
    print(f"Groups {result['groups']}; requirement statuses {result['statuses']}")
    print(f"Problems: {result['initialProblems']} after generation; {result['remainingCritical']} critical left after "
          f"{result['rounds']} correction round(s); requirements disposed unresolved {result['unresolvedRequirements']}, "
          f"unsupported {result['unsupportedRequirements']}; approvable: {result['approvable']}")
    u = result["usage"]
    print(f"ESTIMATED: {(result['estimate'] or {}).get('total')} USD")
    print(f"This invocation: {u['calls']} new calls, {u['reusedSavedReplies']} saved replies reused, cost {u['cost']['total']} USD (by stage: "
          f"{ {k: v['cost'] for k, v in u['byStage'].items()} })")
    print(f"Wrote {result['out']}")
    return 0 if result["approvable"] else 1


if __name__ == "__main__":
    sys.exit(main())
