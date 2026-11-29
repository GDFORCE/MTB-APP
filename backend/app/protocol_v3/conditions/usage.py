"""Token usage and cost per call, from the provider's reported usage and the price table.

Nothing is guessed: a usage field the provider did not report stays None, and a model missing from the
price table gets cost None ("unknown")."""

from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
from typing import Any

PRICES_PATH = Path(__file__).with_name("prices.json")


@lru_cache(maxsize=1)
def prices() -> dict[str, Any]:
    return json.loads(PRICES_PATH.read_text(encoding="utf-8"))


def normalize(raw: dict[str, Any] | None) -> dict[str, Any]:
    """The provider's usage object -> flat counts (None where not reported)."""
    raw = raw or {}
    details = raw.get("input_tokens_details") or raw.get("prompt_tokens_details") or {}
    out_details = raw.get("output_tokens_details") or raw.get("completion_tokens_details") or {}
    input_tokens = raw.get("input_tokens", raw.get("prompt_tokens"))
    cached = details.get("cached_tokens")
    write = details.get("cache_write_tokens")
    out: dict[str, Any] = {
        "input": input_tokens, "cached": cached, "cacheWrite": write,
        "output": raw.get("output_tokens", raw.get("completion_tokens")),
        "reasoning": out_details.get("reasoning_tokens"),
    }
    if isinstance(input_tokens, int):
        out["uncached"] = input_tokens - (cached or 0) - (write or 0)
    else:
        out["uncached"] = None
    return out


def cost(model: str, counts: dict[str, Any], cache_ttl: str, table: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """USD cost of one call, or None when the model is not in the price table or a count is missing."""
    table = table or prices()
    rates_by_tier = (table.get("models") or {}).get(model)
    if not rates_by_tier or not isinstance(counts.get("input"), int) or not isinstance(counts.get("output"), int):
        return None
    long_tier = counts["input"] > rates_by_tier["long_context_above"]
    rates = rates_by_tier["long" if long_tier else "standard"]
    write_rate = rates["cache_write_12h" if cache_ttl == "12h" else "cache_write_30m"]
    parts = {
        "uncached": (counts["uncached"] or 0) * rates["input"] / 1e6,
        "cached": (counts["cached"] or 0) * rates["cached_input"] / 1e6,
        "cacheWrite": (counts["cacheWrite"] or 0) * write_rate / 1e6,
        "output": counts["output"] * rates["output"] / 1e6,  # reasoning tokens are part of output
    }
    parts = {k: round(v, 6) for k, v in parts.items()}
    return {**parts, "total": round(sum(parts.values()), 6), "longContext": long_tier}


def summarize(records: list[dict[str, Any]], hit_rate_floor: float) -> dict[str, Any]:
    """Totals over the calls actually made in this run (reused saved replies are counted separately)."""
    made = [r for r in records if not r.get("reused")]
    keys = ("input", "cached", "uncached", "cacheWrite", "output", "reasoning")
    totals = {k: sum(r["usage"].get(k) or 0 for r in made) for k in keys}
    not_reported = {k: sum(1 for r in made if r["usage"].get(k) is None) for k in keys}
    costs = [r.get("cost") for r in made]
    known = [c for c in costs if c]
    by_stage: dict[str, dict[str, Any]] = {}
    for r in made:
        stage = by_stage.setdefault(r["stage"], {"calls": 0, **{k: 0 for k in keys}, "cost": 0.0})
        stage["calls"] += 1
        for k in keys:
            stage[k] += r["usage"].get(k) or 0
        stage["cost"] = round(stage["cost"] + ((r.get("cost") or {}).get("total") or 0), 6)
    after_first = [r for r in made if r["stage"] != "prewarm" and isinstance(r["usage"].get("input"), int)]
    hit_input = sum(r["usage"]["input"] for r in after_first)
    hit_cached = sum(r["usage"].get("cached") or 0 for r in after_first)
    hit_rate = round(hit_cached / hit_input, 4) if hit_input else None
    return {
        "calls": len(made), "reusedSavedReplies": len(records) - len(made), "tokens": totals,
        "fieldsNotReported": {k: v for k, v in not_reported.items() if v},
        "cost": {
            "total": round(sum(c["total"] for c in known), 6) if known else None,
            "uncached": round(sum(c["uncached"] for c in known), 6),
            "cached": round(sum(c["cached"] for c in known), 6),
            "cacheWrite": round(sum(c["cacheWrite"] for c in known), 6),
            "output": round(sum(c["output"] for c in known), 6),
            "callsWithUnknownCost": len(costs) - len(known),
        },
        "cacheWrites": sum(1 for r in made if (r["usage"].get("cacheWrite") or 0) > 0),
        "cacheHitRate": hit_rate,
        "cacheHitRateBelowFloor": hit_rate is not None and hit_rate < hit_rate_floor,
        "longContextCalls": sum(1 for r in made if (r.get("cost") or {}).get("longContext")),
        "byStage": by_stage,
    }
