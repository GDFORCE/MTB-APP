"""Reading the protocol into one spec (2026-12-10; tested by hand on CORONARY in .tmp/spec-method):

  1  spec      one request: instructions + the protocol -> the spec (ids fixed here)
  2  table     one request per schedule table, read with the spec's visit ids        } run together
  3  sweep     one request per 4 pages: only gaps and disagreements, quoted          }
  4  merge     code: table columns, additions (ids never clash), disagreements -> reviewer questions
  5  check     code: blocks exist, quotes on their page (4+ words), columns map, every page swept, ids resolve,
               WHEN grammar, rule kinds
  6  recheck   only for what 5 found, at most SPEC_RECHECK_ROUNDS (2) rounds

Output: <run>/spec/40_final_spec.json (+ every step's file). The later requests (table, sweep, recheck) carry the
spec, so the reading keeps one memory of ids and decisions.
"""
from __future__ import annotations

import asyncio
import html
import json
import os
import re
from pathlib import Path

from pydantic import BaseModel

from fileio import write_atomic
from llm import CHEAP, STRONG

HERE = Path(__file__).resolve().parent
SYSTEM = ("You read clinical-trial protocols and describe their visit schedules exactly as written. You never invent "
          "clinical behaviour; what the protocol leaves open becomes a question for the reviewer.")
GROUP = 4
KINDS = {"timing", "window", "condition", "repeat", "stop", "event_effect", "dosing", "activity", "screening",
         "eligibility_timing", "period", "conflict_hint"}
WHEN = re.compile(r"(always|(\w+) (is .+|yes|no|entered))")
SPEC_PROTOCOL_TOKENS = int(os.getenv("SPEC_PROTOCOL_TOKENS", "250000"))
TIMING_WORDS = re.compile(r"\b(day|days|week|weeks|month|months|year|visit|visits|window|follow-up|follow up|until|"
                          r"withdraw\w*|discontinu\w*|terminat\w*|hold|cycle|dose|screening|baseline|randomi[sz]\w*)\b", re.I)


class JsonReply(BaseModel):
    reply_json: str


def sweep_model():
    return {"cheap": CHEAP, "strong": STRONG}.get((os.getenv("SPEC_SWEEP_MODEL") or "strong").lower(), STRONG)


def rounds():
    try:
        return max(0, int(os.getenv("SPEC_RECHECK_ROUNDS", "2")))
    except ValueError:
        return 2


