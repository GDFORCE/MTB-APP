"""The flowchart of a map: lanes, boxes and arrows, with every timing and condition in plain words.

`graph(map)` is what the review screen draws, and `describe_*` gives the plain-English labels. Library pieces are
expanded first, so the flowchart shows what will actually run.
"""

from __future__ import annotations

from typing import Any

from .library import expand

OPS = {"<": "below", "<=": "at most", ">": "above", ">=": "at least", "==": "is", "!=": "is not", "in": "is one of"}


def _pending(node: dict) -> str | None:
    return f"not stated (reviewer question {node['pending']})" if isinstance(node, dict) and "pending" in node else None


def describe_span(span: dict | None) -> str:
    if not span:
        return ""
    if _pending(span):
        return _pending(span) or ""
    k = span.get("kind")
    if k == "OFFSET-DAYS":
        days = span.get("days", 0) + 7 * span.get("weeks", 0)
        if span.get("weeks") and not span.get("days"):
            return f"{span['weeks']} week{'s' if span['weeks'] != 1 else ''}"
        return f"{days} day{'s' if days != 1 else ''}"
    if k == "OFFSET-MONTHS":
        months = span.get("months", 0) + 12 * span.get("years", 0)
        return f"{months} calendar month{'s' if months != 1 else ''}"
    if k == "OFFSET-ELAPSED":
        return " ".join(x for x in (f"{span['hours']} hours" if span.get("hours") else "",
                                    f"{span['minutes']} minutes" if span.get("minutes") else "") if x) or "0 hours"
    if k == "OFFSET-BUSINESS":
        return f"{span.get('days', 0)} working days"
    if k == "STUDY-DAY":
        return f"Day {span.get('day')}"
    if k == "COUNTED-DAYS":
        return f"after {span.get('days')} counted days of {(span.get('count') or {}).get('input')}"
    if k == "OFFSET-COMPUTED":
        return f"a length calculated by {span.get('formula') or span.get('code')}"
    return str(k)


def describe_anchor(ref: dict | None) -> str:
    if not ref:
        return "no anchor"
    if _pending(ref):
        return _pending(ref) or ""
    k = ref.get("kind")
    simple = {
        "ANCHOR": lambda: f"the {ref.get('id')} date",
        "ANCHOR-EVENT": lambda: ("each " if ref.get("occurrence") == "each" else "the ") + str(ref.get("input"))
        + (f" ({ref['date']} date)" if ref.get("date") else ""),
        "ANCHOR-STUDY": lambda: f"the study's {ref.get('input')}",
        "ANCHOR-ACTUAL": lambda: f"the actual {ref.get('occurrence', 'first')} {ref.get('step')}",
        "ANCHOR-PLANNED": lambda: f"the planned {ref.get('occurrence', 'first')} {ref.get('step')}",
        "ANCHOR-LANE-START": lambda: f"the start of {ref.get('lane')}",
        "ANCHOR-LANE-END": lambda: f"the end of {ref.get('lane')}",
        "ANCHOR-TRIGGER": lambda: "when the arrow fires",
        "ANCHOR-ARROW": lambda: f"when {ref.get('arrow')} happens",
        "ANCHOR-SEQUENCE": lambda: f"its turn in sequence {ref.get('sequence')}",
        "ANCHOR-PREVIOUS": lambda: f"the previous one (first: {describe_anchor(ref.get('first'))})",
        "JOIN": lambda: "when " + (" and " if ref.get("when", "all") == "all" else " or ").join(ref.get("lanes", []))
        + " have ended",
        "CLOCK-TIME": lambda: f"{describe_anchor(ref.get('of'))} at {ref.get('time') or 'the same clock time'}",
        "FORMULA": lambda: f"a date calculated by {ref.get('id')}",
        "CODE": lambda: f"a date calculated by {ref.get('id')}",
    }
    if k in ("ANCHOR-FIRST-OF", "ANCHOR-LAST-OF"):
        word = "earliest" if k == "ANCHOR-FIRST-OF" else "latest"
        return f"the {word} of " + ", ".join(describe_anchor(r) for r in ref.get("of", []))
    return simple[k]() if k in simple else str(k)


