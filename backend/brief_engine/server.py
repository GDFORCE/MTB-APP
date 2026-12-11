"""Small local web app: upload a protocol PDF -> parse -> extract -> answer questions -> brief.

    pip install -r requirements.txt
    export LLAMA_CLOUD_API_KEY=llx-...  BRIEF_LLM_PROVIDER=anthropic ANTHROPIC_API_KEY=sk-ant-...   # Claude: claude-opus-5-5 / claude-sonnet-5-5 (or OPENAI_API_KEY with provider openai)
    uvicorn server:app --port 8000          # then open http://localhost:8000

Endpoints (all under /api):
    GET  /api/runs                         list protocols with status
    POST /api/upload                       form: file=<pdf>, protocol_id=<optional>  -> starts the run
    GET  /api/runs/{pid}/progress          stage states + review status + cost
    POST /api/runs/{pid}/run               (re)start / finish the run in the background
    GET  /api/runs/{pid}/brief             handoff/brief.md (markdown)
    GET  /api/runs/{pid}/files/{name}      download a handoff file
    + api.py: GET /api/protocols/{pid}/questions, POST /api/protocols/{pid}/answers
"""
from __future__ import annotations

import asyncio
import json
import re
import traceback
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse

import api
from run_extract import STAGES, progress, run_pipeline

RUNS = api.RUNS_DIR
UI = Path(__file__).parent / "ui" / "index.html"
HANDOFF_FILES = {"brief.md", "brief.json", "blocks.json", "decisions.json", "report.md", "applied_decisions.json"}
MAX_PDF_MB = 80

app = FastAPI(title="Protocol -> Brief")
app.include_router(api.router, prefix="/api")
_running: set[str] = set()


def parse_fn(pdf: Path, run: Path):                 # swapped out in tests
    from parse_pdf import parse
    return parse(pdf, run)


def make_llm(run: Path):                            # swapped out in tests
    from llm import LLM
    return LLM(run)


def _pid(name: str) -> str:
    pid = re.sub(r"[^A-Za-z0-9_\-]+", "_", name).strip("_")[:60]
    if not pid:
        raise HTTPException(400, "bad protocol id")
    return pid


def _dir(pid: str) -> Path:
    run = RUNS / _pid(pid)
    if not run.exists():
        raise HTTPException(404, f"unknown protocol {pid}")
    return run


def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default
    except (ValueError, OSError):                    # being rewritten right now -> try again next poll
        return default


async def _job(pid: str):
    """parse (if needed) -> extract -> stops at review or finishes. Errors go to progress.json."""
    run = RUNS / pid
    if pid in _running:
        return
    _running.add(pid)
    try:
        from fileio import has_content
        if not has_content(run / "01_parse.json"):
            progress(run, "parse")
            await asyncio.to_thread(parse_fn, run / "00_source.pdf", run)
        progress(run, "parse", "done", error=None)
        await run_pipeline(run, make_llm(run))
    except Exception as e:                           # shown in the UI, full trace in the file
        cur = _read(run / "progress.json", {}).get("current", "parse")
        progress(run, cur, "error", error=f"{type(e).__name__}: {e}")
        (run / "error.log").write_text(traceback.format_exc(), encoding="utf-8")
    finally:
        _running.discard(pid)


@app.get("/", response_class=HTMLResponse)
def index():
    return UI.read_text(encoding="utf-8")


@app.get("/api/runs")
def list_runs():
    out = []
    for d in sorted(RUNS.glob("*/"), key=lambda p: p.stat().st_mtime, reverse=True) if RUNS.exists() else []:
        prog = _read(d / "progress.json", {})
        rev = _read(d / "review_status.json", {})
        out.append({"id": d.name, "current": prog.get("current"), "error": prog.get("error"),
                    "review": rev.get("status"), "running": d.name in _running})
    return out


@app.post("/api/upload")
async def upload(background: BackgroundTasks, file: UploadFile = File(...), protocol_id: str = Form("")):
    if not (file.filename or "").lower().endswith(".pdf"):
        raise HTTPException(400, "please upload a PDF")
    data = await file.read()
    if len(data) > MAX_PDF_MB * 1024 * 1024:
        raise HTTPException(413, f"PDF larger than {MAX_PDF_MB} MB")
    pid = _pid(protocol_id or Path(file.filename).stem)
    run = RUNS / pid
    run.mkdir(parents=True, exist_ok=True)
    (run / "00_source.pdf").write_bytes(data)
    (run / "progress.json").write_text(json.dumps({"stages": {}, "current": "parse", "error": None}), encoding="utf-8")
    background.add_task(_job, pid)
    return {"id": pid}


@app.post("/api/runs/{pid}/run")
async def start(pid: str, background: BackgroundTasks):
    run = _dir(pid)
    if pid in _running:
        return {"id": pid, "started": False, "reason": "already running"}
    if (run / "review_status.json").exists():
        from resolve import pending
        if (run / "45_brief_fixed.json").exists() and pending(run):
            raise HTTPException(409, f"answer the open questions first: {pending(run)}")
    background.add_task(_job, pid)
    return {"id": pid, "started": True}


@app.get("/api/runs/{pid}/progress")
def get_progress(pid: str):
    run = _dir(pid)
    prog = _read(run / "progress.json", {"stages": {}})
    costs = _read(run / "costs_summary.json", {})
    return {"id": pid, "stages": [{"name": s, "state": prog.get("stages", {}).get(s, "todo")} for s in STAGES],
            "current": prog.get("current"), "error": prog.get("error"),
            "running": pid in _running,
            "review": _read(run / "review_status.json", {}),
            "render": _read(run / "05_render_report.json", {}),
            "cost_usd": (costs.get("TOTAL") or {}).get("usd"),
            "has_brief": (run / "handoff" / "brief.md").exists()}


@app.get("/api/runs/{pid}/brief", response_class=PlainTextResponse)
def get_brief(pid: str):
    p = _dir(pid) / "handoff" / "brief.md"
    if not p.exists():
        raise HTTPException(404, "brief not written yet")
    return p.read_text(encoding="utf-8")


@app.get("/api/runs/{pid}/files/{name}")
def get_file(pid: str, name: str):
    if name not in HANDOFF_FILES:
        raise HTTPException(404, "unknown file")
    p = _dir(pid) / "handoff" / name
    if not p.exists():
        raise HTTPException(404, "not written yet")
    return FileResponse(p, filename=f"{pid}_{name}")
