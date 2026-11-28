"""Offline page ledger and observed assertion links for the current CRD-09 artifact.

Reading a page is separate from certifying its complete semantics. Assertion links are
derived from actual expected output keys/questions, never from scenario `covers` alone.
"""

import importlib.util
import json
import os
from pathlib import Path
import sys

os.environ["CBS_OFFLINE_ONLY"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cbs.contracts import digest, Oracle
from cbs.runtime import runtime_hash
from cbs.store import Store
from cbs.validation import evaluate
from source import OUT


def audit():
    folder = OUT / "01-crd09"
    report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    artifact = Store(OUT / "cbs.sqlite3").get(report["artifact_id"])
    assert report["verification"]["artifact_hash"] == digest(artifact)
    assert report["verification"]["runtime_hash"] == runtime_hash()
    path = Path(__file__).parent / "cases" / "01_crd09.py"
    spec = importlib.util.spec_from_file_location("crd_case", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    config = module.definition()
    assert (
        digest(Oracle.model_validate(config["oracle"]))
        == report["verification"]["oracle_hash"]
    ), "Scenario definitions changed since verification; rerun the CRD09 case first"
    code = (
        (Path(__file__).parent / "support.js").read_text(encoding="utf-8")
        + "\n"
        + (Path(__file__).parent / "programs" / "01-crd09.js").read_text(
            encoding="utf-8"
        )
    )
    assert code == artifact.program, "Program changed since verification"
    links = {r.id: [] for r in artifact.reading.requirements}
    for case in config["oracle"]["scenarios"]:
        schedule = evaluate(artifact, case["input"], repeat=False)
        rows = {r.key: r for r in schedule.rows}
        for expected in case["expect"]:
            row = rows.get(expected["key"])
            if row:
                for rule in row.rules:
                    links[rule].append(
                        {
                            "scenario": case["id"],
                            "key": row.key,
                            "field": expected["field"],
                            "expected": expected["equals"],
                        }
                    )
        for qid in case["question_ids"]:
            for q in [*artifact.questions, *schedule.questions]:
                if q.id == qid:
                    for rule in q.rules:
                        links[rule].append({"scenario": case["id"], "question": qid})
        for count in case["counts"]:
            for row in schedule.rows:
                if row.key.startswith(count["prefix"]):
                    for rule in row.rules:
                        links[rule].append(
                            {
                                "scenario": case["id"],
                                "prefix": count["prefix"],
                                "count": count["count"],
                            }
                        )
    roles = {}

    def group(pages, scope, note):
        for n in pages:
            roles[n] = {"scope": scope, "review_note": note}

    group(
        [1, 2, 3, 12, 13, 14, 15, 16, 17, 63, 69],
        "metadata_or_reference",
        "Title/declarations/contents/abbreviations/contacts/references/signatures; not converted into patient visit dates. Page2 visually inspected.",
    )
    group(
        range(4, 12),
        "synopsis",
        "Cross-checked repeated design,eligibility,restrictions,assessments and blood volume against operative sections; no duplicate visits.",
    )
    group(
        range(18, 31),
        "product_background",
        "Historical product/pharmacology/adverse-event background includes other indications; do not import NSCLC/pancreatic schedules into this breast-cancer crossover trial. Safety precautions stay clinician instructions.",
    )
    group(
        [31, 32, 33],
        "trial_design",
        "Two-stage recruitment/SAP,numbering/blinded analyst,minimum dose gap,screening range,study termination; cohort replacement differs from individual dropout replacement.",
    )
    group(
        [34, 35],
        "imp_site_workflow",
        "Shipment/storage/accountability/retention from IMP plan; patient-specific reconstitution/storage modelled in operative Section7. Full pharmacy inventory is a separate system.",
    )
    group(
        [36, 37, 38],
        "eligibility_and_stop",
        "Quantitative source thresholds and PI review,contraception,prior-treatment/medication restrictions,withdrawal criteria. No guessed washout periods or clinical diagnosis.",
    )
    group(
        range(39, 46),
        "treatment_and_preparation",
        "Housing,feeding,infusion,reconstitution,BSA,storage,pump,PK,actual collection methods,blood volume and restrictions reviewed.",
    )
    group(
        [46, 47, 48],
        "assessment_workflow",
        "Assessment presence,wellbeing,reference ranges,investigator repeat decisions,extra testing and AE documentation; scope conflicts retained.",
    )
    group(
        [49, 50, 51, 52, 53],
        "safety_workflow",
        "AE windows and continuing follow-up; pregnancy conflict; SAE role-specific reporting from historical source; no actual messages/current-law determination.",
    )
    group(
        [54, 55],
        "sample_workflow",
        "Collection/centrifuge/freezer clocks,aliquots,temperature/shipping dependency; third-aliquot allocation remains a question.",
    )
    group(
        [56, 57, 58, 59],
        "analysis_plan",
        "Assay eligibility and missing-draw exclusions represented separately from care; calculations requiring WinNonlin/SAS/SAP are delegated instructions,not implemented statistical software.",
    )
    group(
        [60, 61, 62],
        "governance",
        "Amendment/approval,consent,fees,data handling,reporting,archiving,insurance/confidentiality/publication. No publication,approval,compensation or record-destruction action is executed.",
    )
    group(
        [64],
        "schedule_table",
        "All row/column marks and footnotes visually reviewed; demographics Day0 added; first-vital/immunology conflicts retained; dated2015footer differs from body2016header.",
    )
    group(
        [65],
        "bsa_reference",
        "BSA chart visually reviewed; explicit operative DuBois formula used for mathematical candidate; no invented rounding or chart interpolation.",
    )
    group(
        [66, 67, 68],
        "assessment_reference",
        "ECOG,non-exhaustive CYP interaction list and full lab panel reviewed; tables68 visually inspected; blood-group timing unspecified.",
    )
    assert set(roles) == set(range(1, 70))
    pages = [
        {
            "page": n,
            **roles[n],
            "reviewed_by": "assistant; not an independent reviewer",
            "source_quote_units_certified_complete": False,
        }
        for n in range(1, 70)
    ]
    missing = [r.id for r in artifact.reading.requirements if not links[r.id]]
    result = {
        "artifact_id": artifact.id,
        "source_sha256": artifact.document.sha256,
        "runtime_hash": runtime_hash(),
        "pages_examined": pages,
        "requirement_assertions": links,
        "requirements_without_direct_assertion": missing,
        "source_questions": [q.model_dump() for q in artifact.questions],
        "status": "clear_behaviors_tested_source_questions_pending",
        "independent_acceptance": False,
        "limits": [
            "Actual assertion-to-output-rule links do not prove semantic correctness of rule labels.",
            "Review covers identified scheduling/site clauses; full source-unit certification remains blocked.",
            "Statistical estimation,SAP,IMP management plan and laboratory SOP execution are delegated,not implemented here.",
        ],
    }
    target = folder / "deep-review"
    target.mkdir(exist_ok=True)
    (target / "audit.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "rules": len(links),
                "scenarios": len(config["oracle"]["scenarios"]),
                "pages": len(pages),
                "without_direct_assertion": missing,
                "source_questions": len(artifact.questions),
            }
        )
    )


if __name__ == "__main__":
    audit()
