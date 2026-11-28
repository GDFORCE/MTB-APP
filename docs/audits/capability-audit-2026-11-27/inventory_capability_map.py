"""Requirement-by-requirement capability mapping of the NCT01852942 Condition Inventory (audit, 27 Nov 2026).

Every action, branch and exception id of the saved inventory is placed in one generic capability class, by its
action type, wording, modality and timing (keyword rules below: a programmatic first pass, checked by hand on a
random sample, see the audit report). Each class has a status in each system, taken from the code and the tests
or experiments cited in the report; timing and wording modifiers then adjust it per requirement.

Nothing is executed for an individual requirement: no rules exist for this inventory yet. The status says whether
the system can represent and execute that kind of requirement, with the evidence for that kind.

Run from backend/: python -X utf8 <this file> <inventory.json> <out folder>
"""

from __future__ import annotations

import collections
import csv
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, ".")
from app.protocol_v3.rulegen import inventory as inv  # noqa: E402

# (class, pattern on "action type | text | condition title"), first match wins. Order matters: an ending event or a
# reporting duty is recognised before the generic words a procedure would also match.
CLASSES = [
    ("RECORDING", r"as an? (s?ae|adverse event|serious adverse event|up)\b|consider (the result|it) an? ae|crf|document\w* (the|as|all)"
                  r"|record\w* (the|as|all|complications|ae)"),
    ("REPORTING", r"\breport|notif|susar|\bup reporting|unanticipated problem|expedited|inform (the )?(irb|dsmb|sponsor|daids|pi|participant|subject)"
                  r"|communicat|\bcontact (all|the) (enrolled )?(subjects|participants|sponsor|irb|dsmb)|submit|convey"),
    ("STUDY_LEVEL", r"trial termination|early termination|terminat\w* (the )?(trial|study|cohort)|cohort termination"
                    r"|study (halt|suspension|extension|continuation)|trial continuation|continu\w* the trial"
                    r"|(enrollment|enrolment|site|accrual) (suspension|hold|halt)|suspend (enrollment|enrolment|accrual)"
                    r"|stopping charter|dsmb meeting|meeting (frequency|request|decision|participation)|frequency of .*meetings"
                    r"|participant replacement|replace\w* (the )?participant|\baccrual"),
    ("WITHDRAWAL_END", r"withdraw|study exit|exit (from )?the study|removed? from (the )?study|study removal|remove\w* (the )?(subject|participant) from (the )?study"
                       r"|lost to follow|\bdeath|\bdied|terminat\w* (participation|from the study)"),
    ("TREATMENT_CHANGE", r"\bdos(e|ing)\b|hold|interrupt|resum|discontinu|cessation|rechallenge|escalat|reduc"
                         r"|stop\w* (the )?(treatment|vaccination|vaccine|drug|study drug|study agent|dosing|medication)"
                         r"|suspen\w* (of )?(treatment|dosing|vaccination)|treatment (stopping|suspension|start|duration)|starting dose"
                         r"|(start|initiate)\w* (losartan|treatment|study drug|the drug)|(do not|not) (continue|give|giving|administer)"),
    ("EVENT_FOLLOWUP", r"follow[- ]?up|followup|follow the (participant|subject)|unscheduled|return visit|termination visit|additional visit"
                       r"|until (it )?resolv|reassess|re-?evaluat|repeat (the )?(test|visit|assessment|lab|biopsy|mri)|retest"
                       r"|outcome request|pregnancy management"),
    ("OUTSIDE", r"transport|transfer\w* (all |the |remaining |other )?(blood |tissue )?(samples?|specimens?|half|it|them)|\bplace (remaining )?samples"
                r"|precaution|biohazard|prepar\w* (pill|the drug|drug|vaccine)|storage|\bstore\b|label|develop\w* method|method development"
                r"|significance|statistic|analys[ie]s|assess the impact|review\w* the (mr )?images|aliquot|fixation|\bfix\b|section\w*|staining|assay"
                r"|take the subject out|magnetic field|scanner|hearing protection|signal|confidential|publication|training|personnel"
                r"|weighted|turbo spin|resolution|coils?\b|radiofrequency|energy|allocation|unblind|pharmacist|pharmacy|list of subjects"
                r"|meeting notes|microscop|elisa|cytometry|^(measure|determine|quantify|assess)\b.*(impact|levels?|profile|interactions"
                r"|in (pbmcs|lymph|tissue|plasma|serum))"),
    ("ELIGIBILITY", r"eligib|exclu|inclusion|enrol|randomi|selection|select\b|screening question|substudy|coenrol|candidate|recruit"),
    ("SEQUENCE", r"procedure sequence|order of|prior to|before (the )?(mri|biopsy|dose|dosing|vaccination|procedure|colonoscopy)"
                 r"|fasting|bowel prep"),
    ("PROHIBITION", r"prohibit|contracept|(medication|drug|vaccine|alcohol|food|exercise|activity) restriction|refrain|avoid"
                    r"|not permitted|medication |concomitant"),
    ("VISIT_PROCEDURE", r"collect|draw|biops|\bmri\b|mri|scan|vaccin|sampl|test|\blab|exam|assess|measur|\bpk\b|pharmacokin"
                        r"|colonoscop|questionnaire|imaging|venipuncture|blood|pill count|dispens|adherence|counsel|visit|endpoint"
                        r"|monitor|evaluation|history|flow cytometry|drug level|see the subject|drain"),
    ("RECORDING", r"document|record|grad(e|ing)|classif|attribut|\bdata\b|\blog\b|source|audit|retention|filing|scanning"),
]
# Action types used at least twice in the inventory (102 types, 437 of the 686 actions), mapped by hand. Types used
# once fall back to the patterns above. A few wordings override the type (see classify).
TYPE_MAP = {
    "VISIT_PROCEDURE": ["MRI", "PK_assessment", "assessment", "biopsies", "biopsy", "blood collection", "blood_collection",
                        "blood_draw", "counseling", "drug collection", "drug dispensing", "drug_collection", "drug_return",
                        "laboratory testing", "lymph_node_biopsy", "medical_history", "monitoring", "pharmacokinetic sampling",
                        "physical_exam", "pregnancy testing", "pregnancy_test", "safety testing", "safety_monitoring",
                        "sample_collection", "vaccination", "visit assessment", "drug_level_monitoring", "interaction_assessment"],
    "EVENT_FOLLOWUP": ["AE follow-up", "adverse event reassessment", "follow_up", "telephone followup", "termination visit",
                       "visit scheduling"],
    "TREATMENT_CHANGE": ["dose escalation", "dose maintenance", "dose_escalation", "study treatment", "treatment",
                         "treatment cessation", "treatment stopping", "vaccination cessation"],
    "WITHDRAWAL_END": ["study exit", "study removal", "study withdrawal"],
    "ELIGIBILITY": ["MRI exclusion", "eligibility", "eligibility review", "enrollment", "exclusion", "randomization",
                    "screening questions", "contraception"],
    "REPORTING": ["AE reporting", "SAE reporting", "SUSAR reporting", "UP reporting", "reporting instruction",
                  "candidate notification"],
    "STUDY_LEVEL": ["trial termination", "safety review"],
    "PROHIBITION": ["medication_prohibition"],
    "RECORDING": ["AE classification", "AE documentation", "AE recording", "data_entry", "record maintenance",
                  "record retention", "code maintenance"],
    "OUTSIDE": ["MRI sequence", "allocation release", "assay method", "assay_comparison", "blinding", "candidate contact",
                "consent", "consent review", "data analysis", "data sharing", "drug distribution", "drug measurement",
                "drug preparation", "drug storage", "drug_levels", "endpoint assessment", "endpoint measurement",
                "endpoint_assessment", "meeting section", "noise reduction", "permission request", "personnel",
                "pharmacy contact", "protocol_approval", "recruitment", "registration submission", "specimen processing",
                "specimen transport", "specimen_fixation", "specimen_transport", "staining method", "statistical analysis",
                "trial_assurance"],
}
BY_TYPE = {t: cls for cls, types in TYPE_MAP.items() for t in types}
OUTSIDE_FIRST = re.compile(r"copy of (the )?(written )?report|into the participant.s (study )?chart|seek (necessary )?medical"
                           r"|\bconsent\b|voluntary nature|understands the study|identifier link|complete the [\w -]*form", re.I)
