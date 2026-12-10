"""The template step of the spec method: the engine filled with the spec, then a coder agent that runs the app's
check, the simulation and the locked expectations, and changes hooks / engine fields until the program follows the
protocol, within a budget (BRIEF_CODER_ROUNDS, default 8). The same failures three times in a row stop it; an engine
bug stops it (a developer fixes the engine). Writes template/schedule.py + status.json like template_writer.py, so the
app reads it unchanged; status.json also carries the expectations, every change and what the reviewer must look at."""
from __future__ import annotations

import json
import os
from pathlib import Path

from fileio import write_atomic
from specmethod import expect
from specmethod.engine import build, disagreements, make_code
from specmethod.reader import apply_patch, ask, instructions, pages, protocol_text, quote_problem

HERE = Path(__file__).resolve().parent
ENGINE_FIELDS = {"visits", "ends", "holds", "paths", "rule_examples"}


def budget() -> int:
    try:
        return max(0, int(os.getenv("BRIEF_CODER_ROUNDS", "8")))
    except ValueError:
        return 8


def current_spec(run: Path) -> dict:
    for name in ("50_spec_coder.json", "41_spec_answered.json", "40_final_spec.json"):
        p = run / "spec" / name
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8"))
    raise FileNotFoundError("no spec: run the extract step with BRIEF_METHOD=spec first")


def engine_doc() -> str:
    src = (HERE / "engine_template.py").read_text(encoding="utf-8")
    return src.split('"""', 2)[1]


def evaluate(run: Path, code: str, name: str, primary: list[dict], second: list[dict]) -> dict:
    from template_writer import run_check
    out = run / "template"
    path = out / name
    write_atomic(path, code + "\n")
    result = run_check(path, run / "handoff")
    res1 = expect.run_all(path, primary)
    res2 = expect.run_all(path, second) if second else {}
    f1 = expect.compare(primary, res1)
    f2 = expect.compare(second, res2) if second else []
    return {"check": result, "fails": f1, "second_fails": f2}


def score(ev: dict, disputed: set) -> int:
    rules = (ev["check"].get("rules") or {})
    miss = len(rules.get("notActing") or []) + len(rules.get("unshown") or {}) + (0 if ev["check"].get("passed") else 1)
    return miss + 3 * len(ev["fails"]) + 2 * len([f for f in ev["second_fails"] if f["test"] not in disputed])


def failure_text(ev: dict, disputed: set) -> str:
    L = ["# THE APP'S CHECK", *(ev["check"].get("report") or [])]
    if ev["fails"]:
        L.append("\n# LOCKED EXPECTATIONS THAT FAIL (test, visit: expected -> got; the protocol quote behind the test)")
        L += [f"- {f['test']} ({f.get('story') or ''}) {f['visit']}: expected {f['expected']} -> got {f['got']} | p{f.get('page')}: \"{f.get('quote')}\"" for f in ev["fails"]]
    open2 = [f for f in ev["second_fails"] if f["test"] not in disputed]
    if open2:
        L.append("\n# INDEPENDENT CHECK THAT FAILS (written by a separate reading of the protocol)")
        L += [f"- {f['test']} {f['visit']}: expected {f['expected']} -> got {f['got']} | p{f.get('page')}: \"{f.get('quote')}\"" for f in open2]
    return "\n".join(L)


