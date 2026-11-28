"""List registry studies that have an uploaded protocol document, for one design family.

    python designspace/candidates.py "<advanced filter>" ["<search words>"] [--max-kb 900] [--top 12]

Public API, no key, no model. Prints NCT number, protocol file, size and title, smallest files first,
so a short protocol can be chosen for a representation test.
"""

import argparse
import json
import sys
import urllib.parse
import urllib.request

API = "https://clinicaltrials.gov/api/v2/studies"


def main():
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    p = argparse.ArgumentParser()
    p.add_argument("advanced")
    p.add_argument("term", nargs="?")
    p.add_argument("--max-kb", type=int, default=900)
    p.add_argument("--min-kb", type=int, default=120)
    p.add_argument("--top", type=int, default=12)
    args = p.parse_args()
    advanced = "AREA[LargeDocHasProtocol]true"
    if args.advanced:
        advanced += " AND " + args.advanced
    query = {
        "filter.advanced": advanced,
        "pageSize": "200",
        "countTotal": "true",
        "fields": "NCTId,BriefTitle,Phase,DesignInterventionModel,DesignAllocation,LargeDocumentModule",
    }
    if args.term:
        query["query.term"] = args.term
    request = urllib.request.Request(
        API + "?" + urllib.parse.urlencode(query), headers={"User-Agent": "registry-design-census/1.0"}
    )
    with urllib.request.urlopen(request, timeout=90) as response:
        data = json.loads(response.read().decode("utf-8"))
    found = []
    for study in data.get("studies", []):
        protocol = study["protocolSection"]
        nct = protocol["identificationModule"]["nctId"]
        design = protocol.get("designModule", {})
        info = design.get("designInfo", {})
        for doc in study.get("documentSection", {}).get("largeDocumentModule", {}).get("largeDocs", []):
            if doc.get("hasProtocol") and args.min_kb * 1024 <= doc.get("size", 0) <= args.max_kb * 1024:
                found.append((doc["size"], nct, doc["filename"], "+".join(design.get("phases") or []),
                              info.get("interventionModel"), info.get("allocation"),
                              protocol["identificationModule"].get("briefTitle", "")[:110]))
    print("matching studies with a protocol document:", data.get("totalCount"))
    for size, nct, name, phase, model, allocation, title in sorted(found)[: args.top]:
        print(f"{nct} {name} {size // 1024}KB {phase} {model} {allocation} | {title}")


if __name__ == "__main__":
    main()
