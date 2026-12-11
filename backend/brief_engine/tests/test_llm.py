"""Retry policy of llm.LLM.call, with a fake client (no network, no key)."""
import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import llm  # noqa: E402
from schema import Narrative  # noqa: E402


class APITimeoutError(Exception): ...
class RateLimitError(Exception): ...


@pytest.fixture(autouse=True)
def openai_provider(monkeypatch):
    monkeypatch.setattr(llm.LLM, "provider", "openai")


def _llm(tmp_path, errors):
    """LLM whose client raises the given errors in order, then succeeds."""
    seen = []

    async def parse(**kw):
        seen.append(kw)
        if errors:
            raise errors.pop(0)
        return _reply()

    x = llm.LLM.__new__(llm.LLM)
    x.client = SimpleNamespace(responses=SimpleNamespace(parse=parse))
    x.run_dir, x.sem = tmp_path, asyncio.Semaphore(1)
    return x, seen


def _reply(read=0, write=0, total=10):
    usage = SimpleNamespace(input_tokens=total, output_tokens=5,
                            input_tokens_details=SimpleNamespace(cached_tokens=read, cache_write_tokens=write))
    return SimpleNamespace(usage=usage, output=[], status="completed", output_parsed=Narrative(markdown="ok"))


def _call(x):
    return asyncio.run(x.call(stage="t", model="m", system="s", prefix="p", payload="q", out=Narrative))


def test_timeout_retried_once_then_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "_wait", lambda e, a: 0)
    x, seen = _llm(tmp_path, [APITimeoutError(), APITimeoutError(), APITimeoutError()])
    try:
        _call(x)
        raise AssertionError("should have failed")
    except APITimeoutError:
        pass
    assert len(seen) == 2                      # 1 try + 1 retry, not 5 (or 15 with the SDK's own retries)


def test_rate_limit_retried_and_succeeds(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "_wait", lambda e, a: 0)
    x, seen = _llm(tmp_path, [RateLimitError(), RateLimitError(), APITimeoutError()])
    assert _call(x).markdown == "ok" and len(seen) == 4


def test_wait_uses_retry_after():
    e = SimpleNamespace(response=SimpleNamespace(headers={"retry-after": "7"}))
    assert 7 <= llm._wait(e, 0) < 8
    assert llm._wait(ValueError(), 2) < 5


def test_client_has_no_hidden_retries(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    c = llm.LLM(Path(".")).client
    assert c.max_retries == 0 and c.timeout == llm.TIMEOUT_S


class BadRequestError(Exception): ...


def test_shared_part_ends_in_a_breakpoint_and_task_is_its_own_message(tmp_path, monkeypatch):
    """CG03 (2026-12-10): prefix and task in ONE message -> 0 cached tokens in 36 calls. The cache can only reuse
    what ends at a boundary, so the shared part carries the explicit breakpoint and the task comes after it."""
    monkeypatch.setattr(llm.LLM, "cache_mode", "explicit")
    x, seen = _llm(tmp_path, [])
    _call(x)
    kw = seen[0]
    assert kw["extra_body"] == {"prompt_cache_options": {"mode": "explicit", "ttl": "30m"}}
    system, prefix, task = kw["input"]
    assert system["role"] == "system" and "prompt_cache_breakpoint" not in system["content"][0]
    assert prefix["content"][0] == {"type": "input_text", "text": "p", "prompt_cache_breakpoint": {"mode": "explicit"}}
    assert task["content"] == [{"type": "input_text", "text": "q"}]
    assert kw["store"] is False and kw["text_format"] is Narrative


def test_rejected_cache_options_step_down(tmp_path, monkeypatch):
    monkeypatch.setattr(llm.LLM, "cache_mode", "explicit")
    x, seen = _llm(tmp_path, [BadRequestError("unknown parameter prompt_cache_options")])
    assert _call(x).markdown == "ok"
    assert seen[0]["extra_body"] and seen[1]["extra_body"] is None
    assert "prompt_cache_breakpoint" not in seen[1]["input"][1]["content"][0]
    assert len(seen[1]["input"]) == 3                        # still separate messages (implicit caching)


def test_cost_counts_reads_and_writes(tmp_path, monkeypatch):
    x, _ = _llm(tmp_path, [])
    monkeypatch.setitem(llm.PRICES, "m", (2.0, 0.1, 10.0))
    x._log("t", "m", _reply(read=600, write=300, total=1000).usage, 1.0)
    rec = __import__("json").loads((tmp_path / "costs.jsonl").read_text().splitlines()[-1])
    assert rec["cached"] == 600 and rec["cache_write"] == 300
    assert abs(rec["usd"] - (100 * 2.0 + 300 * 2.5 + 600 * 0.1 + 5 * 10.0) / 1e6) < 1e-9


def test_first_call_with_a_shared_part_goes_alone(tmp_path):
    """Calls sent together all miss the cache and each pays a write: the others wait for the first."""
    order = []

    async def parse(**kw):
        task = kw["input"][-1]["content"][0]["text"]
        order.append(("start", task))
        await asyncio.sleep(0.05 if task == "a" else 0)
        order.append(("end", task))
        return _reply()

    x = llm.LLM.__new__(llm.LLM)
    x.client = SimpleNamespace(responses=SimpleNamespace(parse=parse))
    x.run_dir, x.sem = tmp_path, asyncio.Semaphore(5)

    async def both():
        return await asyncio.gather(*(x.call(stage="t", model="m", system="s", prefix="p", payload=t, out=Narrative)
                                      for t in ("a", "b", "c")))
    asyncio.run(both())
    assert order[:2] == [("start", "a"), ("end", "a")]


def test_real_sdk_sends_the_cache_fields(tmp_path, monkeypatch):
    """The real openai SDK (no network: httpx mock) passes the breakpoint and cache options through unchanged and
    reads the parsed answer and the cache counts back."""
    import json as _json

    import httpx
    from openai import AsyncOpenAI

    monkeypatch.setattr(llm.LLM, "cache_mode", "explicit")
    sent = []

    def handler(request):
        sent.append(_json.loads(request.content))
        return httpx.Response(200, json={
            "id": "resp_1", "object": "response", "created_at": 0, "status": "completed", "model": "m",
            "output": [{"type": "message", "id": "msg_1", "role": "assistant", "status": "completed",
                        "content": [{"type": "output_text", "text": '{"markdown": "ok"}', "annotations": []}]}],
            "parallel_tool_calls": False, "tool_choice": "auto", "tools": [],
            "usage": {"input_tokens": 1000, "output_tokens": 5, "total_tokens": 1005,
                      "input_tokens_details": {"cached_tokens": 900, "cache_write_tokens": 0},
                      "output_tokens_details": {"reasoning_tokens": 0}}})

    x = llm.LLM.__new__(llm.LLM)
    x.client = AsyncOpenAI(api_key="sk-test", max_retries=0,
                           http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    x.run_dir, x.sem = tmp_path, asyncio.Semaphore(1)
    assert _call(x).markdown == "ok"
    body = sent[0]
    assert body["prompt_cache_options"] == {"mode": "explicit", "ttl": "30m"} and body["store"] is False
    assert body["input"][1]["content"][0]["prompt_cache_breakpoint"] == {"mode": "explicit"}
    assert body["text"]["format"]["type"] == "json_schema"
    rec = _json.loads((tmp_path / "costs.jsonl").read_text().splitlines()[-1])
    assert rec["cached"] == 900