def jsave(p: Path, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(p, json.dumps(obj, ensure_ascii=False, indent=1))


def instructions(name: str) -> str:
    return (HERE / "instructions" / f"{name}.md").read_text(encoding="utf-8")


async def ask(llm, stage: str, prefix: str, payload: str, model: str = STRONG) -> dict:
    """One request whose answer is a JSON object in `reply_json`; a reply that is not JSON is asked again once."""
    got = await llm.call(stage=stage, model=model, system=SYSTEM, prefix=prefix, payload=payload, out=JsonReply)
    try:
        return json.loads(got.reply_json)
    except ValueError as error:
        got = await llm.call(stage=stage, model=model, system=SYSTEM, prefix=prefix,
                             payload=payload + f"\n\nYour previous reply_json was not valid JSON ({error}). Reply again with valid JSON.",
                             out=JsonReply)
        return json.loads(got.reply_json)


# ---------------------------------------------------------------- pages and blocks
def pages(run: Path) -> dict:
    from template_writer import protocol_pages
    return protocol_pages(run) or {}


def block_index(pg: dict) -> dict:
    out = {}
    for n, p in pg.items():
        md = p["md"]
        for m in re.finditer(r"=== TABLE \[(p\d+_b\d+)\].*?=== END TABLE \[\1\] ===", md, re.S):
            out[m.group(1)] = (int(n), m.group(0))
        for ln in md.splitlines():
            for b in re.findall(r"\[(p\d+_b\d+)\]", ln):
                out.setdefault(b, (int(n), ln))
    return out


def norm(s) -> str:
    s = html.unescape(re.sub(r"<[^>]+>", " ", str(s)))
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"').replace("–", "-").replace("—", "-")
    return re.sub(r"[^a-z0-9%+<>=/.-]+", " ", s.lower()).strip()


def table_cell(block_text: str, quote: str) -> bool:
    """A short quote is fine when it is a whole cell of a table (a row label such as 'ECG')."""
    cells = re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", block_text or "", re.S)
    q = norm(quote)
    return bool(q) and any(norm(c) == q for c in cells)


def quote_problem(pg: dict, page: int, quote: str, block_text: str = "") -> str | None:
    if block_text and table_cell(block_text, quote):
        return None
    if len(norm(quote).split()) < 4:
        return f"quote too short to check (needs 4+ words): {quote!r}"
    p = pg.get(str(page)) or {}
    if norm(quote) not in norm(p.get("md", "") + " " + (p.get("text") or "")):
        return f"quote not found on page {page}: {str(quote)[:80]}"
    return None


def tables_found(pg: dict) -> list[str]:
    """Table blocks with at least 2 rows carrying 3+ marks (a schedule grid), found by code."""
    found = []
    for p in pg.values():
        for m in re.finditer(r"=== TABLE \[(p\d+_b\d+)\].*?=== END TABLE \[\1\] ===", p["md"], re.S):
            rows = re.findall(r"<tr>(.*?)</tr>", m.group(0), re.S)
            marked = sum(1 for r in rows if len(re.findall(r"<td[^>]*>\s*(?:✓|✔|X|x|•|√|Y)\s*(?:<sup>.*?</sup>)?\s*</td>", r)) >= 3)
            if marked >= 2:
                found.append(m.group(1))
    return found


def protocol_text(pg: dict, numbers=None) -> str:
    return "\n\n".join(pg[str(n)]["md"] for n in sorted(int(k) for k in pg) if numbers is None or n in numbers)


def spec_pages(pg: dict) -> tuple[str, str]:
    """The whole protocol when it fits SPEC_PROTOCOL_TOKENS; otherwise the pages richest in timing words, in order."""
    from template_writer import tokens
    whole = protocol_text(pg)
    if tokens(whole) <= SPEC_PROTOCOL_TOKENS:
        return whole, "every page"
    ranked = sorted(pg, key=lambda k: -len(TIMING_WORDS.findall(pg[k]["md"])) / max(1, len(pg[k]["md"]) ** 0.5))
    chosen, used = [], 0
    for k in ranked:
        t = tokens(pg[k]["md"])
        if used + t > SPEC_PROTOCOL_TOKENS:
            continue
        chosen.append(int(k))
        used += t
    return protocol_text(pg, set(chosen)), f"{len(chosen)} of {len(pg)} pages (the ones richest in timing words; the sweep reads every page)"


def summary(spec: dict) -> str:
    """The spec's ids in one line each: the memory later requests carry."""
    L = [f"anchor: {spec.get('anchor')} (date input `{spec.get('anchor_input')}`), day_zero={spec.get('day_zero')}"]
    for v in spec.get("visits", []):
        L.append(f"visit {v['id']}: {v['name']} | kind {v.get('kind', 'fixed')} | day {v.get('day')} | months {v.get('months')} | -{v.get('wb')}/+{v.get('wa')} | {v.get('timing')}")
    for d in spec.get("decisions", []):
        L.append(f"decision {d['id']} at {d['at']}: {d['what']} -> values {d.get('values')}")
    for e in spec.get("events", []):
        L.append(f"event {e['id']}: {e['name']} ({e.get('trigger')}) inputs {e.get('inputs')}")
    for i in spec.get("inputs", []):
        L.append(f"input {i['id']} ({i['type']}, {i.get('stage')}): {i.get('note')}")
    for k, r in enumerate(spec.get("rules", []), 1):
        L.append(f"rule R{k} [{', '.join(r.get('blocks', []))}] {r.get('kind')} on {r.get('applies')}: WHEN {r.get('when')} -> {r.get('then')}")
    for c in spec.get("conflicts", []):
        L.append(f"question {c['id']}: {c['issue']}")
    for e in spec.get("ends", []):
        L.append(f"ending: {e.get('input')}={e.get('value')} -> {e.get('why')}")
    for h in spec.get("holds", []):
        L.append(f"hold: {h.get('input')}={h.get('value')} -> {h.get('visit')} on hold")
    return "\n".join(L)


# ---------------------------------------------------------------- merge
def merge(spec: dict, tables: dict, sweeps: dict) -> tuple[dict, list[str]]:
    spec = json.loads(json.dumps(spec))
    log, dis = [], []
    spec.setdefault("tables", {})
    vis_ids = {v["id"] for v in spec["visits"]}
    for tid, t in tables.items():
        for nv in t.get("new_visits") or []:
            if nv["id"] in vis_ids:
                nv["id"] = nv["id"] + "_t"
            spec["visits"].append(nv)
            vis_ids.add(nv["id"])
            log.append(f"table {tid}: new visit {nv['id']}")
        spec["tables"][tid] = {"cols": t.get("cols") or [], "skip_rows": t.get("skip_rows", 0), "notes": t.get("notes")}
        if tid not in spec.setdefault("table_ids", []):
            spec["table_ids"].append(tid)
        dis += [{**d, "from": f"table {tid}"} for d in t.get("disagreements") or []]
    for key, s in sweeps.items():
        add = s.get("add") or {}
        for kind in ("visits", "decisions", "events", "inputs", "conflicts"):
            have = {x["id"] for x in spec.get(kind, [])}
            for x in add.get(kind) or []:
                if x.get("id") in have:
                    old, k = x["id"], 2
                    while f"{old}_{k}" in have:
                        k += 1
                    x["id"] = f"{old}_{k}"
                    log.append(f"sweep {key}: {kind} id {old} taken, kept as {x['id']}")
                spec.setdefault(kind, []).append(x)
                have.add(x["id"])
                log.append(f"sweep {key}: added {kind[:-1]} {x['id']}")
        for kind in ("rules", "ends", "holds", "paths", "arms"):
            for x in add.get(kind) or []:
                spec.setdefault(kind, []).append(x)
                log.append(f"sweep {key}: added {kind[:-1]}")
        dis += [{**d, "from": f"sweep {key}"} for d in s.get("disagree") or []]
    ids = {c["id"] for c in spec.get("conflicts", [])}
    n = len(ids)
    for d in dis:                                   # disagreements become reviewer questions, never applied silently
        n += 1
        while f"C{n}" in ids:
            n += 1
        cid = f"C{n}"
        ids.add(cid)
        spec.setdefault("conflicts", []).append({
            "id": cid, "issue": f"{d.get('item')}: the spec says '{d.get('spec_says')}', the protocol says '{d.get('page_says')}' ({d['from']}).",
            "a": [d.get("quote") or d.get("page_says"), [d["block"]] if d.get("block") else []], "b": None, "from_disagreement": True,
            "assumption": d.get("use") or d.get("spec_says"), "human": True, "question": d.get("question") or f"Which is right for {d.get('item')}?",
            "options": [str(o) for o in (d.get("options") or [d.get("use") or d.get("spec_says"), d.get("page_says")])]})
        log.append(f"disagreement -> question {cid} ({d.get('item')})")
    return spec, log


# ---------------------------------------------------------------- checks
def check(spec: dict, pg: dict, tables_needed: list[str], swept: set[int]) -> list[dict]:
    bi = block_index(pg)
    P: list[dict] = []

    def blocks_ok(where, blocks):
        if not blocks:
            P.append({"where": where, "problem": "cites no block"})
        for b in blocks or []:
            if b not in bi:
                P.append({"where": where, "problem": f"block {b} does not exist"})

    vis = {v["id"] for v in spec.get("visits", [])}
    dec = {d["id"] for d in spec.get("decisions", [])}
    evs = {e["id"] for e in spec.get("events", [])}
    inputs = {i["id"] for i in spec.get("inputs", [])} | {spec.get("anchor_input"), spec.get("screen_input") or "screening_date", "actual_visit_dates", "missed_visits"}
    for key in ("anchor", "anchor_input", "visits"):
        if not spec.get(key):
            P.append({"where": key, "problem": f"{key} is missing"})
    if spec.get("anchor") and spec["anchor"] not in vis:
        P.append({"where": "anchor", "problem": f"anchor {spec.get('anchor')} is not a visit"})
    seen = set()
    for v in spec.get("visits", []):
        if v["id"] in seen:
            P.append({"where": f"visit {v['id']}", "problem": "duplicate visit id"})
        seen.add(v["id"])
        blocks_ok(f"visit {v['id']}", v.get("blocks"))
        k = v.get("kind", "fixed")
        if k not in ("fixed", "screen", "month", "entered", "event"):
            P.append({"where": f"visit {v['id']}", "problem": f"kind {k!r} is not fixed|screen|month|entered|event"})
        if k == "fixed" and v.get("day") is None:
            P.append({"where": f"visit {v['id']}", "problem": "kind fixed but no day (use kind entered/event if the protocol gives none)"})
        if k == "screen" and (v.get("dfrom") is None or v.get("dto") is None):
            P.append({"where": f"visit {v['id']}", "problem": "screen visit needs dfrom and dto"})
        if k == "month" and v.get("months") is None:
            P.append({"where": f"visit {v['id']}", "problem": "month visit needs months"})
        if v.get("from") and v["from"] not in vis:
            P.append({"where": f"visit {v['id']}", "problem": f"from {v['from']} is not a visit"})
        if v.get("only_if") and v["only_if"][0] not in inputs:
            P.append({"where": f"visit {v['id']}", "problem": f"only_if input {v['only_if'][0]} is not an input"})
        if v.get("waits_for") and v["waits_for"] not in inputs:
            P.append({"where": f"visit {v['id']}", "problem": f"waits_for {v['waits_for']} is not an input"})
        if not v.get("rule"):
            P.append({"where": f"visit {v['id']}", "problem": "no rule sentence"})
    for d in spec.get("decisions", []):
        blocks_ok(f"decision {d['id']}", d.get("blocks"))
        if d.get("at") not in vis:
            P.append({"where": f"decision {d['id']}", "problem": f"at {d.get('at')} is not a visit"})
        if not d.get("lines"):
            P.append({"where": f"decision {d['id']}", "problem": "no lines"})
    for e in spec.get("events", []):
        blocks_ok(f"event {e['id']}", e.get("blocks"))
        for i in e.get("inputs") or []:
            if i not in inputs:
                P.append({"where": f"event {e['id']}", "problem": f"input {i} is not declared in inputs"})
        if not e.get("lines"):
            P.append({"where": f"event {e['id']}", "problem": "no lines"})
    for x in spec.get("decisions", []) + spec.get("events", []):
        for ln in x.get("lines") or []:
            if not (isinstance(ln, list) and len(ln) >= 3):
                P.append({"where": f"{x['id']} line", "problem": "a line must be [[ids], WHEN, THEN, inputs, if-missing]"})
                continue
            m = WHEN.fullmatch(str(ln[1]).strip())
            if not m:
                P.append({"where": f"{x['id']} line", "problem": f"WHEN '{ln[1]}' is not in the allowed forms"})
            elif m.group(2) and m.group(2) not in inputs:
                P.append({"where": f"{x['id']} line", "problem": f"WHEN names {m.group(2)}, not an input"})
    for k, r in enumerate(spec.get("rules", []), 1):
        blocks_ok(f"rule R{k}", r.get("blocks"))
        if r.get("kind") not in KINDS:
            P.append({"where": f"rule R{k}", "problem": f"kind {r.get('kind')!r} is not one of {sorted(KINDS)}"})
        m = WHEN.fullmatch(str(r.get("when", "")).strip())
        if not m:
            P.append({"where": f"rule R{k}", "problem": f"WHEN '{r.get('when')}' is not in the allowed forms"})
        elif m.group(2) and m.group(2) not in inputs:
            P.append({"where": f"rule R{k}", "problem": f"WHEN names {m.group(2)}, not an input"})
        for a in r.get("applies") or []:
            if a not in vis | dec | evs:
                P.append({"where": f"rule R{k}", "problem": f"applies to {a}, not a visit/decision/event"})
    for c in spec.get("conflicts", []):
        for side in ("a", "b"):
            s = c.get(side)
            if not s:
                continue
            blocks_ok(f"question {c['id']}", s[1])
            if s[0] and s[1] and s[1][0] in bi:
                prob = quote_problem(pg, bi[s[1][0]][0], s[0], bi[s[1][0]][1])
                if prob:
                    P.append({"where": f"question {c['id']} ({s[1][0]})", "problem": prob})
        if not c.get("options"):
            P.append({"where": f"question {c['id']}", "problem": "no options"})
    for kind in ("ends", "holds"):
        for x in spec.get(kind, []):
            if x.get("input") not in inputs:
                P.append({"where": kind, "problem": f"input {x.get('input')} is not declared"})
            for ad in x.get("add") or []:
                if ad.get("visit") not in vis:
                    P.append({"where": kind, "problem": f"adds {ad.get('visit')}, not a visit"})
            if kind == "holds" and x.get("visit") not in vis:
                P.append({"where": kind, "problem": f"holds {x.get('visit')}, not a visit"})
    for p in spec.get("paths", []):
        if p.get("if") and p["if"][0] not in inputs:
            P.append({"where": "paths", "problem": f"path if {p['if'][0]} is not an input"})
    for tid in tables_needed:
        t = (spec.get("tables") or {}).get(tid)
        if not t:
            P.append({"where": f"table {tid}", "problem": "schedule table not read"})
            continue
        flat = [x for c in t["cols"] for x in (c if isinstance(c, list) else [c]) if x]
        for c in flat:
            if c not in vis:
                P.append({"where": f"table {tid}", "problem": f"column visit {c} is not in the spec"})
    if len(tables_needed) == 1 and tables_needed[0] in (spec.get("tables") or {}):
        t = spec["tables"][tables_needed[0]]
        flat = {x for c in t["cols"] for x in (c if isinstance(c, list) else [c]) if x}
        missing = [v["id"] for v in spec["visits"] if v.get("kind", "fixed") in ("fixed", "screen") and v["id"] not in flat]
        if missing:
            P.append({"where": f"table {tables_needed[0]}", "problem": f"dated visits with no column: {missing} (fine only if the text, not the table, gives them)"})
    unswept = sorted(set(int(k) for k in pg) - swept)
    if unswept:
        P.append({"where": "sweep", "problem": f"pages never swept: {unswept}"})
    return P


def apply_patch(spec: dict, ans: dict) -> dict:
    """{"set": [{"path": "visits.V3.wa", "value": ...}], "replace": {"rules": [...]}, "remove": [{"kind", "id"}]}"""
    spec = json.loads(json.dumps(spec))
    for k, v in (ans.get("replace") or {}).items():
        spec[k] = v
    for s in ans.get("set") or ans.get("spec_set") or []:
        parts = s["path"].split(".")
        if len(parts) == 1:
            spec[parts[0]] = s["value"]
            continue
        kind, ident, *field = parts
        items = spec.get(kind)
        if isinstance(items, list):
            obj = next((x for x in items if isinstance(x, dict) and x.get("id") == ident), None)
            if obj is not None and field:
                obj[field[0]] = s["value"]
        elif isinstance(items, dict):
            if field:
                items.setdefault(ident, {})[field[0]] = s["value"]
            else:
                items[ident] = s["value"]
    for r in ans.get("remove") or []:
        spec[r["kind"]] = [x for x in spec.get(r["kind"], []) if x.get("id") != r["id"]]
    return spec


# ---------------------------------------------------------------- driver
async def read(run: Path, llm) -> dict:
    out = run / "spec"
    final = out / "40_final_spec.json"
    if final.exists():
        return json.loads(final.read_text(encoding="utf-8"))
    pg = pages(run)
    if not pg:
        raise ValueError("no protocol pages (01_parse.json missing)")
    first_file = out / "10_spec_first.json"
    if first_file.exists():
        spec = json.loads(first_file.read_text(encoding="utf-8"))
    else:
        text, sent = spec_pages(pg)
        spec = await ask(llm, "spec", instructions("spec") + f"\n\n# THE PROTOCOL ({sent}; block ids in [ ])\n\n" + text,
                         "Write the spec now.")
        jsave(first_file, spec)
    need = list(dict.fromkeys(list(spec.get("table_ids") or []) + tables_found(pg)))
    bi = block_index(pg)
    vis_lines = "\n".join(f"{v['id']}: {v['name']} ({v.get('timing')})" for v in spec.get("visits", []))
    nums = sorted(int(k) for k in pg)
    groups = [nums[i:i + GROUP] for i in range(0, len(nums), GROUP)]
    mem = summary(spec)

    async def table(tid):
        return tid, await ask(llm, "spec_table", instructions("table") + f"\n\n# SPEC VISITS\n{vis_lines}",
                              f"# THE TABLE (page {bi[tid][0]})\n{bi[tid][1]}\n")

    async def sweep(g):
        return f"p{g[0]}-{g[-1]}", await ask(llm, "spec_sweep", instructions("sweep") + f"\n\n# THE SPEC (ids, one line each)\n{mem}",
                                             f"# PAGES {g[0]}-{g[-1]}\n\n" + protocol_text(pg, set(g)), model=sweep_model())

    got_tables = await asyncio.gather(*[table(t) for t in need if t in bi])
    got_sweeps = await asyncio.gather(*[sweep(g) for g in groups])
    tables, sweeps = dict(got_tables), dict(got_sweeps)
    jsave(out / "20_tables.json", tables)
    jsave(out / "25_sweeps.json", sweeps)
    swept = {int(p) for s in sweeps.values() for p in (s.get("pages_checked") or []) if str(p).isdigit()}
    swept |= {n for g in groups for n in g if f"p{g[0]}-{g[-1]}" in sweeps}   # every page was sent; answered = read
    merged, log = merge(spec, tables, sweeps)
    jsave(out / "30_spec_merged.json", merged)
    write_atomic(out / "30_merge_log.txt", "\n".join(log))
    cur, probs, history = merged, [], []
    for rnd in range(1, rounds() + 2):
        probs = check(cur, pg, need, swept)
        history.append({"round": rnd, "problems": probs})
        if not probs or rnd > rounds():
            break
        cited = set()
        for p in probs:
            cited |= {int(x) for x in re.findall(r"page (\d+)", p["problem"])}
            cited |= {int(x) for x in re.findall(r"p(\d+)_b\d+", p["problem"] + p["where"])}
        ans = await ask(llm, "spec_recheck", instructions("recheck"),
                        f"# PROBLEMS\n{json.dumps(probs, ensure_ascii=False, indent=1)}\n\n# THE SPEC\n{json.dumps(cur, ensure_ascii=False)}\n\n"
                        + (f"# PAGES NAMED IN THE PROBLEMS\n\n{protocol_text(pg, cited)}" if cited else ""))
        cur = apply_patch(cur, ans)
        jsave(out / f"35_spec_after_recheck{rnd}.json", cur)
    jsave(out / "38_checks.json", history)
    cur["_reading"] = {"problems_left": probs, "tables": need, "merge_log": log}
    jsave(final, cur)
    return cur


async def apply_answers(run: Path, llm, spec: dict, answered: list[dict]) -> dict:
    """Reviewer answers that differ from the spec's assumption change the spec (one request)."""
    out = run / "spec" / "41_spec_answered.json"
    if out.exists():
        return json.loads(out.read_text(encoding="utf-8"))
    by_id = {c["id"]: c for c in spec.get("conflicts", [])}
    changed = [a for a in answered if a.get("answer") and str(a["answer"]).strip() != str((by_id.get(a["id"]) or {}).get("assumption", "")).strip()
               and str(a["answer"]).strip() != str(((by_id.get(a["id"]) or {}).get("options") or [""])[0]).strip()]
    if not changed:
        jsave(out, spec)
        return spec
    pg = pages(run)
    cited = {int(b[1:].split("_")[0]) for a in changed for side in ("a", "b") for b in ((by_id.get(a["id"]) or {}).get(side) or [None, []])[1]}
    ans = await ask(llm, "spec_answers", instructions("answers"),
                    f"# ANSWERS\n{json.dumps(changed, ensure_ascii=False, indent=1)}\n\n# THE SPEC\n{json.dumps(spec, ensure_ascii=False)}\n\n"
                    f"# PAGES\n\n{protocol_text(pg, cited)}")
    new = apply_patch(spec, ans)
    for a in changed:
        for c in new.get("conflicts", []):
            if c["id"] == a["id"]:
                c["assumption"] = a["answer"]
    new["_answers_applied"] = {"answers": changed, "notes": ans.get("notes")}
    jsave(out, new)
    return new
