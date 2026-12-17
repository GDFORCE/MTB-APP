"""Protocol checker for the single test (2026-12-16, owner; prompt docs/brief-protocol-checker-prompt-2026-12-16.md).

The test writer builds the protocol tests from the brief, so a brief error can be copied into a test, and code written
from the same brief then passes it ("same misreading on both sides"). After the tests are written, one cheap-model
request per test batch reads ONLY the protocol pages and the tests (records + expected results, never the brief) and
answers per test `matches` / `contradicts` / `not_stated` with a quote, plus (once per run) the date-changing rules
and important cases no test covers.

Code rules (free):
- every number in an expected date (`days`/`months`) must be stated in the test's quote or the assertion's own quote
  (or be a multiple of a stated number, e.g. "every 4 weeks" -> 28, 56, 84; weeks count 7 days); otherwise the test
  is set aside and listed: it is not evidence;
- quotes go through the one quote check (quotes.on_page) and need 4+ words.

What happens:
- contradicts (quote on its page): the test is dropped (set_aside) and its cases listed as a likely brief error in
  brief_gaps and to review; a contradiction without a usable quote keeps the test and is listed to review;
- not_stated: kept only when a reviewer answer (an answered brief conflict) names an id the point is about,
  otherwise set aside and listed;
- a missed case whose ids the brief has becomes the required case `missed:<slug>` and the test writer gets ONE extra
  round for those cases only (the new tests are judged too, without asking for coverage again); a missed case needing
  an id the brief lacks goes to brief_gaps, not to the tests.
Everything is saved in the locked template/protocol_tests.json under `protocol_check`, so a resumed run never asks
again and `engine_cli recheck` reruns the tests for free. BRIEF_PROTOCOL_CHECK=0 turns it off;
BRIEF_PROTOCOL_CHECK_MODEL picks the model (cheap model by default).
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

import protocol_suite
import quotes
from llm import CHEAP

BATCH = 20            # tests per checker request
MAX_MISSED = 10


def enabled() -> bool:
    return (os.getenv("BRIEF_PROTOCOL_CHECK") or "1").strip().lower() not in ("0", "false", "off", "no")


def model() -> str:
    return (os.getenv("BRIEF_PROTOCOL_CHECK_MODEL") or "").strip() or CHEAP


class Verdict(BaseModel):
    test: str
    verdict: Literal["matches", "contradicts", "not_stated"]
    page: int = 0
    quote: str = ""
    reason: str = ""
    about: list[str] = []


class Missed(BaseModel):
    slug: str
    kind: Literal["untested_rule", "missed_case"] = "missed_case"
    story: str
    page: int
    quote: str
    changes_dates: bool = True
    needs: list[str] = []


class CheckReply(BaseModel):
    """The protocol checker's answer: one verdict per test; `missed` only when the request asks the coverage questions."""
    verdicts: list[Verdict]
    missed: list[Missed] = []


# ---------------------------------------------------------------- code rules
def _numbers_allowed(texts: list[str]) -> set[int]:
    return {int(n) for t in texts for n in quotes.numbers(t)}


def _stated(n: int, allowed: set[int]) -> bool:
    """n days (or months) is stated by the quote: the number itself, or k x a stated number (k <= 12), or k x 7 x a
    stated number of weeks. A stated 1 allows only 1 and 7 (a "1" would otherwise allow everything)."""
    if n == 0 or n in allowed:
        return True
    for a in allowed:
        if a <= 0:
            continue
        ks = range(1, 13) if a >= 2 else (1,)
        if any(n == k * a or n == k * 7 * a for k in ks):
            return True
    return False


def number_problems(test: dict) -> list[str]:
    """Expected-date numbers the test's quote (or the assertion's own quote) does not state."""
    out = []
    for e in test.get("expect") or []:
        if not isinstance(e, dict):
            continue
        allowed = _numbers_allowed([str(test.get("quote") or ""), str(e.get("quote") or "")])
        dates = [e.get("date")] + list(e.get("dates") or [])
        for d in dates:
            if not isinstance(d, dict):
                continue
            unit = "months" if "months" in d else "days"
            n = d.get(unit)
            if type(n) is int and not _stated(abs(n), allowed):
                out.append(f"{e.get('visit') or e.get('activity') or 'row'}: {d.get('from')} + {n} {unit} - "
                           f"{abs(n)} is not stated in the test's quote")
    return out


