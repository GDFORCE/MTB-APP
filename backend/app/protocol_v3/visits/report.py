"""visits.md: the visit map for a person to read — paths as one flowchart, then visits, events, branches, links,
what the table check and the condition list say, and every open item."""

from __future__ import annotations

from typing import Any


def _cell(value: Any) -> str:
    return str(value if value not in (None, "") else "").replace("|", "/").replace("\n", " ")


def _label(text: Any, size: int = 48) -> str:
    text = " ".join(str(text or "").split())
    text = text if len(text) <= size else text[: size - 1] + "…"
    return text.replace('"', "'").replace("[", "(").replace("]", ")").replace("{", "(").replace("}", ")")


def _f(field: Any) -> str:
    if not isinstance(field, dict):
        return _cell(field)
    if field.get("s") == "stated":
        also = "; also stated: " + ", ".join(str(a.get("v") or a.get("s")) for a in field["also"]) if field.get("also") else ""
        return _cell(f"{field.get('v')}{also}")
    return _cell(f"({field.get('s')}{': ' + str(field.get('v')) if field.get('v') else ''})")


def _active(inv: dict[str, Any], kind: str) -> dict[str, Any]:
    return {k: v for k, v in (inv.get(kind) or {}).items() if not v.get("removed")}


def mermaid(inv: dict[str, Any]) -> list[str]:
    visits, branches = _active(inv, "visits"), _active(inv, "branches")
    lines = ["flowchart TD"]
    nodes: dict[str, str] = {}
    edges: list[tuple[str, str, str, bool]] = []

    def node(nid: str, text: str, shape: str = "box") -> str:
        if nid not in nodes:
            body = _label(text)
            nodes[nid] = {"box": f'{nid}["{body}"]', "choice": f'{nid}{{"{body}"}}', "end": f'{nid}(["{body}"])',
                          "overlay": f'{nid}>"{body}"]'}[shape]
        return nid

    def edge(a: str, b: str, label: str = "", dotted: bool = False) -> None:
        item = (a, b, _label(label, 30), dotted)
        if item not in edges:
            edges.append(item)

    for path in inv.get("paths") or []:
        decided = {}
        for choice in path["choices"]:
            b = branches.get(choice["branch"]) or {}
            at = (b.get("decided") or {}).get("at") if isinstance(b.get("decided"), dict) else None
            decided.setdefault(at, []).append((choice["branch"], choice.get("label") or choice["option"]))
        prev, pending = None, ""
        for bid, label in decided.get("start", []):  # decided before the first visit (a cohort at entry)
            prev = prev or node("START", "Start", "end")
            node(bid, f"{bid} {(branches.get(bid) or {}).get('name')}", "choice")
            edge(prev, bid, pending)
            prev, pending = bid, label
        for vid in path["visits"]:
            v = visits.get(vid) or {}
            node(vid, f"{vid} {v.get('name')}")
            if prev:
                edge(prev, vid, pending)
            prev, pending = vid, ""
            for bid, label in decided.get(vid, []):
                node(bid, f"{bid} {(branches.get(bid) or {}).get('name')}", "choice")
                edge(prev, bid)
                prev, pending = bid, label
        end = path.get("end") or {}
        how = {"end_visit": "end of participation", "ended_by_option": "ends here", "repeats_until":
               f"repeats until {end.get('until')}", "no_end": "NO END STATED"}.get(end.get("how"), end.get("how"))
        if prev:
            edge(prev, node("END_" + path["id"], f"{path['id']}: {how}", "end"), pending)
    for i, ov in enumerate(inv.get("overlays") or [], 1):
        oid = f"O{i}"
        then = ov.get("then") or {}
        what = ", ".join(x for x in (
            ("adds " + " ".join(then.get("adds") or [])) if then.get("adds") else "",
            ("removes " + " ".join(then.get("removes") or [])) if then.get("removes") else "",
            "ends participation" if then.get("ends") else "") if x) or "changes the schedule"
        node(oid, f"{ov.get('name')}: {ov.get('label')} ({what})", "overlay")
        span = ov.get("span") or {}
        start = next((span.get(k) for k in ("from", "at") if isinstance(span.get(k), str) and span.get(k) in visits), None)
        if start:
            edge(start, oid, "can happen", True)
    lines += [f"    {n}" for n in nodes.values()]
    for a, b, label, dotted in edges:
        arrow = "-.->" if dotted else "-->"
        lines.append(f"    {a} {arrow}|{label}| {b}" if label else f"    {a} {arrow} {b}")
    return lines


