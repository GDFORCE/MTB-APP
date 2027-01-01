"""Step 3 in the app: the AI writes the trial's template (schedule.py) from the finished brief.

    python template_writer.py <run_dir>          # needs <run_dir>/handoff/brief.md and brief.json

Writes schedule.py and the writer's notes under <run_dir>/template/. After the first write the template is checked
(template_runner.py check, its own isolated process: every S-rule must take effect in an example patient and be shown
at every visit it concerns). Since 2026-12-10 (code_tests.py) test patients with expected results are written from the
protocol independently of the first draft. Both run on every attempt. Only missing cases are requested again.
While rules are missing or tests fail the writer gets the report, the failed tests and its own code back, up to
BRIEF_TEMPLATE_FIX_ROUNDS more calls (default 6, 0 = write once; the same failures 3 times also stop it); the copy with
the fewest missing rules and failed tests is kept.
The verdict is saved in status.json for the review screen; it never blocks using the template (owner's decision).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import subprocess
import sys
import time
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
    coder_file = handoff / "coder_brief.json"          # parallel merge: the one final JSON (sections, extraction,
    if coder_file.exists():                            # coverage) is the index the coder reads, instead of brief.json
        brief_json = coder_file.read_text(encoding="utf-8")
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
    index_title = ("# BRIEF INDEX (coder_brief.json: the brief's records by section - timing_and_mappings, "
                   "inputs_and_decisions, pathways_and_events, activities_and_treatment, cross_section_dependencies - "
                   "plus original_extractions (skeleton, tables, every rule) and coverage_manifest)"
                   if coder_file.exists() else
                   "# BRIEF INDEX (brief.json: ids, names and links; may be narrower than the text or wrong)")
    prefix = (instructions + "\n\n# BRIEF (brief.md: the complete description of the schedule logic)\n" + brief_md
              + "\n\n" + index_title + "\n" + brief_json)
    extraction = handoff / "extraction.json"           # single-call merge (BRIEF_MERGE=single): what the brief was
    if extraction.exists() and not coder_file.exists():                          # built from, and the account of every rule, go to the coder too
        raw = json.loads(extraction.read_text(encoding="utf-8"))
        cover = handoff / "coverage.json"
        manifest = json.loads(cover.read_text(encoding="utf-8")) if cover.exists() else {}
        extra = ("\n\n# EXTRACTION (what the brief was built from: skeleton, every schedule table as read, every rule "
                 "found on every page with its id; the brief's `logic` items cite these ids)\n"
                 + json.dumps(raw, ensure_ascii=False, separators=(",", ":"))
                 + "\n\n# COVERAGE (where the brief carries each rule: represented, table_reference, not_applicable "
                 "with the reason, unresolved)\n"
                 + json.dumps({"counts": manifest.get("counts"), "rules": {k: [v["status"], *v.get("where", [])]
                                                                           for k, v in (manifest.get("rules") or {}).items()}},
                              ensure_ascii=False, separators=(",", ":")))
        prefix += extra
        info["extraction_tokens"] = tokens(extra)
    if text:
        prefix += f"\n\n# PROTOCOL PAGES ({info['pages_sent']}, as the pipeline read them)\n" + text
    info["total_tokens"] = tokens(prefix)
    return prefix, info


def case_list_text(handoff: Path) -> str:
    """The case checklist sent with the first request (2026-12-16, owner: the first draft covers every case). Each case
    must be reached by one of the template's own examples and reported in its answer; the check fails otherwise."""
    from template_runner import case_check_enabled, case_checklist
    if not case_check_enabled() or not (handoff / "brief.json").exists():
        return ""
    brief = json.loads((handoff / "brief.json").read_text(encoding="utf-8"))
    cases = case_checklist(brief, (handoff / "brief.md").read_text(encoding="utf-8"))
    if not cases:
        return ""
    return ("\n\n# CASE CHECKLIST (every case below must be handled, reached by at least one PATH_EXAMPLES or "
            "RULE_EXAMPLES patient, and reported in that patient's answer: a path id in the top-level `path` list, "
            "every other key in `branch_cases`. The check fails any case no example reports. Also handle the normal "
            "completion of every schedule and every event that adds a visit or limits a date as the brief states.)\n"
            + "\n".join(f"- {k}: {v}" for k, v in cases.items()))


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


#: How the AI services say a request does not fit the model.
TOO_LARGE = ("context_length_exceeded", "exceeds the context window", "maximum context length", "prompt is too long",
             "request_too_large")
#: A request over this many tokens costs double at OpenAI: the complete failure list is then not sent.
WHOLE_TOKENS = 272_000


def too_large(error: Exception) -> bool:
    return any(mark in str(error).lower() for mark in TOO_LARGE)


