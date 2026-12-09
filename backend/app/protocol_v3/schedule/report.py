"""report.md: step 3 for a person to read. Whether the program is complete and ready, the questions to answer, what
the judge decided, what is left, and the dated calendar of each typical participant (the part a person glances at)."""

from __future__ import annotations

from typing import Any


def _cell(value: Any) -> str:
    return str(value if value not in (None, "") else "").replace("|", "/").replace("\n", " ")


def calendar_rows(result: dict[str, Any], names: dict[str, str]) -> list[str]:
    lines = ["| Visit | n | Status | Date | Window | Waiting for | Because | Rules |", "|---|---|---|---|---|---|---|---|"]
    for e in result.get("visits") or []:
        window = f"{e.get('earliest') or ''} – {e.get('latest') or ''}" if e.get("earliest") or e.get("latest") else ""
        lines.append(f"| {_cell(e.get('visit'))} {_cell(names.get(e.get('visit'), ''))} | {_cell(e.get('n'))} | "
                     f"{_cell(e.get('status'))} | {_cell(e.get('date'))} | {_cell(window)} | {_cell(e.get('waiting'))} | "
                     f"{_cell(e.get('because'))} | {_cell(', '.join(e.get('rules') or []))} |")
    ended = result.get("ended")
    if ended:
        lines.append(f"\nParticipation ends on {ended.get('date')}: {_cell(ended.get('why'))}.")
    return lines


def report_markdown(report: dict[str, Any], tests: list[dict[str, Any]], names: dict[str, str]) -> str:
    t = report["tests"]
    status = "Complete" if report["complete"] else "Not complete"
    ready = "ready for use" if report["readyForUse"] else "not ready for use yet"
    out = ["# Schedule program", "",
           f"**{status}, {ready}.** {t['passed']} of {t['of']} tests pass ({t['hidden']['passed']} of "
           f"{t['hidden']['of']} hidden tests the program writer never saw). Tests written {t['written']}: unusable "
           f"{t['unusable']}, rejected by the judge {t['rejected']}, on hold {t['onHold']}. Model {report['model']}, "
           f"instructions {report['instructions']}.", ""]
    if not report["callsComplete"]:
        out += ["**Some calls failed:** " + "; ".join(f"{f.get('key')}: {str(f.get('error'))[:120]}"
                                                     for f in report["failedCalls"][:5]), ""]
    out += ["## Questions for a person", ""]
    for q in report["questions"]:
        choices = f" (choices: {', '.join(str(c) for c in q['choices'])})" if q.get("choices") else ""
        where = f"setting `{q['name']}`" if q["from"] == "setting" else f"test {q.get('test')}"
        out.append(f"- **{where}**: {_cell(q.get('question'))}{choices} {_cell(q.get('why'))}")
    if not report["questions"]:
        out.append("None.")
    out += ["", "Answer a setting in `settings.json` (`\"answers\": {\"name\": value}`) and run "
                "`python -m app.protocol_v3.schedule <step-1 folder> --check`: no AI, no cost."]
    out += ["", "## Rounds", "", "| Round | Stage | Tests passing | Hidden passing | Things to fix |", "|---|---|---|---|---|"]
    for r in report["rounds"]:
        hidden = r.get("hidden") or {}
        out.append(f"| {r['round']} | {r['stage']} | {r.get('passed', '—')}/{r.get('of', '—')} | "
                   f"{hidden.get('passed', '—')}/{hidden.get('of', '—')} | {r.get('toFix', '—')} |")
    if report["failuresLeft"]:
        out += ["", "## Failures left", ""] + [f"- {_cell(f)}" for f in report["failuresLeft"][:100]]
    if report["rulesNotExercised"]:
        out += ["", "## Rules no test result cites", "",
                ", ".join(report["rulesNotExercised"]) + ": either the program does not apply them or no test triggers "
                                                          "them."]
    if report["verdicts"]:
        out += ["", "## What the judge decided", "", "| Test | Verdict | Why | Failures |", "|---|---|---|---|"]
        rows: dict[tuple[Any, Any, Any], int] = {}
        for v in report["verdicts"]:  # one row per test, verdict and reason (a test can fail on several values)
            key = (v.get("test"), v.get("verdict"), v.get("why"))
            rows[key] = rows.get(key, 0) + 1
        for (test, verdict, why), n in rows.items():
            out.append(f"| {_cell(test)} | {_cell(verdict)} | {_cell(why)} | {n} |")
    if report["ruleBookWrong"]:
        out += ["", "**The judge found the rule book (step 2) misreading the protocol** in "
                f"{len(report['ruleBookWrong'])} place(s); the program follows the protocol. Fix step 2 before use."]
    if report["missingFromRuleBook"]:
        out += ["", "## Found by the test writer but not in the rule book", ""]
        out += [f"- {_cell(m.get('text'))}{'' if m.get('verified') else ' (its quotation was not found)'}"
                for m in report["missingFromRuleBook"]]
    typical = [x for x in tests if x.get("typical") and (x.get("outcome") or {}).get("result")]
    if typical:
        out += ["", "## Typical participants (what a person checks at a glance)"]
        for x in typical:
            out += ["", f"### {x['id']}: {_cell(x.get('about'))}", ""] + calendar_rows(x["outcome"]["result"], names)
    return "\n".join(out) + "\n"
