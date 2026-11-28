from case_support import req, inp, e, scenario, oracle


def definition():
    r = [
        req(
            "consent",
            18,
            "prior to randomization and study-specific procedure",
            "Consent and baseline precede surgery",
        ),
        req(
            "postop",
            18,
            "on postoperative day 1 and 2",
            "CKMB on postoperative Days 1 and 2",
        ),
        req(
            "follow",
            18,
            "Day 30, 6 months, and 1-5 years",
            "Postoperative follow-up uses days and calendar months",
        ),
        req(
            "mode",
            18,
            "may be conducted by telephone",
            "Clinic visits may become telephone visits when attendance is not possible",
        ),
        req(
            "common",
            19,
            "until the common end date",
            "Yearly follow-up continues to a site-supplied common end date; never assume five years for every patient",
        ),
        req(
            "tests",
            18,
            "must complete all tests for subsequent visits",
            "Optional battery chosen before randomization becomes obligatory subsequently",
        ),
        req(
            "creatinine",
            18,
            "1 year and 5 year/final",
            "Creatinine at one year and final follow-up",
        ),
        req(
            "duration",
            14,
            "minimum of 4 years and a maximum of 6 years",
            "Duration range conflicts with table example of three to seven years",
            state="DOUBT",
            question="Confirm the common study end date and resolve the 4–6 versus 3–7-year duration descriptions.",
            extra=[(19, "period of 7 years")],
        ),
    ]
    ids = [x["id"] for x in r]
    inputs = [
        inp("surgery", "date", ["postop", "follow"]),
        inp("end", "date", ["common"], scope="site", required=False),
        inp("discharge", "date", ["tests"], required=False),
        inp("battery", "boolean", ["tests"]),
        inp("remote", "boolean", ["mode"]),
    ]
    v = {
        "surgery": "2024-08-31",
        "end": "2030-03-01",
        "discharge": "2024-09-05",
        "battery": True,
        "remote": False,
    }
    cases = [
        scenario(
            "calendar-and-common-end",
            v,
            [
                e("d1", "date", "2024-09-01"),
                e("d2", "date", "2024-09-02"),
                e("d30", "date", "2024-09-30"),
                e("m6", "date", "2025-02-28"),
                e("y1", "date", "2025-08-31"),
                e("final", "date", "2030-03-01"),
                e("y5", "details.mode", "telephone"),
                e("final.battery", "category", "assessment"),
            ],
            ids,
            absent=["y6"],
            questions=["protocol.duration"],
        ),
        scenario(
            "remote-and-no-battery",
            {**v, "remote": True, "battery": False},
            [e("d30", "details.mode", "telephone")],
            ids,
            absent=["final.battery", "d30.battery"],
        ),
        scenario(
            "missing-common-end",
            {k: x for k, x in v.items() if k != "end"},
            [e("final", "status", "pending")],
            ids,
            questions=["end"],
        ),
        scenario(
            "leap-anniversary",
            {**v, "surgery": "2024-02-29", "end": "2027-02-28"},
            [e("y1", "date", "2025-02-28"), e("final", "date", "2027-02-28")],
            ids,
            absent=["y3", "y4", "y5"],
        ),
    ]
    return {
        "requirements": r,
        "inputs": inputs,
        "oracle": oracle(
            cases,
            "CORONARY Sections 3 and 5.2/5.3; calendar arithmetic and common closure reviewed",
        ),
        "notes": [
            "No unstated visit window invented. Final coincident with an anniversary is emitted once. Table-specific additional ECG scope is outside this subset."
        ],
    }
