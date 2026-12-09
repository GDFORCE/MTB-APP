"""Retry policy of llm.LLM.call, with a fake client (no network, no key)."""
import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import llm  # noqa: E402
from schema import Narrative  # noqa: E402


class APITimeoutError(Exception): ...
class RateLimitError(Exception): ...


def _llm(tmp_path, errors):
    """LLM whose client raises the given errors in order, then succeeds."""
    seen = []

    async def parse(**kw):
        seen.append(1)
        if errors:
            raise errors.pop(0)
        usage = SimpleNamespace(prompt_tokens=10, completion_tokens=5, prompt_tokens_details=None)
        msg = SimpleNamespace(refusal=None, parsed=Narrative(markdown="ok"))
        return SimpleNamespace(usage=usage, choices=[SimpleNamespace(message=msg)])

    x = llm.LLM.__new__(llm.LLM)
    x.client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(parse=parse)))
    x.run_dir, x.sem = tmp_path, asyncio.Semaphore(1)
    return x, seen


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


def test_provider_choice():
    assert llm.provider({"BRIEF_LLM_PROVIDER": "gemini"}) == "gemini"
    assert llm.provider({"GEMINI_API_KEY": "g"}) == "gemini"                       # only a Gemini key
    assert llm.provider({"GEMINI_API_KEY": "g", "OPENAI_API_KEY": "o"}) == "openai"
    assert llm.provider({"BRIEF_LLM_PROVIDER": "openai", "GEMINI_API_KEY": "g"}) == "openai"


def test_schema_refused_falls_back_to_plain_json(tmp_path, monkeypatch):
    """Gemini accepts only part of JSON Schema: a 400 on the schema retries the same call as plain JSON, validated
    with the same pydantic model, and later calls of that type go straight to plain JSON."""
    class BadRequestError(Exception): ...
    monkeypatch.setattr(llm, "PROVIDER", "gemini")
    x, seen = _llm(tmp_path, [BadRequestError("Invalid JSON payload: unknown field additionalProperties")])
    created = []

    async def create(**kw):
        created.append(kw)
        usage = SimpleNamespace(prompt_tokens=10, completion_tokens=5, prompt_tokens_details=None)
        msg = SimpleNamespace(content='```json\n{"markdown": "plain"}\n```')
        return SimpleNamespace(usage=usage, choices=[SimpleNamespace(message=msg)])

    x.client.chat.completions.create = create
    assert _call(x).markdown == "plain" and _call(x).markdown == "plain"
    assert len(seen) == 1 and len(created) == 2                                       # schema tried once only
    assert created[0]["response_format"] == {"type": "json_object"} and "JSON Schema" in created[0]["messages"][0]["content"]
