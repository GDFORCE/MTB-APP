"""A hospital uploads a protocol the app has already read (owner, 2026-12-27): which protocol, version and date a file is,
when two are the same, and the untouched original a hospital may copy. No HTTP here; ``brief_routes`` asks.

Rules that must stay true:
- Every organization works in its own folder; two never share a reading.
- The original is kept the moment a protocol was first read, before anybody can change it. A copy is made from it alone.
- Offered only when ID, sponsor, version and version date are all known and equal. File names are never looked at.
- An unclear date is asked, never guessed.
- An original holds no name of the organization or person it came from (one whose typed answers do is not kept).
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import unicodedata
import uuid
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional

FIELDS = ("protocolId", "sponsor", "version", "versionDate")
ORGANIZATION = "organization"          # marks a folder that belongs to one organization (its text says which)
PROTOCOL = "protocol.json"             # what the file is: read from it, or confirmed by the hospital
CHOICE = "reuse.json"                  # {"choice": "saved" | "again" | "read", "copied": bool (saved only)}
CURRENT = "current.txt"                # beside brief/: the folder a new upload of the same file goes on with
#: Never copied: the first hospital's own file, what it said about it, and what its reading cost.
NOT_COPIED = ("00_source.pdf", "identity.json", PROTOCOL, CHOICE, "costs.jsonl", "costs_summary.json", "failed_calls.jsonl")

MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november",
          "december")
_WORD = r"([A-Za-z]{3,9})"
_ORDINAL = r"(\d{1,2})(?:st|nd|rd|th)?"


def _month(word: str) -> Optional[int]:
    word = word.casefold()
    word = "sep" if word == "sept" else word
    return next((n for n, name in enumerate(MONTHS, 1) if name.startswith(word)), None)


def _iso(year: Any, month: Any, day: Any) -> Optional[str]:
    try:
        return date(int(year), int(month or 0), int(day)).isoformat()
    except ValueError:
        return None


def read_day(text: Optional[str]) -> Dict[str, Any]:
    """The day a printed date means: ``{"day": ISO or None, "options": [the days it could mean]}``. Only one possible
    meaning counts as a day: 01/09/2019, a month without a day or a year of two digits stay open."""
    text = " ".join(str(text or "").split())
    found: List[List[str]] = []
    rest = text
    for pattern, days in (
            (r"(?<!\d)(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)", lambda a, b, c: [_iso(a, b, c)]),
            (rf"(?<!\d){_ORDINAL}(?:\s+of)?[\s\-./,]*{_WORD}[\s\-./,]*(\d{{4}})(?!\d)", lambda a, b, c: [_iso(c, _month(b), a)]),
            (rf"(?<![A-Za-z]){_WORD}[\s\-./,]*{_ORDINAL}[\s\-./,]+(\d{{4}})(?!\d)", lambda a, b, c: [_iso(c, _month(a), b)]),
            (r"(?<!\d)(\d{1,2})[-/. ]+(\d{1,2})[-/. ]+(\d{4})(?!\d)", lambda a, b, c: [_iso(c, b, a), _iso(c, a, b)])):
        for m in re.finditer(pattern, rest):
            found.append([d for d in days(*m.groups()) if d])
        rest = re.sub(pattern, " ", rest)
    options = list(dict.fromkeys(d for days_ in found for d in days_))
    return {"day": options[0] if len(options) == 1 and all(found) else None, "options": options}


def same_text(value: Optional[str]) -> str:
    """For comparing: capitals, spaces and dashes do not count."""
    text = unicodedata.normalize("NFKC", str(value or "")).casefold()
    return "".join(c for c in text if not c.isspace() and unicodedata.category(c) != "Pd" and c not in "\u2212\u00ad")


def same_version(value: Optional[str]) -> str:
    """"Version 3.0", "v3.0" and "3.0" are one version; "Amendment No. 2" is "Amendment 2", never "Version 2"."""
    text = unicodedata.normalize("NFKC", str(value or "")).casefold()
    text = re.sub(r"\b(?:protocol|number|no|nr)\b\.?|#", " ", text)
    text = re.sub(r"\b(?:version|ver)\b\.?|\bv\.?\s*(?=\d)", " ", text)
    return same_text(text) or same_text(value)


def same_phase(value: Optional[str]) -> str:
    text = re.sub(r"\b(iv|iii|ii|i)(?=[ab]?\b)", lambda m: {"i": "1", "ii": "2", "iii": "3", "iv": "4"}[m[1]],
                  str(value or "").casefold())
    return re.sub(r"phase|[^0-9a-z]", "", text)


def same_title(value: Optional[str]) -> str:
    return re.sub(r"[\W_]", "", unicodedata.normalize("NFKC", str(value or "")).casefold())


def known(info: Optional[dict]) -> bool:
    return bool(info) and all(info.get(k) for k in FIELDS)


def _key(*parts: str) -> str:
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()


def family(info: dict) -> str:
    """The same protocol of the same sponsor, whatever its version."""
    return _key(same_text(info["protocolId"]), same_text(info["sponsor"]))


def original_id(info: dict) -> str:
    return _key(family(info), same_version(info["version"]), info["versionDate"])


def differences(info: dict, original: dict) -> List[Dict[str, str]]:
    out = []
    for what, key, same in (("Title", "title", same_title), ("Phase", "phase", same_phase)):
        yours, saved = info.get(key), original.get(key)
        if yours and saved and same(yours) != same(saved):
            out.append({"what": what, "yours": yours, "saved": saved})
    return out


# ------------------------------------------------------------------------------------------------
# What a file is

def from_reading(got: dict) -> Dict[str, Any]:
    """The first-pages reading as the app keeps it. ``says`` is the printed date when it is not one clear day."""
    day = read_day(got.get("version_date"))
    out = {"protocolId": got.get("id"), "sponsor": got.get("sponsor"), "version": got.get("version"), "versionDate": day["day"],
           "title": got.get("title"), "phase": got.get("phase")}
    if got.get("version_date") and not day["day"]:
        out["says"], out["options"] = got["version_date"], day["options"]
    return out


def to_confirm(info: dict) -> Dict[str, Any]:
    """The screen "Which version is this?": what was read, and what the hospital has to fill in."""
    return {**{k: info.get(k) or "" for k in FIELDS}, "ask": [k for k in FIELDS if not info.get(k)],
            "dateSays": info.get("says") or "", "dateOptions": info.get("options") or []}


def read_json(path: Path) -> Optional[dict]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding="utf-8")


# ------------------------------------------------------------------------------------------------
# Folders: <work root>/<key>/brief; the key has the shape of a SHA-256, like the file's own hash that named it before

def own_key(sha: str, organization: str) -> str:
    """One organization's folder for one file."""
    return _key(sha, organization)


