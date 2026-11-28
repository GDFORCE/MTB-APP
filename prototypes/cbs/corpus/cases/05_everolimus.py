from case_support import req, inp, history, e, scenario, oracle


def definition():
    r = [
        req(
            "screen",
            38,
            "screening period of 21 days",
            "Consent and screening within 21 days; Day 0 allowed",
        ),
        req(
            "daily",
            60,
            "Day 1 to Day 14 in period-I and Day 15",
            "Daily treatment for 28 days with sequence crossover and no extra washout",
        ),
        req(
            "home",
            40,
            "Day 6 (± 1 Day)",
            "Return visits Day 6 and 20 with one-day windows",
            extra=[(42, "Day 20 (± 1 Day)")],
        ),
        req(
            "housing",
            40,
            "On Day 11",
            "Housing starts Day 11 and Day 25",
            extra=[(42, "On day 25")],
        ),
        req(
            "pre",
            50,
            "within 5 minutes prior to dosing",
            "Predose draws on eight specified days",
        ),
        req(
            "pk",
            50,
            "0.17, 0.25, 0.50",
            "Eighteen postdose samples on Days 14 and 28; decimal hours preserved",
        ),
        req(
            "tol",
            42,
            "within + 3 minutes",
            "Ordinary postdose windows are asymmetric +3 minutes",
        ),
        req(
            "last",
            40,
            "within 10 minutes prior to dosing on day 15",
            "Day-14 24-hour sample must precede crossover dosing",
        ),
        req(
            "last_window",
            50,
            "within 10 minutes of the nominal",
            "Last sample tolerance conflicts with universal +3 minutes",
            state="DOUBT",
            question="For the 24-hour samples, which tolerance governs: +3 minutes, within 10 minutes nominal, or the pre-next-dose limit?",
        ),
        req(
            "fast",
            60,
            "fasting of at least 10.00 hours",
            "Days 14 and 28 overnight fast and one-hour water restriction",
            extra=[(42, "4.00 hours")],
        ),
        req(
            "vitals",
            52,
            "1.00, 3.00 hrs post dose",
            "Additional vitals at one and three hours ±30 minutes",
        ),
        req(
            "eos",
            42,
            "after the last sample is collected on day 29",
            "EOS after final Day-29 blood collection",
        ),
        req(
            "withdraw",
            48,
            "End of study procedure will be performed",
            "Actual withdrawal ends subsequent doses and requires early EOS",
        ),
        req(
            "vomit",
            48,
            "4 hours on Day 14 & Day 28",
            "Vomiting at or before four hours on intensive days triggers withdrawal",
        ),
    ]
    ids = [x["id"] for x in r]
    inputs = [
        inp("day1", "date", ["daily", "home", "housing"]),
        inp("sequence", "choice", ["daily"], options=["TR", "RT"]),
        history("doses", ["pre", "pk", "last", "fast", "vitals"], {"at": "instant"}),
        history(
            "events",
            ["withdraw", "vomit"],
            {"type": "string", "at": "instant", "day": "number", "minutes": "number"},
        ),
    ]
    v = {
        "day1": "2026-01-01",
        "sequence": "TR",
        "doses": [
            {"key": "14", "at": "2026-01-14T08:00:00+05:30"},
            {"key": "15", "at": "2026-01-15T08:00:00+05:30"},
            {"key": "28", "at": "2026-01-28T08:00:00+05:30"},
        ],
        "events": [],
    }
    cases = [
        scenario(
            "crossover-and-intensive-pk",
            v,
            [
                e("dose.14", "details.product", "T"),
                e("dose.15", "details.product", "R"),
                e("visit.6", "earliest", "2026-01-05"),
                e("visit.20", "latest", "2026-01-21"),
                e("house.25", "date", "2026-01-25"),
                e("pk.14.0", "at", "2026-01-14T02:40:12.000Z"),
                e("pk.14.0", "latest", "2026-01-14T02:43:12.000Z"),
                e("pk.14.17", "at", "2026-01-15T02:30:00.000Z"),
                e("eos", "at", "2026-01-29T02:30:00.000Z"),
                e("fast.14", "at", "2026-01-13T16:30:00.000Z"),
            ],
            ids,
            questions=["protocol.last_window"],
            counts=[("dose.", 28), ("pk.14.", 18), ("pk.28.", 18)],
        ),
        scenario(
            "reverse-sequence",
            {**v, "sequence": "RT"},
            [e("dose.1", "details.product", "R"), e("dose.15", "details.product", "T")],
            ids,
        ),
        scenario(
            "no-clock-input",
            {**v, "doses": []},
            [e("pk.14.0", "status", "pending"), e("eos", "status", "pending")],
            ids,
        ),
        scenario(
            "vomit-boundary",
            {
                **v,
                "events": [
                    {
                        "key": "v",
                        "type": "vomit",
                        "at": "2026-01-14T12:00:00+05:30",
                        "day": 14,
                        "minutes": 240,
                    }
                ],
            },
            [
                e("dose.15", "status", "cancelled"),
                e("pk.28.0", "status", "cancelled"),
                e("eos", "status", "cancelled"),
                e("early.eos", "at", "2026-01-14T06:30:00.000Z"),
            ],
            ids,
        ),
        scenario(
            "vomit-outside-threshold",
            {
                **v,
                "events": [
                    {
                        "key": "v",
                        "type": "vomit",
                        "at": "2026-01-14T12:01:00+05:30",
                        "day": 14,
                        "minutes": 241,
                    }
                ],
            },
            [e("dose.15", "status", "planned")],
            ids,
        ),
    ]
    return {
        "requirements": r,
        "inputs": inputs,
        "oracle": oracle(
            cases,
            "CR178-17 Sections 4,5.5,7.1,7.2 and10.2; actual timestamp offsets checked",
        ),
        "notes": [
            "Last-sample nominal targets are represented; their allowable window stays pending clarification. No invented dosing clock when actual times are missing."
        ],
    }