def fix_rounds() -> int:
    try:
        return max(0, int(os.getenv("BRIEF_TEMPLATE_FIX_ROUNDS", "6")))
    except ValueError:
        return 6


def stall_rounds() -> int:
    """BRIEF_TEMPLATE_STALL: stop after this many fix rounds in a row that improve nothing (default 2, 0 = off)."""
    try:
        return max(0, int(os.getenv("BRIEF_TEMPLATE_STALL", "2")))
    except ValueError:
        return 2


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


def rank(result: dict, tests: dict | None, docs: dict | None, single: bool) -> list[int]:
    """How a round compares with the others: real failures first, cases no test checks only to break a tie.
    Before 2026-12-18 both were added into one number, so a fix that let the made-up patients reach more untested
    cases looked worse (ACT16903: round 3 cut the failures 6 -> 2 but scored 448 > 409 and was dropped)."""
    import single_test
    if single:                    # the failure table itself (part 1 + part 2); a crash has no rules and is worst
        real = len(single_test.failures(single_test.rows(result, tests, docs))) + (0 if result.get("rules") else 10 ** 6)
    else:
        real = missing(result) + (3 * len(tests["fails"]) + 2 * len(tests["second_fails"]) if tests else 0)
    return [real, len(tests["coverage_missing"]) if tests else 0]