def quote_ok(pg: dict, page: int, quote: str) -> bool:
    from specmethod.reader import quote_problem          # the one quote check (quotes.py) used everywhere
    return type(page) is int and isinstance(quote, str) and quote_problem(pg, page, quote) is None


def slug(text: str) -> str:
    return "-".join(re.findall(r"[a-z0-9]+", str(text or "").lower()))[:60] or "case"


def brief_ids(brief: dict) -> dict[str, list[str]]:
    return {"visits": [str(v["id"]) for v in brief.get("visits") or [] if v.get("id")],
            "inputs": [str(i["id"]) for i in brief.get("inputs") or [] if i.get("id")],
            "decisions": [str(d["id"]) for d in brief.get("decisions") or [] if d.get("id")],
            "events": [str(e["id"]) for e in brief.get("events") or [] if e.get("id")]}


def answered_conflicts(brief: dict) -> list[dict]:
    """Reviewer answers: brief conflicts with an answer, with every brief id their text names."""
    every = {i for ids in brief_ids(brief).values() for i in ids}
    out = []
    for c in brief.get("conflicts") or []:
        if not isinstance(c, dict) or not c.get("answer"):
            continue
        text = json.dumps(c, ensure_ascii=False)
        named = {i for i in every if re.search(rf"(?<![A-Za-z0-9_]){re.escape(i)}(?![A-Za-z0-9_])", text)}
        out.append({"id": c.get("id"), "ids": named})
    return out


def requirement(item: dict) -> dict:
    """The required case a kept missed case becomes (key `missed:<slug>`)."""
    return {"missed": True, "kind": item.get("kind"), "scenario": item.get("story"), "pages": [item.get("page")],
            "quote": item.get("quote"), "changes_dates": item.get("changes_dates", True)}


# ---------------------------------------------------------------- requests
def prefix(run: Path, brief: dict) -> str:
    from specmethod.reader import instructions, pages, spec_pages

    text, sent = spec_pages(pages(run))
    ids = brief_ids(brief)
    return (instructions("protocol_check") + f"\n\n# SOURCE PROTOCOL ({sent})\n{text}\n\n# IDS THE PROGRAM USES\n"
            + "\n".join(f"{k}: {', '.join(v) or '-'}" for k, v in ids.items()))


def _test_view(t: dict) -> dict:
    """What the checker sees of a test: never `covers` (case keys carry the brief's wording)."""
    return {k: t[k] for k in ("id", "story", "record", "today", "expect", "quote", "page") if k in t}


def payload(batch: list[dict], every: list[dict], coverage: bool) -> str:
    return ((("# ALL TESTS (id: story)\n" + "\n".join(f"{t['id']}: {t.get('story') or ''}" for t in every) + "\n\n")
             if coverage else "")
            + "# TESTS TO JUDGE\n" + json.dumps([_test_view(t) for t in batch], ensure_ascii=False, separators=(",", ":"))
            + ("\n\nALSO ANSWER THE COVERAGE QUESTIONS (section 2) in `missed`." if coverage
               else "\n\nAnswer `missed: []`: the coverage questions are not asked in this request."))


async def _ask(llm, pre: str, pay: str) -> CheckReply:
    from specmethod.reader import SYSTEM

    return await llm.call(stage="protocol_check", model=model(), system=SYSTEM, prefix=pre, payload=pay, out=CheckReply)


