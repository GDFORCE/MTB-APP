"""Code tools (keyword creation step 5): a small Python function an AI writes when no keyword, combination or
formula can express a protocol rule.

A code tool is used only when ALL of these hold:
1. `validate` accepts the source. The checks:
   - one `compute(facts, this)` function;
   - imports only from `datetime`, `calendar` and `math`;
   - no names or attributes starting with "_";
   - no eval/exec/open/getattr/globals and similar, no `global`/`nonlocal`;
   - at most 20,000 characters.
2. Its tests pass. They must be written independently of the code (`testsWrittenBy: "independent"`), and there must
   be at least 2.
3. It runs in a separate Python process:
   - started with `-I -S` (isolated, no site packages);
   - with only safe builtins;
   - with JSON in and JSON out;
   - with a time limit (`TIMEOUT_S`) and an output size limit.

It never sees the database, files, the network or other participants: only the facts it declares (`reads`), passed as
JSON. The result is cached by (code, facts, this), so the same inputs always give the same answer.

**Limits, stated plainly:**
- A Python-level sandbox is a strong safeguard, not a proof.
- Memory is not capped on Windows: there is no `resource` module. The time limit stops runaway work.
- In production, run the same runner inside an OS-level sandbox (a container with no network) as well.
- A tool that is AI-written stays limited to its protocol until a developer has reviewed it
  (`developerReviewed: true`).
"""

from __future__ import annotations

import ast
import hashlib
import json
import subprocess
import sys
from typing import Any

ALLOWED_MODULES = {"datetime", "calendar", "math"}
FORBIDDEN_NAMES = {
    "eval", "exec", "compile", "open", "__import__", "globals", "locals", "vars", "getattr", "setattr", "delattr",
    "input", "breakpoint", "help", "exit", "quit", "memoryview", "object", "type", "super", "classmethod",
    "staticmethod", "property", "dir", "id", "hash", "print", "bytearray", "bytes",
}
FORBIDDEN_ATTRS = {"format", "format_map"}  # str.format can reach attributes through its format string
MAX_SOURCE = 20_000
TIMEOUT_S = 5
MAX_OUTPUT = 1_000_000

_RUNNER = r'''
import json, sys
import datetime as _dt, calendar as _cal, math as _math
_MODULES = {"datetime": _dt, "calendar": _cal, "math": _math}

def _imp(name, globals=None, locals=None, fromlist=(), level=0):
    if level != 0 or name not in _MODULES:
        raise ImportError("only datetime, calendar and math may be imported")
    return _MODULES[name]

_SAFE = {n: __builtins__[n] if isinstance(__builtins__, dict) else getattr(__builtins__, n) for n in (
    "abs", "all", "any", "bool", "dict", "divmod", "enumerate", "filter", "float", "frozenset", "int", "isinstance",
    "len", "list", "map", "max", "min", "range", "reversed", "round", "set", "sorted", "str", "sum", "tuple", "zip",
    "ValueError", "TypeError", "KeyError", "IndexError", "ZeroDivisionError", "Exception", "True", "False", "None")
    if (isinstance(__builtins__, dict) and n in __builtins__) or hasattr(__builtins__, n)}
_SAFE["__import__"] = _imp

def _plain(v):
    if isinstance(v, (_dt.date, _dt.datetime)):
        return v.isoformat()
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    if isinstance(v, dict):
        return {str(k): _plain(x) for k, x in v.items()}
    return v

payload = json.loads(sys.stdin.read())
ns = {"__builtins__": _SAFE}
try:
    exec(compile(payload["code"], "<code tool>", "exec"), ns)
    out = ns["compute"](payload["facts"], payload["this"])
    sys.stdout.write(json.dumps({"ok": True, "value": _plain(out)}))
except Exception as exc:
    sys.stdout.write(json.dumps({"ok": False, "error": type(exc).__name__ + ": " + str(exc)}))
'''

_CACHE: dict[str, dict] = {}