def _amounts(timing: dict[str, Any]) -> str:
    """A timing's numbers in short: "3 month (offset); 7 day (window_before)"."""
    parts = []
    for a in timing.get("amounts") or []:
        if isinstance(a, dict):
            before = " before" if str(a.get("direction") or "").lower() == "before" else ""
            parts.append(f"{a.get('value', a.get('asWritten'))} {a.get('unit') or ''}{before} ({a.get('means') or '?'})")
    return "; ".join(parts)


def _then(then: Any) -> str:
    if not isinstance(then, dict) or not then:
        return ""
    bits = [f"adds {', '.join(then['adds'])}" if then.get("adds") else "",
            f"removes {', '.join(then['removes'])}" if then.get("removes") else "",
            ("ends participation" + (f" (keeps {', '.join(then.get('keeps') or [])})" if then.get("keeps") else ""))
            if then.get("ends") else ""]
    for e in then.get("effects") or []:
        if isinstance(e, dict):
            modality = e.get("modality") if e.get("modality") not in (None, "", "unstated") else None
            what = " ".join(str(x) for x in (modality, e.get("do"), e.get("target")) if x)
            bits.append(f"{what}: {e.get('text')}" if e.get("text") else what)
    return "; ".join(b for b in bits if b)


def _when(when: Any) -> str:
    """When an input can be entered: "at V01", "at the start", "V02 to V05", or the words as written."""
    if not isinstance(when, dict):
        return _cell(when)
    if when.get("at"):
        return "at the start" if when["at"] == "start" else f"at {when['at']}"
    if when.get("from") or when.get("to"):
        return f"{when.get('from') or '…'} to {when.get('to') or '…'}"
    return _cell(when.get("text") or "")


def rule_book_markdown(inv: dict[str, Any]) -> list[str]:
    """The rule book's own parts: inputs, rules, conventions, questions, excluded."""
    out: list[str] = []
    inputs, rules = _active(inv, "inputs"), _active(inv, "rules")
    out += ["", "## What the site enters (inputs)", "", "| Id | Input | Type | Choices | Records / decides | When | By |",
            "|---|---|---|---|---|---|---|"]
    for iid, i in sorted(inputs.items()):
        out.append(f"| {iid} | {_cell(i.get('name'))} | {_cell(i.get('type'))} {_cell(i.get('unit'))} | "
                   f"{_cell(', '.join(i.get('choices') or []))} | {_cell(i.get('records'))} {_cell(i.get('decides'))} | "
                   f"{_when(i.get('when'))} | {_cell(i.get('by'))} |")
    if not inputs:
        out.append("| — | none yet | | | | | |")
    out += ["", "## Rules (if this happens, the schedule changes)", ""]
    for rid, r in sorted(rules.items()):
        when = r.get("when") or {}
        on = f" [on {', '.join(when['on'])}]" if when.get("on") else ""
        scope = (r.get("for") or {}).get("text")
        out.append(f"- **{rid} {_cell(r.get('name'))}**: {_cell(r.get('text'))}")
        out.append(f"  - when: {_cell(when.get('text'))}{on}" + (f"; for: {_cell(scope)}" if scope else ""))
        out.append(f"  - then: {_cell(_then(r.get('then'))) or '(no effect given)'}")
        if r.get("else"):
            out.append(f"  - otherwise: {_cell(_then(r.get('else')))}")
        for e in r.get("exceptions") or []:
            out.append(f"  - except: {_cell(e.get('text') if isinstance(e, dict) else e)}")
    if not rules:
        out.append("None yet.")
    conventions = inv.get("conventions") or {}
    out += ["", "## How the protocol counts time (conventions)", ""]
    out += [f"- {name}: {_f(field)}" for name, field in sorted(conventions.items())] or ["None stated."]
    out += ["", "## Questions for a person", ""]
    for q in inv.get("questions") or []:
        out.append(f"- **{q.get('id')}** ({q.get('from')}) {_cell(q.get('question'))} — {_cell(q.get('why'))}")
    if not inv.get("questions"):
        out.append("None.")
    if inv.get("excluded"):
        out += ["", "## Requirements left out of the rule book (they decide no visit, date or action)", ""]
        for x in inv["excluded"]:
            out.append(f"- {_cell(x.get('text'))} — {_cell(x.get('why'))} ({x.get('section')})")
    return out


