"""A protocol's program: taken out of the AI's reply, run on one participant's record in the sandbox.

The program is one Python function ``compute(facts, this)``: ``facts`` is the record (``contract``), ``this`` is
``{"settings": {...}}``. It runs in the existing sandbox (``app/flowmap/sandbox.py``: checked source, a separate
isolated process, only datetime/calendar/math, a time limit), because it is code an AI wrote from an uploaded PDF and
it runs on the server.

**Settings** are what the protocol does not state and a person must answer (is the first day Day 0 or Day 1?). The
program declares them; their answers live in ``settings.json`` next to the program, so answering one never needs a new
AI call: the same program reads the answer and the waiting dates get their dates.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any

from ...flowmap import sandbox
from ...kit.llm import parse_json_tolerant
from . import contract as ct

#: A whole protocol's program is longer than a single code tool.
MAX_PROGRAM = 150_000


def extract(text: str | None) -> tuple[str | None, list[dict[str, Any]], list[str]]:
    """(program, declared settings, problems) from a reply. The AI client asks the provider for JSON replies only, so
    the reply is {"program": "...", "settings": [...]}; a ```python block followed by a ```json settings block is read
    too (a client that allows plain text)."""
    if not text:
        return None, [], ["the reply was empty"]
    try:
        given = parse_json_tolerant(text)
    except Exception:  # noqa: BLE001 - not JSON: read the blocks below
        given = None
    if isinstance(given, dict) and ("program" in given or "settings" in given):
        code = given.get("program")
        issues: list[str] = []
        if not isinstance(code, str) or "def compute" not in code:
            issues.append('the reply\'s "program" must be the whole Python program, with def compute(facts, this)')
            code = None
        items = given.get("settings")
        if items is None:
            items = []
        if not isinstance(items, list):
            issues.append('"settings" must be a list ([] when there is none)')
            items = []
        return (code.strip() + "\n" if code else None,
                [s for s in items if isinstance(s, dict) and s.get("name")], issues)
    problems: list[str] = []
    block = re.search(r"```(?:python|py)\s*\n(.*?)```", text, re.S)
    code = block.group(1).strip() + "\n" if block else (text.strip() + "\n" if "def compute" in text and "```" not in text
                                                        else None)
    if code is None:
        problems.append("the reply had no ```python block with the program")
    settings: list[dict[str, Any]] = []
    found = re.search(r"```json\s*\n(.*?)```", text, re.S)
    if found:
        try:
            given = json.loads(found.group(1))
            items = given.get("settings") if isinstance(given, dict) else None
            if not isinstance(items, list):
                problems.append('the ```json block must be {"settings": [...]}')
            else:
                settings = [s for s in items if isinstance(s, dict) and s.get("name")]
        except json.JSONDecodeError as error:
            problems.append(f"the ```json settings block is not valid JSON: {error}")
    else:
        problems.append('the reply had no ```json block with {"settings": [...]} (give {"settings": []} when none)')
    return code, settings, problems


def source_problems(code: str | None) -> list[str]:
    if not code:
        return ["there is no program"]
    return sandbox.validate(code, MAX_PROGRAM)


def run(code: str, record: dict[str, Any], settings: dict[str, Any] | None = None, *, nonce: int = 0) -> dict[str, Any]:
    """{"ok": True, "value": result} or {"ok": False, "error": ...}; never raises. ``nonce`` makes the sandbox run the
    code again instead of answering from its cache (the determinism check)."""
    this: dict[str, Any] = {"settings": settings or {}}
    if nonce:
        this["run"] = nonce
    return sandbox.run(code, record, this, MAX_PROGRAM)


def load_settings(folder: Path) -> dict[str, Any]:
    """The answered settings ({"day_numbering": 1, ...}); empty when none has been answered."""
    path = Path(folder) / "settings.json"
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {k: v for k, v in (data.get("answers") or {}).items()} if isinstance(data, dict) else {}


def dates_for(folder: Path, record: dict[str, Any], visit_ids: set[str] | None = None,
              rule_ids: set[str] | None = None) -> dict[str, Any]:
    """One participant's dates from a protocol's saved program and its answered settings."""
    folder = Path(folder)
    code = (folder / "schedule.py").read_text(encoding="utf-8")
    ran = run(code, record, load_settings(folder))
    if not ran.get("ok"):
        return {"ok": False, "error": ran.get("error")}
    problems = ct.result_problems(ran["value"], visit_ids, rule_ids)
    return {"ok": not problems, "problems": problems, "result": ran["value"]}