def validate(code: Any, max_source: int = MAX_SOURCE) -> list[str]:
    """Reasons the source may not run; empty when it may. ``max_source``: a whole schedule program is longer than a
    code tool (2026-12-01); every other check is the same."""
    if not isinstance(code, str) or not code.strip():
        return ["the code is empty"]
    if len(code) > max_source:
        return [f"the code is longer than {max_source} characters"]
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return [f"syntax error: {exc.msg} (line {exc.lineno})"]
    problems: list[str] = []
    computes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "compute"]
    if len(computes) != 1:
        problems.append("define exactly one function: compute(facts, this)")
    elif len(computes[0].args.args) != 2:
        problems.append("compute must take two arguments: facts and this")
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.Import, ast.ImportFrom, ast.Assign, ast.Expr)):
            problems.append(f"line {node.lineno}: only imports, constants and functions may be at the top level")
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name not in ALLOWED_MODULES:
                    problems.append(f"line {node.lineno}: import of {alias.name!r} is not allowed")
        elif isinstance(node, ast.ImportFrom):
            if node.level != 0 or node.module not in ALLOWED_MODULES:
                problems.append(f"line {node.lineno}: import from {node.module!r} is not allowed")
        elif isinstance(node, ast.Attribute) and (node.attr.startswith("_") or node.attr in FORBIDDEN_ATTRS):
            problems.append(f"line {node.lineno}: attribute {node.attr!r} is not allowed")
        elif isinstance(node, ast.Name) and (node.id in FORBIDDEN_NAMES or node.id.startswith("_")):
            problems.append(f"line {node.lineno}: {node.id!r} is not allowed")
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            problems.append(f"line {node.lineno}: global/nonlocal are not allowed")
        elif isinstance(node, (ast.AsyncFunctionDef, ast.Await, ast.Yield, ast.YieldFrom)):
            problems.append(f"line {node.lineno}: async code and generators are not allowed")
    return problems


def run(code: str, facts: dict, this: dict | None = None, max_source: int = MAX_SOURCE) -> dict:
    """{"ok": True, "value": ...} or {"ok": False, "error": ...}. Never raises."""
    problems = validate(code, max_source)
    if problems:
        return {"ok": False, "error": "; ".join(problems)}
    payload = json.dumps({"code": code, "facts": facts, "this": this or {}}, sort_keys=True, default=str)
    key = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    if key in _CACHE:
        return _CACHE[key]
    try:
        proc = subprocess.run([sys.executable, "-I", "-S", "-c", _RUNNER], input=payload, capture_output=True,
                              text=True, timeout=TIMEOUT_S, encoding="utf-8")
    except subprocess.TimeoutExpired:
        result = {"ok": False, "error": f"the code took longer than {TIMEOUT_S} s"}
    else:
        out = proc.stdout or ""
        if len(out) > MAX_OUTPUT:
            result = {"ok": False, "error": "the code returned too much output"}
        else:
            try:
                result = json.loads(out)
            except json.JSONDecodeError:
                result = {"ok": False, "error": (proc.stderr or "no output").strip()[-500:]}
    _CACHE[key] = result
    return result


def run_tests(tool: dict) -> list[str]:
    """Failures of a code tool's own tests; empty when all pass."""
    tests = tool.get("tests") or []
    failures: list[str] = []
    if len(tests) < 2:
        failures.append("a code tool needs at least 2 tests")
    if tool.get("testsWrittenBy") != "independent":
        failures.append('the tests must be written independently of the code (testsWrittenBy: "independent")')
    for i, test in enumerate(tests, 1):
        result = run(tool.get("code", ""), test.get("facts", {}), test.get("this"))
        if not result.get("ok"):
            failures.append(f"test {i}: {result.get('error')}")
        elif result.get("value") != test.get("expect"):
            failures.append(f"test {i}: expected {test.get('expect')!r}, got {result.get('value')!r}")
    return failures