# ---------------------------------------------------------------- applying the answers
def apply(doc: dict, brief: dict, pg: dict, todo: list[dict], replies: list[CheckReply], *, coverage: bool) -> dict:
    """Code decides what each verdict does to the locked suite (doc changed in place); returns the missed cases kept."""
    state = doc.setdefault("protocol_check", {"verdicts": [], "review": [], "brief_gaps": [], "counts": {}})
    by_test = {}
    for r in replies:
        for v in r.verdicts:
            by_test.setdefault(v.test, v)
    settled = answered_conflicts(brief)
    keep, drop = [], {}
    todo_ids = {t["id"] for t in todo}
    for t in doc["tests"]:
        if t["id"] not in todo_ids:
            keep.append(t)
            continue
        entry = {"test": t["id"], "story": t.get("story")}
        nums = number_problems(t)
        v = by_test.get(t["id"])
        if nums:
            drop[t["id"]] = [f"protocol checker (code): {n}" for n in nums]
            entry.update(verdict="numbers", outcome="set aside", reason="; ".join(nums))
        elif v is None:
            entry.update(verdict="none", outcome="kept")
            state["review"].append(f"{t['id']}: the protocol checker gave no verdict")
        elif v.verdict == "contradicts" and quote_ok(pg, v.page, v.quote):
            drop[t["id"]] = [f"protocol checker: the protocol contradicts this test - {v.reason} (p{v.page}: \"{v.quote}\")"]
            entry.update(verdict="contradicts", outcome="dropped", reason=v.reason, page=v.page, quote=v.quote)
            state["brief_gaps"].append({"kind": "likely_brief_error", "needs": [f"likely brief error: {v.reason}"],
                                        "cases": list(t.get("covers") or []), "story": t.get("story"),
                                        "page": v.page, "quote": v.quote, "test": t["id"]})
            state["review"].append(f"{t['id']}: likely brief error - the protocol says otherwise: {v.reason} "
                                   f"(p{v.page}: \"{v.quote}\"); test dropped")
        elif v.verdict == "contradicts":
            entry.update(verdict="contradicts", outcome="kept (no usable quote)", reason=v.reason)
            state["review"].append(f"{t['id']}: the checker says the protocol contradicts it ({v.reason}) but its quote "
                                   f"is not on p{v.page}; test kept")
        elif v.verdict == "not_stated":
            about = set(v.about) | {x for x in re.findall(r"[A-Za-z0-9_]+", v.reason)}
            by = [c["id"] for c in settled if about & c["ids"]]
            if by:
                entry.update(verdict="not_stated", outcome=f"kept (reviewer answer {', '.join(map(str, by))})", reason=v.reason)
            else:
                drop[t["id"]] = [f"protocol checker: the protocol does not state this - {v.reason}"]
                entry.update(verdict="not_stated", outcome="set aside", reason=v.reason)
                state["review"].append(f"{t['id']}: the protocol does not state what this test expects ({v.reason}); "
                                       "set aside (no reviewer answer settles it)")
        else:
            ok = quote_ok(pg, v.page, v.quote)
            entry.update(verdict="matches", outcome="kept", page=v.page, quote=v.quote)
            if not ok:
                state["review"].append(f"{t['id']}: matches, but the checker's quote is not on p{v.page}")
        state["verdicts"].append(entry)
        if t["id"] not in drop:
            keep.append(t)
    doc["tests"] = keep
    doc["set_aside"] = list(doc.get("set_aside") or []) + [
        {**t, "set_aside": drop[t["id"]]} for t in todo if t["id"] in drop]
    state["counts"].update({k: sum(e["verdict"] == k for e in state["verdicts"]) for k in ("matches", "contradicts", "not_stated", "numbers", "none")})
    if not coverage:
        return {}
    ids = {i for v in brief_ids(brief).values() for i in v}
    kept: dict[str, Missed] = {}
    for r in replies:
        for m in r.missed:
            if not m.story.strip() or not quote_ok(pg, m.page, m.quote):
                state["review"].append(f"missed case dropped (no quote of 4+ words found on p{m.page}): {m.story[:120]}")
                continue
            key = f"missed:{slug(m.slug or m.story)}"
            kept.setdefault(key, m)
    ranked = sorted(kept.items(), key=lambda kv: not kv[1].changes_dates)[:MAX_MISSED]
    out = {}
    for key, m in ranked:
        lacking = [n for n in m.needs if n.strip().upper().startswith("NEW") or n.strip() not in ids]
        item = {"key": key, "kind": m.kind, "story": m.story, "page": m.page, "quote": m.quote,
                "changes_dates": m.changes_dates, "needs": m.needs}
        if lacking:
            state["brief_gaps"].append({"kind": "missed_case", "needs": lacking, "cases": [key], "story": m.story,
                                        "page": m.page, "quote": m.quote})
            item["outcome"] = "brief gap"
        else:
            out[key] = requirement(item)
            item["outcome"] = "required case"
            item["requirement"] = out[key]
        state.setdefault("missed", []).append(item)
    return out


