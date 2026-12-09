"""The step-2 test's scorer (scripts/visit_path_score.py) on the NCT01852942 answer key.

A map built to say exactly what the key says must score full marks; a map with a visit left out, a window invented
and a path broken must lose exactly those. This checks the scorer, not the AI.
"""

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
KEY = json.loads((ROOT / "docs" / "audits" / "nct01852942-visit-path-reference-2026-12-01.json").read_text(encoding="utf-8"))
spec = importlib.util.spec_from_file_location("visit_path_score", ROOT / "backend" / "scripts" / "visit_path_score.py")
vps = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vps)


def perfect(key):
    """A visits.json that states exactly what the key states, with the key's own quotations as evidence."""
    evidence = {}

    def ev(page, quote):
        qid = f"Q{len(evidence) + 1:04d}"
        evidence[qid] = {"page": page, "part": "pdf_text", "quote": quote, "check": {"state": "exact"}}
        return qid

    vid = {k["id"]: f"V{i + 1:02d}" for i, k in enumerate(key["visits"])}
    eid = {k["id"]: f"E{i + 1:02d}" for i, k in enumerate(key["events"])}
    bid = {k["id"]: f"B{i + 1:02d}" for i, k in enumerate(key["branches"])}
    ref = {**vid, **eid, **bid}
    visits = {}
    for k in key["visits"]:
        timing = {}
        if isinstance(k.get("from"), str) and k["from"] in ref:
            timing["from"] = {"s": "stated", "v": ref[k["from"]]}
        visits[vid[k["id"]]] = {"id": vid[k["id"]], "name": k["names"][0], "aliases": k["names"][1:], "timing": timing,
                                "activities": [{"name": a} for a in k.get("activities") or []],
                                "entry": k.get("entry"), "end": k.get("end"),
                                "ev": {"primary": ev(k["page"], k["quote"]), "supporting": []}}
    events = {eid[k["id"]]: {"id": eid[k["id"]], "name": k["names"][0], "ev": {"primary": ev(k["page"], k["quote"])}}
              for k in key["events"]}
    branches, overlays = {}, []
    for k in key["branches"]:
        options = [{"id": f"o{i + 1}", "label": o["label"], "then": {}} for i, o in enumerate(k.get("options") or [])]
        if k["kind"] == "overlay":
            effect = k.get("effect") or {}
            options = [{"id": "o1", "label": k["names"][0], "then": {
                "ends": effect.get("ends") is True, "adds": [vid[x] for x in effect.get("adds") or [] if x in vid]}}]
            overlays.append({"option": f"{bid[k['id']]}.o1", "branch": bid[k["id"]], "then": options[0]["then"]})
        branches[bid[k["id"]]] = {"id": bid[k["id"]], "name": k["names"][0], "options": options,
                                  "ev": {"primary": ev(k["page"], k["quote"])}}

    def one(x):
        x = x[0] if isinstance(x, list) else x
        return ref.get(x, x)

    links = {f"L{i + 1:03d}": {"id": f"L{i + 1:03d}", "name": k["how"].upper(), "from": one(k["from"]), "to": one(k["to"]),
                               "changes": k["changes"], "rule": k["rule"], "ev": {"primary": ev(k["page"], k["quote"])}}
             for i, k in enumerate(key["links"])}
    unplaced = [{"text": c["about"], "why": "two passages disagree", "ev": [ev(c["a"]["page"], c["a"]["quote"])]}
                for c in key["conflicts"]]
    paths = [{"id": f"P{i + 1:02d}", "choices": [], "visits": [vid[x] for x in p["visits"]], "end": {"how": "end_visit"}}
             for i, p in enumerate(key["paths"])]
    return {"visits": visits, "events": events, "branches": branches, "links": links, "unplaced": unplaced,
            "paths": paths, "overlays": overlays, "evidence": evidence, "problems": [], "conflicts": [],
            "counts": {}, "run": {"complete": True}, "document": {}}


