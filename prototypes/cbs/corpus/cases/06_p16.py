from case_support import req, inp, history, e, scenario, oracle

VISUAL = {
    4: "Signatures: prepared and reviewed by sponsor personnel. [Assistant visual administrative-page review; no full OCR.]",
    5: "Approved by sponsor Vice-President, Discovery and Clinical Development. [Assistant visual administrative-page review; no schedule text.]",
}


def definition():
    r = [
        req(
            "grid",
            34,
            "2 weeks ± 2 days after randomization",
            "Visits at Weeks 2,4,8,12,13 and37 measured from randomization",
        ),
        req(
            "scope",
            53,
            "not be less than 5 days",
            "Endoscopy 5–7 days before randomization",
        ),
        req(
            "scope_type",
            54,
            "colonoscopy has not been performed in past 1 year",
            "Colonoscopy instead of sigmoidoscopy if no qualifying colonoscopy in prior year",
        ),
        req(
            "fast",
            55,
            "in fasting state next day",
            "Non-fasting labs move to the next day while other visit work stays",
        ),
        req(
            "stool",
            55,
            "morning of next visit day",
            "Container supplied at prior visit; first morning stool on next visit",
        ),
        req(
            "dose",
            62,
            "breakfast shall be allowed after 2 hours",
            "Twice-daily treatment with meal restrictions; evening preferably12 hours later, no forced clock",
        ),
        req(
            "dispense",
            36,
            "no IP will be dispensed during this visit",
            "No dispensing at EOT",
        ),
        req(
            "close",
            58,
            "next available date",
            "Extension closure needs actual next available appointment; last subject has no extension",
        ),
        req(
            "phone",
            34,
            "contacted telephonically",
            "Telephone alternative at extension endpoint",
        ),
        req(
            "early",
            60,
            "at least 4 weeks",
            "Early withdrawal assessment package depends on completed treatment duration",
        ),
        req(
            "unscheduled",
            58,
            "related to UC during treatment period",
            "Unscheduled UC visit always has partial Mayo; diary evaluation only during treatment",
        ),
        req(
            "follow_anchor",
            57,
            "24 weeks after completing Visit 7",
            "Delayed V7 creates a possible difference from the randomization-based Week37 grid",
            state="DOUBT",
            question="If V7 moves, does V8 retain Week37 from randomization or shift to 24 weeks after actual V7?",
            extra=[(34, "37 weeks ± 7 days after randomization")],
        ),
        req(
            "ae",
            34,
            "resolution /stabilization",
            "Ongoing AEs remain followed beyond routine follow-up",
        ),
    ]
    ids = [x["id"] for x in r]
    inputs = [
        inp("randomized", "date", ["grid", "scope"]),
        inp("endoscopy", "date", ["scope"], required=False),
        inp("recent_colonoscopy", "boolean", ["scope_type"]),
        inp("fasted_w4", "boolean", ["fast"]),
        inp("last_subject", "boolean", ["close"]),
        inp("closure", "date", ["close"], required=False),
        inp("closure_appointment", "date", ["close"], required=False),
        inp("remote", "boolean", ["phone"]),
        inp("withdrawn", "date", ["early"], required=False),
        inp(
            "completed_days",
            "number",
            ["early"],
            required=False,
            minimum=0,
            integer=True,
        ),
        history(
            "visits",
            ["unscheduled"],
            {"date": "date", "uc": "boolean", "on_treatment": "boolean"},
        ),
        inp("ongoing_ae", "boolean", ["ae"]),
    ]
    v = {
        "randomized": "2026-01-01",
        "endoscopy": "2025-12-26",
        "recent_colonoscopy": True,
        "fasted_w4": True,
        "last_subject": False,
        "remote": False,
        "visits": [],
        "ongoing_ae": False,
    }
    cases = [
        scenario(
            "normal",
            v,
            [
                e("w2", "date", "2026-01-15"),
                e("w12", "latest", "2026-03-28"),
                e("w13", "earliest", "2026-04-02"),
                e("w13", "latest", "2026-04-05"),
                e("w37", "date", "2026-09-17"),
                e("w4.labs", "date", "2026-01-29"),
                e("screen.scope", "details.kind", "sigmoidoscopy"),
            ],
            ids,
            absent=["w12.dispense"],
            questions=["protocol.follow_anchor"],
        ),
        scenario(
            "not-fasted-and-no-recent-scope",
            {**v, "fasted_w4": False, "recent_colonoscopy": False},
            [
                e("w4.labs", "date", "2026-01-30"),
                e("w4", "date", "2026-01-29"),
                e("screen.scope", "details.kind", "colonoscopy"),
            ],
            ids,
        ),
        scenario(
            "last-subject",
            {**v, "last_subject": True},
            [e("w13", "date", "2026-04-02")],
            ids,
            absent=["w37"],
        ),
        scenario(
            "study-closure-needs-real-appointment",
            {**v, "closure": "2026-06-01"},
            [
                e("w37", "status", "cancelled"),
                e("extension.close", "status", "pending"),
            ],
            ids,
            questions=["closure_appointment"],
        ),
        scenario(
            "study-closure",
            {
                **v,
                "closure": "2026-06-01",
                "closure_appointment": "2026-06-03",
                "remote": True,
            },
            [
                e("extension.close", "date", "2026-06-03"),
                e("extension.close", "details.mode", "telephone"),
            ],
            ids,
        ),
        scenario(
            "early-before-four-weeks",
            {**v, "withdrawn": "2026-01-20", "completed_days": 19, "ongoing_ae": True},
            [
                e("early", "details.package", "V7 plus partial Mayo and IBDQ"),
                e("w4", "status", "cancelled"),
                e("ae.follow", "category", "instruction"),
            ],
            ids,
        ),
        scenario(
            "early-four-weeks-boundary",
            {**v, "withdrawn": "2026-01-29", "completed_days": 28},
            [
                e(
                    "early",
                    "details.package",
                    "V6 including sigmoidoscopy/biopsy if feasible",
                )
            ],
            ids,
        ),
        scenario(
            "uc-after-treatment",
            {
                **v,
                "visits": [
                    {
                        "key": "u",
                        "date": "2026-05-01",
                        "uc": True,
                        "on_treatment": False,
                    }
                ],
            },
            [e("unscheduled.u.mayo", "category", "assessment")],
            ids,
            absent=["unscheduled.u.diary"],
        ),
    ]
    return {
        "requirements": r,
        "inputs": inputs,
        "oracle": oracle(
            cases,
            "P16 Sections6,9.4,10,11.1; source-dependent branches and boundary days",
        ),
        "rejections": [
            {"id": "scope-too-close", "input": {**v, "endoscopy": "2025-12-28"}}
        ],
        "notes": [
            "Full table coverage and individual Mayo-score calculation remain unverified. Evening timing is a preference, not an obligatory twelve-hour constraint."
        ],
    }