def verdict(state: dict, ev: dict, primary: list, second: list, set_aside: list, second_set_aside: list) -> dict:
    """status.json for the spec method: the app's check plus the locked expectations, the second reading and what the
    reviewer must look at. Used after the coder loop and by recheck (no model call)."""
    check = ev["check"]
    disputed = set(state.get("disputed") or [])
    engine_problems = state.get("engine_problems") or []
    open_second = [f for f in ev["second_fails"] if f["test"] not in disputed]
    passed = bool(check.get("passed")) and not ev["fails"] and not open_second and not engine_problems
    report = list(check.get("report") or [])
    report.append(f"Expectations {len(primary) - len({f['test'] for f in ev['fails']})}/{len(primary)} locked tests pass"
                  + (f"; {len(set_aside)} set aside (unusable)" if set_aside else ""))
    report += [f"  FAIL {f['test']} {f['visit']}: expected {f['expected']}, got {f['got']} (p{f.get('page')})" for f in ev["fails"]]
    failing2 = {f["test"] for f in ev["second_fails"]}
    disputed_failing = failing2 & disputed
    report.append(f"Independent {len(second) - len(failing2)}/{len(second)} tests of the second reading pass"
                  + (f"; {len(disputed_failing)} fail but are disputed (REVIEW)" if disputed_failing else ""))
    report += [f"  FAIL {f['test']} {f['visit']}: expected {f['expected']}, got {f['got']} (p{f.get('page')})" for f in open_second]
    if state.get("hooks"):
        report.append(f"Custom code  hooks written for this protocol (REVIEW): {state['hooks']}")
    report += [f"  REVIEW change: {c.get('kind')} {c.get('path') or c.get('test') or ''} {c.get('reason') or ''}".rstrip() for c in state.get("changes") or []]
    report += [f"  REVIEW dispute {d.get('test')}: {d.get('reason')} (p{d.get('page')})" for d in state.get("disputes") or []]
    report += [f"  ENGINE problem: {p}" for p in engine_problems]
    report.append(f"Coder  {len(state.get('history') or [])} round(s); best round {state.get('round')}; {'done' if passed else state.get('stop')}")
    return {**state, "check": {"passed": passed, "report": report, "rules": check.get("rules") or {}},
            "expectations": {"tests": len(primary), "failed": ev["fails"], "set_aside": set_aside},
            "second_reading": {"tests": len(second), "failed": open_second, "set_aside": second_set_aside}}


def recheck(run: Path) -> dict:
    """Check the saved schedule.py again with the saved expectations (no model call); keeps the coder's history."""
    out = run / "template"
    state = json.loads((out / "status.json").read_text(encoding="utf-8"))
    used = json.loads((out / "expectations_used.json").read_text(encoding="utf-8"))
    code = (out / "schedule.py").read_text(encoding="utf-8")
    ev = evaluate(run, code, "recheck.py", used["primary"], used["second"])
    keep = {k: state.get(k) for k in ("method", "notes", "round", "history", "changes", "disputes", "disputed", "engine_problems", "stop", "hooks")}
    metadata = verdict(keep, ev, used["primary"], used["second"], used.get("set_aside") or [], used.get("second_set_aside") or [])
    if ev["check"].get("simulation"):
        write_atomic(out / "simulation.json", json.dumps(ev["check"]["simulation"], ensure_ascii=False))
    if ev["check"].get("walkthrough"):
        write_atomic(out / "walkthrough.md", ev["check"]["walkthrough"])
    write_atomic(out / "status.json", json.dumps(metadata, ensure_ascii=False))
    return metadata["check"]


