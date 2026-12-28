"""One page of a protocol as a picture, for "Open the whole page" (no. 239)."""
from __future__ import annotations

import base64
import hashlib
from pathlib import Path
from typing import Any, Optional

import storage


def sha_of(path: Path) -> Optional[str]:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def count(data: bytes) -> int:
    import fitz
    try:
        with fitz.open(stream=data, filetype="pdf") as doc:
            return len(doc)
    except Exception:  # noqa: BLE001
        return 0


def picture(data: bytes, number: int) -> Optional[dict]:
    import fitz
    with fitz.open(stream=data, filetype="pdf") as doc:
        if not 1 <= number <= len(doc):
            return None
        page = doc[number - 1]
        page.set_cropbox(page.mediabox)                 # a cropped page hides its footnotes
        wide = max(page.rect.width, 1)
        shot = page.get_pixmap(matrix=fitz.Matrix(1400 / wide, 1400 / wide), alpha=False)
        return {"page": number, "pages": len(doc), "width": shot.width, "height": shot.height,
                "image": "data:image/jpeg;base64," + base64.b64encode(shot.tobytes("jpeg", jpg_quality=72)).decode()}


async def of_trial(db: Any, trial_id: str, doc: dict, run: Path) -> Optional[bytes]:
    """The PDF the schedule was read from: its reading folder, else the same file among the trial's documents. Another
    protocol file of the trial is never shown for it, its pages would not fit."""
    source = run / "00_source.pdf"
    if source.is_file():
        return source.read_bytes()
    query = {"scope.id": trial_id, "kind": "protocol", **({"sha256": doc["pdf_sha256"]} if doc.get("pdf_sha256") else {})}
    found = await db.files.find(query, {"_id": 0, "key": 1}).to_list(2)
    if len(found) != 1:
        return None
    try:
        return (await storage.get_storage().open(found[0]["key"]))[0]
    except Exception:  # noqa: BLE001 - the file is gone (a server without a permanent disk)
        return None
