"""Step 3 in the app: the AI writes the trial's template (schedule.py) from the finished brief.

    python template_writer.py <run_dir>          # needs <run_dir>/handoff/brief.md and brief.json

Writes schedule.py and the writer's notes under <run_dir>/template/. After the first write the template is checked
(template_runner.py check, its own isolated process: every S-rule must take effect in an example patient and be shown
at every visit it concerns). Since 2026-12-10 (code_tests.py) test patients with expected results are written from the
protocol before any code; the writer gets the locked set, a second set runs unseen, and both run on every attempt.
While rules are missing or tests fail the writer gets the report, the failed tests and its own code back, up to
BRIEF_TEMPLATE_FIX_ROUNDS more calls (default 6, 0 = write once; the same failures 3 times also stop it); the copy with
the fewest missing rules and failed tests is kept.
The verdict is saved in status.json for the review screen; it never blocks using the template (owner's decision).
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

from pydantic import BaseModel

from fileio import write_atomic
from llm import LLM, STRONG, prompt

HERE = Path(__file__).resolve().parent
SYSTEM = ("You write Python code that implements a clinical-trial visit schedule exactly as a written spec states. "
          "You never invent clinical behaviour, and you return only what the response format asks for.")
CHECK_TIMEOUT_S = int(os.getenv("BRIEF_TEMPLATE_CHECK_TIMEOUT", "300"))
# The whole protocol goes to the writer when its pages fit this many tokens; otherwise only the pages the brief cites.
# Measured 2026-12-09 (o200k tokens): Picankibart 15k, MDMA 38k, ARENA 151k (ARENA's cited pages: 44k).
PROTOCOL_TOKENS = int(os.getenv("BRIEF_TEMPLATE_PROTOCOL_TOKENS", "60000"))


def tokens(text: str) -> int:
    try:
        import tiktoken
        return len(tiktoken.get_encoding("o200k_base").encode(text))
    except Exception:  # noqa: BLE001 - an estimate is enough to choose what to send
        return len(text) // 4


def protocol_pages(run: Path) -> dict[str, dict] | None:
    """{page number: {"md": the page as the pipeline read it (page-marked, block ids), "text": LlamaParse's own text}}
    from 01_parse.json, kept in handoff/protocol_pages.json (made on first use). None when the run has no parse."""
    saved = run / "handoff" / "protocol_pages.json"
    if saved.exists():
        return json.loads(saved.read_text(encoding="utf-8"))
    parse = run / "01_parse.json"
    if not parse.exists():
        return None
    import render
    doc = render.load(json.loads(parse.read_text(encoding="utf-8")))
    pages = {str(page.number): {"md": render.page_md(doc, page), "text": page.source_text or ""} for page in doc.pages}
    saved.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(saved, json.dumps(pages, ensure_ascii=False))
    return pages


def cited_pages(brief: dict) -> list[int]:
    """Every page any record of brief.json cites (src.pages, `more` pages, conflict sides)."""
    found: set[int] = set()

    def walk(x):
        if isinstance(x, dict):
            if isinstance(x.get("pages"), list):
                found.update(n for n in x["pages"] if isinstance(n, int))
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(brief)
    return sorted(found)


def request_prefix(run: Path) -> tuple[str, dict]:
    """What the writer reads (2026-12-09): the instructions, brief.md (the complete description), the whole brief.json
    (the index: ids and names) and the protocol pages, the whole protocol when it fits PROTOCOL_TOKENS, else every
    page the brief cites. Returns the prefix and what was sent, with token counts (saved as template/request.json)."""
    handoff = run / "handoff"
    instructions = prompt("template_writer")
    brief_md = (handoff / "brief.md").read_text(encoding="utf-8")
    brief_json = ""
    brief: dict = {}
    if (handoff / "brief.json").exists():
        brief = json.loads((handoff / "brief.json").read_text(encoding="utf-8"))
        brief_json = json.dumps(brief, ensure_ascii=False, separators=(",", ":"))
    pages = protocol_pages(run) or {}
    whole = "\n\n".join(pages[k]["md"] for k in sorted(pages, key=int))
    info = {"brief_md_tokens": tokens(brief_md), "brief_json_tokens": tokens(brief_json),
            "instructions_tokens": tokens(instructions), "protocol_pages_total": len(pages),
            "protocol_tokens_whole": tokens(whole) if whole else 0, "protocol_budget": PROTOCOL_TOKENS}
    if not pages:
        text, info["pages_sent"], info["pages"] = "", "none (no 01_parse.json in the run)", []
    elif info["protocol_tokens_whole"] <= PROTOCOL_TOKENS:
        text, info["pages_sent"], info["pages"] = whole, "whole protocol", sorted(int(k) for k in pages)
    else:
        cited = [n for n in cited_pages(brief) if str(n) in pages]
        text = "\n\n".join(pages[str(n)]["md"] for n in cited)
        info["pages_sent"], info["pages"] = "pages the brief cites", cited
    info["protocol_tokens_sent"] = tokens(text) if text else 0
    prefix = (instructions + "\n\n# BRIEF (brief.md: the complete description of the schedule logic)\n" + brief_md
              + "\n\n# BRIEF INDEX (brief.json: ids, names and links; may be narrower than the text or wrong)\n"
              + brief_json)
    if text:
        prefix += f"\n\n# PROTOCOL PAGES ({info['pages_sent']}, as the pipeline read them)\n" + text
    info["total_tokens"] = tokens(prefix)
    return prefix, info


class TemplateOut(BaseModel):
    code: str
    notes: str


def fix_rounds() -> int:
    try:
        return max(0, int(os.getenv("BRIEF_TEMPLATE_FIX_ROUNDS", "6")))
    except ValueError:
        return 6


def run_check(code_path: Path, handoff: Path) -> dict:
    """template_runner.py check in its own isolated process: {passed, report, rules}. The protocol pages (for the
    quotes in BRIEF_DISAGREEMENTS) are made from the run's 01_parse.json when they are not there yet."""
    try:
        try:
            protocol_pages(handoff.parent)
        except Exception:  # noqa: BLE001 - without pages the quotes are reported as not checked
            pass
        pages = handoff / "protocol_pages.json"
        done = subprocess.run([sys.executable, "-I", str(HERE / "template_runner.py"), "check", str(code_path),
                               str(handoff / "brief.md"), str(handoff / "brief.json"),
                               *([str(pages)] if pages.exists() else [])],
                              capture_output=True, text=True, encoding="utf-8", timeout=CHECK_TIMEOUT_S)
        result = json.loads(done.stdout.strip().splitlines()[-1])
        sim = (result.get("rules") or {}).pop("simulation", None)
        if sim:                       # every made-up patient goes to simulation.json; the verdict keeps a summary
            result["simulation"] = sim
            try:                      # every whole path, for a person to read against the protocol
                from template_runner import walkthrough_md
                result["walkthrough"] = walkthrough_md(sim, json.loads((handoff / "brief.json").read_text(encoding="utf-8")),
                                                     result.get("rules"))
            except Exception:  # noqa: BLE001 - the walkthrough is a reading aid; never fail the check for it
                pass
            result["rules"]["simulation"] = {"patients": sim.get("patients"), "problems": len(sim.get("problems") or []),
                                             "review": sim.get("review") or []}
        return result
    except subprocess.TimeoutExpired:
        return {"passed": False, "report": [f"TIMEOUT: the check did not finish within {CHECK_TIMEOUT_S} s"], "rules": {}}
    except (ValueError, IndexError):
        return {"passed": False, "report": ["The check crashed"], "rules": {}}


def missing(result: dict) -> int:
    """How far a template is from complete: rules that never act + rules not shown at their visits (crash = worst)."""
    rules = result.get("rules") or {}
    if not rules:
        return 10 ** 6
    return len(rules.get("notActing") or []) + len(rules.get("unshown") or {}) + (0 if result.get("passed") else 1)


def fix_payload(code: str, result: dict) -> str:
    report = "\n".join(result.get("report") or [])
    return ("Your schedule.py below did not pass the app's check. Implement EVERY rule the report lists: make each one "
            "take effect in an example patient (add RULE_EXAMPLES where no path example triggers it) and list every "
            "rule's state in `conditions` on every visit row it concerns. Keep everything that already works. Return "
            "the complete corrected file.\n\n# CHECK REPORT\n" + report + "\n\n# YOUR schedule.py\n```python\n" + code
            + "\n```")


async def write_template(run: Path, llm) -> dict:
    import code_tests
    handoff, out = run / "handoff", run / "template"
    out.mkdir(parents=True, exist_ok=True)
    prefix, sent = request_prefix(run)
    write_atomic(out / "request.json", json.dumps(sent, ensure_ascii=False, indent=1))
    docs = await code_tests.prepare(run, llm) if code_tests.enabled() and (handoff / "brief.json").exists() else None
    payload = "Write the complete schedule.py now." + (code_tests.first_payload(docs) if docs else "")
    best: dict | None = None
    history = []
    seen: dict = {}
    stop = "passed"
    for attempt in range(1 + fix_rounds()):
        got: TemplateOut = await llm.call(stage="template", model=STRONG, system=SYSTEM, prefix=prefix,
                                          payload=payload, out=TemplateOut)
        code = got.code.strip()
        if not code:
            if best is None and attempt == 0:
                raise ValueError("The model returned an empty schedule template")
            continue
        candidate = out / f"attempt_{attempt + 1}.py"
        write_atomic(candidate, code + "\n")
        result = run_check(candidate, handoff) if (handoff / "brief.json").exists() else {"passed": None, "report": []}
        tests = code_tests.evaluate(run, candidate, docs) if docs else None
        sc = missing(result) + (code_tests.score(tests) if tests else 0)
        history.append({"round": attempt + 1, "passed": result.get("passed"), "report": result.get("report") or [],
                        "rules": result.get("rules") or {}, "score": sc,
                        **({"failed_tests": len(tests["fails"]), "failed_second": len(tests["second_fails"])} if tests else {})})
        if best is None or sc < best["score"]:
            best = {"code": code, "notes": got.notes, "result": result, "round": attempt + 1, "tests": tests, "score": sc}
        if result.get("passed") is not False and not (tests and (tests["fails"] or tests["second_fails"])):
            break
        sig = json.dumps([sorted(f"{f['test']}/{f['visit']}" for f in (tests["fails"] + tests["second_fails"])) if tests else [],
                          (result.get("rules") or {}).get("notActing") or [], sorted((result.get("rules") or {}).get("unshown") or {})])
        seen[sig] = seen.get(sig, 0) + 1
        if seen[sig] >= 3:
            stop = "the same failures came back 3 times: a person must look"
            break
        if attempt == fix_rounds():
            stop = f"budget used ({fix_rounds()} fix rounds)"
            break
        payload = fix_payload(code, result) + ("\n\n" + code_tests.failure_text(tests) if tests else "")
    assert best is not None
    result = best["result"]
    report = list(result.get("report") or [])
    tests = best["tests"]
    passed = result.get("passed")
    if tests:
        report += code_tests.report_lines(tests, docs)
        if tests["fails"] or tests["second_fails"]:
            passed = False
    report.append(f"Writer  {len(history)} round(s); best round {best['round']}; {'done' if passed else stop}")
    metadata = {"notes": best["notes"], "check": {"passed": passed, "report": report, "rules": result.get("rules") or {}},
                "round": best["round"], "history": history, "request": sent, "stop": stop,
                **({"tests": {k: tests[k] for k in ("fails", "second_fails", "disputes", "tests", "second_tests")}} if tests else {})}
    if result.get("simulation"):
        write_atomic(out / "simulation.json", json.dumps(result["simulation"], ensure_ascii=False))
    if result.get("walkthrough"):
        write_atomic(out / "walkthrough.md", result.pop("walkthrough"))
    write_atomic(out / "status.json", json.dumps(metadata, ensure_ascii=False))
    write_atomic(out / "schedule.py", best["code"] + "\n")
    return metadata


def main():
    run = Path(sys.argv[1])
    print(json.dumps(asyncio.run(write_template(run, LLM(run)))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