def describe_window(window: dict | None) -> str:
    if not window:
        return "on the day"
    if window.get("none"):
        return "no window"
    if _pending(window):
        return "window " + (_pending(window) or "")
    k = window.get("kind")
    if k == "WINDOW-BETWEEN":
        return f"between {describe_anchor(window.get('after'))} and {describe_anchor(window.get('before'))}"
    if k == "ALLOWED-TIMES":
        parts = [f"−{(r.get('before') or {}).get('days', 0)}/+{(r.get('after') or {}).get('days', 0)} days"
                 for r in window.get("ranges") or [{}]]
        extra = [f"not on {', '.join(window['excludeWeekdays'])}"] if window.get("excludeWeekdays") else []
        if window.get("clock"):
            extra.append(f"{window['clock'].get('from')}–{window['clock'].get('to')}")
        return "allowed " + "; ".join(parts + extra)
    unit = "working days" if window.get("business") else "days"
    return f"−{(window.get('before') or {}).get('days', 0)}/+{(window.get('after') or {}).get('days', 0)} {unit}"


def describe_repeat(rep: dict | None) -> str:
    if not rep:
        return ""
    if rep.get("kind") == "REPEAT-STAGES":
        return ", then ".join(f"every {describe_span(s.get('every'))} × {s.get('count', '?')}"
                              for s in rep.get("stages", []))
    end = (f" × {rep['count']}" if isinstance(rep.get("count"), int)
           else f" until {(rep.get('until') or {}).get('input')}" if (rep.get("until") or {}).get("input")
           else f", end {_pending(rep.get('until') or {}) or 'not stated'}")
    basis = " after the previous actual one" if rep.get("basis") == "previous_actual" else ""
    return f"every {describe_span(rep.get('every'))}{basis}{end}"


def describe_condition(c: dict | None) -> str:
    if not c:
        return ""
    if _pending(c):
        return _pending(c) or ""
    k = c.get("kind")
    of = c.get("of") or []
    if k == "ALL":
        return " and ".join(describe_condition(x) for x in of)
    if k == "ANY":
        return " or ".join(describe_condition(x) for x in of)
    if k == "K-OF-N":
        return f"at least {c.get('k')} of: " + "; ".join(describe_condition(x) for x in of)
    if k == "NOT":
        return f"not ({describe_condition(c.get('of'))})"
    field = c.get("field", "value")
    who = f"{c['input']}." if c.get("input") else ""
    if k == "COMPARE":
        return f"{who}{field} {OPS.get(c.get('op', '=='), c.get('op'))} {c.get('value')}"
    if k == "TIMES-NORMAL":
        return f"{who}{field} {OPS.get(c.get('op', '>'), c.get('op'))} {c.get('times')} × the normal limit"
    if k == "WITHIN-PERIOD":
        did = "happened" if c.get("happened", True) else "did not happen"
        return f"{c.get('input')} {did}" + (f" within {describe_span(c['within'])}" if c.get("within") else "")
    if k == "LOOKBACK":
        return f"{c.get('input')} in the {describe_span(c.get('within'))} before"
    if k == "COUNT-IN-PERIOD":
        return (f"{OPS.get(c.get('op', '>='), c.get('op'))} {c.get('value')} {c.get('input')} in "
                f"{describe_span(c.get('within'))}")
    if k == "IN-A-ROW":
        return f"{c.get('n', 2)} {c.get('step') or c.get('input')} in a row" + (f" {c['is']}" if c.get("is") else "")
    if k == "SUSTAINED":
        return f"{c.get('input')} for {describe_span(c.get('for'))}"
    if k == "CHANGE-FROM-BASELINE":
        unit = "%" if c.get("as") == "percent" else ""
        return f"{c.get('input')} change from baseline {OPS.get(c.get('op', '>='), c.get('op'))} {c.get('value')}{unit}"
    if k == "VALUE-STATE":
        return f"{c.get('input')} is {c.get('is')}"
    if k == "STEP-STATUS":
        return f"{c.get('key') or c.get('step')} is {c.get('is', 'done')}"
    if k == "ANSWER":
        return f"answer to {c.get('ask')} is {c.get('equals', c.get('in'))}"
    if k == "MIN-GAP":
        return f"at least {describe_span(c.get('atLeast'))} after {describe_anchor(c.get('from'))}"
    if k in ("FORMULA", "CODE"):
        return f"calculated by {c.get('id')}"
    return str(k)