EXPOSURE = re.compile(r"medication|drug|vaccin|agent|steroid|food|drink|alcohol|mri|metal|exposure|pregnan|breast|blood donation|study", re.I)
EVENT_WORDING = re.compile(r"\bif\b|\bwhen\b|immediately|\boccur|develops?\b|in case", re.I)
NEGATED = {"must_not", "may_not"}
HOURS = re.compile(r"\bhours?\b|\bhrs?\b|\bminutes?\b|\bmins?\b|overnight", re.I)
MONTHS = re.compile(r"\bmonths?\b|\byears?\b|\bannual", re.I)
WINDOW = re.compile(r"±|\+/-|plus or minus|window", re.I)
BUSINESS = re.compile(r"business day|working day", re.I)
ABSENCE = re.compile(r"\bno (sae|serious|further|response|evidence|resolution|recovery)|not (resolved|recovered|returned)"
                     r"|fails? to|has not|have not|absence of|unable to contact|cannot be contacted", re.I)
DECISION = re.compile(r"discretion|clinically indicated|judg|investigator (decides|may|determines|opinion)|deemed|considered appropriate", re.I)
COUNTING = re.compile(r"\b(two|three|four|five|2|3|4|5) (consecutive|attempts|times|missed)|\battempts\b|\b\d+ (phone )?(calls|letters)\b", re.I)

