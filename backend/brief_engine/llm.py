"""Single entry point for every LLM call: structured output, retries,
prompt-cache-friendly ordering, usage/cost logging."""
from __future__ import annotations

import asyncio
import json
import os
import random
import time
from pathlib import Path
from typing import Type, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)

GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"


def provider(env=os.environ) -> str:
    """Which AI service writes the brief and template: BRIEF_LLM_PROVIDER (openai | gemini); unset = gemini when only
    GEMINI_API_KEY is set, else openai. Gemini is called through its OpenAI-compatible endpoint, same code path."""
    chosen = (env.get("BRIEF_LLM_PROVIDER") or "").strip().lower()
    if chosen in ("openai", "gemini"):
        return chosen
    return "gemini" if (env.get("GEMINI_API_KEY") or "").strip() and not (env.get("OPENAI_API_KEY") or "").strip() else "openai"


PROVIDER = provider()
_DEFAULTS = {"openai": ("gpt-6.2-sol", "gpt-6.1-terra"), "gemini": ("gemini-pro-latest", "gemini-flash-latest")}
# One strong model (skeleton, tables, merge, fix-up, narrative, template) and one cheap one (page sweep).
STRONG = os.getenv("MODEL_STRONG") or _DEFAULTS[PROVIDER][0]
CHEAP = os.getenv("MODEL_CHEAP") or _DEFAULTS[PROVIDER][1]
MAX_PARALLEL = int(os.getenv("MAX_PARALLEL", "15"))
# A non-streamed call returns nothing until it is done, so this is the limit for the WHOLE answer.
# Merge B is split in two calls to stay well under it (S-103: one 24k-token answer took 286 s).
TIMEOUT_S = float(os.getenv("LLM_TIMEOUT", "600"))
MAX_TIMEOUT_RETRIES = 1        # a call that timed out once will likely time out again: retry once, then fail

# USD per 1M tokens: (input, cached_input, output), OpenAI Standard tier, short context,
# from developers.openai.com/api/docs/pricing (checked 2026-12-03). Cache-write fees are not counted.
PRICES = {
    "gpt-6.2-astra": (8.00, 0.40, 40.00),
    "gpt-6.2-sol":   (2.00, 0.10, 10.00),
    "gpt-6.1-sol":   (2.00, 0.10, 10.00),
    "gpt-6.1-terra": (0.50, 0.025, 2.50),
    "gpt-6-luna":    (0.05, 0.005, 0.25),
}
# Gemini prices are not built in (they change by model and context size): set BRIEF_PRICES as JSON, e.g.
# {"gemini-pro-latest": [in, cached_in, out]} in USD per 1M tokens; without it Gemini calls log usd 0 ("not priced").
try:
    PRICES.update({k: tuple(v) for k, v in json.loads(os.getenv("BRIEF_PRICES") or "{}").items()})
except (ValueError, TypeError):
    pass

PROMPTS = Path(__file__).parent / "prompts"


def prompt(name: str) -> str:
    return (PROMPTS / f"{name}.md").read_text(encoding="utf-8")


