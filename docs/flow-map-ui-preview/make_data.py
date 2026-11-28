"""Real follower output for the UI preview page (no AI calls)."""
import json, re, sys
from pathlib import Path
BACKEND = Path(sys.argv[1])
sys.path.insert(0, str(BACKEND))
from app.flowmap import check_map, follow, required_inputs
from app.flowmap.graph import graph

fmap = json.loads((BACKEND / "app/flowmap/examples/cycles_toxicity.map.json").read_text(encoding="utf-8"))
# A question a CRC raised about a rule, as the Questions screen would add it.
fmap["questions"].append({"id": "S1", "text": "If the last planned dose is missed, does the safety visit count from the last dose actually given?",
                          "about": "safety_visit", "raisedBy": "crc", "date": "2026-03-04"})
AS_OF, SITE = "2026-03-05", {"timezone": "Europe/London"}
def e(eid, inp, dates, **fields): return {"id": eid, "input": inp, "dates": dates, "fields": fields}
def done(key, d): return {"key": key, "status": "done", "date": d}
patients = [
  {"id": "P-001", "label": "Recovered from a toxicity hold", "record": {"entries": [
      e("d1", "c1d1", {"effective": "2026-01-05"}), e("ae1", "ae", {"onset": "2026-02-10"}, grade=3),
      e("t1", "tox_assessment", {"effective": "2026-02-24"}, grade=1),
      e("sae1", "sae", {"onset": "2026-02-10", "awareness": "2026-02-11T09:30"})],
    "steps": [done("dose#c1", "2026-01-05"), done("dose#c2", "2026-01-27"), done("dose#c3", "2026-02-25"),
              done("sae_report#e:sae1", "2026-02-11T15:00")]}},
  {"id": "P-002", "label": "Not recovered within 21 days", "record": {"entries": [
      e("d1", "c1d1", {"effective": "2026-01-05"}), e("ae1", "ae", {"onset": "2026-02-10"}, grade=3),
      e("t1", "tox_assessment", {"effective": "2026-02-24"}, grade=2)],
    "steps": [done("dose#c1", "2026-01-05"), done("dose#c2", "2026-01-27")]}},
  {"id": "P-003", "label": "On hold now", "record": {"entries": [
      e("d1", "c1d1", {"effective": "2026-01-19"}), e("ae1", "ae", {"onset": "2026-03-01"}, grade=4)],
    "steps": [done("dose#c1", "2026-01-19"), done("dose#c2", "2026-02-09")]}},
  {"id": "P-004", "label": "Just enrolled", "record": {"entries": [e("d1", "c1d1", {"effective": "2026-03-02"})],
    "steps": [done("dose#c1", "2026-03-02")]}},
]
for p in patients:
    p["result"] = follow(fmap, p["record"], AS_OF, SITE)
g = graph(fmap)
def mid(x): return re.sub(r"[^A-Za-z0-9_]", "_", x or "none")
def lab(t): return (t or "").replace('"', "'").replace("|", "/")
lines = ['flowchart LR']
for lane in [n for n in g["nodes"] if n["type"] == "lane"]:
    lines.append(f'  subgraph {mid(lane["id"])}["{lab(lane["label"])}"]')
    for s in [n for n in g["nodes"] if n.get("lane") == lane["id"]]:
        lines.append(f'    {mid(s["id"])}["{lab(s["label"])}"]')
    lines.append("  end")
for s in [n for n in g["nodes"] if n["type"] == "step" and not n.get("lane")]:
    lines.append(f'  {mid(s["id"])}[["{lab(s["label"])}"]]')
used = {x for ed in g["edges"] for x in (ed["from"], ed["to"])}
for i in [n for n in g["nodes"] if n["type"] == "input" and n["id"] in used]:
    lines.append(f'  {mid(i["id"])}(["{lab(i["label"])}"])')
for ed in g["edges"]:
    if not ed.get("to"): continue
    label = lab(ed.get("label") or "")
    lines.append(f'  {mid(ed["from"])} -->|"{label}"| {mid(ed["to"])}' if label else f'  {mid(ed["from"])} --> {mid(ed["to"])}')
data = {"asOf": AS_OF, "site": SITE, "protocol": fmap["protocol"], "graph": g, "mermaid": "\n".join(lines),
        "problems": [p.as_dict() for p in check_map(fmap)], "inputs": required_inputs(fmap),
        "questions": fmap["questions"], "patients": patients}
out = Path(sys.argv[2]); out.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
for p in patients:
    occ = {o["key"]: o for o in p["result"]["occurrences"]}
    print(p["id"], [(k, o["target"], o["status"], o.get("dose")) for k, o in occ.items() if k.startswith(("dose#c", "safety"))][:7])
print(len(json.dumps(data)), "bytes;", sum(x["blocking"] for x in data["problems"]), "blocking")
print(data["mermaid"][:900])
