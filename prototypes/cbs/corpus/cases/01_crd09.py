from case_support import req, inp, history, e, scenario, oracle

VISUAL = {
    2: "SPONSOR’S DECLARATIONS\nSPONSOR CONTACT DETAILS\n[Administrative signature/contact page visually reviewed by the assistant; full OCR transcription not provided.]"
}


def first_pass_definition():
    rules = [
        req(
            "screen",
            33,
            "not earlier than 10 days before first dosing",
            "Screen within ten days before the first dose",
            anchor="first dosing",
        ),
        req(
            "checkin",
            39,
            "check in on day 0 at least 12 hours",
            "Day 0 check-in at least 12 hours before each dose",
            extra=[(39, "prior to dosing")],
        ),
        req(
            "dose",
            39,
            "260 mg/m2 via IV infusion in 30",
            "Assigned T/R product, 260 mg/m2 over 30 minutes with a one-minute tolerance",
        ),
        req(
            "gap",
            39,
            "at least 21 days between two successive",
            "Doses must be at least 21 days apart",
        ),
        req(
            "pk",
            42,
            "A total of 20 blood samples will be collected during each period.",
            "Twenty PK samples in each of two periods",
        ),
        req(
            "pk_window",
            43,
            "within + 2 minutes",
            "Post-start samples through 48 hours allow two minutes late",
        ),
        req(
            "site",
            46,
            "around 0.25, 1.00, 24.00 and 48.00",
            "Infusion-site checks at 15 min, 1 h, 24 h, 48 h from infusion start",
        ),
        req(
            "vitals",
            46,
            "3 hour, 6 hour,",
            "Routine vital timepoints; pre-dose within one hour and post-dose tolerance per source",
        ),
        req(
            "half_vital",
            46,
            "0.5 hour (from completion of infusion)",
            "Clarify the first post-dose vital anchor and tolerance against Annexure I",
            state="DOUBT",
            timed=True,
            question="Page 46 says 0.5 h from infusion completion with 10-minute tolerance; Annexure I says 0.5 h post-dose and 30-minute tolerance. Which approved anchor/window applies?",
            extra=[(64, "Post‐dose Vitals will be measured within  30 minutes")],
        ),
        req(
            "assessments",
            46,
            "Hematology, Blood chemistry and Urinalysis",
            "Screening and end-of-study safety tests; hematology at each check-in and Period I checkout",
            extra=[(45, "Physical examination: At screening, check-in day")],
        ),
        req(
            "ecg2",
            46,
            "prior to check-in of period II",
            "Repeat ECG before Period II check-in",
        ),
        req(
            "pregtests",
            46,
            "check-in day in each period (urine)",
            "Serum pregnancy at screening/end, urine at both check-ins",
        ),
        req(
            "xray",
            46,
            "within 6 months of first dosing",
            "A recent chest X-ray may be reused; do not demand another if the recorded result is valid",
        ),
        req(
            "food",
            39,
            "same meal must be provided at the same time",
            "Fasting where feasible; otherwise same standard non-high-fat meal in both periods",
        ),
        req(
            "restrictions",
            45,
            "Exceptions are:",
            "Medication restrictions preserve listed exceptions and investigator decisions; grapefruit/pomelo and substance restrictions continue for their stated durations",
        ),
        req(
            "withdrawal",
            38,
            "If patient on her own, wishes to withdraw consent.",
            "Record an actual withdrawal decision; do not automate discretionary severe-reaction withdrawal",
        ),
        req(
            "early_assessments",
            39,
            "Any patient withdrawal",
            "Early-withdrawal assessment package is not specified here",
            state="DOUBT",
            question="Which assessments should a withdrawn participant receive? No complete early-termination package is specified.",
            extra=[(39, "Any patient withdrawal during the study")],
        ),
        req(
            "preg_follow",
            51,
            "pregnancy outcome until 8 weeks post-partum/termination of pregnancy",
            "Pregnancy follow-up conflicts with the following no-further-follow-up sentence",
            state="DOUBT",
            timed=True,
            question="For post-exposure pregnancy, reconcile the 8-week outcome follow-up and the following sentence that no further follow-up will be done.",
            extra=[(51, "further follow up will not be done")],
        ),
        req(
            "phone",
            64,
            "Patient will be followed telephonically 30 days after the last study drug administration",
            "Safety telephone contact thirty days after last study administration",
        ),
        req(
            "ae_cutoff",
            46,
            "or till next chemotherapy cycle whichever is earlier",
            "AE recording cutoff is independent of the day-30 phone call",
        ),
        req(
            "ae_ongoing",
            51,
            "regardless of whether the patient is still",
            "Existing AEs continue until resolution/outcome/stabilization/explanation after withdrawal or recording cutoff",
        ),
        req(
            "cannula",
            42,
            "within 15 minutes of infusion completion",
            "Remove the infusion cannula, not the sampling cannula, after infusion",
        ),
    ]
    inputs = [
        inp(
            "first",
            "instant",
            [
                "screen",
                "checkin",
                "dose",
                "gap",
                "pk",
                "pk_window",
                "site",
                "vitals",
                "assessments",
                "pregtests",
                "ecg2",
                "cannula",
            ],
        ),
        inp("second", "instant", ["gap"], required=False),
        inp(
            "screening",
            "date",
            ["screen", "assessments", "pregtests", "xray"],
            required=False,
        ),
        inp("sequence", "choice", ["dose"], options=["TR", "RT"]),
        inp("feeding", "choice", ["food"], options=["fasting", "fed"], required=False),
        inp("recent_xray", "date", ["xray"], required=False),
        inp("next_chemo", "instant", ["ae_cutoff"], required=False),
        history(
            "events",
            ["withdrawal", "preg_follow", "early_assessments"],
            {"type": "string", "at": "instant"},
        ),
        history(
            "actual_doses", ["phone", "ae_cutoff"], {"at": "instant"}, required=False
        ),
    ]
    v = {
        "first": "2026-01-01T10:00:00Z",
        "second": "2026-01-22T10:00:00Z",
        "screening": "2025-12-26",
        "sequence": "TR",
        "feeding": "fasting",
        "events": [],
        "actual_doses": [],
    }
    covers = [r["id"] for r in rules]
    cases = [
        scenario(
            "normal-two-periods",
            v,
            [
                e("p1.dose", "details.product", "T"),
                e("p2.dose", "details.product", "R"),
                e("p1.dose", "details.mg_per_m2", 260),
                e("p1.pk.19", "at", "2026-01-03T10:00:00.000Z"),
                e("p2.pk.19", "at", "2026-01-24T10:00:00.000Z"),
                e("p1.pk.1", "latest", "2026-01-01T10:07:00.000Z"),
                e("p1.site.0", "at", "2026-01-01T10:15:00.000Z"),
                e("p1.checkin", "latest", "2025-12-31T22:00:00.000Z"),
                e("p1.vital.half", "status", "pending"),
                e("p1.cannula", "earliest", "2026-01-01T10:29:00.000Z"),
                e("p1.cannula", "latest", "2026-01-01T10:46:00.000Z"),
                e("phone", "at", "2026-02-21T10:00:00.000Z"),
                e("p2.end.labs", "category", "assessment"),
            ],
            covers,
            questions=[
                "protocol.half_vital",
                "protocol.preg_follow",
                "protocol.early_assessments",
            ],
            counts=[("p1.pk.", 20), ("p2.pk.", 20)],
        ),
        scenario(
            "reverse-sequence-fed",
            {**v, "sequence": "RT", "feeding": "fed", "recent_xray": "2025-09-01"},
            [
                e("p1.dose", "details.product", "R"),
                e("p2.dose", "details.product", "T"),
                e("p1.food", "details.mode", "fed"),
                e("screen.xray", "details.reused", True),
            ],
            covers,
        ),
        scenario(
            "withdraw-after-first",
            {
                **v,
                "events": [
                    {"key": "stop", "type": "withdrawal", "at": "2026-01-10T10:00:00Z"}
                ],
                "actual_doses": [{"key": "p1", "at": "2026-01-01T10:00:00Z"}],
            },
            [
                e("p2.dose", "status", "cancelled"),
                e("phone", "at", "2026-01-31T10:00:00.000Z"),
                e("early_assessments", "status", "pending"),
            ],
            covers,
            absent=["p2.pk.1"],
        ),
        scenario(
            "withdraw-missing-actual",
            {
                **v,
                "events": [
                    {"key": "stop", "type": "withdrawal", "at": "2026-01-10T10:00:00Z"}
                ],
            },
            [e("phone", "status", "pending")],
            covers,
            questions=["actual_doses"],
        ),
        scenario(
            "chemotherapy-before-phone",
            {**v, "next_chemo": "2026-01-25T10:00:00Z"},
            [
                e("ae.cutoff", "at", "2026-01-25T10:00:00.000Z"),
                e("phone", "at", "2026-02-21T10:00:00.000Z"),
                e("ae.ongoing", "category", "instruction"),
            ],
            covers,
        ),
        scenario(
            "pregnancy-conflict",
            {
                **v,
                "events": [
                    {"key": "preg", "type": "pregnancy", "at": "2026-01-10T10:00:00Z"}
                ],
                "actual_doses": [{"key": "p1", "at": "2026-01-01T10:00:00Z"}],
            },
            [
                e("p2.dose", "status", "cancelled"),
                e("pregnancy.followup", "status", "pending"),
                e("phone", "status", "pending"),
            ],
            covers,
        ),
        scenario(
            "second-date-unselected",
            {k: value for k, value in v.items() if k != "second"},
            [
                e("p2.dose", "status", "pending"),
                e("p1.pk.19", "at", "2026-01-03T10:00:00.000Z"),
                e("phone", "status", "pending"),
            ],
            covers,
            questions=["second"],
        ),
    ]
    return {
        "requirements": rules,
        "inputs": inputs,
        "oracle": oracle(
            cases,
            "CRD/09 PDF pp.33,38–46,51,64; source-based expected dates and counts authored separately from the CBS program",
        ),
        "rejections": [
            {"id": "gap-too-short", "input": {**v, "second": "2026-01-21T10:00:00Z"}},
            {"id": "screen-too-early", "input": {**v, "screening": "2025-12-20"}},
        ],
        "notes": [
            "The first-vital and pregnancy-source conflicts remain open; early-withdrawal assessments are not invented.",
            "Normal follow-up uses a visibly labelled planned-last-dose projection; withdrawal requires actual administration history.",
            "This is a schedule-focused, assistant-authored representation test, not an independent full-protocol clinical certification.",
        ],
    }


def definition():
    from crd09_review import deepen

    return deepen(first_pass_definition())