def fix_payload(code: str, result: dict, history: list[str] | None = None, tests_text: str = "",
                note: str = "", single: bool = False) -> str:
    # BRIEF_TEST=single: the one failure table (in tests_text) replaces the staged check report
    report = "" if single else "\n# CHECK REPORT\n" + "\n".join(result.get("report") or [])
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
            + report
            + (f"\n\n{tests_text}" if tests_text else "")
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
    import fix_short
    import single_test
    single = code_tests.single()

    def failure_text(base: dict) -> str:
        if single:
            return single_test.fix_text(single_test.rows(base["result"], base["tests"], docs), base["result"],
                                        base["tests"], docs)
        return code_tests.failure_text(base["tests"], docs) if base["tests"] else ""
    started = time.monotonic()
    handoff, out = run / "handoff", run / "template"
    out.mkdir(parents=True, exist_ok=True)
    prefix, sent = request_prefix(run)
    write_atomic(out / "request.json", json.dumps(sent, ensure_ascii=False, indent=1))
    docs = None
    payload = "Write the complete schedule.py now." + case_list_text(handoff)
    generate_tests = code_tests.enabled() and (handoff / "brief.json").exists()
    timings = {}
    draft_file = out / "first_draft.json"

    async def first_draft():
        # Test generation runs alongside the draft. Save the draft as soon as it returns so
        # a later test or repair failure does not cause a second charge for the same request.
        from memory import MemoryLLM, memory_text

        memory = memory_text(run) if isinstance(llm, MemoryLLM) else ""
        request = [getattr(llm, "provider", None), STRONG, SYSTEM, prefix, payload, memory]
        fingerprint = hashlib.sha256(json.dumps(request, ensure_ascii=False).encode("utf-8")).hexdigest()
        try:
            saved = json.loads(draft_file.read_text(encoding="utf-8"))
            if isinstance(saved, dict) and saved.get("source") == fingerprint:
                draft = TemplateOut.model_validate(saved.get("draft"))
                if draft.code.strip():
                    return draft
        except (FileNotFoundError, ValueError):
            pass
        draft = await llm.call(stage="template", model=STRONG, system=SYSTEM, prefix=prefix,
                               payload=payload, out=TemplateOut)
        if draft.code.strip():
            write_atomic(draft_file, json.dumps({"source": fingerprint, "draft": draft.model_dump()}, ensure_ascii=False))
        return draft

    async def timed(key, work):
        start = time.monotonic()
        value = await work
        timings[key] = round(time.monotonic() - start, 3)
        return value

    refused: set[str] = set()       # the forms of a correction request that did not fit the model: not tried again
    sent_as = "whole"               # the form of the latest correction

    async def correction(full: str, brief_one: dict | None):
        """A fix round's request (2027-01-01, owner: what is wrong, short, WITH the context, to need few rounds).
        "context": the brief and the protocol pages, exactly as the first draft got them (so cached), + the short list
        of mistakes (fix_short.py). "whole": the same + the complete failure list, after a round that improved nothing and
        only within WHOLE_TOKENS (ACT16903: 3,980 failures, 288k tokens; the short list says the same in a few lines).
        "short": the list with only the brief rules concerned, when the context does not fit the model."""
        nonlocal sent_as
        forms = {"whole": (prefix, full)}
        if brief_one is not None:
            fits = bool(stalled) and sent["total_tokens"] + tokens(full) <= WHOLE_TOKENS
            forms = {**(forms if fits else {}), "context": (prefix, brief_one["context"]),
                     "short": (prompt("template_writer") + fix_short.PREFIX_NOTE, brief_one["short"])}
        last = list(forms)[-1]
        for name, (head, text) in forms.items():
            if name in refused and name != last:
                continue
            sent_as = name
            try:
                return await llm.call(stage="template", model=STRONG, system=SYSTEM, prefix=head, payload=text,
                                      out=TemplateFix)
            except Exception as error:
                if name == last or not too_large(error):
                    raise
                refused.add(name)

    def short_payload(note: str) -> dict | None:
        """Only with the one test (BRIEF_TEST=single): its failure rows say what is wrong and where."""
        if not (single and fix_short.enabled()) or not last_rows:
            return None
        return {name: fix_short.payload(current, last_rows, docs, handoff, history, note, with_brief=name == "short")
                for name in ("context", "short")}

    last_rows: list[dict] = []
    brief_one: dict | None = None

    best: dict | None = None
    history_rows: list[dict] = []
    rounds: list[dict] = []
    seen: dict = {}
    stalled = 0                     # fix rounds in a row that did not beat the best copy
    last_result: dict = {}
    last_tests_text = ""
    stop = "passed"
    current = ""                    # the code the next fix round's edits apply to
    history: list[str] = []         # one line per round, sent back so the writer knows what it already tried
    for attempt in range(1 + fix_rounds()):
        first = attempt == 0
        draft = first_draft() if first else correction(payload, brief_one)
        if first and generate_tests:
            start = time.monotonic()
            async def tests_then_check():
                # the protocol checker (2026-12-16) reads only the protocol and the tests, never the brief
                import protocol_check
                docs = await timed("initial_tests", code_tests.prepare(run, llm))
                if single and protocol_check.enabled():
                    docs = await timed("protocol_check", protocol_check.run(run, llm, docs))
                return docs

            got, docs = await asyncio.gather(timed("first_draft", draft), tests_then_check())
            timings["parallel_elapsed"] = round(time.monotonic() - start, 3)
        else:
            try:
                got = await draft
            except Exception as error:
                # 2026-12-30, a tester's protocol: a correction failed and took the written schedule with it, and every
                # "Finish the schedule" failed the same way. A request that can never fit keeps the best copy instead.
                if first or not (too_large(error) or "the answer was cut off" in str(error)):
                    raise
                stop = "a correction was too large for the AI model: a person must look"
                rounds.append({"round": attempt + 1, "applied": False, "problems": [str(error)[:300]]})
                break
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
                payload = fix_payload(current, last_result, history, last_tests_text,
                                      note="Your last edits were NOT applied: " + " | ".join(problems), single=single)
                brief_one = short_payload("Your last edits were NOT applied: " + " | ".join(problems))
                continue
            code = code.strip()
            edit_note = f"{len(got.edits)} edit(s): " + "; ".join((e.why or "")[:80] for e in got.edits[:8])
        candidate = out / f"attempt_{attempt + 1}.py"
        write_atomic(candidate, code + "\n")
        result = run_check(candidate, handoff) if (handoff / "brief.json").exists() else {"passed": None, "report": []}
        tests = None
        if docs:
            simulation = result.get("simulation") or {}
            previous_results = {}
            tests = code_tests.evaluate(run, candidate, docs, simulation, previous_results=previous_results)
            old_suite = docs["primary"]
            if tests["coverage"].get("missing") and not single:   # the one test asks for no more tests mid-loop
                tests = await timed(f"gap_fill_{attempt+1}", code_tests.fill_gaps(
                    run, llm, candidate, docs, simulation, tests, previous_results))
            elif single and tests["coverage"].get("unchecked") and not code_tests.reached_done(docs):
                # once per run: tests for the cases only the made-up patients reached (dates not checked yet)
                tests = await timed("reached_tests", code_tests.fill_reached(
                    run, llm, candidate, docs, simulation, tests, previous_results))
            # A previous best must face exactly the same expanded suite as today's candidate.
            if best and docs["primary"] is not old_suite:
                best["tests"] = code_tests.evaluate(run, best["candidate"], docs, best["result"].get("simulation"))
                best["score"] = rank(best["result"], best["tests"], docs, single)
        sc = rank(result, tests, docs, single)
        history.append(f"round {attempt + 1} ({edit_note}): {_summary(result, tests)}")
        rounds.append({"round": attempt + 1, "applied": True, "score": sc, **({} if first else {"request": sent_as})})
        history_rows.append({"round": attempt + 1, "passed": result.get("passed"), "report": result.get("report") or [],
                             "rules": result.get("rules") or {}, "score": sc, "change": edit_note,
                             **({"failed_tests": len(tests["fails"]), "failed_second": len(tests["second_fails"])} if tests else {})})
        worse = best is not None and sc > best["score"]
        stalled = 0 if best is None or sc < best["score"] else stalled + 1
        unchanged = not first and code == current.strip()
        if best is None or sc < best["score"]:
            best = {"code": code, "candidate": candidate, "notes": got.notes, "result": result,
                    "round": attempt + 1, "tests": tests, "score": sc}
        if single:                    # the one test decides: nothing fails -> done
            if not single_test.failures(single_test.rows(result, tests, docs)):
                break
        elif result.get("passed") is not False and not (tests and (tests["fails"] or tests["second_fails"])):
            # A missing test is not a code defect. Only request a code repair if the test
            # exists but the schedule didn't report the expected branch.
            gaps = set(tests["coverage"].get("missing", [])) if tests else set()
            if not gaps or not any(gaps.intersection(t.get("covers", [])) for t in docs["primary"]["tests"]):
                break
        sig = json.dumps([sorted(f"{f['test']}/{f['visit']}" for f in (tests["fails"] + tests["second_fails"])) if tests else [],
                          tests["coverage_missing"] if tests else [],
                          (result.get("rules") or {}).get("notActing") or [], sorted((result.get("rules") or {}).get("unshown") or {})])
        seen[sig] = seen.get(sig, 0) + 1
        if seen[sig] >= 3:
            stop = "the same failures came back 3 times: a person must look"
            break
        # 2026-12-22: CG03, CRD-09 and ACT16903 each paid for rounds that changed nothing before the rule above stopped them
        if stall_rounds() and unchanged:
            stop = "the writer changed nothing and failures remain: a person must look"
            break
        if stall_rounds() and stalled >= stall_rounds():
            stop = f"{stalled} fix rounds in a row improved nothing: a person must look"
            break
        if attempt == fix_rounds():
            stop = f"budget used ({fix_rounds()} fix rounds)"
            break
        # the next round works on the best code so far: a change that made things worse is not built on
        base = best if worse else {"code": code, "result": result, "tests": tests}
        current, last_result = base["code"] + "\n", base["result"]     # exactly as written to attempt_<n>.py
        last_tests_text = failure_text(base)
        note = (f"Round {attempt + 1} made things worse (failures, untested cases {sc} > {best['score']}); its change was dropped and "
                f"the code below is round {best['round']}'s." if worse else "")
        payload = fix_payload(current, last_result, history, last_tests_text, note=note, single=single)
        last_rows = single_test.failures(single_test.rows(base["result"], base["tests"], docs)) if single else []
        brief_one = short_payload(note)
    assert best is not None
    result = best["result"]
    report = list(result.get("report") or [])
    tests = best["tests"]
    passed = result.get("passed")
    if tests and not single:
        report += code_tests.report_lines(tests, docs)
        if tests["fails"] or tests["second_fails"] or tests["coverage_missing"]:
            passed = False
        if tests["coverage_missing"] and stop == "passed":
            stop = "protocol test coverage incomplete"
    if single:                        # the one test: its table is the verdict
        found = single_test.rows(result, tests, docs)
        report += single_test.table(found, result, tests)
        passed = not single_test.failures(found)
    report.append(f"Writer  {len(rounds)} round(s); best round {best['round']}; {'done' if passed else stop}")
    metadata = {"notes": best["notes"], "check": {"passed": passed, "report": report, "rules": result.get("rules") or {}},
                "round": best["round"], "history": history_rows, "rounds": rounds, "request": sent, "stop": stop,
                **({"tests": code_tests.summary(tests)} if tests else {})}
    if docs and (docs.get("primary") or {}).get("protocol_check"):
        import protocol_check
        metadata["protocol_check"] = protocol_check.summary(docs["primary"])
    if single:
        single_test.export(run, docs)
    elif docs and tests["coverage"]:
        code_tests.export_pytest(run, docs)
    if result.get("simulation"):
        write_atomic(out / "simulation.json", json.dumps(result["simulation"], ensure_ascii=False))
    if result.get("walkthrough"):
        write_atomic(out / "walkthrough.md", result.pop("walkthrough"))
    metadata["timing_seconds"] = {**timings, "template_total": round(time.monotonic() - started, 3)}
    write_atomic(out / "status.json", json.dumps(metadata, ensure_ascii=False))
    write_atomic(out / "schedule.py", best["code"] + "\n")
    draft_file.unlink(missing_ok=True)
    return metadata


def main():
    run = Path(sys.argv[1])
    print(json.dumps(asyncio.run(write_template(run, LLM(run)))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
