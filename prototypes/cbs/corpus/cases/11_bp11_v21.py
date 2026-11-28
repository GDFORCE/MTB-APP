from case_support import req, inp, history, e, scenario, oracle


def definition():
    rules = [
        req(
            "version",
            1,
            "Version 2.1 Final",
            "Keep India Version2.1 distinct from Version2.0",
        ),
        req(
            "india_cap",
            31,
            "more than 300 (50%)",
            "India enrollment cap revised to300; no schedule change inferred",
        ),
        req(
            "grid",
            49,
            "Schedule of Assessments",
            "Visits: screening, diary, Weeks 0,2,4,8,12,16,20,24,32,40; windows follow Table 3",
        ),
        req(
            "dose",
            42,
            "a total of 6 doses",
            "Six dosing administrations, each with two injections, not twelve dosing visits",
        ),
        req(
            "rerand",
            43,
            "All continuing patients at Week 12 will be rerandomized",
            "Record authorized rerandomization before Week 12 dosing, including original BP11 patients",
        ),
        req(
            "stop",
            38,
            "before rerandomization at Week 12",
            "Treatment stop preserves safety/immunogenicity; efficacy continues through Week 12 if stopped before rerandomization",
        ),
        req(
            "study_stop",
            39,
            "Once a patient is withdrawn from the study",
            "Study withdrawal is distinct from treatment discontinuation",
        ),
        req(
            "early_date",
            56,
            "4 weeks after the last study drug administration",
            "If early-termination workflow applies, its target is four weeks after actual last dose with seven-day tolerance",
        ),
        req(
            "early_scope",
            56,
            "in case of early termination",
            "Clarify coexistence/replacement of early EOS and remaining follow-up",
            state="DOUBT",
            question="How does four-weeks-after-last-dose early EOS coexist with safety follow-up through scheduled EOS?",
            extra=[(38, "safety and immunogenicity to the EOS visit")],
        ),
        req(
            "late_eos",
            34,
            "20 weeks after last dose of study drug",
            "Nominal Week 40 and twenty weeks after an actual delayed last dose can disagree",
            state="DOUBT",
            question="If the final dose is late, is EOS fixed at Week 40 or twenty weeks after actual last administration?",
        ),
        req(
            "diary",
            50,
            "Day -7",
            "Resolve the negative-day/Day-0 convention and diary endpoint",
            state="DOUBT",
            question="Confirm seven prebaseline days versus table Day -7 through Day 0, and the exact endpoint for twice-daily entries.",
            extra=[(52, "From 7 days before the Baseline visit")],
        ),
        req(
            "table_tests",
            49,
            "Physical examination",
            "Assessment presence follows all marked Table 3 visit columns, not every visit",
        ),
        req(
            "exam",
            50,
            "An abbreviated, symptom-driven physical examination",
            "Post-screening physical examination remains investigator-indicated",
            state="JUDGMENT",
        ),
        req(
            "weight",
            59,
            "Body weight (without shoes) will be recorded whenever vital signs",
            "Weight narrative and table markings differ",
            state="DOUBT",
            question="Should weight be added at Week 2, Week 24 and Week 40, where the narrative and table markings differ?",
        ),
        req(
            "pregtests",
            50,
            "All females of childbearing potential",
            "Serum at screening and urine at later marked visits only for FOCBP",
        ),
        req(
            "stool",
            50,
            "eosinophil count >2",
            "Stool test requires parasite risk AND eosinophils strictly greater than twice ULN",
        ),
        req(
            "covid",
            50,
            "if required, according to local regulations",
            "Conditional COVID footnote conflicts with the screening bullet",
            state="DOUBT",
            question="Reconcile conditional local-rule/investigator COVID testing with the unqualified screening bullet.",
            extra=[(52, "A COVID-19 test will be performed.")],
        ),
        req(
            "coag",
            50,
            "Screening, Week 12, and Week 24",
            "Coagulation is not attached to every hematology visit",
        ),
        req(
            "clock",
            50,
            "before planned dosing (within 2 hours)",
            "Predose PK/PD uses the planned administration clock; observation uses actual administration plus at least sixty minutes",
            extra=[(42, "at least 60 minutes after")],
        ),
        req(
            "nondose_pk",
            50,
            "PK and PD samples will be collected before planned dosing",
            "PK/PD remains scheduled at Weeks 24/40 without inventing a dose",
            state="DOUBT",
            question="What clock applies to marked Week 24/40 PK/PD when neither visit has a study dose?",
        ),
        req(
            "order",
            51,
            "patient-reported outcomes",
            "Patient-reported outcomes first; vital signs/ECG before blood; routine assessments before dosing",
        ),
        req(
            "pregnancy",
            40,
            "must not receive any further doses",
            "Pregnancy stops study treatment while safety and pregnancy outcome follow-up continue",
        ),
        req(
            "blinding",
            43,
            "assignment and dose level throughout",
            "Do not expose assigned product or dose level in the schedule",
        ),
    ]
    inputs = [
        inp("baseline", "date", ["grid", "dose", "table_tests", "coag"]),
        inp("screening", "date", ["grid", "table_tests"], required=False),
        inp("wocbp", "boolean", ["pregtests"]),
        inp("parasite_risk", "boolean", ["stool"], required=False),
        inp("eosinophils_uln", "number", ["stool"], required=False, minimum=0),
        inp("rerandomized", "boolean", ["rerand"], required=False),
        history(
            "events",
            ["stop", "study_stop", "pregnancy", "early_date"],
            {"type": "string", "date": "date"},
        ),
        history(
            "actual_doses", ["early_date", "late_eos"], {"date": "date"}, required=False
        ),
        history(
            "dose_times",
            ["clock"],
            {"planned": "instant", "actual": "instant"},
            required=False,
        ),
    ]
    v = {
        "baseline": "2026-01-01",
        "screening": "2025-12-10",
        "wocbp": True,
        "parasite_risk": True,
        "eosinophils_uln": 2.1,
        "rerandomized": True,
        "events": [],
        "actual_doses": [],
        "dose_times": [
            {
                "key": "w4",
                "planned": "2026-01-29T10:00:00Z",
                "actual": "2026-01-29T10:10:00Z",
            }
        ],
    }
    allr = [r["id"] for r in rules]
    cases = [
        scenario(
            "routine-grid-and-conditional-tests",
            v,
            [
                e("version", "details.version", "2.1"),
                e("india.cap", "details.limit", 300),
                e("visit.w2", "date", "2026-01-15"),
                e("visit.w4", "earliest", "2026-01-26"),
                e("visit.w4", "latest", "2026-02-01"),
                e("visit.w16", "earliest", "2026-04-18"),
                e("visit.w32", "date", "2026-08-13"),
                e("visit.w32", "details.modality", "phone"),
                e("visit.w40", "date", "2026-10-08"),
                e("screen.stool", "category", "assessment"),
                e("screen.pregnancy", "details.method", "serum"),
                e("preg.w24", "details.method", "urine"),
                e("clock.w4", "earliest", "2026-01-29T08:00:00.000Z"),
                e("clock.w4", "latest", "2026-01-29T10:00:00.000Z"),
                e("observe.w4", "earliest", "2026-01-29T11:10:00.000Z"),
                e("dose.w0", "details.injections", 2),
                e("clock.w24", "status", "pending"),
            ],
            allr,
            absent=[
                "dose.w2",
                "dose.w24",
                "dose.w32",
                "dose.w40",
                "labs.w8",
                "labs.w20",
                "coag.w4",
                "preg.w40",
                "ecg.w32",
            ],
            questions=[
                "protocol.early_scope",
                "protocol.late_eos",
                "protocol.diary",
                "protocol.weight",
                "protocol.covid",
                "protocol.nondose_pk",
            ],
            counts=[("dose.", 6)],
        ),
        scenario(
            "risk-boundary-no-stool",
            {**v, "wocbp": False, "eosinophils_uln": 2},
            [e("visit.w0", "date", "2026-01-01")],
            allr,
            absent=["screen.stool", "screen.pregnancy", "preg.w4"],
        ),
        scenario(
            "missing-stool-fact",
            {k: x for k, x in v.items() if k != "eosinophils_uln"},
            [e("screen.stool", "status", "pending")],
            allr,
            questions=["eosinophils_uln"],
        ),
        scenario(
            "stop-before-week12",
            {
                **v,
                "events": [
                    {"key": "s", "type": "treatment_stop", "date": "2026-02-10"}
                ],
                "actual_doses": [
                    {"key": "w0", "date": "2026-01-01"},
                    {"key": "w4", "date": "2026-01-29"},
                ],
            },
            [
                e("dose.w8", "status", "cancelled"),
                e("visit.w16", "date", "2026-04-23"),
                e("early.candidate", "date", "2026-02-26"),
                e("early.candidate", "earliest", "2026-02-19"),
                e("early.visit", "status", "pending"),
                e("diary.w12", "category", "assessment"),
            ],
            allr,
            absent=["dlqi.w16", "diary.w16"],
        ),
        scenario(
            "stop-after-week12",
            {
                **v,
                "events": [
                    {"key": "s", "type": "treatment_stop", "date": "2026-04-01"}
                ],
                "actual_doses": [{"key": "w12", "date": "2026-03-26"}],
            },
            [
                e("dlqi.w16", "category", "assessment"),
                e("dose.w16", "status", "cancelled"),
            ],
            allr,
        ),
        scenario(
            "late-last-dose-conflict",
            {**v, "actual_doses": [{"key": "w20", "date": "2026-05-24"}]},
            [
                e("visit.w40", "status", "pending"),
                e("eos.bases", "details.fixed", "2026-10-08"),
                e("eos.bases", "details.actual_based", "2026-10-11"),
            ],
            allr,
        ),
        scenario(
            "rerandomization-not-known",
            {k: x for k, x in v.items() if k != "rerandomized"},
            [e("dose.w12", "status", "pending"), e("dose.w0", "status", "planned")],
            allr,
            questions=["rerandomized"],
        ),
        scenario(
            "pregnancy-keeps-safety",
            {**v, "events": [{"key": "p", "type": "pregnancy", "date": "2026-02-10"}]},
            [
                e("dose.w8", "status", "cancelled"),
                e("visit.w24", "date", "2026-06-18"),
                e("pregnancy.followup", "category", "instruction"),
            ],
            allr,
        ),
    ]
    return {
        "requirements": rules,
        "inputs": inputs,
        "oracle": oracle(
            cases,
            "Version 2.1: visually reviewed Table 3 pp.49–50 and procedure/withdrawal sections pp.31–60",
        ),
        "notes": [
            "Product and dose-level assignments are deliberately not exposed in these schedule outputs.",
            "The baseline/positive-week calendar is tested separately from unresolved negative-day labels.",
            "Scoring algorithms and full-document source completeness are not certified by these schedule-focused tests.",
        ],
    }