# Status per class in each system. Kit = the live app (Add Trial model, kit engine, staff screens). v3 = the new
# pipeline's engine, backend only (no route or screen reads it), so its best status is composition in the engine.
CLASS_STATUS = {
    # class: (kit status, v3 engine status, inputs, trigger, conditions, actions, missing capability or limitation)
    "VISIT_PROCEDURE": ("Fully supported", "Supported through composition",
                        "none, or an answer / logged event gating it", "scheduled (visit timing)",
                        "procedure 'if' (answer, event happened, visit status)",
                        "kit: visit + procedure (+ if, need, within_before, timepoints); v3: activity occursIn/parent + when",
                        ""),
    "ELIGIBILITY": ("Supported through composition", "Supported through composition",
                    "staff decision / answer (choice, yes-no, number) entered at enrolment",
                    "answer recorded; screen failure = logged ending event",
                    "answer in / compare; any / not",
                    "kit: participant or decision question + include_if, ending event; v3: decision fact + condition + end_participation",
                    "the criteria themselves are not evaluated by the system (by design: authorized staff decide)"),
    "TREATMENT_CHANGE": ("Supported through composition", "Supported through composition",
                         "logged event (with answers), visit check values (measures, grades), staff dose level",
                         "event logged / check answered / anchor date",
                         "event answers, limits on measured values (incl. baseline factor, worst so far, lasting N days)",
                         "kit: rule pause (shift/skip, resume date), stop_visits, dose_changes, check actions (give/reduce/skip/hold); "
                         "v3: pause/resume/dose_plan/cancel",
                         ""),
    "EVENT_FOLLOWUP": ("Fully supported", "Supported through composition",
                       "logged event with its questions", "event logged",
                       "event answers (choice/yes-no), include_if",
                       "kit: event visits (repeat, chain, until check met), keeps_visits; v3: triggered activity + activate",
                       ""),
    "WITHDRAWAL_END": ("Fully supported", "Supported through composition",
                       "logged ending event (withdrawal, death, lost to follow-up)", "event logged",
                       "event answers",
                       "kit: event ends_schedule + keeps_visits (+ last_visit anchor); v3: end_participation keep",
                       ""),
    "REPORTING": ("Partially supported", "Supported through composition",
                  "logged event and its awareness date", "event logged (awareness)",
                  "event answers (seriousness, relatedness)",
                  "kit: only as an event 'visit' dated in days (no task type, no hours, nothing sent); "
                  "v3: obligation/staff_task activity with a deadline in hours",
                  "a reporting/notification task type with its deadline (kit has none); delivery of notifications (both)"),
    "STUDY_LEVEL": ("Partially supported", "Partially supported",
                    "study-wide event confirmed by the study team", "confirmation (kit) / study fact in each record (v3)",
                    "audience by phase or field (kit); appliesTo (v3)",
                    "kit: study_events supersede visits / add one visit per participant; v3: study-scope fact + rule",
                    "kit: only supersede/add-visit effects, manual confirmation, no enrolment or site suspension; "
                    "v3: nothing copies a study event into every participant's record"),
    "PROHIBITION": ("Partially supported", "Partially supported",
                    "none (no medication or exposure record)", "-",
                    "-",
                    "kit: visit instructions / prep text (shown, not checked); v3: activity instructions/prep",
                    "a generic restriction check (record of a prohibited medication or exposure, and a rule that flags it)"),
    "SEQUENCE": ("Partially supported", "Schema only",
                 "visit/check-in/dose times", "-", "-",
                 "kit: timepoints in minutes, arrive_before hours, within_before, instructions kind 'order' (shown, not enforced); "
                 "v3: activity order/prep (not enforced: S-103 ordering probe fails)",
                 "enforcing the order of procedures within a visit (both engines)"),
    "RECORDING": ("Outside scheduling scope", "Outside scheduling scope", "-", "-", "-", "-",
                  "data capture or documentation duty; only the values a rule reads matter to the schedule"),
    "OUTSIDE": ("Outside scheduling scope", "Outside scheduling scope", "-", "-", "-", "-",
                "administrative, regulatory, laboratory-method or statistical requirement; no schedule effect"),
    "BRANCH": ("Supported through composition", "Supported through composition",
               "the answer, event answer or value the branch depends on", "the parent condition's trigger",
               "kit: rule 'if' (answer, event_question, timing, occurrence, any/not); v3: conditions incl. all/any/not/compare/between",
               "separate rules told apart by their conditions", ""),
    "EXCEPTION": ("Supported through composition", "Supported through composition",
                  "the answer or event that makes the exception apply", "the parent condition's trigger",
                  "kit: 'not' / rule if / procedure if; v3: not / appliesWhen", "condition on the rule it modifies", ""),
}
RANK = ["Fully supported", "Supported through composition", "Partially supported", "Schema only", "Not supported",
        "Unverified", "Outside scheduling scope"]


