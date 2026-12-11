"""Claude provider of llm.LLM (BRIEF_LLM_PROVIDER=anthropic): the real Anthropic SDK against a local fake server
(httpx MockTransport answering with a streamed reply), so the request shape, the parsed answer, refusals, cut-off
answers and cost logging are checked with no network and no key."""
import asyncio
import json
import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import llm  # noqa: E402
from memory import MemoryLLM  # noqa: E402
from schema import Brief, BriefADetails, BriefAVisitPlan, BriefB1, BriefB2, Narrative, Skeleton  # noqa: E402
from stages import merge  # noqa: E402

anthropic = pytest.importorskip("anthropic")


def _sse(text: str, stop: str, model: str) -> bytes:
    usage = {"input_tokens": 100, "output_tokens": 0, "cache_read_input_tokens": 1000,
             "cache_creation_input_tokens": 200}
    events = [
        ("message_start", {"type": "message_start", "message": {
            "id": "msg_1", "type": "message", "role": "assistant", "model": model, "content": [],
            "stop_reason": None, "stop_sequence": None, "usage": usage}}),
        ("content_block_start", {"type": "content_block_start", "index": 0,
                                 "content_block": {"type": "text", "text": ""}}),
        ("content_block_delta", {"type": "content_block_delta", "index": 0,
                                 "delta": {"type": "text_delta", "text": text}}),
        ("content_block_stop", {"type": "content_block_stop", "index": 0}),
        ("message_delta", {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None},
                           "usage": {"output_tokens": 50}}),
        ("message_stop", {"type": "message_stop"}),
    ]
    return "".join(f"event: {e}\ndata: {json.dumps(d)}\n\n" for e, d in events).encode()


def _llm(tmp_path, replies):
    """LLM on the real AsyncAnthropic client; each request gets the next (text, stop_reason) reply."""
    sent = []

    def handler(request: httpx.Request):
        body = json.loads(request.content)
        sent.append(body)
        text, stop = replies.pop(0)
        return httpx.Response(200, headers={"content-type": "text/event-stream"},
                              content=_sse(text, stop, body["model"]))

    x = llm.LLM.__new__(llm.LLM)
    x.client = anthropic.AsyncAnthropic(api_key="test", max_retries=0,
                                        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    x.run_dir, x.sem = tmp_path, asyncio.Semaphore(1)
    return x, sent


def _call(x):
    return asyncio.run(x.call(stage="narrative", model="claude-opus-5-5", system="sys", prefix="PREFIX",
                              payload="PAYLOAD", out=Narrative, retries=1))


@pytest.fixture(autouse=True)
def claude(monkeypatch):
    monkeypatch.setattr(llm.LLM, "provider", "anthropic")
    monkeypatch.setattr(llm, "FALLBACK", "claude-opus-4-8")
    monkeypatch.setattr(llm, "_wait", lambda e, a: 0)


def test_request_shape_parsed_answer_and_cost(tmp_path):
    x, sent = _llm(tmp_path, [(json.dumps({"markdown": "ok"}), "end_turn")])
    assert _call(x).markdown == "ok"
    body = sent[0]
    assert body["model"] == "claude-opus-5-5" and body["stream"] is True and body["max_tokens"] == llm.MAX_OUT
    assert body["system"] == "sys" and "thinking" not in body and "temperature" not in body
    assert body["output_config"]["effort"] == llm.EFFORT
    assert body["output_config"]["format"]["type"] == "json_schema"          # the stage's pydantic model
    first, second = body["messages"][0]["content"]
    assert first == {"type": "text", "text": "PREFIX", "cache_control": {"type": "ephemeral"}}
    assert second["text"] == "PAYLOAD"
    cost = json.loads((tmp_path / "costs.jsonl").read_text().splitlines()[0])
    assert cost["in"] == 1300 and cost["cached"] == 1000 and cost["cache_write"] == 200 and cost["out"] == 50
    assert cost["usd"] == round((100 * 4 + 200 * 4 * 1.25 + 1000 * 0.2 + 50 * 20) / 1e6, 5)


def test_merge_splits_structure_and_preserves_the_full_brief(tmp_path):
    gold_path = Path(__file__).resolve().parents[1] / "gold" / "BP11-301.brief.json"
    gold = Brief.model_validate_json(gold_path.read_text(encoding="utf-8"))
    skeleton = Skeleton(protocol=gold.protocol, time_convention_hint="Day 1 = V3",
                        schedules=[], periods=[], visits=[], decisions=[], events=[], schedule_table_ids=[])
    parts = (BriefAVisitPlan, BriefADetails, BriefB1, BriefB2)
    replies = [(json.dumps(gold.model_dump(include=set(part.model_fields))), "end_turn") for part in parts]
    client, sent = _llm(tmp_path, replies)

    result = asyncio.run(merge(MemoryLLM(client, tmp_path), skeleton, [], []))

    assert result == gold
    assert len(sent) == 4
    for request, part in zip(sent, parts):
        schema = request["output_config"]["format"]["schema"]
        assert set(schema["properties"]) == set(part.model_fields)
        assert json.dumps(schema).count('"anyOf"') <= 16
    first_content, second_content = (request["messages"][0]["content"] for request in sent[:2])
    assert first_content[0] == second_content[0]
    assert skeleton.model_dump_json() in first_content[0]["text"]
    assert json.loads(second_content[1]["text"].split("FINAL VISIT PLAN:\n")[1]) == result.model_dump(
        include=set(BriefAVisitPlan.model_fields))


def test_refusal_is_rerun_on_the_fallback_model(tmp_path):
    x, sent = _llm(tmp_path, [("", "refusal"), (json.dumps({"markdown": "ok"}), "end_turn")])
    assert _call(x).markdown == "ok"
    assert [b["model"] for b in sent] == ["claude-opus-5-5", "claude-opus-4-8"]


def test_refusal_with_no_fallback_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "FALLBACK", "")
    x, sent = _llm(tmp_path, [("", "refusal")])
    with pytest.raises(RuntimeError, match="refusal"):
        _call(x)
    assert len(sent) == 1