def describe_timing(timing: dict | None) -> str:
    if not timing:
        return "started by an arrow"
    parts = [describe_anchor(timing.get("anchor"))]
    if timing.get("offset"):
        parts.append("+ " + describe_span(timing["offset"]))
    if timing.get("series"):
        parts.append("at " + ", ".join(describe_span(s) for s in timing["series"]))
    if timing.get("repeat"):
        parts.append(describe_repeat(timing["repeat"]))
    parts.append(describe_window(timing.get("window")))
    if timing.get("align"):
        a = timing["align"]
        parts.append("moved to " + (a.get("weekday") or (f"weekday {a['nthWeekday']['n']} {a['nthWeekday']['weekday']}"
                                                         if a.get("nthWeekday") else f"a working day ({a.get('workingDay')})")))
    for c in timing.get("constraints", []):
        parts.append(f"at least {describe_span(c.get('atLeast'))} "
                     f"{'after' if c.get('after') else 'before'} {describe_anchor(c.get('after') or c.get('before'))}")
    return ", ".join(p for p in parts if p)


def _only_if(condition: dict | None) -> str:
    return f"; only if {describe_condition(condition)}" if condition else ""


def _starts_from(ref: dict | None) -> list[str]:
    """The node ids a time reference depends on, for drawing the arrows into a lane or a step."""
    if not isinstance(ref, dict):
        return []
    k = ref.get("kind")
    if k in ("ANCHOR-EVENT", "ANCHOR-STUDY"):
        return [f"inputs.{ref.get('input')}"]
    if k in ("ANCHOR-ACTUAL", "ANCHOR-PLANNED"):
        return [f"steps.{ref.get('step')}"]
    if k == "ANCHOR-LANE-END":
        return [f"lanes.{ref.get('lane')}"]
    if k == "JOIN":
        return [f"lanes.{lane}" for lane in ref.get("lanes", [])]
    if k == "ANCHOR-SEQUENCE":
        return [f"lanes.{ref.get('sequence')}"]
    if k == "ANCHOR-ARROW":
        return [f"arrows.{ref.get('arrow')}"]
    if k in ("ANCHOR-FIRST-OF", "ANCHOR-LAST-OF"):
        return [n for r in ref.get("of", []) for n in _starts_from(r)]
    if k == "CLOCK-TIME":
        return _starts_from(ref.get("of"))
    if k == "ANCHOR-PREVIOUS":
        return _starts_from(ref.get("first"))
    return []