def kept_key(sha: str, organization: str) -> str:
    """One organization's part of an older folder that several organizations had shared."""
    return _key(sha, organization, "kept")


def new_folder(root: Path, key: str, organization: str, uploaders: List[str]) -> Path:
    folder = root / key
    (folder / "brief").mkdir(parents=True, exist_ok=True)
    (folder / ORGANIZATION).write_text(organization, encoding="utf-8")
    if not (folder / "uploaders.json").is_file():
        write_json(folder / "uploaders.json", uploaders)
    return folder


def current(root: Path, base: str) -> str:
    try:
        key = (root / base / CURRENT).read_text(encoding="utf-8").strip()
    except OSError:
        return base
    return key if (root / key / "brief").is_dir() else base


def another_reading(root: Path, base: str, key: str, organization: str, uploaders: List[str]) -> str:
    """A new, empty folder for the same file: nothing of the earlier reading is in it, and the earlier one stays as it is."""
    made = _key(base, uuid.uuid4().hex)
    folder = new_folder(root, made, organization, uploaders)
    for name in ("00_source.pdf", "identity.json", PROTOCOL):
        if (root / key / "brief" / name).is_file():
            shutil.copy2(root / key / "brief" / name, folder / "brief" / name)
    (root / base).mkdir(parents=True, exist_ok=True)
    (root / base / CURRENT).write_text(made, encoding="utf-8")
    return made


def read_before(run: Path) -> bool:
    """Something of the long reading is here, not only the pages and what the file is."""
    return any(run.glob("[1-9]*_*.json")) or (run / "handoff").is_dir() or (run / "spec").is_dir()


# ------------------------------------------------------------------------------------------------
# The untouched original

def original_dir(root: Path, folder: str) -> Path:
    return root / "originals" / folder


def original_fields(info: dict) -> Dict[str, Any]:
    return {"family": family(info), **{k: info.get(k) for k in (*FIELDS, "title", "phase")}}


def keep_original(root: Path, run: Path) -> str:
    """Copy this first reading as it is now; the name of the copy's folder."""
    folder = uuid.uuid4().hex
    try:
        shutil.copytree(run, original_dir(root, folder) / "brief", ignore=shutil.ignore_patterns(*NOT_COPIED))
    except OSError:
        shutil.rmtree(original_dir(root, folder), ignore_errors=True)
        raise
    return folder


def copy_original(root: Path, folder: str, run: Path) -> None:
    shutil.copytree(original_dir(root, folder) / "brief", run, dirs_exist_ok=True)


def own_protocol(run: Path, protocol: dict) -> dict:
    """The protocol as this organization's own file names it. On a copy that is also its ID, title and sponsor."""
    info = read_json(run / PROTOCOL) or {}
    if not (info.get("version") or info.get("versionDate")):
        return protocol
    copied = (read_json(run / CHOICE) or {}).get("choice") == "saved"
    own = {"version": info.get("version")} | ({"id": info.get("protocolId"), "title": info.get("title"), "sponsor": info.get("sponsor")} if copied else {})
    return {**protocol, **{k: v for k, v in own.items() if v}, "versionDate": info.get("versionDate")}


def names_in(text: str, names: List[str]) -> bool:
    text = " ".join(str(text or "").casefold().split())
    return any(re.search(rf"(?<!\w){re.escape(' '.join(n.casefold().split()))}(?!\w)", text) for n in names if n and n.strip())
