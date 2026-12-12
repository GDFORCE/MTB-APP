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


_PART_B = "\n\n---\n\n## Part B \u2014 YAML\n\n```yaml\n"
_PART_B_NOTE = "Part A is the narrative; Part B is the same content as YAML for the coder."


def writer_brief_md(text: str) -> str:
    """brief.md without Part B (2026-12-11, owner): Part B is the brief's records as YAML, built by output.to_yaml_dict
    from the same fields brief.json holds in full, and the writer gets brief.json in the same request. Sending both
    put CG03's request at 316k tokens, over the 272k line where every call costs double. Only the writer's copy
    changes; brief.md on disk and in the app keeps Part B."""
    start = text.find(_PART_B)
    if start < 0:
        return text
    end = text.find("\n```", start + len(_PART_B))
    rest = text[end + len("\n```"):] if end >= 0 else ""
    head = (text[:start].replace(_PART_B_NOTE, "Part A is the narrative; the records are in the BRIEF INDEX "
                                                "(brief.json) below.")
            .replace("(already applied in Part A and Part B)", "(already applied in Part A and in brief.json)"))
    return head + rest.rstrip() + "\n"


def request_prefix(run: Path) -> tuple[str, dict]:
    """What the writer reads (2026-12-09): the instructions, brief.md (the complete description), the whole brief.json
    (the index: ids and names) and the protocol pages, the whole protocol when it fits PROTOCOL_TOKENS, else every
    page the brief cites. Returns the prefix and what was sent, with token counts (saved as template/request.json)."""
    handoff = run / "handoff"
    instructions = prompt("template_writer")
    full_md = (handoff / "brief.md").read_text(encoding="utf-8")
    brief_md = writer_brief_md(full_md)
    brief_json = ""
    brief: dict = {}
    if (handoff / "brief.json").exists():
        brief = json.loads((handoff / "brief.json").read_text(encoding="utf-8"))
        brief_json = json.dumps(brief, ensure_ascii=False, separators=(",", ":"))
    pages = protocol_pages(run) or {}
    whole = "\n\n".join(pages[k]["md"] for k in sorted(pages, key=int))
    info = {"brief_md_tokens": tokens(brief_md), "brief_md_yaml_left_out_tokens": tokens(full_md) - tokens(brief_md),
            "brief_json_tokens": tokens(brief_json),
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


class CodeEdit(BaseModel):
    old: str        # exact text in the current schedule.py, found exactly once
    new: str        # what replaces it
    why: str        # the failure it fixes, in one line


class TemplateFix(BaseModel):
    """A fix round's answer (2026-12-11, owner): only the changes, applied by code, so everything that already works
    stays exactly as it was. `code` is "" unless the file really has to be rewritten as a whole."""
    edits: list[CodeEdit]
    code: str
    notes: str


def apply_edits(code: str, edits: list) -> tuple[str, list[str]]:
    """Apply every edit in order, all or nothing: each `old` must be found exactly once in the code as it stands when
    that edit is applied. Returns (new code, problems); with any problem the code is returned unchanged."""
    out, problems = code, []
    for n, e in enumerate(edits, 1):
        old, new = getattr(e, "old", ""), getattr(e, "new", "")
        found = out.count(old) if old else 0
        if found != 1:
            problems.append(f"edit {n}: its `old` text is found {found} times in the code (it must be exactly once): "
                            f"{old[:120]!r}")
            continue
        out = out.replace(old, new, 1)
    return (code, problems) if problems else (out, [])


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


def fix_payload(code: str, result: dict, history: list[str] | None = None, tests_text: str = "",
                locked: str = "", note: str = "") -> str:
    report = "\n".join(result.get("report") or [])
    return ("Your schedule.py below did not pass the app's check. Fix ONLY what the report and the failing tests name: "
            "make each listed rule take effect in an example patient (add RULE_EXAMPLES where no path example triggers "
            "it) and list every rule's state in `conditions` on every visit row it concerns. Everything else already "
            "works: keep it exactly as it is.\n"
            "Answer with `edits`: each edit is {old, new, why}, where `old` is text copied exactly from the code below "
            "and found there exactly once (include enough surrounding lines), `new` replaces it, and `why` names the "
            "failure it fixes. Code applies the edits in order; if one `old` is not found exactly once, none is applied "
            "and you are asked again. Leave `code` empty; fill it with the complete file only if the file truly has to "
            "be rewritten as a whole.\n"
            + (f"\n# NOTE\n{note}\n" if note else "")
            + ("\n# EARLIER ROUNDS (what failed and what was changed; do not repeat a change that made things worse)\n"
               + "\n".join(history) + "\n" if history else "")
            + "\n# CHECK REPORT\n" + report
            + (f"\n\n{tests_text}" if tests_text else "")
            + (locked if locked else "")
            + "\n\n# YOUR schedule.py (the code your edits apply to)\n```python\n" + code + "\n```")


def _summary(result: dict, tests: dict | None) -> str:
    rules = result.get("rules") or {}
    parts = [f"{len(rules.get('notActing') or [])} rule(s) not acting", f"{len(rules.get('unshown') or {})} rule(s) not shown"]
    if tests:
        parts.append(f"locked tests failing: {sorted({f['test'] for f in tests['fails']}) or 'none'}")
        parts.append(f"separate tests failing: {len({f['test'] for f in tests['second_fails']})}")
    bad = [line.strip() for line in result.get("report") or [] if line.strip().startswith(("PROBLEM", "FAIL", "Enrolment", "CRASH"))]
    return "; ".join(parts) + (f"; {len(bad)} other problem line(s)" if bad else "")


async def write_template(run: Path, llm) -> dict:
    import code_tests
    handoff, out = run / "handoff", run / "template"
    out.mkdir(parents=True, exist_ok=True)
    prefix, sent = request_prefix(run)
    write_atomic(out / "request.json", json.dumps(sent, ensure_ascii=False, indent=1))
    docs = await code_tests.prepare(run, llm) if code_tests.enabled() and (handoff / "brief.json").exists() else None
    payload = "Write the complete schedule.py now." + (code_tests.first_payload(docs) if docs else "")
    best: dict | None = None
    history_rows: list[dict] = []
    rounds: list[dict] = []
    seen: dict = {}
    last_result: dict = {}
    last_tests_text = ""
    stop = "passed"
    current = ""                    # the code the next fix round's edits apply to
    history: list[str] = []         # one line per round, sent back so the writer knows what it already tried
    locked = code_tests.first_payload(docs) if docs else ""
    for attempt in range(1 + fix_rounds()):
        first = attempt == 0
        got = await llm.call(stage="template", model=STRONG, system=SYSTEM, prefix=prefix,
                             payload=payload, out=TemplateOut if first else TemplateFix)
        if first or (got.code or "").strip():
            code, edit_note = got.code.strip(), "the whole file"
            if not code:
                if best is None and first:
                    raise ValueError("The model returned an empty schedule template")
                continue
        else:
            code, problems = apply_edits(current, got.edits)
            if problems:              # nothing applied: same code, ask again with what did not match
                history.append(f"round {attempt + 1}: edits not applied ({len(problems)} did not match)")
                rounds.append({"round": attempt + 1, "applied": False, "problems": problems})
                if attempt == fix_rounds():
                    stop = f"budget used ({fix_rounds()} fix rounds)"
                    break
                payload = fix_payload(current, last_result, history, last_tests_text, locked,
                                      note="Your last edits were NOT applied: " + " | ".join(problems))
                continue
            code = code.strip()
            edit_note = f"{len(got.edits)} edit(s): " + "; ".join((e.why or "")[:80] for e in got.edits[:8])
        candidate = out / f"attempt_{attempt + 1}.py"
        write_atomic(candidate, code + "\n")
        result = run_check(candidate, handoff) if (handoff / "brief.json").exists() else {"passed": None, "report": []}
        tests = code_tests.evaluate(run, candidate, docs) if docs else None
        sc = missing(result) + (code_tests.score(tests) if tests else 0)
        history.append(f"round {attempt + 1} ({edit_note}): {_summary(result, tests)}")
        rounds.append({"round": attempt + 1, "applied": True, "score": sc})
        history_rows.append({"round": attempt + 1, "passed": result.get("passed"), "report": result.get("report") or [],
                             "rules": result.get("rules") or {}, "score": sc, "change": edit_note,
                             **({"failed_tests": len(tests["fails"]), "failed_second": len(tests["second_fails"])} if tests else {})})
        worse = best is not None and sc > best["score"]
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
        # the next round works on the best code so far: a change that made things worse is not built on
        base = best if worse else {"code": code, "result": result, "tests": tests}
        current, last_result = base["code"] + "\n", base["result"]     # exactly as written to attempt_<n>.py
        last_tests_text = code_tests.failure_text(base["tests"]) if base["tests"] else ""
        note = (f"Round {attempt + 1} made things worse (score {sc} > {best['score']}); its change was dropped and "
                f"the code below is round {best['round']}'s." if worse else "")
        payload = fix_payload(current, last_result, history, last_tests_text, locked, note=note)
    assert best is not None
    result = best["result"]
    report = list(result.get("report") or [])
    tests = best["tests"]
    passed = result.get("passed")
    if tests:
        report += code_tests.report_lines(tests, docs)
        if tests["fails"] or tests["second_fails"] or tests["coverage_missing"]:
            passed = False
        if tests["coverage_missing"] and stop == "passed":
            stop = "protocol test coverage incomplete"
    report.append(f"Writer  {len(rounds)} round(s); best round {best['round']}; {'done' if passed else stop}")
    metadata = {"notes": best["notes"], "check": {"passed": passed, "report": report, "rules": result.get("rules") or {}},
                "round": best["round"], "history": history_rows, "rounds": rounds, "request": sent, "stop": stop,
                **({"tests": {k: tests[k] for k in ("fails", "second_fails", "disputes", "tests", "second_tests",
                                                   "coverage_missing")}} if tests else {})}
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