def graph(fmap: dict) -> dict:
    m, _ = expand(fmap)
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []

    def src(item: dict) -> dict:
        return item.get("source") or {}

    lane_origins: dict[str, list[str]] = {}
    for lane in m.get("lanes", []):
        nodes.append({"id": f"lanes.{lane['id']}", "type": "lane", "kind": lane.get("kind"), "label": lane.get("name")
                      or lane["id"], "detail": "starts at " + describe_anchor(lane.get("start"))
                      + (f"; every {describe_span(lane['repeat'].get('every'))} × {lane['repeat'].get('count')}"
                         if lane.get("repeat") else "") + _only_if(lane.get("appliesTo")), "source": src(lane)})
        lane_origins[lane["id"]] = _starts_from(lane.get("start"))
        for origin in lane_origins[lane["id"]]:
            edges.append({"from": origin, "to": f"lanes.{lane['id']}", "kind": "NEXT", "label": "starts"})
    for step in m.get("steps", []):
        node_id = f"steps.{step['id']}"
        detail = describe_timing(step.get("timing")) + _only_if(step.get("appliesTo"))
        anchor = (step.get("timing") or {}).get("anchor") or {}
        if anchor.get("occurrence") == "each":
            detail += _only_if(step.get("when"))
        else:
            # What a step counts from, when that is not its lane's own start (a discharge date, the study's end, an
            # earlier visit): before, these links were not drawn, so the flowchart showed the step unconnected.
            for origin in _starts_from(anchor):
                if origin not in lane_origins.get(step.get("lane") or "", []) and origin != node_id:
                    edges.append({"from": origin, "to": node_id, "kind": "NEXT", "label": "counts from"})
        if step.get("kind") == "CHECK":
            detail = f"before {step.get('guards')}: {describe_condition(step.get('condition'))}"
            edges.append({"from": node_id, "to": f"steps.{step.get('guards')}", "kind": "CHECK",
                          "label": "must pass" if step.get("onFail", "block") == "block" else "warns"})
        nodes.append({"id": node_id, "type": "step", "kind": step.get("kind"), "label": step.get("name") or step["id"],
                      "lane": f"lanes.{step['lane']}" if step.get("lane") else None, "detail": detail,
                      "fromPiece": step.get("fromPiece"), "source": src(step),
                      # What to do at the visit (from the schedule table) and the protocol rules linked to it.
                      "activities": step.get("activities") or [], "requirements": step.get("requirements") or []})
        anchor = (step.get("timing") or {}).get("anchor") or {}
        if anchor.get("occurrence") == "each":
            edges.append({"from": f"inputs.{anchor.get('input')}", "to": node_id, "kind": "ADD", "label": "each one"})
        if (step.get("order") or {}).get("after"):
            edges.append({"from": f"steps.{step['order']['after']}", "to": node_id, "kind": "ORDER", "label": "before"})
    for item in m.get("inputs", []):
        nodes.append({"id": f"inputs.{item['id']}", "type": "input", "kind": item.get("kind"),
                      "label": item.get("name") or item["id"], "detail": "recorded by " + ", ".join(item.get("recordedBy")
                                                                                                    or []),
                      "scope": item.get("scope", "participant"), "source": src(item)})
    for ask in m.get("asks", []):
        nodes.append({"id": f"asks.{ask['id']}", "type": "ask", "kind": ask.get("kind"), "label": ask.get("text"),
                      "detail": "answered by " + ", ".join(ask.get("roles") or []), "source": src(ask)})
    for arrow in m.get("arrows", []):
        spec = arrow.get("then") if arrow.get("kind") == "STUDY-WIDE" else arrow
        spec = spec or {}
        frm = arrow.get("from") or {}
        origin = (f"inputs.{frm['input']}" if frm.get("input") else f"asks.{frm['ask']}" if frm.get("ask")
                  else f"steps.{frm.get('step')}")
        to = spec.get("to") or {}
        target = f"steps.{to['step']}" if to.get("step") else f"lanes.{to.get('lane')}" if to.get("lane") else None
        if target is None and spec.get("dose"):
            target = f"doses.{spec['dose']}"
        elif target is None and spec.get("anchor"):
            target = f"anchors.{spec['anchor'] if isinstance(spec['anchor'], str) else spec['anchor'].get('id')}"
        label = " if " + describe_condition(arrow.get("condition")) if arrow.get("condition") else ""
        if frm.get("step") and not (frm.get("input") or frm.get("ask")):
            label = f" when it is {frm.get('status', 'missed').replace('_', ' ')}" + label
        if spec.get("kind") == "PAUSE":
            label += f"; resume when {describe_condition((spec.get('resumeWhen') or {}).get('where'))}"
        if arrow.get("needsApproval"):
            label += f"; needs approval ({arrow['needsApproval'].get('ask')})"
        edge = {"id": f"arrows.{arrow['id']}", "from": origin, "to": target, "kind": spec.get("kind"),
                "studyWide": arrow.get("kind") == "STUDY-WIDE", "label": (spec.get("kind") or "").lower() + label,
                "source": src(arrow), **({"branchOf": f"arrows.{arrow['branchOf']}"} if arrow.get("branchOf") else {})}
        edges.append(edge)
        if spec.get("kind") == "SWITCH":
            edges.append({"from": f"lanes.{(spec.get('leave') or {}).get('lane')}", "to": target, "kind": "SWITCH",
                          "label": "switch"})
        if spec.get("kind") == "SUBSTITUTE":
            edges.append({"from": target, "to": f"steps.{(spec.get('with') or {}).get('step')}", "kind": "SUBSTITUTE",
                          "label": "instead"})
    return {"nodes": nodes, "edges": edges,
            "questions": [{"id": q["id"], "text": q.get("text")} for q in m.get("questions", [])],
            "conventions": {k: v.get("value") if isinstance(v, dict) else v
                            for k, v in (m.get("conventions") or {}).items()}}
