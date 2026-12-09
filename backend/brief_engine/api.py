"""FastAPI router for the review UI (mount it in your existing backend).

    from api import router
    app.include_router(router)

GET  /protocols/{pid}/status      -> review_status.json: {"status": "awaiting_review"|"done", "pending": [...]}
GET  /protocols/{pid}/questions   -> {"protocol_id", "pending": n, "questions": [MCQ, ...]}
POST /protocols/{pid}/answers     body {"answers": {"C1": {"option": 0}, "C3": {"text": "..."}}}
                                  -> {"pending": [ids still open], "ready_to_finish": bool}
POST /protocols/{pid}/finish      -> writes narrative + handoff WITH the answers (LLM call, ~1 min)
                                  -> {"status": "done", "handoff": [files]}

Run folders live in RUNS_DIR (default ./runs): RUNS_DIR/<pid>/45_brief_fixed.json, 50_answers.json, handoff/
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

import json

import resolve

router = APIRouter(prefix="/protocols", tags=["protocol review"])
RUNS_DIR = Path(os.getenv("RUNS_DIR", "runs"))


class Answer(BaseModel):
    option: int | None = None      # index into options (0 = recommended)
    text: str | None = None        # typed answer instead of an option


class AnswersIn(BaseModel):
    answers: dict[str, Answer]


def _run(pid: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9_\-]+", pid):          # no path tricks
        raise HTTPException(400, "bad protocol id")
    run = RUNS_DIR / pid
    if not (run / resolve.BRIEF).exists():
        raise HTTPException(404, f"no extracted brief for {pid} yet")
    return run


@router.get("/{pid}/status")
def get_status(pid: str):
    p = _run(pid) / "review_status.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"status": "unknown", "pending": resolve.pending(_run(pid))}


@router.get("/{pid}/questions")
def get_questions(pid: str):
    qs = resolve.questions(_run(pid))
    return {"protocol_id": pid, "pending": len(qs), "questions": qs}


@router.post("/{pid}/answers")
def post_answers(pid: str, body: AnswersIn):
    payload = {k: {kk: vv for kk, vv in v.model_dump().items() if vv is not None} for k, v in body.answers.items()}
    try:
        left = resolve.apply(_run(pid), payload)
    except (KeyError, ValueError) as e:
        raise HTTPException(422, str(e))
    return {"pending": left, "ready_to_finish": not left}


@router.post("/{pid}/finish")
async def finish(pid: str):
    """All questions answered -> write narrative + handoff (finished stages are reused, no re-extraction)."""
    from llm import LLM
    from run_extract import run_pipeline
    run = _run(pid)
    if resolve.pending(run):
        raise HTTPException(409, f"questions still open: {resolve.pending(run)}")
    await run_pipeline(run, LLM(run))
    return {"status": "done", "handoff": sorted(f.name for f in (run / "handoff").iterdir())}