def classify(item: dict, condition: dict) -> str:
    if item["kind"] == "branch":
        return "BRANCH"
    if item["kind"] == "exception":
        return "EXCEPTION"
    own = (item.get("text") or "").lower()
    if OUTSIDE_FIRST.search(own):
        return "OUTSIDE"
    by_type = BY_TYPE.get(item.get("action") or "")
    if by_type:
        if by_type == "VISIT_PROCEDURE" and EVENT_WORDING.search(item.get("text") or ""):
            return "EVENT_FOLLOWUP"
        return by_type
    if own.startswith(("counsel", "monitor")):
        return "VISIT_PROCEDURE"
    text = " | ".join(str(x or "") for x in (item.get("action"), item.get("text"), condition.get("title"))).lower().replace("_", " ")
    for name, pattern in CLASSES:
        if name == "PROHIBITION" and item.get("modality") in NEGATED and EXPOSURE.search(text):
            return name
        if re.search(pattern, text):
            # a procedure done only when something happens ("see the subject immediately if complications occur")
            if name == "VISIT_PROCEDURE" and EVENT_WORDING.search(item.get("text") or ""):
                return "EVENT_FOLLOWUP"
            return name
    return "PROHIBITION" if item.get("modality") in NEGATED and EXPOSURE.search(text) else "OUTSIDE"


