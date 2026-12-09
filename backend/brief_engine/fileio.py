"""Safe file writes: UTF-8 always (Windows defaults to cp1252, which can't store ≤ ± β ₁),
and atomic (temp file + rename), so a crash never leaves an empty or half-written result."""
from __future__ import annotations

import os
from pathlib import Path


def write_atomic(path: Path, text: str) -> None:
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)            # atomic on Windows and Linux


def has_content(path: Path) -> bool:
    """A result file counts as 'done' only if it exists AND is not empty."""
    path = Path(path)
    return path.exists() and path.stat().st_size > 0