def inventory_markdown(inv: dict[str, Any]) -> str:
    counts, run, doc = inv.get("counts") or {}, inv.get("run") or {}, inv.get("document") or {}
    visits, events, branches, links = (_active(inv, k) for k in ("visits", "events", "branches", "links"))
    rule_book = inv.get("conditionList") is None
    source = ("Rule book: one step, no separate condition list." if rule_book else
              f"Condition list: {(inv.get('conditionList') or {}).get('conditions')} conditions.")
    out = ["# Schedule rule book" if rule_book else "# Visit and path map", "",
           f"Model {run.get('model')} (reasoning {run.get('reasoningEffort')}), instructions {run.get('instructions')}, "
           f"{(inv.get('source') or {}).get('pages')} pages. {source}", ""]
    if doc.get("partial"):
        out += [f"> **The PDF is only part of the protocol.** {doc.get('note')}", ""]
    extra = (f", {counts.get('inputs')} inputs, {counts.get('rules')} rules, {counts.get('questions')} questions"
             if rule_book else "")
    out += [f"**{'Complete' if run.get('complete') else 'Not complete'}:** {counts.get('visits')} visits, "
            f"{counts.get('events')} events, {counts.get('branches')} branches, {counts.get('links')} links{extra}, "
            f"{counts.get('paths')} paths, {counts.get('overlays')} overlays; {counts.get('blocking')} blocking and "
            f"{counts.get('review')} review items open (blocking before the review: {counts.get('blockingBeforeReview')}).",
            ""]
    if not run.get("callsComplete", True):
        failed = run.get("failedCalls") or []
        out += [f"**{len(failed)} calls failed; their parts are missing:** "
                + "; ".join(f"{f.get('key')}: {str(f.get('error'))[:120]}" for f in failed[:5])
                + (f"; and {len(failed) - 5} more (reports/coverage.json)" if len(failed) > 5 else ""), ""]
    out += ["## Paths", ""]
    out += ["```mermaid", *mermaid(inv), "```", ""] if inv.get("paths") else ["No paths yet.", ""]
    if inv.get("pathsTruncated"):
        out += ["Only the first paths are shown: there are more combinations of decisions than the limit.", ""]
    out += ["| Path | Decisions | Visits | End | Can also happen |", "|---|---|---|---|---|"]
    for p in inv.get("paths") or []:
        end = p.get("end") or {}
        out.append(f"| {p['id']} | {_cell(', '.join(c.get('label') or c['option'] for c in p['choices']) or 'everyone')} | "
                   f"{_cell(' → '.join(p['visits']))} | {_cell(end.get('how'))} {_cell(end.get('visit') or end.get('option') or '')} | "
                   f"{_cell(', '.join(p.get('overlays') or []))} |")
    out += ["", "## Visits", "", "| Id | Visit | Kind | Who | Counted from | Offset | Window | Repeat / until | "
            "Activities | Conditions |", "|---|---|---|---|---|---|---|---|---|---|"]
    for vid, v in sorted(visits.items(), key=lambda kv: (_seq(kv[1]), kv[0])):
        t = v.get("timing") or {}
        name = v.get("name") + (f" (also: {', '.join(v.get('aliases') or [])})" if v.get("aliases") else "")
        who = "everyone" if v.get("forEveryone") is not False else "some (see branches)"
        flags = " ".join(x for x in ("entry" if v.get("entry") else "", "end" if v.get("end") else "") if x)
        acts = "; ".join(a.get("name") + (f" (if {a['if']})" if a.get("if") else "")
                         + (f" [on {', '.join(a['on'])}]" if a.get("on") else "") for a in v.get("activities") or [])
        basis = f" ({_f(t.get('basis'))} date)" if isinstance(t.get("basis"), dict) and t["basis"].get("s") == "stated" else ""
        numbers = f" [{_cell(_amounts(t))}]" if t.get("amounts") else ""
        out.append(f"| {vid} | {_cell(name)} | {_cell(v.get('label'))} {flags} | {who} | {_f(t.get('from'))}{basis} | "
                   f"{_f(t.get('offset'))}{numbers} | {_f(t.get('window'))} | {_f(t.get('repeat'))} / {_f(t.get('until'))} | "
                   f"{_cell(acts)} | {_cell(', '.join(v.get('conditions') or []))} |")
    if events:
        out += ["", "## Events", "", "| Id | Event | Kind | Can happen | Recorded |", "|---|---|---|---|---|"]
        for eid, e in sorted(events.items()):
            out.append(f"| {eid} | {_cell(e.get('name'))} | {_cell(e.get('label'))} | {_cell(e.get('canHappen'))} | "
                       f"{_cell(e.get('recorded'))} |")
    if branches:
        out += ["", "## Branches", ""]
        for bid, b in sorted(branches.items()):
            out.append(f"- **{bid} {b.get('name')}** ({b.get('label')}), decided {_cell(b.get('decided'))}"
                       f"{'' if b.get('exclusive') is not False else ', several can apply'}:")
            for o in (b.get("options") or []) + ([b["otherwise"]] if isinstance(b.get("otherwise"), dict) else []):
                then = o.get("then") or {}
                bits = [f"adds {', '.join(then['adds'])}" if then.get("adds") else "",
                        f"removes {', '.join(then['removes'])}" if then.get("removes") else "",
                        "ends participation" + (f" (keeps {', '.join(then.get('keeps') or [])})" if then.get("keeps") else "")
                        if then.get("ends") else ""]
                out.append(f"  - {bid}.{o['id']} {o.get('label')}: {o.get('if') or ''} → "
                           f"{'; '.join(x for x in bits if x) or 'no change'}"
                           f"{' (requires ' + ', '.join(o['requires']) + ')' if o.get('requires') else ''}")
    if links:
        out += ["", "## Links", "", "| Id | Name | From → to | Changes | In plain words | Only if |", "|---|---|---|---|---|---|"]
        for lid, link in sorted(links.items()):
            cond = link.get("if") or {}
            only = cond.get("text") if isinstance(cond, dict) else cond
            out.append(f"| {lid} | {_cell(link.get('name'))} | {_cell(link.get('from'))} → {_cell(link.get('to'))} | "
                       f"{_cell(', '.join(link.get('changes') or []))} | {_cell(link.get('plain') or link.get('rule'))} | "
                       f"{_cell(only)} |")
    if rule_book:
        out += rule_book_markdown(inv)
    table = inv.get("tableCheck") or {}
    out += ["", "## Table check (the program's second reading)", "", _cell(table.get("note"))]
    for t in table.get("tables") or []:
        unmatched = [c for c, owners in (t.get("columns") or {}).items() if not owners]
        out.append(f"- {t['id']} (pages {', '.join(map(str, t['pages']))}): {t.get('marksCarried')} of {t.get('marks')} "
                   f"marks carried{'; columns with no visit: ' + ', '.join(unmatched) if unmatched else ''}.")
    if not rule_book:
        cov = inv.get("conditionCoverage") or {}
        out += ["", "## Conditions", "",
                f"{cov.get('onTheMap')} of {cov.get('conditions')} conditions are on the map; {cov.get('notAboutVisits')} "
                "are said not to be about visits, timing or routes; not accounted for: "
                f"{', '.join(cov.get('notAccounted') or []) or 'none'}."]
    labels = inv.get("labels") or {}
    out += ["", "## Labels the AI used (none is a closed list)", ""]
    for key in ("links.name", "links.changes", "visits.label", "events.label", "branches.label", "visits.ownFields",
                "links.ownFields", "visits.timingOwnParts", "inputs.type", "rules.effects.do", "timing.amounts.means",
                "inputs.ownFields", "rules.ownFields"):
        if labels.get(key):
            out.append(f"- {key}: " + ", ".join(f"{k} ({n})" for k, n in labels[key].items()))
    problems = [p for p in inv.get("problems") or [] if p["level"] != "info"]
    out += ["", "## Open items", ""]
    if not problems:
        out.append("None.")
    for p in problems:
        out.append(f"- **{p['id']} {p['level']}** `{p['code']}` {_cell(p['message'])}")
    if inv.get("unplaced"):
        out += ["", "## Found but not placed on any item", ""]
        for u in inv["unplaced"]:
            out.append(f"- {_cell(u.get('text'))} — {_cell(u.get('why'))} ({u.get('section')})")
    return "\n".join(out) + "\n"


def _seq(visit: dict[str, Any]) -> float:
    try:
        return float(visit.get("seq"))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return float("inf")