def test_a_map_that_says_what_the_key_says_scores_full_marks():
    result = vps.Scorer(KEY, perfect(KEY)).run()
    v = result["visits"]
    required = sum(1 for k in KEY["visits"] if k.get("required"))
    assert v["scheduledFound"] == f"{required}/{required}"
    assert v["eventVisitsFound"].split("/")[0] == v["eventVisitsFound"].split("/")[1]
    assert v["countedFromRight"].split("/")[0] == v["countedFromRight"].split("/")[1]
    assert v["inventedWindows"] == [] and v["outputVisitsNotInKey"] == []
    assert all(r["activities"].split("/")[0] == r["activities"].split("/")[1] for r in v["rows"])
    assert result["paths"]["exact"] == result["paths"]["of"] == len(KEY["paths"])
    assert result["links"]["missing"] == 0 and result["links"]["found"] == len(KEY["links"])
    assert result["events"]["found"] == f"{len(KEY['events'])}/{len(KEY['events'])}"
    assert result["conflicts"]["found"] == len(KEY["conflicts"])
    text = vps.report(result)
    assert "| Scheduled visits found |" in text and "| Complete paths |" in text


def test_a_missing_visit_an_invented_window_and_a_broken_path_are_each_counted():
    out = perfect(KEY)
    day7 = next(i for i, k in enumerate(KEY["visits"]) if k["id"] == "KV04")
    gone = f"V{day7 + 1:02d}"
    del out["visits"][gone]
    for p in out["paths"]:
        p["visits"] = [v for v in p["visits"] if v != gone]
    day14 = f"V{next(i for i, k in enumerate(KEY['visits']) if k['id'] == 'KV05') + 1:02d}"
    out["visits"][day14]["timing"]["window"] = {"s": "stated", "v": "±3 days"}
    result = vps.Scorer(KEY, out).run()
    rows = {r["key"]: r for r in result["visits"]["rows"]}
    assert rows["KV04"]["found"] == [] and rows["KV04"]["how"] == "not found"
    assert result["visits"]["inventedWindows"] == [(day14, "±3 days")]
    paths = {r["key"]: r for r in result["paths"]["rows"]}
    assert paths["KP01"]["status"] == "close" and paths["KP01"]["missing"] == ["KV04"]
    assert paths["KP04"]["status"] == "exact"


def test_numbers_in_a_name_must_agree():
    assert vps.name_score(["Month 1"], [1], {"name": "Month 12"}) == -1.0
    assert vps.name_score(["Month 1"], [1], {"name": "Month 1 visit"}) > 1.0
    assert vps.name_score(["Month 29.5"], [29.5], {"name": "Month 29.5 Visit"}) > 1.0
    quarterly = next(k for k in KEY["visits"] if k["id"] == "KV08")
    assert vps.name_score(quarterly["names"], quarterly["numbers"], {"name": "Month 15 visit"}) > 1.0
    assert vps.name_score(quarterly["names"], quarterly["numbers"], {"name": "Month 12"}) == -1.0
    assert vps.words("Months visits biopsies") == {"month", "biopsy"}


def test_the_answer_key_quotes_are_all_on_their_pages():
    from app.protocol_v3.conditions import verify

    pages = ROOT / ".tmp" / "condition-inventory" / "nct01852942" / "step1" / "pages.json"
    if not pages.is_file():
        import pytest

        pytest.skip("the NCT01852942 step-1 folder is not on this machine")
    index = verify.PageIndex(json.loads(pages.read_text(encoding="utf-8")))
    items = [(x["id"], x["page"], x["quote"]) for kind in ("visits", "events", "branches", "links") for x in KEY[kind]]
    items += [(c["id"], c[s]["page"], c[s]["quote"]) for c in KEY["conflicts"] for s in ("a", "b") if s in c]
    bad = [i for i, page, quote in items if verify.check({"page": page, "part": "pdf_text", "quote": quote}, index)["state"] != "exact"]
    assert bad == []