def worse(a: str, b: str) -> str:
    if a == "Outside scheduling scope":
        return a
    return a if RANK.index(a) >= RANK.index(b) else b


def assess(item_id: str, item: dict, condition: dict) -> dict:
    cls = classify(item, condition)
    kit, v3, inputs, trigger, conditions, actions, missing = CLASS_STATUS[cls]
    timing = (item.get("timing") or {}).get("v") or "" if (item.get("timing") or {}).get("s") == "stated" else ""
    wording = " ".join(str(x or "") for x in (item.get("text"), condition.get("title"), (condition.get("trigger") or {}).get("v"),
                                              (condition.get("criteria") or {}).get("v")))
    notes, gaps = [], [missing] if missing else []
    if timing and HOURS.search(timing) and cls not in ("VISIT_PROCEDURE", "SEQUENCE", "OUTSIDE", "RECORDING"):
        kit = worse(kit, "Partially supported")
        gaps.append("hour-level timing for event-driven items (kit counts these in days)")
        notes.append(f"hours: {timing}")
    if timing and MONTHS.search(timing) and cls not in ("OUTSIDE", "RECORDING"):
        kit = worse(kit, "Supported through composition")
        notes.append(f"calendar months/years: {timing} (kit: CALENDAR_MONTHS pattern rule; v3: calendar span, tested)")
    if timing and BUSINESS.search(timing):
        notes.append("business days (kit: BUSINESS_DAYS pattern; v3: business span, tested)")
    if timing and WINDOW.search(timing):
        notes.append(f"window: {timing}")
    if ABSENCE.search(wording) and cls not in ("OUTSIDE", "RECORDING"):
        v3 = worse(v3, "Partially supported")
        gaps.append("v3: 'nothing happened within N days' is decided only when another record is entered afterwards")
        notes.append("depends on something not happening")
    if COUNTING.search(wording) and cls not in ("OUTSIDE", "RECORDING"):
        kit = worse(kit, "Partially supported")
        gaps.append("kit: counting attempts or consecutive occurrences (v3: metric count/consecutive, tested)")
        notes.append("counts attempts or consecutive occurrences")
    if DECISION.search(wording) and cls not in ("OUTSIDE", "RECORDING"):
        notes.append("needs an investigator decision (kit: decision question or if_indicated; v3: decision fact with roles)")
    status = condition.get("status")
    if status in ("ambiguous", "unresolved") and kit != "Outside scheduling scope":
        notes.append(f"inventory entry is {status}: {'; '.join(str(u) for u in condition.get('unresolved') or [])[:200]}")
        kit = v3 = "Unverified"
        gaps.append("the inventory entry itself is not resolved (condition identification)")
    return {
        "id": item_id, "condition": item["condition"], "section": condition.get("section"), "kind": item["kind"],
        "conditionTitle": condition.get("title"), "requirement": item.get("text"), "actionType": item.get("action"),
        "modality": item.get("modality"), "timing": timing, "class": cls,
        "inputs": inputs, "trigger": trigger, "conditions": conditions, "actions": actions,
        "kit": kit, "v3": v3, "appRecording": "kit screens" if kit not in ("Outside scheduling scope",) else "-",
        "missing": "; ".join(dict.fromkeys(g for g in gaps if g)), "notes": "; ".join(notes),
        "rootCause": root_cause(cls, gaps, kit, v3),
        "evidence": "category-level (see report section D); no rule generated for this requirement yet",
    }


ROOT_CAUSES = [
    ("not resolved (condition identification)", "Incomplete condition identification"),
    ("reporting/notification task type", "Insufficient scheduling schema capabilities (kit: no task type)"),
    ("delivery of notifications", "Missing engine operations (no notification delivery)"),
    ("nothing happened within", "Missing engine operations (v3: absence not re-checked when the period ends)"),
    ("nothing copies a study event", "Backend limitations (v3: no study-wide distribution)"),
    ("only supersede/add-visit", "Insufficient scheduling schema capabilities (kit study events)"),
    ("generic restriction check", "Insufficient rule language capabilities; Missing input collection functionality"),
    ("order of procedures", "Missing engine operations (order not enforced)"),
    ("counting attempts", "Insufficient rule language capabilities (kit)"),
    ("hour-level timing", "Insufficient scheduling schema capabilities (kit: days only for event items)"),
]