class LLM:
    """Real client. Swap for FakeLLM in tests."""

    def __init__(self, run_dir: Path):
        from openai import AsyncOpenAI
        # max_retries=0: retries happen only in call() below (the SDK would otherwise retry each failure
        # 2 more times on its own, multiplying timeouts and cost)
        if PROVIDER == "gemini":
            key = (os.getenv("GEMINI_API_KEY") or "").strip()
            if not key:
                raise RuntimeError("invalid_api_key: GEMINI_API_KEY is not set (BRIEF_LLM_PROVIDER=gemini)")
            self.client = AsyncOpenAI(api_key=key, base_url=GEMINI_BASE_URL, timeout=TIMEOUT_S, max_retries=0)
        else:
            self.client = AsyncOpenAI(timeout=TIMEOUT_S, max_retries=0)
        self.json_mode: set[str] = set()    # answer types the service would not take as a schema: plain JSON instead
        self.run_dir = run_dir
        self.sem = asyncio.Semaphore(MAX_PARALLEL)

    async def call(self, *, stage: str, model: str, system: str, prefix: str,
                   payload: str, out: Type[T], retries: int = 4) -> T:
        # prefix (instructions + shared context) first -> identical across calls -> prompt cache hit
        messages = [{"role": "system", "content": system},
                    {"role": "user", "content": f"{prefix}\n\n{payload}" if prefix else payload}]
        async with self.sem:
            timeouts = 0
            for attempt in range(retries + 1):
                try:
                    t0 = time.time()
                    if out.__name__ in getattr(self, "json_mode", ()):
                        return await self._json_call(stage, model, messages, out, t0)
                    try:
                        resp = await self.client.chat.completions.parse(
                            model=model, messages=messages, response_format=out)
                    except Exception as e:  # noqa: BLE001
                        if PROVIDER == "gemini" and type(e).__name__ == "BadRequestError" and "key" not in str(e).lower():
                            # Gemini takes only part of JSON Schema: ask for plain JSON that follows the schema
                            # (given in the prompt) and validate it here with the same pydantic model.
                            self.__dict__.setdefault("json_mode", set()).add(out.__name__)
                            return await self._json_call(stage, model, messages, out, t0)
                        raise
                    self._log(stage, model, resp.usage, time.time() - t0)
                    msg = resp.choices[0].message
                    if getattr(msg, "refusal", None):
                        raise RuntimeError(f"{stage}: refusal: {msg.refusal}")
                    if msg.parsed is None:
                        raise ValueError(f"{stage}: the answer did not match the requested format")
                    return msg.parsed
                except Exception as e:  # rate limits / timeouts / transient 5xx
                    name = type(e).__name__
                    timeouts += "Timeout" in name
                    transient = any(k in name for k in ("RateLimit", "Timeout", "APIConnection", "InternalServer",
                                                        "ValidationError")) or isinstance(e, ValueError)
                    text = str(e)
                    if "insufficient_quota" in text or ("RESOURCE_EXHAUSTED" in text and "quota" in text.lower()
                                                        and "per day" in text.lower()):
                        transient = False                 # out of credits / daily quota: waiting never fixes it
                    if not transient or attempt == retries or timeouts > MAX_TIMEOUT_RETRIES:
                        raise
                    await asyncio.sleep(_wait(e, attempt))

    async def _json_call(self, stage: str, model: str, messages: list, out: Type[T], t0: float) -> T:
        schema = json.dumps(out.model_json_schema(), ensure_ascii=False)
        msgs = [{"role": "system", "content": messages[0]["content"] + "\n\nReply with one JSON object only, valid "
                 "against this JSON Schema (no markdown, no comments):\n" + schema}] + messages[1:]
        resp = await self.client.chat.completions.create(model=model, messages=msgs,
                                                         response_format={"type": "json_object"})
        self._log(stage, model, resp.usage, time.time() - t0)
        text = (resp.choices[0].message.content or "").strip()
        if text.startswith("```"):
            text = text.strip("`").split("\n", 1)[-1].rsplit("```", 1)[0]
        return out.model_validate_json(text)

    def _log(self, stage, model, usage, secs):
        if usage is None:
            usage = type("U", (), {"prompt_tokens": 0, "completion_tokens": 0})()
        cached = getattr(getattr(usage, "prompt_tokens_details", None), "cached_tokens", 0) or 0
        pin, pcache, pout = PRICES.get(model, (0, 0, 0))
        cost = ((usage.prompt_tokens - cached) * pin + cached * pcache
                + usage.completion_tokens * pout) / 1e6
        rec = {"stage": stage, "model": model, "in": usage.prompt_tokens, "cached": cached,
               "out": usage.completion_tokens, "usd": round(cost, 5), "secs": round(secs, 2)}
        with open(self.run_dir / "costs.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")


def _wait(e: Exception, attempt: int) -> float:
    """Seconds before the next try: the server's Retry-After when it sends one (rate limits), else backoff."""
    try:
        ra = float(e.response.headers.get("retry-after"))     # type: ignore[attr-defined]
        if ra >= 0:
            return min(60.0, ra + random.random())
    except (AttributeError, TypeError, ValueError):
        pass
    return min(60.0, 2 ** attempt + random.random())


def cost_summary(run_dir: Path) -> dict:
    p = run_dir / "costs.jsonl"
    if not p.exists():
        return {}
    by: dict = {}
    for line in p.read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        s = by.setdefault(r["stage"], {"calls": 0, "usd": 0.0, "in": 0, "out": 0})
        s["calls"] += 1; s["usd"] += r["usd"]; s["in"] += r["in"]; s["out"] += r["out"]
    by["TOTAL"] = {"calls": sum(v["calls"] for v in by.values()),
                   "usd": round(sum(v["usd"] for v in by.values()), 4)}
    return by
