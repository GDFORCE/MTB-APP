"""Windows safety: UTF-8 everywhere, no empty 'finished' files after a crash."""
import asyncio
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fileio import has_content, write_atomic  # noqa: E402


def test_every_text_read_write_is_utf8():
    """Windows defaults to cp1252, which can't store ≤ ± β ₁ (common in protocols).
    Every read_text / write_text / open(...) in the code must name the encoding."""
    bad = []
    for f in ROOT.rglob("*.py"):
        if "tests" in f.parts:
            continue
        src = f.read_text(encoding="utf-8")
        for m in re.finditer(r"\.(read_text|write_text)\(|(?<![\w.])open\(", src):
            # take the full call (balanced parentheses) and check it names an encoding
            i, depth = m.end(), 1
            while depth and i < len(src):
                depth += {"(": 1, ")": -1}.get(src[i], 0); i += 1
            call = src[m.start():i]
            if "encoding=" not in call and "rb" not in call and "wb" not in call:
                bad.append(f"{f.name}:{src[:m.start()].count(chr(10)) + 1}: {call[:60]}")
    assert not bad, "missing encoding=:\n" + "\n".join(bad)


def test_write_atomic_keeps_special_characters_and_leaves_no_tmp(tmp_path):
    p = tmp_path / "x.json"
    write_atomic(p, '{"t": "UAS7 ≤ 6, ±3 days, β-hCG, H₁"}')
    assert p.read_text(encoding="utf-8") == '{"t": "UAS7 ≤ 6, ±3 days, β-hCG, H₁"}'
    assert not list(tmp_path.glob("*.tmp"))


def test_empty_file_from_a_crash_is_not_done(tmp_path):
    p = tmp_path / "01_parse.json"
    p.write_text("", encoding="utf-8")             # what the Windows crash left behind
    assert not has_content(p)
    p.write_text("{}", encoding="utf-8")
    assert has_content(p)


def test_cached_stage_reruns_when_checkpoint_is_empty(tmp_path):
    import run_extract
    (tmp_path / "10_skeleton.json").write_text("", encoding="utf-8")
    calls = []

    async def make():
        calls.append(1); return "fresh"
    out = asyncio.run(run_extract.cached(tmp_path, "narrative", str, make))   # str stage for simplicity
    assert out == "fresh" and calls == [1]
    (tmp_path / "60_narrative.md").write_text("", encoding="utf-8")
    assert asyncio.run(run_extract.cached(tmp_path, "narrative", str, make)) == "fresh" and calls == [1, 1]