def root_cause(cls: str, gaps: list[str], kit: str, v3: str) -> str:
    if kit == "Outside scheduling scope":
        return "-"
    found = [cause for key, cause in ROOT_CAUSES if any(key in g for g in gaps)]
    if cls == "ELIGIBILITY" and not found:
        return "None for scheduling (criteria are a staff decision by design)"
    found.append("v3 only: Frontend and backend limitations (no route, screen or storage reads v3)")
    return "; ".join(dict.fromkeys(found))


def write_markdown(rows: list[dict], path: Path) -> None:
    nl = chr(10)
    head = ["# NCT01852942 requirement-by-requirement capability map", "",
            "Generated by `inventory_capability_map.py` from the saved (incomplete) Condition Inventory. "
            "Kit = the live app; v3 = the new engine, backend only. Classification is programmatic and about 90% "
            "accurate on a hand-checked sample (see the audit report); statuses are category-level, with evidence "
            "cited in the report, because no rules exist for these requirements yet.", "",
            "| Requirement | Kind | Protocol requirement | Required capability | Existing representation | Kit status "
            "| v3 status | Missing capability | Root cause |",
            "|---|---|---|---|---|---|---|---|---|"]

    def cell(v):
        return str(v or "").replace("|", "/").replace(nl, " ")

    lines = [f"| {r['id']} | {r['kind']} | {cell(r['requirement'])[:160]} | {r['class']} | {cell(r['actions'])[:140]} | "
             f"{r['kit']} | {r['v3']} | {cell(r['missing'])[:160]} | {cell(r['rootCause'])[:120]} |" for r in rows]
    path.write_text(nl.join(head + lines) + nl, encoding="utf-8")


def main(inventory_path: str, out: str) -> None:
    inventory = json.loads(Path(inventory_path).read_text(encoding="utf-8"))
    items = inv.items(inventory)
    rows = [assess(i, it, inventory["conditions"][it["condition"]]) for i, it in items.items()]
    out_dir = Path(out)
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "nct01852942-requirement-capability-map.csv").open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    write_markdown(rows, out_dir / "nct01852942-requirement-capability-map.md")
    summary = {"requirements": len(rows), "conditions": len(inventory["conditions"]),
               "inventoryComplete": (inventory.get("run") or {}).get("complete"),
               "byKind": {}, "byClass": collections.Counter(r["class"] for r in rows),
               "timingStated": sum(1 for r in rows if r["timing"])}
    for system in ("kit", "v3"):
        summary[system] = {"all": collections.Counter(r[system] for r in rows)}
        for kind in ("action", "branch_action", "branch", "exception"):
            summary[system][kind] = collections.Counter(r[system] for r in rows if r["kind"] == kind)
        summary[system]["timing"] = collections.Counter(r[system] for r in rows if r["timing"])
    # per condition: the weakest status of its requirements (a condition is only as supported as its weakest part)
    per_condition: dict[str, dict[str, str]] = {}
    for r in rows:
        c = per_condition.setdefault(r["condition"], {"kit": "Fully supported", "v3": "Fully supported", "scope": "out"})
        for system in ("kit", "v3"):
            if r[system] != "Outside scheduling scope":
                c["scope"] = "in"
                c[system] = r[system] if c[system] == "Fully supported" or RANK.index(r[system]) > RANK.index(c[system]) else c[system]
    for system in ("kit", "v3"):
        summary[system]["conditions"] = collections.Counter(
            c[system] if c["scope"] == "in" else "Outside scheduling scope" for c in per_condition.values())
    (out_dir / "nct01852942-capability-summary.json").write_text(json.dumps(summary, indent=1, default=dict), encoding="utf-8")
    print(json.dumps(summary, indent=1, default=dict))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
