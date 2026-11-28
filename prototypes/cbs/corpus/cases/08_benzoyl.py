from case_support import req, inp, history, e, scenario, oracle


def definition():
    r = [
        req(
            "visits",
            46,
            "Day 28 ± 4 days from the date of Visit 1",
            "All three follow-ups retain baseline anchor",
            extra=[
                (47, "Day 56 ± 4 days from the date of Visit 1"),
                (48, "Day 70 ± 4 days from the date of Visit 1"),
            ],
        ),
        req(
            "assess",
            48,
            "Lesion count",
            "Lesions,IGA,local irritation,AEs,conmeds,compliance at follow-up",
        ),
        req(
            "preg",
            46,
            "female subjects of childbearing potential",
            "Pregnancy test conditional on participant status",
        ),
        req(
            "return",
            47,
            "A new subject diary card",
            "Collect/replace supplies at interim visits; collect only at final",
        ),
        req(
            "unscheduled",
            49,
            "exception of the collection",
            "Continuing unscheduled visit retains supplies; early discontinuation collects",
        ),
        req(
            "miss",
            50,
            "misses more than 1 scheduled visit",
            "Two missed scheduled visits trigger discontinuation even if not consecutive",
        ),
        req(
            "early",
            50,
            "procedures scheduled for Visit 4",
            "Discontinuation gets final-visit assessment package; actual appointment required",
        ),
        req(
            "apply",
            54,
            "minimum 5 hour gap",
            "Morning/evening applications ≥5h apart;10min after washing; no washing4h after",
        ),
        req(
            "home",
            46,
            "container will not be opened at the study center",
            "First application at home; keep blind",
        ),
        req(
            "miss_dose",
            54,
            "before or by afternoon of the same day",
            "Missed morning application can be made by afternoon; not a doubled next-day application",
        ),
        req(
            "ae",
            50,
            "resolved/ become clinically insignificant",
            "Ongoing AE follow-up after discontinuation",
        ),
    ]
    ids = [x["id"] for x in r]
    inputs = [
        inp("baseline", "date", ["visits"]),
        inp("wocbp", "boolean", ["preg"]),
        history("attendance", ["miss"], {"date": "date", "status": "string"}),
        history(
            "unscheduled", ["unscheduled"], {"date": "date", "discontinued": "boolean"}
        ),
        inp("early_actual", "date", ["early"], required=False),
        inp("morning", "instant", ["apply"], required=False),
        inp("evening", "instant", ["apply"], required=False),
        inp("ongoing_ae", "boolean", ["ae"]),
    ]
    v = {
        "baseline": "2026-01-01",
        "wocbp": True,
        "attendance": [],
        "unscheduled": [],
        "ongoing_ae": False,
        "morning": "2026-01-01T08:00:00+05:30",
        "evening": "2026-01-01T18:00:00+05:30",
    }
    cases = [
        scenario(
            "normal",
            v,
            [
                e("v2", "date", "2026-01-29"),
                e("v3", "date", "2026-02-26"),
                e("v4", "date", "2026-03-12"),
                e("v4", "earliest", "2026-03-08"),
                e("v2.preg", "category", "assessment"),
                e("v2.dispense", "category", "task"),
                e("apply.earliest_evening", "at", "2026-01-01T07:30:00.000Z"),
            ],
            ids,
            absent=["v4.dispense"],
        ),
        scenario(
            "late-visit-does-not-rebase",
            {
                **v,
                "attendance": [{"key": "v2", "date": "2026-02-02", "status": "done"}],
            },
            [e("v3", "date", "2026-02-26")],
            ids,
        ),
        scenario(
            "no-pregnancy-assessment",
            {**v, "wocbp": False},
            [e("v4", "date", "2026-03-12")],
            ids,
            absent=["v2.preg", "v3.preg", "v4.preg"],
        ),
        scenario(
            "one-miss",
            {
                **v,
                "attendance": [{"key": "v2", "date": "2026-02-03", "status": "missed"}],
            },
            [e("v3", "status", "planned")],
            ids,
            absent=["early"],
        ),
        scenario(
            "two-nonconsecutive-misses",
            {
                **v,
                "attendance": [
                    {"key": "v2", "date": "2026-02-03", "status": "missed"},
                    {"key": "v3", "date": "2026-03-01", "status": "done"},
                    {"key": "v4", "date": "2026-03-17", "status": "missed"},
                ],
            },
            [e("early", "status", "pending")],
            ids,
            questions=["early_actual"],
        ),
        scenario(
            "continuing-unscheduled",
            {
                **v,
                "unscheduled": [
                    {"key": "u", "date": "2026-01-12", "discontinued": False}
                ],
            },
            [
                e(
                    "u.u.assess",
                    "details.package",
                    "V4 assessments except product/diary collection",
                )
            ],
            ids,
            absent=["u.u.collect"],
        ),
        scenario(
            "early-unscheduled",
            {
                **v,
                "unscheduled": [
                    {"key": "u", "date": "2026-01-12", "discontinued": True}
                ],
                "early_actual": "2026-01-12",
                "ongoing_ae": True,
            },
            [
                e("v2", "status", "cancelled"),
                e("u.u.collect", "category", "task"),
                e("early", "date", "2026-01-12"),
                e("ae.follow", "category", "instruction"),
            ],
            ids,
        ),
        scenario(
            "short-application-gap",
            {**v, "evening": "2026-01-01T12:59:00+05:30"},
            [e("apply.warning", "details.violation", True)],
            ids,
        ),
    ]
    return {
        "requirements": r,
        "inputs": inputs,
        "oracle": oracle(
            cases,
            "NCS-CT-006-AL-BENZ Sections14–16; baseline anchor, miss count, supplies and application gap",
        ),
        "notes": [
            "No arbitrary clock cutoff invented for afternoon/night missed-dose advice. Missed status is entered fact, not inferred from a date alone."
        ],
    }
