from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
import time
import functools
from pathlib import Path

import psutil

from .contracts import CBSError, canonical, digest

ROOT = Path(__file__).resolve().parents[1] / "runtime"


@functools.lru_cache(maxsize=1)
def node_version():
    node = shutil.which("node")
    return (
        subprocess.check_output(
            [node, "--version"],
            text=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).strip()
        if node
        else "unavailable"
    )


def runtime_hash() -> str:
    files = {
        p: (ROOT / p).read_text(encoding="utf-8")
        for p in ("runner.mjs", "core.js", "package-lock.json")
    }
    files.update(
        {
            p: (Path(__file__).parent / p).read_text(encoding="utf-8")
            for p in ("runtime.py", "contracts.py", "validation.py")
        }
    )
    return digest(
        {
            "files": files,
            "node": node_version(),
            "policy": "quickjs-32m/wasm-64m/node-96m/wall-8s/output-1m/v1",
        }
    )


def execute(program: str, record: dict, *, timeout_ms=500, inspect_only=False) -> dict:
    node = shutil.which("node")
    if not node or not (ROOT / "node_modules/quickjs-emscripten").exists():
        raise CBSError(
            "runtime_unavailable",
            "Install the isolated CBS runtime with npm ci in prototypes/cbs/runtime",
        )
    payload = canonical(
        {
            "program": program,
            "input": record,
            "timeout_ms": timeout_ms,
            "inspect_only": inspect_only,
        }
    ).encode()
    if len(payload) > 2 * 1024 * 1024:
        raise CBSError("input_limit", "CBS input exceeds 2 MiB")
    # The worker never receives provider credentials, DB addresses or the parent's environment.
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() in {"SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATH"}
    }
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.Popen(
        [
            node,
            "--max-old-space-size=96",
            "--wasm-max-mem-pages=1024",
            str(ROOT / "runner.mjs"),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=ROOT,
        env=env,
        creationflags=flags,
    )
    finished = threading.Event()
    reason = []

    def monitor():
        try:
            process = psutil.Process(proc.pid)
            deadline = time.monotonic() + 8
            while not finished.wait(0.02):
                if time.monotonic() > deadline:
                    reason.append("wall_time_limit")
                    proc.kill()
                    return
                if process.memory_info().rss > 384 * 1024 * 1024:
                    reason.append("memory_limit")
                    proc.kill()
                    return
        except (psutil.NoSuchProcess, ProcessLookupError):
            pass

    watcher = threading.Thread(target=monitor, daemon=True)
    watcher.start()
    try:
        stdout, _ = proc.communicate(payload, timeout=10)
    except subprocess.TimeoutExpired as e:
        proc.kill()
        proc.communicate()
        raise CBSError("wall_time_limit", "CBS worker exceeded its time limit") from e
    finally:
        finished.set()
        watcher.join(timeout=1)
    if reason:
        raise CBSError(reason[0], "CBS worker exceeded a resource limit")
    if len(stdout) > 1024 * 1024 + 100:
        raise CBSError("output_limit", "CBS worker output is too large")
    try:
        result = json.loads(stdout)
    except ValueError as e:
        raise CBSError(
            "runtime_failure", "CBS worker failed without a valid response"
        ) from e
    if not result.get("ok"):
        raise CBSError(
            result.get("error", "runtime_failure"),
            "CBS rejected the program or its execution",
        )
    return result["value"]
