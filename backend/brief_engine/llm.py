"""Single entry point for every LLM call: structured output, retries,
prompt-cache-friendly ordering, usage/cost logging."""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import random
import time
from pathlib import Path
from typing import Type, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)

# AI service (2026-12-10, owner: the app uses Claude): BRIEF_LLM_PROVIDER=anthropic (Claude) or openai (default when
# unset, the earlier setup). One strong model (skeleton, tables, merge, fix-up, narrative, template) and one cheap one
# (page sweep); MODEL_STRONG / MODEL_CHEAP override the defaults of the chosen provider.
PROVIDER = (os.getenv("BRIEF_LLM_PROVIDER") or "openai").strip().lower()
if PROVIDER not in ("openai", "anthropic"):
    raise ValueError(f"BRIEF_LLM_PROVIDER must be openai or anthropic, not {PROVIDER!r}")
_DEFAULTS = {"openai": ("gpt-6.2-sol", "gpt-6.1-terra"), "anthropic": ("claude-opus-5-5", "claude-sonnet-5-5")}
STRONG = os.getenv("MODEL_STRONG") or _DEFAULTS[PROVIDER][0]
CHEAP = os.getenv("MODEL_CHEAP") or _DEFAULTS[PROVIDER][1]
# Claude only: how hard the model thinks (low|medium|high|xhigh|max; Claude Opus 5.5 defaults to medium, so it is
# set explicitly), the model a declined request is re-run on ("" = none), and the longest answer (streamed).
EFFORT = (os.getenv("BRIEF_EFFORT") or "high").strip()
FALLBACK = os.getenv("MODEL_FALLBACK", "claude-opus-4-8").strip()
MAX_OUT = int(os.getenv("BRIEF_MAX_OUTPUT_TOKENS", "64000"))
# 15 until 2026-12-22. T5's 50 sweep calls total ~460k tokens, inside the 1M tokens/minute of OpenAI's lowest paid tier.
MAX_PARALLEL = int(os.getenv("MAX_PARALLEL", "30"))
RATE_LIMIT_RETRIES = 10        # "too many tokens this minute" only needs waiting: counted apart from real failures
# A non-streamed call returns nothing until it is done, so this is the limit for the WHOLE answer.
# Merge B is split in two calls to stay well under it (S-103: one 24k-token answer took 286 s).
TIMEOUT_S = float(os.getenv("LLM_TIMEOUT", "600"))
# Stages whose one answer can be long (the single-call merge writes the whole coder brief): streamed on OpenAI too
# (Claude is always streamed), with this limit on the whole stream instead of TIMEOUT_S.
STREAM_STAGES = {"merge_single", "single_repair", "single_apply", "parallel_review", "part_timing",
                 "part_decisions", "part_paths", "part_activities",
                 # 2026-12-22: schedule.py (20k+ tokens) and the skeleton calls (T5 ran past 600 s) are long too
                 "template", "skeleton", "skeleton_details", "skeleton_logic", "skeleton_inputs"}
STREAM_TIMEOUT_S = float(os.getenv("BRIEF_STREAM_TIMEOUT", "1800"))
MAX_TIMEOUT_RETRIES = 1        # a call that timed out once will likely time out again: retry once, then fail

# USD per 1M tokens: (input, cached_input, output). OpenAI Standard tier, short context, from
# developers.openai.com/api/docs/pricing (checked 2026-12-11); a cache write is counted at 1.25 x input (30 min lifetime). Claude:
# Anthropic API list prices (2026-12-10); a Claude cache write is counted at 1.25 x input.
PRICES = {
    "gpt-6.2-astra": (8.00, 0.40, 40.00),
    "gpt-6.2-sol":   (2.00, 0.10, 10.00),
    "gpt-6.1-sol":   (2.00, 0.10, 10.00),
    "gpt-6.1-terra": (1.00, 0.05, 5.00),      # Standard (was the Flex price until 2026-12-11)
    "gpt-6-luna":    (0.05, 0.005, 0.25),
    "claude-opus-5-5":   (4.00, 0.20, 20.00),
    "claude-sonnet-5-5": (2.00, 0.10, 10.00),
    "claude-haiku-5-5":  (0.10, 0.01, 0.50),
    "claude-opus-4-8":   (5.00, 0.50, 25.00),
}
# Prices for other models: set BRIEF_PRICES as JSON {"model": [in, cached_in, out]} in USD per 1M tokens.
try:
    PRICES.update({k: tuple(v) for k, v in json.loads(os.getenv("BRIEF_PRICES") or "{}").items()})
