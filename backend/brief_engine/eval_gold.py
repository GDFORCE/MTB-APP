"""Compare a generated brief with the hand-made gold brief.

    python eval_gold.py runs/bp11_301/handoff/brief.json gold/BP11-301.brief.json
"""
from __future__ import annotations

import json
import sys

try:
    from rapidfuzz import fuzz, process
except ImportError:                       # standard-library fallback (same 0-100 scale; slightly different scores)
    from difflib import SequenceMatcher
    from types import SimpleNamespace

    def _token_set_ratio(a, b, **_):
        a, b = " ".join(sorted(set(str(a).split()))), " ".join(sorted(set(str(b).split())))
        return 100 * SequenceMatcher(None, a, b).ratio()

    def _extract_one(query, choices, scorer=_token_set_ratio, score_cutoff=0, **_):
        best = max(((c, scorer(query, c), i) for i, c in enumerate(choices)), key=lambda x: x[1], default=None)
        return best if best and best[1] >= score_cutoff else None

    fuzz = SimpleNamespace(token_set_ratio=_token_set_ratio)
    process = SimpleNamespace(extractOne=_extract_one)

from schema import Brief


def _norm(s: str) -> str:
    return s.lower().replace("_", " ").replace("-", " ")


def _match(names_gen, names_gold, cutoff=70):
    """gold name -> best generated name (or None)."""
    out = {}
    for g in names_gold:
        m = process.extractOne(_norm(g), [_norm(x) for x in names_gen], scorer=fuzz.token_set_ratio,
                               score_cutoff=cutoff)
        out[g] = names_gen[m[2]] if m else None
    return out


def compare(gen: Brief, gold: Brief) -> dict:
    rep: dict = {}

    # visits
    gv, dv = {v.id: v for v in gen.visits}, {v.id: v for v in gold.visits}
    vis = {"missing": sorted(set(dv) - set(gv)), "extra": sorted(set(gv) - set(dv)), "field_mismatch": []}
    for vid in sorted(set(dv) & set(gv), key=lambda x: list(dv).index(x)):
        a, b = gv[vid], dv[vid]
        for f in ("day", "day_from", "day_to", "window_before", "window_after"):
            if getattr(a, f) != getattr(b, f):
                vis["field_mismatch"].append(f"{vid}.{f}: got {getattr(a, f)} want {getattr(b, f)}")
        if (a.mode == "telephone") != (b.mode == "telephone"):
            vis["field_mismatch"].append(f"{vid}.mode: got {a.mode} want {b.mode}")
    rep["visits"] = vis

    # activities: (activity[/variant], visit) pairs
    def key(a):
        return a.activity + (f" {a.variant}" if a.variant else "")
    gen_acts = {key(a): set(a.visits) for a in gen.activities}
    gold_acts = {key(a): set(a.visits) for a in gold.activities}

    def best(g: str):
        """Same row = similar name AND similar visits (rows are often renamed: body_weight ->
        'height_and_weight body_weight_only', telephone_contact -> telephonic_follow_up)."""
        top, pick = 0.0, None
        for x, vis in gen_acts.items():
            name = fuzz.token_set_ratio(_norm(g), _norm(x)) / 100
            jac = len(vis & gold_acts[g]) / max(1, len(vis | gold_acts[g]))
            score = 0.45 * name + 0.55 * jac
            if name >= 0.35 and score > top:
                top, pick = score, x
        return pick if top >= 0.6 else None
    mapping = {g: best(g) for g in gold_acts}
    tp = fn = 0
    act_errs, unmatched = [], [g for g, m in mapping.items() if m is None]
    for g, m in mapping.items():
        want = gold_acts[g]
        got = gen_acts.get(m, set())
        tp += len(want & got); fn += len(want - got)
        if m and want != got:
            act_errs.append(f"{g} (as '{m}'): missing {sorted(want - got)} extra {sorted(got - want)}")
    fp = sum(len(v) for v in gen_acts.values()) - tp
    rep["activities"] = {"pair_recall": round(tp / max(1, tp + fn), 3),
                         "pair_precision": round(tp / max(1, tp + fp), 3),
                         "unmatched_gold_rows": unmatched, "row_errors": act_errs}

    # events, decisions, inputs, conflicts (fuzzy, by name)
    def recall(gen_names, gold_names, cutoff=60):
        m = _match(gen_names, gold_names, cutoff)
        found = [g for g, x in m.items() if x]
        return {"recall": f"{len(found)}/{len(gold_names)}", "missing": [g for g, x in m.items() if not x]}
    rep["events"] = recall([e.name + " " + e.trigger for e in gen.events], [e.name for e in gold.events])
    rep["decisions"] = recall([d.what + " " + d.effect for d in gen.decisions], [d.what.replace("_", " ") for d in gold.decisions], 50)
    rep["inputs"] = recall([i.id for i in gen.inputs], [i.id for i in gold.inputs])
    rep["conflicts"] = recall([c.issue + " " + c.question + " " + c.assumption for c in gen.conflicts],
                              [c.issue + " " + c.question for c in gold.conflicts], 50)
    rep["anchor_ok"] = gen.time_convention.anchor_visit == gold.time_convention.anchor_visit
    rep["day_zero_ok"] = gen.time_convention.day_zero_exists == gold.time_convention.day_zero_exists
    dec_dates = {d.what: d.changes_dates for d in gen.decisions}
    rep["decision_changes_dates_ok"] = {d.what: dec_dates.get(_match(list(dec_dates), [d.what])[d.what]) == d.changes_dates
                                        for d in gold.decisions}
    return rep


if __name__ == "__main__":
    gen = Brief.model_validate_json(open(sys.argv[1], encoding="utf-8").read())
    gold = Brief.model_validate_json(open(sys.argv[2], encoding="utf-8").read())
    print(json.dumps(compare(gen, gold), indent=2))
