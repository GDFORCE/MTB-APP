from case_support import req, inp, history, e, scenario, oracle


def definition():
    r = [
        req(
            "induction",
            156,
            "W14",
            "SubstudyA induction grid includesW4;SS1/2 omitW4",
            extra=[(160, "W14"), (164, "W14")],
        ),
        req(
            "a_extension",
            156,
            "W66",
            "SubstudyA extension throughW66;EndW15 exactday requires clarification",
        ),
        req(
            "endw15",
            156,
            "End W15",
            "StartW15 andEndW15 are separate visits with insufficient exact-day definition",
            state="DOUBT",
            question="What exact date defines End of Week15 relative to the separate Week15 visit?",
        ),
        req(
            "ei",
            84,
            "within 1 week",
            "Nonresponders enter extended induction using an actual EIFD date; SS2 EI-W1 only if selected3mg",
        ),
        req(
            "maintenance",
            168,
            "M-38",
            "Maintenance intervals6/14/22/30/38weeks from actualMFD",
        ),
        req(
            "lte",
            172,
            "Weeks 12, 24, 36, 64",
            "LTE explicitly lists twelve-week/annual visits; do not inventW48/60/72",
            extra=[(172, "Weeks 52, 104, 156, and 208")],
        ),
        req(
            "entry",
            87,
            "no later than 14 days",
            "LTE entry within14days parent visit; same-day duplicate assessments omitted",
        ),
        req(
            "follow",
            88,
            "14 days (± 3 days) and 28 days",
            "Follow-up from actual last daily dose, not last clinic visit",
        ),
        req("waive", 172, "ET Visit is ≥ 28 days", "LateET≥28d waivesFU1/FU2"),
        req(
            "et",
            76,
            "within 7 days",
            "ET within7days oflastdose andbefore newtreatment; actual date may be late and mustremain recorded",
        ),
        req(
            "reuse",
            76,
            "within 6 weeks",
            "No repeatETendoscopy within6weeks or forpregnancy",
        ),
        req(
            "consent",
            76,
            "no further evaluation should be performed",
            "Withdrawn consent prevents subsequent evaluations/data collection",
        ),
        req(
            "fu_pk",
            172,
            "≥ 800 cells/mm3",
            "FU2PKonly iflymphocytes<800 atFU1 orAE duringfollow-up",
        ),
        req(
            "cardiac",
            104,
            "Hours 1, 2, and 3",
            "First-dose monitoring hourly1–4±15min, noautomaticdischarge",
        ),
        req(
            "restart",
            106,
            "≥ 2 consecutive days",
            "Firstweekrestartmonitoringafter≥2consecutivemisses; later≥7days;noHolter",
            extra=[(107, "≥ 7 consecutive days")],
        ),
        req(
            "uveitis",
            108,
            "every 3 months",
            "Activeuveitisreview1calendar month thenevery3months untilstabilized",
        ),
        req(
            "lor",
            86,
            "remaining duration of the SS3-M",
            "LORdoesnotrestartmaintenancegrid; clinicianconfirmsbranch",
        ),
    ]
    r.append(
        req(
            "a_window",
            156,
            "W20",
            "TableW20±3 conflicts with extension narrative default±7",
            state="DOUBT",
            timed=True,
            question="For SSA-P2 Week20, does the table ±3-day window supersede the narrative ±7-day extension window?",
            extra=[(79, "± 7 days is permitted for the other study visits")],
        )
    )
    r.append(
        req(
            "uveitis_repeat",
            108,
            "and then every 3 months",
            "Month-end handling and the later ophthalmic recurrence anchor need confirmation",
            state="DOUBT",
            timed=True,
            question="After the one-month uveitis review, are three-month repeats anchored to the first scheduled review or its actual date, and how are month-end dates handled?",
        )
    )
    ids = [x["id"] for x in r]
    inputs = [
        inp(
            "substudy",
            "choice",
            ["induction", "maintenance", "lte"],
            options=["A", "1", "2", "3", "4"],
        ),
        inp("start", "date", ["induction", "maintenance", "lte"]),
        inp("nonresponder", "boolean", ["ei"]),
        inp("ei_start", "date", ["ei"], required=False),
        inp("selected3", "boolean", ["ei"]),
        inp("parent_last", "date", ["entry"], required=False),
        inp("last_dose", "date", ["follow", "et"], required=False),
        inp("et_actual", "date", ["et", "waive", "reuse"], required=False),
        inp("last_endoscopy", "date", ["reuse"], required=False),
        inp("pregnant", "boolean", ["reuse"]),
        inp("withdrawn_consent", "boolean", ["consent"]),
        inp("fu1_lymphocytes", "number", ["fu_pk"], required=False, minimum=0),
        inp("followup_ae", "boolean", ["fu_pk"]),
        inp("first_clock", "instant", ["cardiac"], required=False),
        history(
            "interruptions",
            ["restart"],
            {"restart": "instant", "first_week": "boolean", "missed_days": "number"},
        ),
        inp("uveitis", "date", ["uveitis"], required=False),
        inp("stabilized", "date", ["uveitis"], required=False),
        inp("lor", "date", ["lor"], required=False),
    ]
    v = {
        "substudy": "2",
        "start": "2026-01-01",
        "nonresponder": False,
        "selected3": False,
        "pregnant": False,
        "withdrawn_consent": False,
        "followup_ae": False,
        "interruptions": [],
        "first_clock": "2026-01-01T08:00:00+05:30",
    }
    cases = [
        scenario(
            "ss2-induction",
            v,
            [
                e("w1", "date", "2026-01-08"),
                e("w1", "latest", "2026-01-09"),
                e("w14", "date", "2026-04-09"),
                e("cardiac.4", "at", "2026-01-01T06:30:00.000Z"),
            ],
            ids,
            absent=["w4", "ei.w1"],
            questions=["protocol.endw15"],
        ),
        scenario(
            "ss1-induction",
            {**v, "substudy": "1"},
            [e("w6", "date", "2026-02-12")],
            ids,
            absent=["w4"],
        ),
        scenario(
            "ssa-extension",
            {**v, "substudy": "A"},
            [
                e("w4", "date", "2026-01-29"),
                e("a.w66", "date", "2027-04-08"),
                e("a.endw15", "status", "pending"),
            ],
            ids,
        ),
        scenario(
            "ss2-extended2mg",
            {**v, "nonresponder": True, "ei_start": "2026-04-12"},
            [e("ei.w6", "date", "2026-05-24")],
            ids,
            absent=["ei.w1"],
        ),
        scenario(
            "ss2-extended3mg",
            {**v, "nonresponder": True, "selected3": True, "ei_start": "2026-04-12"},
            [e("ei.w1", "date", "2026-04-19")],
            ids,
        ),
        scenario(
            "ss2-missing-eifd",
            {**v, "nonresponder": True},
            [e("ei.start", "status", "pending")],
            ids,
        ),
        scenario(
            "maintenance-lor-keeps-grid",
            {**v, "substudy": "3", "lor": "2026-03-01"},
            [e("m.14", "date", "2026-04-09"), e("lor", "date", "2026-03-01")],
            ids,
            absent=["cardiac.1"],
        ),
        scenario(
            "lte-explicit-stages",
            {**v, "substudy": "4", "parent_last": "2025-12-25"},
            [e("lte.52", "date", "2026-12-31"), e("lte.64", "date", "2027-03-25")],
            ids,
            absent=["lte.48", "lte.60", "lte.72"],
            counts=[("lte.", 16)],
        ),
        scenario(
            "actual-last-dose-between-visits",
            {
                **v,
                "last_dose": "2026-01-18",
                "et_actual": "2026-01-22",
                "last_endoscopy": "2025-12-20",
                "fu1_lymphocytes": 799,
            },
            [
                e("fu1", "date", "2026-02-01"),
                e("fu2", "date", "2026-02-15"),
                e("et.endoscopy", "details.repeat", False),
                e("fu2.pk", "category", "assessment"),
            ],
            ids,
        ),
        scenario(
            "late-et-inclusive28",
            {**v, "last_dose": "2026-01-18", "et_actual": "2026-02-15"},
            [e("et", "date", "2026-02-15")],
            ids,
            absent=["fu1", "fu2"],
        ),
        scenario(
            "lymphocyte-boundary",
            {
                **v,
                "last_dose": "2026-01-18",
                "et_actual": "2026-01-22",
                "fu1_lymphocytes": 800,
            },
            [e("fu2", "date", "2026-02-15")],
            ids,
            absent=["fu2.pk"],
        ),
        scenario(
            "consent-withdrawn",
            {**v, "withdrawn_consent": True, "last_dose": "2026-01-18"},
            [e("consent.stop", "category", "instruction")],
            ids,
            absent=["fu1", "fu2", "et", "cardiac.1"],
        ),
        scenario(
            "restart-boundaries",
            {
                **v,
                "interruptions": [
                    {
                        "key": "a",
                        "restart": "2026-01-05T08:00:00Z",
                        "first_week": True,
                        "missed_days": 2,
                    },
                    {
                        "key": "b",
                        "restart": "2026-02-05T08:00:00Z",
                        "first_week": False,
                        "missed_days": 6,
                    },
                    {
                        "key": "c",
                        "restart": "2026-03-05T08:00:00Z",
                        "first_week": False,
                        "missed_days": 7,
                    },
                ],
            },
            [e("restart.a", "category", "task"), e("restart.c", "category", "task")],
            ids,
            absent=["restart.b"],
        ),
        scenario(
            "uveitis-calendar-months",
            {**v, "uveitis": "2026-01-31", "stabilized": "2026-06-01"},
            [
                e("uveitis.1", "date", "2026-02-28"),
                e("uveitis.4", "status", "pending"),
            ],
            ids,
            absent=["uveitis.7"],
            questions=["protocol.uveitis_repeat"],
        ),
    ]
    return {
        "requirements": r,
        "inputs": inputs,
        "oracle": oracle(
            cases,
            "APD334-202 Amendment2.0 five substudy tables andSections8–10; transitions and follow-up exceptions",
        ),
        "rejections": [
            {
                "id": "late-lte-entry",
                "input": {**v, "substudy": "4", "parent_last": "2025-12-01"},
            }
        ],
        "notes": [
            "All five visit calendars exercised; full assessment matrix, cardiac discharge eligibility, monthly pregnancy tests, rescue decisions and every event branch are not certified. LOR is a clinician-confirmed event; programme does not diagnose loss of response."
        ],
    }