async def build_template(run: Path, llm) -> dict:
    out = run / "template"
    out.mkdir(parents=True, exist_ok=True)
    spec = current_spec(run)
    P = build(spec)
    brief_md = (run / "handoff" / "brief.md").read_text(encoding="utf-8")
    dis = disagreements(spec)
    exp_doc = await expect.write(run, llm, P)
    sec_doc = await expect.write(run, llm, P, second=True)
    primary, second = list(exp_doc["tests"]), list(sec_doc["tests"])
    pg = pages(run)
    hooks, notes, changes, disputes, engine_problems, history = "", [], [], [], [], []
    disputed: set = set()
    best = None
    seen: dict = {}
    stop_reason = "passed"
    for rnd in range(1 + budget()):
        code = make_code(P, brief_md, hooks, dis)
        ev = evaluate(run, code, f"attempt_{rnd + 1}.py", primary, second)
        sc = score(ev, disputed)
        history.append({"round": rnd + 1, "passed": ev["check"].get("passed"), "failed_expectations": len(ev["fails"]),
                        "failed_second": len(ev["second_fails"]), "score": sc})
        if best is None or sc <= best["score"]:
            best = {"code": code, "ev": ev, "score": sc, "round": rnd + 1, "hooks": hooks, "P": json.loads(json.dumps(P))}
        if sc == 0:
            break
        sig = json.dumps(sorted(f"{f['test']}/{f['visit']}" for f in ev["fails"] + ev["second_fails"]) + (ev["check"].get("report") or [])[:3])
        seen[sig] = seen.get(sig, 0) + 1
        if seen[sig] >= 3:
            stop_reason = "the same failures came back 3 times: a person must look"
            break
        if rnd == budget():
            stop_reason = f"budget used ({budget()} coder rounds)"
            break
        cited = {int(f["page"]) for f in ev["fails"] + ev["second_fails"] if str(f.get("page") or "").isdigit()}
        prefix = (instructions("coder") + "\n\n# THE ENGINE\n" + engine_doc()
                  + (f"\n\n# PROTOCOL PAGES BEHIND THE FAILURES\n\n{protocol_text(pg, cited)}" if cited else ""))
        engine_part = {k: P[k] for k in ("anchor", "anchor_input", "screen_input", "day_zero", "visits", "ends", "holds", "paths", "decisions", "events", "inputs") if k in P}
        payload = (failure_text(ev, disputed) + "\n\n# THE SPEC THE ENGINE READS\n" + json.dumps(engine_part, ensure_ascii=False)
                   + "\n\n# S-RULES (brief.md)\n" + "\n".join(ln for ln in brief_md.splitlines() if ln.strip().startswith("S") and " WHEN " in ln)
                   + f"\n\n# YOUR CURRENT HOOKS\n```python\n{hooks or 'HOOKS = []'}\n```")
        ans = await ask(llm, "spec_coder", prefix, payload)
        notes.append(ans.get("notes") or "")
        if ans.get("engine_problems"):
            engine_problems += ans["engine_problems"]
            stop_reason = "engine problem reported: a developer must fix the engine"
            break
        if ans.get("hooks") is not None:
            hooks = ans["hooks"]
        sets = [s for s in ans.get("spec_set") or [] if s.get("path", "").split(".")[0] in ENGINE_FIELDS]
        if sets:
            P = apply_patch(P, {"set": sets})
            changes += [{"round": rnd + 1, "kind": "spec", **s} for s in sets]
        for ch in ans.get("expectation_changes") or []:
            prob = quote_problem(pg, int(ch.get("page") or 0), ch.get("quote") or "")
            if prob:
                changes.append({"round": rnd + 1, "kind": "expectation change refused", "why": prob, **ch})
                continue
            for t in primary:
                if t["id"] == ch.get("test"):
                    t["expect"] = [e for e in t["expect"] if e["visit"] != ch.get("visit")] + [{"visit": ch.get("visit"), **(ch.get("expected") or {})}]
            changes.append({"round": rnd + 1, "kind": "expectation changed", **ch})
        for d in ans.get("disputes") or []:
            prob = quote_problem(pg, int(d.get("page") or 0), d.get("quote") or "")
            disputes.append({**d, "round": rnd + 1, **({"refused": prob} if prob else {})})
            if not prob:
                disputed.add(d.get("test"))
    assert best is not None
    ev = best["ev"]
    check = ev["check"]
    hooks_list = [ln for ln in (best["hooks"] or "").splitlines() if '"rule"' in ln or "'rule'" in ln]
    state = {"method": "spec", "notes": "\n".join(n for n in notes if n) or "engine filled from the spec",
             "round": best["round"], "history": history, "changes": changes, "disputes": disputes,
             "disputed": sorted(disputed), "engine_problems": engine_problems, "stop": stop_reason,
             "hooks": len(hooks_list) if best["hooks"].strip() else 0}
    write_atomic(out / "expectations_used.json", json.dumps({"primary": primary, "second": second,
                 "set_aside": exp_doc.get("set_aside") or [], "second_set_aside": sec_doc.get("set_aside") or []}, ensure_ascii=False, indent=1))
    metadata = verdict(state, ev, primary, second, exp_doc.get("set_aside") or [], sec_doc.get("set_aside") or [])
    if check.get("simulation"):
        write_atomic(out / "simulation.json", json.dumps(check["simulation"], ensure_ascii=False))
    if check.get("walkthrough"):
        write_atomic(out / "walkthrough.md", check["walkthrough"])
    if best["P"] != build(spec):
        write_atomic(run / "spec" / "50_spec_coder.json", json.dumps({**spec, **{k: best["P"][k] for k in ENGINE_FIELDS if k in best["P"]}}, ensure_ascii=False, indent=1))
    write_atomic(out / "status.json", json.dumps(metadata, ensure_ascii=False))
    write_atomic(out / "schedule.py", best["code"] + "\n")
    return metadata
