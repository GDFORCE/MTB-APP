"""CRD-09 second-pass, page-by-page scheduling review. No provider requests.

Expected values below come from reviewed source requirements, not generated output.
The source ledger explicitly separates patient schedules, site work and analysis instructions.
"""

from copy import deepcopy
from case_support import req, inp, history, e, scenario


def deepen(config):
    rules = config["requirements"]
    # Explicit manual timing audit of the original requirements. Never infer timing from keywords.
    timed = {
        "screen": (33, "not earlier than 10 days before first dosing"),
        "checkin": (39, "check in on day 0 at least 12 hours prior to dosing"),
        "dose": (39, "260 mg/m2 via IV infusion in 30 minutes"),
        "gap": (39, "at least 21 days between two successive"),
        "pk_window": (
            43,
            "48 hours after starting of the intravenous infusion will be collected within + 2 minutes",
        ),
        "site": (
            46,
            "0.25, 1.00, 24.00 and 48.00 (check-out) hours after start of infusion",
        ),
        "vitals": (
            46,
            "3 hour, 6 hour, 12 hour, 24 hour and 48 hour in each period after dosing",
        ),
        "ecg2": (46, "prior to check-in of period II"),
        "pregtests": (46, "check-in day in each period (urine)"),
        "xray": (46, "within 6 months of first dosing"),
        "phone": (64, "30 days after the last study drug administration"),
        "ae_cutoff": (
            46,
            "30 days after the last dose of study drug administration or till next chemotherapy cycle whichever is earlier",
        ),
        "cannula": (42, "within 15 minutes of infusion completion"),
    }
    for rule in rules:
        if rule["state"] == "DOUBT":
            continue
        rule["timed"] = rule["id"] in timed
        rule["anchor_quote"] = timed[rule["id"]][1] if rule["id"] in timed else None
        if rule["id"] in timed and timed[rule["id"]] not in rule["quotes"]:
            rule["quotes"].append(timed[rule["id"]])

    def add(
        i, p, q, s, *, timed=False, anchor=None, state="STATED", question=None, extra=()
    ):
        rules.append(
            req(
                i,
                p,
                q,
                s,
                timed=timed,
                anchor=anchor,
                state=state,
                question=question,
                extra=extra,
            )
        )

    add(
        "consent",
        61,
        "sign the ICD prior to admission",
        "Consent before admission; retain missing dates as questions",
        timed=True,
        anchor="prior to admission",
    )
    add(
        "eligibility1",
        36,
        "Patients meeting all of the following criteria",
        "PI eligibility review before PeriodI; quantitative criteria do not replace clinical judgment",
    )
    add(
        "eligibility2",
        64,
        "Inclusion/Exclusion",
        "Recheck eligibility at Day0 of both periods; no dose when review is missing",
    )
    add(
        "eligibility_limits",
        36,
        "Serum Creatinine < 1.5 times",
        "Known failed quantitative inclusion criterion blocks planned dosing; source inequalities kept",
        extra=[(36, "Alkaline phosphatase < 2 times"), (36, "ANC")],
    )
    add(
        "actual_records",
        41,
        "Start time and end time of infusion will be documented",
        "Retain actual infusion clocks and protocol deviations separately from planned targets",
    )
    add(
        "fast_intervals",
        39,
        "10 hours before dosing and for 4 hours after dosing",
        "Fasting and water intervals relative to each dose",
        timed=True,
        anchor="before dosing",
    )
    add(
        "fed_match",
        39,
        "same meal must be provided at the same time relative to dosing",
        "Fed plan needs actual meal identity and relative interval; no invented breakfast gap",
        timed=True,
        anchor="relative to dosing",
    )
    add(
        "substances",
        45,
        "48 hours prior to first dose administration",
        "Substance restriction starts48h before first dose and applies throughout housing",
        timed=True,
        anchor="first dose administration",
    )
    add(
        "grapefruit",
        45,
        "within 10 days prior to first dose administration till the end of study period",
        "Grapefruit/pomelo restriction has a different ten-day start",
        timed=True,
        anchor="first dose administration",
    )
    add(
        "medication_window",
        45,
        "for 14 days prior to dosing and during the study",
        "Medication restriction has fourteen-day lead-in; named exceptions and PI decisions remain",
        timed=True,
        anchor="prior to dosing",
    )
    add(
        "prophylaxis",
        44,
        "same prophylaxis in both periods",
        "Antiemetic prophylaxis is permitted but must match between periods",
    )
    add(
        "continuous_monitor",
        41,
        "monitored continuously",
        "Continuous trained-person monitoring during infusion, not just discrete site checks",
    )
    add(
        "position",
        45,
        "supine position during drug administration",
        "Supine/no wandering during infusion; medical-event positioning exception; no strenuous activity",
    )
    add(
        "dose_change",
        41,
        "they will be withdrawn from the study",
        "Recorded need to change260mg/m2 or infusion duration triggers withdrawal; never invent a reduction ladder",
    )
    add(
        "clinical_judgment",
        47,
        "decision for repeat vitals measurement",
        "Out-of-range vitals require physician/PI repeat decision, not an automated clinical conclusion",
        state="JUDGMENT",
    )
    add(
        "lab_repeat",
        48,
        "repeat any abnormal result ONCE",
        "A physician may repeat an abnormal result once to rule out laboratory error; do not automatically repeat",
        state="JUDGMENT",
    )
    add(
        "extra_tests",
        48,
        "additional laboratory investigations may be performed",
        "Additional labs/blood and symptom-driven ECG require a recorded investigator order",
        state="JUDGMENT",
        extra=[(46, "At the discretion of the investigator, an ECG may be performed")],
    )
    add(
        "wellbeing",
        47,
        "questioned for well-being",
        "Ask well-being/AEs at every physical examination and vital-sign assessment",
    )
    add(
        "panels",
        68,
        "LABORATORY PARAMETERS",
        "Preserve named hematology, chemistry,serology and urine parameters; pregnancy method remains visit-specific",
    )
    add(
        "blood_group",
        68,
        "BLOOD GROUP",
        "Blood-group assessment timing is not stated",
        state="DOUBT",
        question="AnnexureV lists BLOOD GROUP without a visit. At which visit(s) is it required?",
    )
    add(
        "immunology",
        64,
        "Immunology",
        "The EOS immunology panel in the table is not defined by the screening-only viral-serology narrative",
        state="DOUBT",
        question="Which immunology tests are required at EOS? AnnexureI marks an immunology panel at EOS but Section10.2 names viral serology only at screening.",
        extra=[(46, "HIV and Hepatitis screen: Screening")],
    )
    add(
        "safety_reporting",
        51,
        "within 24 hours of occurrence",
        "SAE and exposed-pregnancy first reporting deadline24h from occurrence; does not automatically cancel treatment",
        timed=True,
        anchor="occurrence",
    )
    add(
        "safety_detail",
        52,
        "within 14 calendar days of SAE",
        "Separate investigator/sponsor detailed-report deadlines14calendar days; use source text, not a current-law claim",
        timed=True,
        anchor="of SAE",
    )
    add(
        "safety_letter",
        52,
        "within 15 days of SAE occurrence",
        "CRO physician safety letter to other investigators15days after SAE",
        timed=True,
        anchor="SAE occurrence",
    )
    add(
        "ec_death",
        52,
        "within 30 calendar days of the occurrence of the SAE of death",
        "Ethics Committee death report30calendar days",
        timed=True,
        anchor="occurrence of the SAE of death",
    )
    add(
        "ec_nondeath",
        52,
        "In case of SAE other than death the Ethics Committee",
        "Nonfatal EC clause incorrectly names occurrence of death as its anchor",
        state="DOUBT",
        timed=True,
        question="For a nonfatal SAE, confirm the EC30-day reporting anchor: the nonfatal clause on p52 says occurrence of the SAE of death.",
    )
    add(
        "centrifuge",
        54,
        "within 60 minutes from the time of collection",
        "Centrifuge within60min of actual collection; centrifuge10min at3000RPM with method-specific temperature",
        timed=True,
        anchor="time of collection",
    )
    add(
        "freezer",
        55,
        "within 60 minutes from the start of centrifugation",
        "Freezer deadline is60min from actual centrifuge START, not collection or centrifuge END",
        timed=True,
        anchor="start of centrifugation",
    )
    add(
        "aliquots",
        55,
        "divided into 3 aliquots",
        "Three analyte/backup aliquots, labels and cold chain; do not invent missing backup volume",
    )
    add(
        "aliquot_volume",
        55,
        "remaining plasma will be transferred into a second aliquot",
        "Three aliquots are required but subsequent allocation only describes first and second",
        state="DOUBT",
        question="How is plasma allocated to the third backup aliquot? Section11 says three aliquots, then allocates1mL to first and all remaining plasma to second.",
    )
    add(
        "shipment",
        55,
        "Once the initial set has been confirmed to have been received",
        "Second aliquot set cannot ship before actual receipt confirmation of first set",
    )
    add(
        "reconstitution",
        40,
        "minimum of 1 minute",
        "Reconstitution steps have minimum1min injection,5min wetting,2min swirl and conditional15min foam wait; staff confirms appearance",
    )
    add(
        "storage",
        41,
        "total combined refrigerated storage time",
        "Refrigeration clock combines vial+bag; at most24h then at most4h ambient",
        timed=True,
        anchor="refrigerated storage time",
    )
    add(
        "dose_formula",
        40,
        "Dubois & Dubois formula",
        "Unrounded BSA/dose/volume calculation can be represented; dose rounding and order need clinical authority",
    )
    add(
        "pump",
        41,
        "same infusion pump",
        "Use the same patient-specific pump across periods; retain actual pump identifiers",
    )
    add(
        "blood_budget",
        44,
        "207.0 + 5.0",
        "Stated blood budget212mL; retain actual collection/discard volumes and do not treat missing entries as zero",
    )
    add(
        "analysis_disposition",
        55,
        "withdrawn due to AE",
        "AE withdrawal samples assayed separately for safety; personal/noncompliance dropouts not assayed; no cancellation of safety care",
        extra=[(56, "will not be assayed")],
    )
    add(
        "analysis_missing",
        57,
        "three or more consecutive missing samples",
        "Three consecutive missing draws affect PK/statistical evaluation, not automatic treatment withdrawal",
    )
    add(
        "analysis_instructions",
        58,
        "less than five consecutive non-zero post dose",
        "Five consecutive nonzero concentrations and predose5%Cmax exclusion are analysis instructions; no guessed missing values",
    )
    add(
        "no_replacement",
        31,
        "Any drop-out after IP administration will not be replaced",
        "Individual replacement rule and cohort top-up below36 are distinct site instructions",
    )
    add(
        "archive",
        62,
        "archived for at least 15 years",
        "Archival duration instruction; no guessed clock start when none is specified",
    )
    add(
        "study_termination",
        33,
        "discontinue the study at any time",
        "Logged sponsor/PI/EC termination stops remaining trial procedures; outcome follow-up needs explicit handling",
    )
    add(
        "clinical_references",
        47,
        "Respiratory Rate: 12–20 breaths per minute.",
        "Preserve source vital-reference ranges as clinical reference; repeat decisions remain physician/PI judgment",
    )
    add(
        "contraception_anchor",
        37,
        "until 30 days after the study has ended (last study procedure)",
        "Contraception duration depends on unstated lead-in basis and which final procedure counts",
        timed=True,
        state="DOUBT",
        question="Confirm the anchor of the30-day contraception lead-in and what counts as the last study procedure for the30-day continuation, including whether the safety telephone follow-up counts.",
    )
    add(
        "withdrawal_document",
        39,
        "along with the reason thereof shall be documented",
        "An actual ending decision can stop treatment while its missing reason remains a separate documentation question",
    )
    inputs = config["inputs"]
    for item in inputs:
        if item["id"] == "actual_doses":
            item["record_fields"].update(end="instant", pump="string")
    inputs += [
        inp("consent", "instant", ["consent"], required=False),
        inp("p1_eligible", "boolean", ["eligibility1"], required=False),
        inp("p2_eligible", "boolean", ["eligibility2"], required=False),
        inp("meal_gap_minutes", "number", ["fed_match"], required=False, minimum=0),
        inp("meal_id", "string", ["fed_match"], required=False),
        history("checkins", ["checkin", "ecg2"], {"at": "instant"}, required=False),
        history(
            "eligibility_values",
            ["eligibility_limits"],
            {
                k: "number"
                for k in [
                    "anc",
                    "platelets",
                    "hemoglobin",
                    "creatinine_uln",
                    "ast_uln",
                    "alt_uln",
                    "alp_uln",
                    "bilirubin_uln",
                ]
            },
            required=False,
        ),
        history(
            "sample_steps",
            ["actual_records", "centrifuge", "freezer", "blood_budget"],
            {
                "at": "instant",
                "centrifuge": "instant",
                "frozen": "instant",
                "volume": "number",
                "discard": "number",
            },
            required=False,
        ),
        history(
            "clinical_orders",
            ["clinical_judgment", "lab_repeat", "extra_tests"],
            {
                "kind": "string",
                "result": "string",
                "at": "instant",
                "approved": "boolean",
            },
            required=False,
        ),
        history(
            "preparations",
            ["reconstitution", "storage"],
            {
                "injection_start": "instant",
                "injection_end": "instant",
                "wet_end": "instant",
                "swirl_end": "instant",
                "foam": "boolean",
                "foam_cleared": "instant",
                "reconstituted": "instant",
                "ambient": "instant",
            },
            required=False,
        ),
        inp("aliquot1_received", "instant", ["shipment"], required=False),
        inp("aliquot2_shipped", "instant", ["shipment"], required=False),
        inp(
            "withdrawal_reason",
            "choice",
            ["analysis_disposition"],
            required=False,
            options=["adverse_event", "personal", "noncompliance"],
        ),
        history(
            "missing_draws",
            ["analysis_missing"],
            {"period": "number", "index": "number"},
            required=False,
        ),
    ]
    # Upgrade shared synthetic inputs; no human/source clarification is fabricated.
    for case in [*config["oracle"]["scenarios"], *config["rejections"]]:
        case["input"].update(
            consent="2025-12-25T09:00:00Z", p1_eligible=True, p2_eligible=True
        )
    normal = config["oracle"]["scenarios"][0]
    normal["expect"] = [x for x in normal["expect"] if x["key"] != "p1.cannula"]
    normal["expect"].append(e("p1.cannula", "status", "pending"))
    v = deepcopy(normal["input"])
    allr = [r["id"] for r in rules]
    cases = config["oracle"]["scenarios"]
    cases += [
        scenario(
            "deep-preparation-and-explicit-scope",
            v,
            [
                e("restriction.substances", "at", "2025-12-30T10:00:00.000Z"),
                e("restriction.grapefruit", "at", "2025-12-22T10:00:00.000Z"),
                e("restriction.medications", "at", "2025-12-18T10:00:00.000Z"),
                e("p1.fast.start", "at", "2026-01-01T00:00:00.000Z"),
                e("p1.fast.end", "at", "2026-01-01T14:00:00.000Z"),
                e("p1.water.start", "at", "2026-01-01T09:00:00.000Z"),
                e("p1.water.end", "at", "2026-01-01T11:00:00.000Z"),
                e("p1.monitor.continuous", "category", "instruction"),
                e("p1.position", "category", "instruction"),
                e("p1.checkin.demographics", "category", "assessment"),
                e("screen.consent", "at", "2025-12-25T09:00:00.000Z"),
                e("p1.pk.1", "details.wellbeing", False),
                e("p1.vital.pre", "details.wellbeing", True),
                e("blood.budget", "details.recorded_ml", None),
                e("p1.pump", "status", "pending"),
                e("lab.blood_group", "status", "pending"),
                e("p2.end.immunology", "status", "pending"),
                e("aliquots.instructions", "details.count", 3),
                e("analysis.instructions", "category", "instruction"),
                e("recruitment.instructions", "category", "instruction"),
                e("archive.instructions", "details.minimum_years", 15),
            ],
            allr,
            questions=[
                "protocol.blood_group",
                "protocol.immunology",
                "protocol.aliquot_volume",
            ],
        ),
        scenario(
            "stop-during-period-I",
            {
                **v,
                "events": [
                    {"key": "s", "type": "withdrawal", "at": "2026-01-01T10:10:00Z"}
                ],
                "actual_doses": [{"key": "p1", "at": v["first"]}],
            },
            [
                e("p1.pk.19", "status", "cancelled"),
                e("p1.site.0", "status", "cancelled"),
                e("p1.pk.1", "status", "planned"),
                e("p2.dose", "status", "cancelled"),
                e("phone", "at", "2026-01-31T10:00:00.000Z"),
            ],
            ["withdrawal", "phone"],
        ),
        scenario(
            "actual-last-dose-without-withdrawal",
            {
                **v,
                "actual_doses": [
                    {
                        "key": "p1",
                        "at": v["first"],
                        "end": "2026-01-01T10:29:00Z",
                        "pump": "A",
                    },
                    {
                        "key": "p2",
                        "at": "2026-01-24T10:00:00Z",
                        "end": "2026-01-24T10:31:00Z",
                        "pump": "A",
                    },
                ],
            },
            [
                e("phone", "at", "2026-02-23T10:00:00.000Z"),
                e("phone", "details.basis", "actual"),
                e("p1.cannula", "earliest", "2026-01-01T10:29:00.000Z"),
                e("p1.cannula", "latest", "2026-01-01T10:44:00.000Z"),
                e("p2.cannula", "latest", "2026-01-24T10:46:00.000Z"),
                e("p2.pk.19", "at", "2026-01-26T10:00:00.000Z"),
                e("p2.pump", "details.matches", True),
            ],
            ["actual_records", "phone", "cannula", "pump"],
        ),
        scenario(
            "actual-admission-and-final-collection",
            {
                **v,
                "checkins": [{"key": "p2", "at": "2026-01-21T20:00:00Z"}],
                "sample_steps": [{"key": "p2.pk.19", "at": "2026-01-24T10:02:00Z"}],
            },
            [
                e("p2.ecg", "latest", "2026-01-21T20:00:00.000Z"),
                e("p2.end", "earliest", "2026-01-24T10:02:00.000Z"),
                e("record.p2.checkin", "at", "2026-01-21T20:00:00.000Z"),
            ],
            ["actual_records", "ecg2", "assessments"],
        ),
        scenario(
            "missing-periodII-eligibility",
            {k: x for k, x in v.items() if k != "p2_eligible"},
            [
                e("p1.dose", "status", "planned"),
                e("p2.dose", "status", "pending"),
                e("p2.pk.19", "status", "pending"),
            ],
            ["eligibility1", "eligibility2"],
            questions=["p2_eligible"],
        ),
        scenario(
            "failed-known-threshold",
            {
                **v,
                "eligibility_values": [
                    {
                        "key": "p1",
                        "anc": 1499,
                        "platelets": 100000,
                        "hemoglobin": 9,
                        "creatinine_uln": 1.49,
                        "ast_uln": 2.5,
                        "alt_uln": 2.5,
                        "alp_uln": 1.99,
                        "bilirubin_uln": 1.5,
                    }
                ],
            },
            [e("p1.dose", "status", "pending"), e("p2.dose", "status", "pending")],
            ["eligibility_limits"],
        ),
        scenario(
            "inclusive-and-strict-thresholds",
            {
                **v,
                "eligibility_values": [
                    {
                        "key": "p1",
                        "anc": 1500,
                        "platelets": 100000,
                        "hemoglobin": 9,
                        "creatinine_uln": 1.49,
                        "ast_uln": 2.5,
                        "alt_uln": 2.5,
                        "alp_uln": 1.99,
                        "bilirubin_uln": 1.5,
                    }
                ],
            },
            [e("p1.dose", "status", "planned")],
            ["eligibility_limits"],
        ),
        scenario(
            "creatinine-boundary-is-strict",
            {**v, "eligibility_values": [{"key": "p1", "creatinine_uln": 1.5}]},
            [e("p1.dose", "status", "pending")],
            ["eligibility_limits"],
        ),
        scenario(
            "alkaline-phosphatase-boundary-is-strict",
            {**v, "eligibility_values": [{"key": "p1", "alp_uln": 2}]},
            [e("p1.dose", "status", "pending")],
            ["eligibility_limits"],
        ),
        scenario(
            "missing-consent",
            {k: x for k, x in v.items() if k != "consent"},
            [
                e("p1.dose", "status", "pending"),
                e("screen.consent", "status", "pending"),
            ],
            ["consent"],
            questions=["consent"],
        ),
        scenario(
            "fed-plan-needs-details",
            {**v, "feeding": "fed"},
            [e("p1.fed.plan", "status", "pending")],
            ["fed_match"],
            questions=["meal_id", "meal_gap_minutes"],
        ),
        scenario(
            "fed-plan-does-not-invent-gap",
            {**v, "feeding": "fed", "meal_id": "standard-A", "meal_gap_minutes": 90},
            [
                e("p1.fed.plan", "earliest", "2026-01-01T08:00:00.000Z"),
                e("p1.fed.plan", "latest", "2026-01-01T08:30:00.000Z"),
                e("p2.fed.plan", "latest", "2026-01-22T08:30:00.000Z"),
            ],
            ["fed_match", "fast_intervals"],
            absent=["p1.fast.start", "p2.fast.start"],
        ),
        scenario(
            "required-dose-change-withdraws",
            {
                **v,
                "events": [
                    {
                        "key": "d",
                        "type": "dose_change_required",
                        "at": "2026-01-10T10:00:00Z",
                    }
                ],
                "actual_doses": [{"key": "p1", "at": v["first"]}],
            },
            [
                e("p2.dose", "status", "cancelled"),
                e("dose.change.instructions", "category", "instruction"),
            ],
            ["dose_change"],
        ),
        scenario(
            "sae-does-not-automatically-withdraw",
            {
                **v,
                "events": [
                    {"key": "x", "type": "sae", "at": "2026-01-10T22:00:00+05:30"}
                ],
            },
            [
                e("p2.dose", "status", "planned"),
                e("report.x.initial", "latest", "2026-01-11T16:30:00.000Z"),
                e("report.x.investigator", "latest", "2026-01-24"),
                e("report.x.sponsor", "latest", "2026-01-24"),
                e("report.x.letter", "latest", "2026-01-25"),
                e("report.x.ec", "status", "pending"),
            ],
            ["safety_reporting", "safety_detail", "safety_letter", "ec_nondeath"],
            questions=["protocol.ec_nondeath"],
        ),
        scenario(
            "death-cancels-patient-contact-keeps-reporting",
            {
                **v,
                "events": [{"key": "x", "type": "death", "at": "2026-01-10T10:00:00Z"}],
                "actual_doses": [{"key": "p1", "at": v["first"]}],
            },
            [
                e("p2.dose", "status", "cancelled"),
                e("phone", "status", "cancelled"),
                e("report.x.ec", "latest", "2026-02-09"),
            ],
            ["ec_death", "withdrawal"],
        ),
        scenario(
            "sample-processing-two-independent-clocks",
            {
                **v,
                "sample_steps": [
                    {
                        "key": "p1.pk.1",
                        "at": "2026-01-01T10:07:00Z",
                        "centrifuge": "2026-01-01T10:40:00Z",
                        "volume": 4,
                        "discard": 0.5,
                    }
                ],
            },
            [
                e("sample.p1.pk.1.centrifuge", "latest", "2026-01-01T11:07:00.000Z"),
                e("sample.p1.pk.1.freezer", "latest", "2026-01-01T11:40:00.000Z"),
                e("sample.p1.pk.1.centrifuge", "details.duration_minutes", 10),
                e("blood.budget", "details.recorded_ml", 4.5),
            ],
            ["centrifuge", "freezer", "blood_budget"],
        ),
        scenario(
            "freezer-clock-needs-actual-centrifuge",
            {**v, "sample_steps": [{"key": "p1.pk.1", "at": "2026-01-01T10:07:00Z"}]},
            [e("sample.p1.pk.1.freezer", "status", "pending")],
            ["freezer"],
        ),
        scenario(
            "late-sample-retains-actual",
            {**v, "sample_steps": [{"key": "p1.pk.1", "at": "2026-01-01T10:08:00Z"}]},
            [
                e("p1.pk.1", "details.actual_at", "2026-01-01T10:08:00.000Z"),
                e("deviation.p1.pk.1", "details.violation", True),
            ],
            ["actual_records"],
        ),
        scenario(
            "shipment-needs-receipt-confirmation",
            v,
            [e("shipment.second", "status", "pending")],
            ["shipment"],
        ),
        scenario(
            "shipment-recorded-receipt",
            {**v, "aliquot1_received": "2026-02-01T10:00:00Z"},
            [e("shipment.second", "earliest", "2026-02-01T10:00:00.000Z")],
            ["shipment"],
        ),
        scenario(
            "clinical-orders-not-automatic",
            {
                **v,
                "clinical_orders": [
                    {
                        "key": "l1",
                        "kind": "lab_repeat",
                        "result": "abnormal-1",
                        "approved": True,
                        "at": "2026-01-01T11:00:00Z",
                    },
                    {
                        "key": "l2",
                        "kind": "lab_repeat",
                        "result": "abnormal-1",
                        "approved": True,
                        "at": "2026-01-01T12:00:00Z",
                    },
                    {"key": "v", "kind": "vital_repeat", "approved": False},
                    {
                        "key": "e",
                        "kind": "extra_ecg",
                        "approved": True,
                        "at": "2026-01-01T11:00:00Z",
                    },
                ],
            },
            [
                e("order.l1", "category", "instruction"),
                e("order.l1", "details.assessment", "lab_repeat"),
                e("order.l2", "status", "pending"),
                e("order.v", "status", "pending"),
                e("order.e", "details.assessment", "extra_ecg"),
            ],
            ["clinical_judgment", "lab_repeat", "extra_tests"],
        ),
        scenario(
            "reconstitution-and-combined-storage",
            {
                **v,
                "preparations": [
                    {
                        "key": "p1",
                        "injection_start": "2026-01-01T07:00:00Z",
                        "injection_end": "2026-01-01T07:01:00Z",
                        "wet_end": "2026-01-01T07:06:00Z",
                        "swirl_end": "2026-01-01T07:08:00Z",
                        "foam": True,
                        "foam_cleared": "2026-01-01T07:23:00Z",
                        "reconstituted": "2026-01-01T07:08:00Z",
                        "ambient": "2026-01-02T07:08:00Z",
                    }
                ],
            },
            [
                e("prep.p1.inject", "earliest", "2026-01-01T07:01:00.000Z"),
                e("prep.p1.wet", "earliest", "2026-01-01T07:06:00.000Z"),
                e("prep.p1.swirl", "earliest", "2026-01-01T07:08:00.000Z"),
                e("prep.p1.foam", "earliest", "2026-01-01T07:23:00.000Z"),
                e("prep.p1.fridge", "latest", "2026-01-02T07:08:00.000Z"),
                e("prep.p1.ambient", "latest", "2026-01-02T11:08:00.000Z"),
            ],
            ["reconstitution", "storage"],
        ),
        scenario(
            "analysis-disposition-does-not-stop-safety",
            {
                **v,
                "withdrawal_reason": "adverse_event",
                "missing_draws": [
                    {"key": "a", "period": 1, "index": 1},
                    {"key": "b", "period": 1, "index": 2},
                    {"key": "c", "period": 1, "index": 3},
                ],
            },
            [
                e("analysis.disposition", "details.assay", "safety_only"),
                e("analysis.p1", "details.excluded", True),
                e("p2.dose", "status", "planned"),
            ],
            ["analysis_disposition", "analysis_missing"],
        ),
        scenario(
            "nonconsecutive-missing-draws-not-automatic-exclusion",
            {
                **v,
                "withdrawal_reason": "personal",
                "missing_draws": [
                    {"key": "a", "period": 1, "index": 1},
                    {"key": "b", "period": 1, "index": 3},
                    {"key": "c", "period": 1, "index": 5},
                ],
            },
            [
                e("analysis.disposition", "details.assay", "do_not_assay"),
                e("analysis.p1", "details.excluded", False),
            ],
            ["analysis_disposition", "analysis_missing"],
        ),
    ]
    inputs += [
        history(
            "body_sizes",
            ["dose_formula"],
            {"height_cm": "number", "weight_kg": "number"},
            required=False,
        ),
        history(
            "prophylaxis_records",
            ["prophylaxis"],
            {"regimen": "string"},
            required=False,
        ),
    ]
    for item in inputs:
        if item["id"] == "meal_gap_minutes":
            item["label"] = (
                "Approved interval from meal FINISH to dose, in minutes; same in both periods"
            )
    cases += [
        scenario(
            "formula-calculation-without-prescribing",
            {**v, "body_sizes": [{"key": "p1", "height_cm": 160, "weight_kg": 60}]},
            [
                e("calculation.p1", "details.display_bsa_m2", "1.622063"),
                e("calculation.p1", "details.clinical_order_required", True),
            ],
            ["dose_formula"],
        ),
        scenario(
            "missing-discard-volume-is-not-zero",
            {
                **v,
                "sample_steps": [
                    {"key": "p1.pk.1", "at": "2026-01-01T10:05:00Z", "volume": 4}
                ],
            },
            [
                e("blood.budget", "details.recorded_ml", None),
                e("blood.budget", "details.known_components_ml", 4),
                e("blood.budget", "details.exceeded", None),
            ],
            ["blood_budget"],
        ),
        scenario(
            "known-blood-volume-over-limit-retained",
            {
                **v,
                "sample_steps": [
                    {
                        "key": "p1.pk.1",
                        "at": "2026-01-01T10:05:00Z",
                        "volume": 213,
                        "discard": 0,
                    }
                ],
            },
            [
                e("blood.budget", "details.recorded_ml", 213),
                e("blood.budget", "details.exceeded", True),
            ],
            ["blood_budget"],
        ),
        scenario(
            "pump-mismatch-keeps-facts",
            {
                **v,
                "actual_doses": [
                    {"key": "p1", "at": v["first"], "pump": "A"},
                    {"key": "p2", "at": v["second"], "pump": "B"},
                ],
            },
            [
                e("p2.pump", "details.matches", False),
                e("deviation.pump", "details.violation", True),
            ],
            ["pump"],
        ),
        scenario(
            "recorded-prophylaxis-mismatch",
            {
                **v,
                "prophylaxis_records": [
                    {"key": "p1", "regimen": "A"},
                    {"key": "p2", "regimen": "B"},
                ],
            },
            [e("prophylaxis.instructions", "details.matches", False)],
            ["prophylaxis"],
        ),
        scenario(
            "late-admission-recorded-without-moving",
            {**v, "checkins": [{"key": "p1", "at": "2026-01-01T00:00:00Z"}]},
            [
                e("record.p1.checkin", "at", "2026-01-01T00:00:00.000Z"),
                e("deviation.p1.checkin", "details.violation", True),
            ],
            ["checkin", "actual_records"],
        ),
    ]
    cases.append(
        scenario(
            "clinical-reference-and-unresolved-contraception",
            v,
            [
                e("clinical.references", "details.temperature.unit", "F"),
                e("clinical.references", "details.respiratory.high", 20),
                e("contraception.plan", "status", "pending"),
            ],
            ["clinical_references", "contraception_anchor"],
            questions=["protocol.contraception_anchor"],
        )
    )
    inputs.append(
        history(
            "event_reasons",
            ["withdrawal_document"],
            {"reason": "string"},
            required=False,
        )
    )
    cases += [
        scenario(
            "screening-and-pregnancy-assessment-catalog",
            v,
            [
                e("screen", "earliest", "2025-12-22"),
                e("screen.test.5", "label", "Serum pregnancy"),
                e("p1.checkin.test.4", "label", "Urine pregnancy"),
                e("p2.end.pregnancy", "category", "assessment"),
                e("restrictions", "details.medication_review_required", True),
                e("physical.instructions", "category", "instruction"),
            ],
            ["screen", "pregtests", "restrictions", "wellbeing"],
        ),
        scenario(
            "missing-periodI-eligibility",
            {k: x for k, x in v.items() if k != "p1_eligible"},
            [e("p1.dose", "status", "pending"), e("p2.dose", "status", "pending")],
            ["eligibility1"],
            questions=["p1_eligible"],
        ),
        scenario(
            "whole-study-termination",
            {
                **v,
                "events": [
                    {
                        "key": "t",
                        "type": "study_termination",
                        "at": "2026-01-10T10:00:00Z",
                    }
                ],
                "actual_doses": [{"key": "p1", "at": v["first"]}],
            },
            [
                e("study.termination", "category", "instruction"),
                e("p2.dose", "status", "cancelled"),
                e("event.t.reason", "status", "pending"),
            ],
            ["study_termination", "withdrawal_document"],
            questions=["event_reasons"],
        ),
        scenario(
            "withdrawal-reason-recorded",
            {
                **v,
                "events": [
                    {"key": "s", "type": "withdrawal", "at": "2026-01-10T10:00:00Z"}
                ],
                "actual_doses": [{"key": "p1", "at": v["first"]}],
                "event_reasons": [{"key": "s", "reason": "Participant decision"}],
            },
            [e("event.s.reason", "details.reason", "Participant decision")],
            ["withdrawal_document"],
        ),
    ]
    cases += [
        scenario(
            "safety-contact-and-received-dose-preparation-survive-stop",
            {
                **v,
                "events": [
                    {"key": "s", "type": "withdrawal", "at": "2026-01-01T10:10:00Z"}
                ],
                "actual_doses": [{"key": "p1", "at": v["first"]}],
            },
            [
                e("p1.pk.19", "status", "cancelled"),
                e("phone", "status", "planned"),
                e("ae.cutoff", "status", "planned"),
                e("p1.fast.end", "status", "planned"),
                e("p2.fast.start", "status", "cancelled"),
            ],
            ["withdrawal", "phone", "ae_cutoff", "fast_intervals"],
        ),
        scenario(
            "recorded-sample-is-not-erased-by-stop",
            {
                **v,
                "events": [
                    {"key": "s", "type": "withdrawal", "at": "2026-01-01T10:10:00Z"}
                ],
                "actual_doses": [{"key": "p1", "at": v["first"]}],
                "sample_steps": [{"key": "p1.pk.19", "at": "2026-01-03T10:01:00Z"}],
            },
            [
                e("record.sample.p1.pk.19", "at", "2026-01-03T10:01:00.000Z"),
                e("p1.pk.19", "status", "done"),
                e("deviation.afterstop.p1.pk.19", "details.violation", True),
            ],
            ["actual_records", "withdrawal"],
        ),
        scenario(
            "unapproved-plan-does-not-erase-recorded-fact",
            {
                **v,
                "p1_eligible": False,
                "sample_steps": [{"key": "p1.pk.1", "at": "2026-01-01T10:05:00Z"}],
            },
            [
                e("p1.pk.1", "status", "pending"),
                e("record.sample.p1.pk.1", "at", "2026-01-01T10:05:00.000Z"),
            ],
            ["actual_records", "eligibility1"],
        ),
    ]
    config["notes"] += [
        "Second pass reviewed all69page positions and visually inspected the schedule/lab/BSA tables. This is an identified-clause audit, not independent acceptance or proof of exhaustive semantic extraction.",
        "Actual end times, check-ins and sample processing clocks are retained separately from plans. Missing fact-dependent actions remain pending.",
        "Site reporting deadlines are represented from this historical protocol; nothing is sent and no claim about current regulatory law is made.",
        "PK estimation/ANOVA/SAP, sponsor IMP plan, laboratory SOPs and clinical judgment remain delegated instructions, not implemented analysis software.",
    ]
    config["oracle"][
        "basis"
    ] = "CRD09 second-pass review of all69page positions, schedule/table images and Sections4–18; source conflicts remain unanswered"
    config["review"] = {
        "pass": "deep1",
        "pages_examined": list(range(1, 70)),
        "table_images_examined": [64, 65, 68],
        "authority_answers_received": False,
        "status": "awaiting_source_clarification",
        "scope": "patient schedule plus explicitly separated site/lab workflow; analysis/governance represented as instructions",
    }
    return config