except (ValueError, TypeError):
    pass

PROMPTS = Path(__file__).parent / "prompts"


def prompt(name: str) -> str:
    return (PROMPTS / f"{name}.md").read_text(encoding="utf-8")


class LLM:
    """Real client. Swap for FakeLLM in tests."""

    provider = PROVIDER

    def __init__(self, run_dir: Path):
        # max_retries=0: retries happen only in call() below (the SDK would otherwise retry each failure
        # 2 more times on its own, multiplying timeouts and cost)
        if self.provider == "anthropic":
            from anthropic import AsyncAnthropic
            self.client = AsyncAnthropic(timeout=TIMEOUT_S, max_retries=0)
        else:
            from openai import AsyncOpenAI
            self.client = AsyncOpenAI(timeout=TIMEOUT_S, max_retries=0)
        self.run_dir = run_dir
        self.sem = asyncio.Semaphore(MAX_PARALLEL)

    async def call(self, *, stage: str, model: str, system: str, prefix: str,
                   payload: str, out: Type[T], retries: int = 4) -> T:
        # prefix (instructions + shared context) first -> identical across calls -> prompt cache hit. The first call
        # with a new shared part goes alone and the others wait for it (2026-12-11): calls sent together all miss the
        # cache and each pays a cache write (1.25 x input), which made parallel stages dearer than no cache at all.
        key = hashlib.sha256(f"{model}\0{system}\0{prefix}".encode()).hexdigest()
        warm = self._warm.get(key) if hasattr(self, "_warm") else None
        if warm is None:
            if not hasattr(self, "_warm"):
                self._warm = {}
            self._warm[key] = asyncio.Event()
            try:
                return await self._call(stage, model, system, prefix, payload, out, retries)
            finally:
                self._warm[key].set()
        await warm.wait()
        return await self._call(stage, model, system, prefix, payload, out, retries)

    async def _call(self, stage, model, system, prefix, payload, out, retries):
        async with self.sem:
            timeouts = attempt = limited = 0
            while True:
                t0 = time.time()
                try:
                    if self.provider == "anthropic":
                        return await self._claude(stage, model, system, prefix, payload, out, t0)
                    return await self._openai(stage, model, system, prefix, payload, out, t0)
                except Exception as e:  # rate limits / timeouts / transient 5xx
                    name = type(e).__name__
                    timeouts += "Timeout" in name
                    transient = any(k in name for k in ("RateLimit", "Timeout", "APIConnection", "InternalServer",
                                                        "Overloaded", "ServiceUnavailable", "ValidationError")) \
                        or isinstance(e, ValueError)
                    text = str(e)
                    if "insufficient_quota" in text or "credit balance is too low" in text:
                        transient = False                 # out of credits: waiting never fixes it
                    rate_limited = transient and "RateLimit" in name
                    give_up = (not transient or timeouts > MAX_TIMEOUT_RETRIES
                               or (limited >= RATE_LIMIT_RETRIES if rate_limited else attempt >= retries))
                    wait = 0.0 if give_up else _wait(e, limited if rate_limited else attempt)
                    self._log_failure(stage, model, e, time.time() - t0, wait, give_up)
                    if give_up:
                        raise
                    if rate_limited:
                        limited += 1
                    else:
                        attempt += 1
                    await asyncio.sleep(wait)

    def _log_failure(self, stage, model, e, secs, wait, gave_up):
        """Every failed attempt goes to failed_calls.jsonl (2026-12-22): T5 lost ~50 s before one answer and nothing
        showed why. Kept apart from costs.jsonl, whose lines are paid answers. Never hides the real error."""
        rec = {"at": round(time.time(), 1), "stage": stage, "model": model, "error": type(e).__name__,
               "message": str(e)[:300], "secs": round(secs, 2), "wait": round(wait, 2), "gave_up": gave_up}
        try:
            with open(self.run_dir / "failed_calls.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        except OSError:
            pass

    # OpenAI prompt cache (2026-12-11). On GPT-5.6 and later the cache is looked up at message boundaries / explicit
    # breakpoints only: the brief used to send prefix + task as ONE message, so the boundary fell after the varying
    # task and nothing was ever reused (CG03: 0 cached tokens in 36 calls, 25 of them sharing a 32k-token prefix).
    # Now the instructions + shared prefix end in an explicit breakpoint (Responses API, provider guide read
    # 2026-12-11) and the task is a separate message. A provider that rejects the cache options steps down:
    # explicit -> implicit (still separate messages) -> no options, and the step-down is kept for the run.
    cache_mode = os.getenv("BRIEF_OPENAI_CACHE", "explicit").strip().lower()
    CACHE_TTL = "30m"

    def _openai_input(self, system: str, prefix: str, payload: str) -> tuple[list, dict]:
        mark = {"prompt_cache_breakpoint": {"mode": "explicit"}} if self.cache_mode == "explicit" else {}
        shared = [{"role": "system", "content": [{"type": "input_text", "text": system}]}]
        if prefix:
            shared.append({"role": "user", "content": [{"type": "input_text", "text": prefix}]})
        shared[-1]["content"][0].update(mark)          # the breakpoint closes the part every call of the stage shares
        extra = ({"prompt_cache_options": {"mode": "explicit", "ttl": self.CACHE_TTL}} if self.cache_mode == "explicit"
                 else {})
        return shared + [{"role": "user", "content": [{"type": "input_text", "text": payload}]}], extra

    async def _openai(self, stage, model, system, prefix, payload, out, t0):
        while True:
            items, extra = self._openai_input(system, prefix, payload)
            try:
                if stage in STREAM_STAGES or stage.startswith("part_"):      # a long answer: streamed, so no request time limit cuts it off
                    async def streamed():
                        async with self.client.responses.stream(model=model, input=items, text_format=out, store=False,
                                                                extra_body=extra or None,
                                                                timeout=STREAM_TIMEOUT_S) as stream:
                            return await stream.get_final_response()
                    # the client's timeout only limits the silence between two pieces; this limits the whole answer
                    resp = await asyncio.wait_for(streamed(), STREAM_TIMEOUT_S)
                else:
                    resp = await self.client.responses.parse(model=model, input=items, text_format=out, store=False,
                                                             extra_body=extra or None)
                break
            except Exception as e:  # noqa: BLE001
                if "BadRequest" in type(e).__name__ and "prompt_cache" in str(e).lower() and self.cache_mode != "none":
                    type(self).cache_mode = self.cache_mode = "implicit" if self.cache_mode == "explicit" else "none"
                    continue
                raise
        self._log(stage, model, resp.usage, time.time() - t0)
        for item in getattr(resp, "output", None) or []:
            for part in getattr(item, "content", None) or []:
                if getattr(part, "type", None) == "refusal":
                    raise RuntimeError(f"{stage}: refusal: {getattr(part, 'refusal', '')}")
        if getattr(resp, "status", "completed") == "incomplete":
            why = getattr(getattr(resp, "incomplete_details", None), "reason", None)
            raise RuntimeError(f"{stage}: the answer was cut off ({why})")
        if resp.output_parsed is None:
            raise ValueError(f"{stage}: the answer did not match the requested format")
        return resp.output_parsed

    async def _claude(self, stage, model, system, prefix, payload, out, t0):
        """One Claude call: system prompt, then the shared prefix (cached: identical across the run's calls) and the
        payload; the reply is constrained to `out`'s JSON schema and validated with pydantic. Streamed so a long
        answer (merge, template) never hits a request timeout. A declined request (stop_reason refusal) is re-run once
        on MODEL_FALLBACK; a cut-off answer (max_tokens) is an error and never used."""
        from anthropic import transform_schema
        content = ([{"type": "text", "text": prefix, "cache_control": {"type": "ephemeral"}}] if prefix else []) \
            + [{"type": "text", "text": payload or "(no payload)"}]
        # the schema is sent as a plain format (not output_format=) so the stop reason is read BEFORE the answer is
        # parsed: a refusal or a cut-off answer must not be mistaken for a format error and paid for again
        config = {"effort": EFFORT, "format": {"type": "json_schema", "schema": transform_schema(out)}}
        for use in [model] + ([FALLBACK] if FALLBACK and FALLBACK != model else []):
            async with self.client.messages.stream(
                    model=use, max_tokens=MAX_OUT, system=system,
                    messages=[{"role": "user", "content": content}], output_config=config) as stream:
                msg = await stream.get_final_message()
            self._log_claude(stage, use, msg.usage, time.time() - t0)
            if msg.stop_reason == "refusal":
                why = getattr(getattr(msg, "stop_details", None), "category", None)
                if use == model and FALLBACK and FALLBACK != model:
                    continue
                raise RuntimeError(f"{stage}: refusal by {use} ({why})")
            if msg.stop_reason == "max_tokens":
                raise RuntimeError(f"{stage}: the answer was cut off at {MAX_OUT} tokens (BRIEF_MAX_OUTPUT_TOKENS)")
            text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
            if not text.strip():
                raise ValueError(f"{stage}: the answer did not match the requested format")
            return out.model_validate_json(text)          # pydantic ValidationError -> retried like a format error
        raise RuntimeError(f"{stage}: no model answered")

    def _log_claude(self, stage, model, usage, secs):
        read = getattr(usage, "cache_read_input_tokens", 0) or 0
        write = getattr(usage, "cache_creation_input_tokens", 0) or 0
        fresh = usage.input_tokens or 0
        pin, pcache, pout = PRICES.get(model, (0, 0, 0))
        cost = (fresh * pin + write * pin * 1.25 + read * pcache + (usage.output_tokens or 0) * pout) / 1e6
        rec = {"stage": stage, "model": model, "in": fresh + read + write, "cached": read, "cache_write": write,
               "out": usage.output_tokens or 0, "usd": round(cost, 5), "secs": round(secs, 2)}
        with open(self.run_dir / "costs.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")

    def _log(self, stage, model, usage, secs):
        """Responses API usage: input_tokens includes cached reads and cache writes; a write is billed at 1.25 x input
        (30 min lifetime, GPT-5.6+), a read at the cached price."""
        details = getattr(usage, "input_tokens_details", None)
        total = getattr(usage, "input_tokens", 0) or 0
        read = getattr(details, "cached_tokens", 0) or 0
        write = getattr(details, "cache_write_tokens", 0) or 0
        if write == 0 and isinstance(getattr(details, "model_extra", None), dict):
            write = details.model_extra.get("cache_write_tokens") or 0
        outn = getattr(usage, "output_tokens", 0) or 0
        pin, pcache, pout = PRICES.get(model, (0, 0, 0))
        cost = ((total - read - write) * pin + write * pin * 1.25 + read * pcache + outn * pout) / 1e6
        rec = {"stage": stage, "model": model, "in": total, "cached": read, "cache_write": write,
               "out": outn, "usd": round(cost, 5), "secs": round(secs, 2), "cache_mode": self.cache_mode}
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
