"""Build docs/schedule-pipeline-explained-<date>.md: the pipeline's code, piece by piece, with plain explanations.

python scripts/code_walkthrough.py [--out <file>]

The explanations are written by hand in docs/code-walkthrough/*.md (read in name order). Each piece of code is put in
by a marker, so the code shown is always exactly the code in the file, with its real line numbers:

    {{code app/protocol_v3/schedule/cases.py::parse_offset}}      a top-level function, class or constant
    {{code app/protocol_v3/visits/paths.py::Checker.build_paths}} a method
    {{code app/protocol_v3/visits/paths.py::Checker:head}}        a class line, its docstring and attributes
    {{code app/protocol_v3/schedule/cases.py::imports}}           the imports at the top
    {{code app/protocol_v3/schedule/cases.py::doc}}               the module docstring

For every file in FULL, the script checks that every top-level piece and every method appears in the walkthrough and
prints any that do not, so no line of those files is skipped.
"""

from __future__ import annotations

import argparse
import ast
from pathlib import Path
import re
import time

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent
PARTS = REPO / "docs" / "code-walkthrough"
MARKER = re.compile(r"\{\{code (?P<path>[^:}]+)::(?P<name>[^}]+)\}\}")
#: Files every line of which must be explained.
FULL = [
    "app/flowmap/pipeline.py",
    "app/protocol_v3/document.py",
    "app/protocol_v3/visits/__init__.py", "app/protocol_v3/visits/tables.py", "app/protocol_v3/visits/requests.py",
    "app/protocol_v3/visits/model.py", "app/protocol_v3/visits/paths.py", "app/protocol_v3/visits/run.py",
    "app/protocol_v3/visits/report.py", "app/protocol_v3/visits/__main__.py",
    "app/protocol_v3/schedule/__init__.py", "app/protocol_v3/schedule/cases.py",
    "app/protocol_v3/schedule/requests.py", "app/protocol_v3/schedule/program.py",
    "app/protocol_v3/schedule/checks.py", "app/protocol_v3/schedule/run.py", "app/protocol_v3/schedule/__main__.py",
    "app/flowmap/sandbox.py",
]


def _start(node: ast.AST, lines: list[str]) -> int:
    """First line of a node, its decorators and the comment lines right above it (1-based)."""
    start = min([node.lineno] + [d.lineno for d in getattr(node, "decorator_list", [])])
    while start > 1 and lines[start - 2].lstrip().startswith("#"):
        start -= 1
    return start


def pieces(path: str) -> dict[str, tuple[int, int]]:
    """name -> (first line, last line) of every piece of a file."""
    text = (BACKEND / path).read_text(encoding="utf-8")
    lines = text.splitlines()
    tree = ast.parse(text)
    found: dict[str, tuple[int, int]] = {}
    imports: list[tuple[int, int]] = []
    for i, node in enumerate(tree.body):
        start, end = _start(node, lines), node.end_lineno or node.lineno
        if i == 0 and isinstance(node, ast.Expr) and isinstance(getattr(node, "value", None), ast.Constant):
            found["doc"] = (1, end)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            imports.append((start, end))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            found[node.name] = (start, end)
        elif isinstance(node, ast.ClassDef):
            methods = [n for n in node.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
            head_end = (_start(methods[0], lines) - 1) if methods else end
            while head_end > start and not lines[head_end - 1].strip():
                head_end -= 1
            found[f"{node.name}:head"] = (start, head_end)
            for m in methods:
                found[f"{node.name}.{m.name}"] = (_start(m, lines), m.end_lineno or m.lineno)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            target = node.targets[0] if isinstance(node, ast.Assign) else node.target
            found[getattr(target, "id", f"line{start}")] = (start, end)
        elif isinstance(node, ast.If) and "__main__" in ast.unparse(node.test):
            found["main-guard"] = (start, end)
        else:
            found[f"line{start}"] = (start, end)
    if imports:
        found["imports"] = (imports[0][0], imports[-1][1])
    return found


def render(path: str, name: str) -> str:
    spans = pieces(path)
    if name not in spans:
        raise SystemExit(f"{path} has no piece {name!r}; it has: {', '.join(spans)}")
    first, last = spans[name]
    lines = (BACKEND / path).read_text(encoding="utf-8").splitlines()
    width = len(str(last))
    body = "\n".join(f"{n:>{width}}  {lines[n - 1]}" for n in range(first, last + 1))
    return f"`{path}` lines {first}–{last}\n\n```python\n{body}\n```"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    out = args.out or REPO / "docs" / f"schedule-pipeline-explained-{time.strftime('%Y-%m-%d')}.md"
    text = "\n\n".join(p.read_text(encoding="utf-8").strip() for p in sorted(PARTS.glob("*.md")))
    used = {(m.group("path"), m.group("name")) for m in MARKER.finditer(text)}
    text = MARKER.sub(lambda m: render(m.group("path"), m.group("name")), text)
    out.write_text(text + "\n", encoding="utf-8")
    missing = [(path, name) for path in FULL for name in pieces(path) if (path, name) not in used]
    lines = len(text.splitlines())
    print(f"Wrote {out} ({lines:,} lines)")
    if missing:
        print(f"NOT EXPLAINED YET ({len(missing)}):")
        for path, name in missing:
            print(f"  {path}::{name}")
        return 1
    print("Every piece of every fully covered file is explained.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
