"""Run memory (2026-12-10, owner): every model request of a run sees what earlier steps of the same run decided.

The pipeline's stages are unchanged; the AI client is wrapped. Before each request, code reads the latest finished
stage file of the run (a stage file is written only when its stage is done, so requests running side by side see
the same memory, and a rerun sees exactly what the first run saw) and lists its ids with their names: schedules,
periods, arms, visits, inputs, decisions, events, reviewer questions, plus every reviewer answer. The list is appended
to the request's payload (after the cached prefix, so prompt caching still works): ids are reused instead of renamed,
and a later step knows what an earlier one already found. The last list sent is kept in <run>/memory.md.
BRIEF_MEMORY=0 turns it off.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from fileio import write_atomic

# latest first: the first that exists is what the run has decided so far
STATE_FILES = ("55_brief_final.json", "45_brief_fixed.json", "40_brief_merged.json", "10_skeleton.json")
KINDS = ("schedules", "periods", "arms", "visits", "inputs", "decisions", "events", "conflicts")
NAME_KEYS = ("name", "what", "question", "title", "label", "trigger", "note")
MAX_CHARS = int(os.getenv("BRIEF_MEMORY_CHARS", "24000"))


def enabled() -> bool:
    return (os.getenv("BRIEF_MEMORY") or "1").strip() not in ("0", "false", "off", "no")


def _name(obj: dict) -> str:
    for k in NAME_KEYS:
        v = obj.get(k)
        if isinstance(v, (str, int, float)) and str(v).strip():
            return " ".join(str(v).split())[:140]
    return ""


def memory_text(run: Path) -> str:
    run = Path(run)
    state, source = None, None
    for name in STATE_FILES:
        p = run / name
        if p.exists() and p.stat().st_size:
            try:
                state, source = json.loads(p.read_text(encoding="utf-8")), name
                break
            except ValueError:
                continue
    lines = []
    if isinstance(state, dict):
        for kind in KINDS:
            items = [x for x in state.get(kind) or [] if isinstance(x, dict) and x.get("id")]
            if items:
                lines.append(f"{kind}: " + "; ".join(f"{x['id']} = {_name(x)}" for x in items))
    answers = run / "50_answers.json"
    if answers.exists():
        try:
            saved = json.loads(answers.read_text(encoding="utf-8"))
            lines += [f"reviewer answer {k}: {v.get('answer') if isinstance(v, dict) else v}" for k, v in saved.items()]
        except ValueError:
            pass
    if not lines:
        return ""
    text = (f"# RUN MEMORY (what earlier steps of this run decided, from {source or 'the reviewer'}; reuse these ids,"
            " never rename them; the protocol still decides)\n" + "\n".join(lines))
    return text if len(text) <= MAX_CHARS else text[:MAX_CHARS] + "\n... (memory cut here)"


class MemoryLLM:
    """Wraps an LLM client (anything with async call(stage=, model=, system=, prefix=, payload=, out=))."""

    def __init__(self, llm, run: Path):
        self.llm, self.run = llm, Path(run)

    def __getattr__(self, name):
        return getattr(self.llm, name)

    async def call(self, *, stage, payload="", **kw):
        mem = memory_text(self.run)
        if mem:
            write_atomic(self.run / "memory.md", mem + "\n")
        return await self.llm.call(stage=stage, payload=(f"{payload}\n\n{mem}" if mem else payload), **kw)


def wrap(llm, run: Path):
    return MemoryLLM(llm, run) if enabled() else llm
