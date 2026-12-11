"""Narrative batches run PARALLEL at a time (2026-12-11: was 3)."""
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import narrative  # noqa: E402
from narrative import BatchItem, BatchReply  # noqa: E402


def test_batches_run_parallel_up_to_the_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(narrative, "PARALLEL", 8)
    live, peak = [0], [0]

    class FakeLLM:
        async def call(self, *, payload, **kw):
            live[0] += 1
            peak[0] = max(peak[0], live[0])
            await asyncio.sleep(0.02)
            live[0] -= 1
            refs = json.loads(payload.split("ASSIGNED RECORDS:\n", 1)[1])
            return BatchReply(items=[BatchItem(ref=r, lines=[f"line {r}"]) for r in refs])

    sources = {f"r{i}": {"x": "y" * 6000} for i in range(20)}       # one record per batch -> 20 batches
    got = asyncio.run(narrative._write_batches(FakeLLM(), tmp_path, "t", "common", "task", sources,
                                               lambda ref, fact, lines: []))
    assert list(got) == list(sources) and peak[0] == 8