def test_cut_off_answer_is_never_used(tmp_path):
    x, sent = _llm(tmp_path, [('{"markdown": "o', "max_tokens")])
    with pytest.raises(RuntimeError, match="cut off"):
        _call(x)
    assert len(sent) == 1


def test_no_credits_is_not_retried(tmp_path):
    sent = []

    def handler(request):
        sent.append(1)
        return httpx.Response(400, json={"type": "error", "error": {
            "type": "invalid_request_error",
            "message": "Your credit balance is too low to access the Anthropic API."}})

    x = llm.LLM.__new__(llm.LLM)
    x.client = anthropic.AsyncAnthropic(api_key="test", max_retries=0,
                                        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    x.run_dir, x.sem = tmp_path, asyncio.Semaphore(1)
    with pytest.raises(anthropic.BadRequestError):
        _call(x)
    assert len(sent) == 1


def test_overloaded_is_retried(tmp_path):
    sent, ok = [], _sse(json.dumps({"markdown": "ok"}), "end_turn", "claude-opus-5-5")

    def handler(request):
        sent.append(1)
        if len(sent) == 1:
            return httpx.Response(529, json={"type": "error", "error": {"type": "overloaded_error",
                                                                        "message": "Overloaded"}})
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=ok)

    x = llm.LLM.__new__(llm.LLM)
    x.client = anthropic.AsyncAnthropic(api_key="test", max_retries=0,
                                        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    x.run_dir, x.sem = tmp_path, asyncio.Semaphore(1)
    assert _call(x).markdown == "ok" and len(sent) == 2


def test_claude_client_has_no_hidden_retries(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    c = llm.LLM(Path(".")).client
    assert isinstance(c, anthropic.AsyncAnthropic) and c.max_retries == 0 and c.timeout == llm.TIMEOUT_S