async def run(run_dir: Path, llm, docs: dict) -> dict:
    """Check every test not judged yet; once per run, ask for missed cases and give the writer one round for them."""
    import asyncio

    from specmethod.reader import pages
    from template_writer import writer_brief_md
    from code_tests import ids_from_brief

    if not enabled():
        return docs
    brief, pg = docs["brief"], pages(run_dir)
    pre = prefix(run_dir, brief)

    async def judge(doc: dict, coverage: bool) -> dict:
        state = doc.get("protocol_check") or {}
        judged = {e["test"] for e in state.get("verdicts") or []}
        todo = [t for t in doc["tests"] if t["id"] not in judged]
        if not todo and not coverage:
            return {}
        chunks = [todo[i:i + BATCH] for i in range(0, len(todo), BATCH)] or [[]]
        replies = await asyncio.gather(*(_ask(llm, pre, payload(chunk, doc["tests"], coverage and n == 0))
                                         for n, chunk in enumerate(chunks)))
        found = apply(doc, brief, pg, todo, list(replies), coverage=coverage)
        doc["protocol_check"]["coverage_asked"] = doc["protocol_check"].get("coverage_asked") or coverage
        doc["brief_gaps"] = protocol_suite.brief_gaps(doc["set_aside"], pg) + list(doc["protocol_check"]["brief_gaps"])
        protocol_suite.save(run_dir, doc)
        return found

    doc = docs["primary"]
    await judge(doc, coverage=not (doc.get("protocol_check") or {}).get("coverage_asked"))
    # the one extra round: missed cases kept as required cases that are not requirements yet. Decided from the saved
    # state, not a flag set before asking: a run stopped while the round was being written asks it again on resume,
    # and once written the keys are requirements, so it is never asked twice.
    pending = {m["key"]: m.get("requirement") or requirement(m) for m in (doc.get("protocol_check") or {}).get("missed") or []
               if m.get("outcome") == "required case" and m["key"] not in doc["requirements"]}
    pending.update(retry_refused(doc, pending))
    if pending:
        brief_md = writer_brief_md((run_dir / "handoff" / "brief.md").read_text(encoding="utf-8"))
        doc = await protocol_suite.write(run_dir, llm, brief, brief_md, ids_from_brief(brief),
                                         supplement=pending, previous=doc)
        doc["protocol_check"]["missed_round_done"] = True
        doc["protocol_check"]["missed_round"] = sorted(pending)
        protocol_suite.save(run_dir, doc)
        await judge(doc, coverage=False)          # the new tests are checked too (no new coverage questions)
    docs["primary"] = doc
    return docs


def retry_refused(doc: dict, pending: dict) -> dict:
    """Situations plan: a case whose only test was refused because its expectation contradicts its own record (code,
    free) is asked again in the same one extra round, with the reason; before, the case was simply left uncovered
    (CG03 2026-12-16: the D8 progression test expected an attended cycle cancelled, so D8 lost its only test)."""
    state = doc.get("protocol_check") or {}
    if protocol_suite.plan() != "situations" or state.get("missed_round_done"):
        return {}
    covered = {k for t in doc["tests"] for k in t.get("covers") or [] if isinstance(k, str)}
    out = {}
    for t in doc.get("set_aside") or []:
        why = [w for w in t.get("set_aside") or [] if isinstance(w, str) and "but the record gives" in w]
        for k in (t.get("covers") or []) if why else []:
            if isinstance(k, str) and k in doc["requirements"] and k not in covered and k not in pending:
                out[k] = {**doc["requirements"][k], "retry": f"an earlier test ({t.get('story')}) was refused: {'; '.join(why)}"}
    return out


def summary(doc: dict) -> dict:
    state = doc.get("protocol_check") or {}
    return {"counts": state.get("counts") or {}, "missed": state.get("missed") or [],
            "missed_round": state.get("missed_round") or [], "brief_gaps": state.get("brief_gaps") or [],
            "review": state.get("review") or []}
