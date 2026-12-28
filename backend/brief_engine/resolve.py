"""Reviewer answers open conflicts (MCQ) BEFORE the narrative and handoff are written.

Pipeline position:  ... merge -> checks/fix (45_brief_fixed.json) -> [REVIEW] -> narrative -> handoff

Answers live in runs/<id>/50_answers.json  ({conflict_id: {question, answer}}), separate from the brief,
so re-running merge/fix keeps them (re-applied by id when the question is unchanged).

    questions(run)        -> open MCQs (question, options with [0] = recommended, both protocol quotes)
    apply(run, answers)   -> saves answers; clears any stale narrative/handoff; returns ids still open
    pending(run)          -> ids still unanswered
    with_answers(run, b)  -> brief with answers filled in (used by run_extract before the narrative)

Terminal fallback (no UI):   python resolve.py runs/bp11_301
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

from render import block_index, load as load_doc
from schema import Brief

BRIEF = "45_brief_fixed.json"
ANSWERS = "50_answers.json"


def _brief(run: Path) -> Brief:
    return Brief.model_validate_json((run / BRIEF).read_text(encoding="utf-8"))


def _answers(run: Path) -> dict:
    p = run / ANSWERS
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def with_answers(run: str | Path, b: Brief | None = None) -> Brief:
    """Fill conflict.answer from 50_answers.json (only if the question text still matches)."""
    run = Path(run)
    b = (b or _brief(run)).model_copy(deep=True)
    saved = _answers(run)
    for c in b.conflicts:
        s = saved.get(c.id)
        if c.needs_human and s and s.get("answer") and s.get("question") == (c.question or c.issue):
            c.answer, c.resolved_by = s["answer"], "human"
    return b


def pending(run: str | Path) -> list[str]:
    return [c.id for c in with_answers(run).conflicts if c.needs_human and not c.answer]


def _quote(side, idx: dict) -> dict | None:
    if not side:
        return None
    text = " ".join(idx[x]["text"] for x in side.src.blocks if x in idx).strip() or side.text
    return {"pages": sorted(set(side.src.pages)), "summary": side.text, "protocol_text": text[:1200]}


def questions(run: str | Path) -> list[dict]:
    run = Path(run)
    b = with_answers(run)
    idx = _index(run)
    return [_shown(c, idx) for c in b.conflicts if c.needs_human and not c.answer]


def answered(run: str | Path) -> list[dict]:
    """The questions a person answered, as ``questions`` gives them plus ``answer`` {option} or {text}: shown to check
    when another organization copies a saved schedule (2026-12-27)."""
    run = Path(run)
    b = with_answers(run)
    idx = _index(run)
    out = []
    for c in b.conflicts:
        if c.needs_human and c.answer:
            opts = c.options or [c.assumption]
            out.append(_shown(c, idx) | {"answer": {"option": opts.index(c.answer)} if c.answer in opts else {"text": c.answer}})
    return out


def _index(run: Path) -> dict:
    parse = run / "01_parse.json"
    return block_index(load_doc(json.loads(parse.read_text(encoding="utf-8")))) if parse.exists() else {}


def _shown(c, idx: dict) -> dict:
    opts = c.options or [c.assumption]
    return {"id": c.id, "question": c.question or c.issue, "issue": c.issue,
            "options": [{"index": i, "text": t, "recommended": i == 0} for i, t in enumerate(opts)],
            "allow_custom": True, "side_a": _quote(c.side_a, idx), "side_b": _quote(c.side_b, idx)}


def apply(run: str | Path, answers: dict[str, dict]) -> list[str]:
    """answers = {"C1": {"option": 0}} or {"C1": {"text": "..."}}. Returns ids still open."""
    run = Path(run)
    b = _brief(run)
    by_id = {c.id: c for c in b.conflicts}
    saved = _answers(run)
    for cid, a in answers.items():
        c = by_id.get(cid)
        if c is None or not c.needs_human:
            raise KeyError(f"no open question {cid}")
        opts = c.options or [c.assumption]
        if a.get("option") is not None:
            i = int(a["option"])
            if not 0 <= i < len(opts):
                raise ValueError(f"{cid}: option {i} out of range 0..{len(opts) - 1}")
            ans = opts[i]
        elif (a.get("text") or "").strip():
            ans = a["text"].strip()
        else:
            raise ValueError(f"{cid}: give 'option' or non-empty 'text'")
        saved[cid] = {"question": c.question or c.issue, "answer": ans}
    (run / ANSWERS).write_text(json.dumps(saved, indent=2, ensure_ascii=False), encoding="utf-8")
    # anything written from older answers is now stale
    for stale in ("55_brief_final.json", "55_apply_log.json", "60_narrative.md"):
        (run / stale).unlink(missing_ok=True)
    for folder in ("handoff", "template"):       # a template exists only when an answer is changed later
        shutil.rmtree(run / folder, ignore_errors=True)
    return pending(run)


def _cli(run: str):
    qs = questions(run)
    if not qs:
        print("No open questions.")
        return
    answers = {}
    for q in qs:
        print(f"\n{q['id']}: {q['question']}")
        for side in ("side_a", "side_b"):
            if q[side]:
                print(f"  {side[-1].upper()} (p{', p'.join(map(str, q[side]['pages']))}): {q[side]['protocol_text'][:300]}")
        for o in q["options"]:
            print(f"  [{o['index'] + 1}] {o['text']}" + ("  (recommended)" if o["recommended"] else ""))
        raw = input("  number, or type your own answer: ").strip()
        answers[q["id"]] = {"option": int(raw) - 1} if raw.isdigit() else {"text": raw}
    left = apply(run, answers)
    print("\nSaved." + (f" Still open: {left}" if left else f" All answered. Now run: python run_extract.py {run}"))


if __name__ == "__main__":
    _cli(sys.argv[1])
