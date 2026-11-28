"""Exact count of every study-design combination registered on ClinicalTrials.gov.

Pages through the whole registry asking only for the structured design fields and tallies them.
No model is involved. Public API, no key. Resumable: progress is saved every 20 pages.

    python designspace/census.py            # from prototypes/cbs

Output: .tmp/cbs-designspace/census/census.json (combinations with counts and example NCT numbers).
"""

from collections import Counter
from pathlib import Path
import json
import sys
import time
import urllib.parse
import urllib.request

OUT = Path(__file__).resolve().parents[3] / ".tmp/cbs-designspace/census"
API = "https://clinicaltrials.gov/api/v2/studies"
FIELDS = (
    "NCTId,StudyType,DesignAllocation,DesignInterventionModel,DesignMasking,DesignPrimaryPurpose,"
    "Phase,ArmGroupType,InterventionType,DesignObservationalModel,DesignTimePerspective,LargeDocHasProtocol"
)
NOT_STATED = "not stated"


def fetch(token):
    query = {"pageSize": "1000", "fields": FIELDS}
    if token:
        query["pageToken"] = token
    request = urllib.request.Request(
        API + "?" + urllib.parse.urlencode(query),
        headers={"User-Agent": "registry-design-census/1.0", "Accept": "application/json"},
    )
    for attempt in range(6):
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                return json.loads(response.read().decode("utf-8"))
        except Exception as error:  # noqa: BLE001 - slow down and retry, then give up visibly
            wait = 5 * (attempt + 1)
            print(f"request failed ({error}); waiting {wait}s", flush=True)
            time.sleep(wait)
    raise SystemExit("The registry did not answer after several tries; run again to resume.")


def arms_bucket(n):
    return NOT_STATED if n == 0 else str(n) if n <= 4 else "5-8" if n <= 8 else "9+"


def row(study):
    protocol = study.get("protocolSection", {})
    design = protocol.get("designModule", {})
    info = design.get("designInfo", {})
    arms = protocol.get("armsInterventionsModule", {})
    docs = study.get("documentSection", {}).get("largeDocumentModule", {}).get("largeDocs", [])
    return {
        "nct": protocol.get("identificationModule", {}).get("nctId"),
        "type": design.get("studyType") or NOT_STATED,
        "allocation": info.get("allocation") or NOT_STATED,
        "model": info.get("interventionModel") or NOT_STATED,
        "masking": (info.get("maskingInfo") or {}).get("masking") or NOT_STATED,
        "purpose": info.get("primaryPurpose") or NOT_STATED,
        "phase": "+".join(design.get("phases") or []) or NOT_STATED,
        "arms": arms_bucket(len(arms.get("armGroups") or [])),
        "interventions": sorted({i.get("type") for i in arms.get("interventions") or [] if i.get("type")}),
        "obs_model": info.get("observationalModel") or NOT_STATED,
        "obs_time": info.get("timePerspective") or NOT_STATED,
        "protocol": any(d.get("hasProtocol") for d in docs),
    }


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    state_path = OUT / "progress.json"
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {
        "token": None, "pages": 0, "studies": 0, "done": False, "combos": {}, "with_protocol": {},
        "examples": {}, "interventions": {}, "observational": {}, "doc_examples": {},
    }
    if state["done"]:
        print("census already complete")
    combos, with_protocol = Counter(state["combos"]), Counter(state["with_protocol"])
    interventions, observational = Counter(state["interventions"]), Counter(state["observational"])
    examples, doc_examples = state["examples"], state["doc_examples"]
    token = state["token"]
    while not state["done"]:
        data = fetch(token)
        for study in data.get("studies", []):
            r = row(study)
            if r["type"] == "INTERVENTIONAL":
                key = "|".join((r["allocation"], r["model"], r["masking"], r["purpose"], r["phase"], r["arms"]))
            else:
                key = "|".join((r["type"], r["obs_model"], r["obs_time"]))
                observational[key] += 1
            combos[r["type"] + "|" + key] += 1
            full = r["type"] + "|" + key
            if len(examples.setdefault(full, [])) < 3:
                examples[full].append(r["nct"])
            if r["protocol"]:
                with_protocol[full] += 1
                if len(doc_examples.setdefault(full, [])) < 5:
                    doc_examples[full].append(r["nct"])
            for kind in r["interventions"]:
                interventions[kind] += 1
                if r["protocol"]:
                    interventions[kind + "|with_protocol"] += 1
        state["studies"] += len(data.get("studies", []))
        state["pages"] += 1
        token = data.get("nextPageToken")
        state["done"] = not token
        if state["pages"] % 20 == 0 or state["done"]:
            state.update(token=token, combos=dict(combos), with_protocol=dict(with_protocol), examples=examples,
                         interventions=dict(interventions), observational=dict(observational), doc_examples=doc_examples)
            state_path.write_text(json.dumps(state), encoding="utf-8")
            print(f"{state['pages']} pages, {state['studies']} studies", flush=True)
        time.sleep(0.25)
    ordered = [
        {"combination": key, "studies": count, "with_protocol_document": with_protocol.get(key, 0),
         "examples": examples.get(key, []), "examples_with_protocol": doc_examples.get(key, [])}
        for key, count in combos.most_common()
    ]
    result = {
        "source": "ClinicalTrials.gov API v2, full registry pass",
        "studies": state["studies"],
        "key_interventional": "type|allocation|model|masking|purpose|phase|arms",
        "key_other": "type|type|observational model|time perspective",
        "combinations": ordered,
        "intervention_types": dict(interventions.most_common()),
    }
    (OUT / "census.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(f"done: {state['studies']} studies, {len(ordered)} combinations")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    main()
