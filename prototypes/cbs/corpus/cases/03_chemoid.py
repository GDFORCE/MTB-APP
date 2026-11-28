from case_support import req, inp, history, e, scenario, oracle

VISUAL = {
    2: "SIGNATURE PAGE\nCG03-EOC\n[Assistant visually reviewed the administrative sponsor/signature page; no schedule text transcribed.]"
}


def definition():
    r = [
        req(
            "screen",
            77,
            "No screening exams will take place until",
            "Consent precedes screening; no fixed screening-to-biopsy gap is invented",
        ),
        req(
            "t1",
            78,
            "Visit T1 (Pre-biopsy visit)",
            "Schedule biopsy/fluid collection without inventing a date",
        ),
        req(
            "t2",
            79,
            "Tamoxifen treatment is started.",
            "Post-biopsy pathology/cell-growth review and tamoxifen start",
        ),
        req(
            "t3",
            79,
            "only for patients enrolled in the active arm",
            "Randomization after viable/growing sample; assay results restricted to Arm 2",
        ),
        req(
            "t4",
            79,
            "Review of ChemoID Assay results",
            "Arm 2 assay review and treatment discussion; T3/T4 may be telephone visits",
        ),
        req(
            "tamoxifen",
            42,
            "stop tamoxifen day prior to planned IV chemo",
            "Tamoxifen stops the day before first IV chemotherapy",
        ),
        req(
            "cycles",
            50,
            "thirteen regimens",
            "Investigator selects a source-listed regimen; no automatic drug choice",
        ),
        req(
            "weeklies",
            50,
            "on days 1, 8,",
            "Regimen-specific within-cycle administration days are preserved",
        ),
        req(
            "topotecan",
            51,
            "on days 1 to 5, every 21",
            "Topotecan is administered on five consecutive cycle days",
        ),
        req(
            "reg13",
            51,
            "every 28 days",
            "Regimen 13 cycle interval conflicts across the source",
            state="DOUBT",
            question="Regimen 13 is every 28 days in Section 7.4 but a 21-day cycle in Section 7.5. Which interval governs?",
            extra=[(54, "Regimen 13:   A cycle will be 21 days")],
        ),
        req(
            "reg9",
            53,
            "Gemcitabine infusion should occur prior to carboplatin infusion",
            "Regimen 9 identifies cisplatin but names carboplatin in an ordering sentence",
            state="DOUBT",
            question="Confirm the platinum agent/order and Day-15 platinum schedule in Regimen 9 before executing it.",
        ),
        req(
            "reg1",
            52,
            "PLD) and carboplatin",
            "Regimen 1 heading mentions carboplatin but the detailed bullet lists PLD alone",
            state="DOUBT",
            question="Does Regimen 1 contain PLD only, or also carboplatin as stated in its heading?",
        ),
        req(
            "window",
            50,
            "If the treatment due date is a Friday",
            "Day-1 ±24-hour window has an explicit Friday-to-Monday exception",
        ),
        req(
            "late_cycles",
            50,
            "delayed up to 7 days",
            "The effect of a delayed cycle on subsequent cycle dates is not explicitly settled",
            state="DOUBT",
            question="After a delayed cycle, do later cycles rebase on actual administration or retain the original grid?",
        ),
        req(
            "count",
            54,
            "number of cycles will be per the investigator",
            "Cycle count is not a fixed clinical maximum; entered preview horizon is administrative",
        ),
        req(
            "stop",
            50,
            "not progression of disease by CA125 alone",
            "RECIST/imaging progression or actual stop decisions change treatment; CA125 alone does not",
        ),
        req(
            "imaging",
            48,
            "time-based, and not cycle-based",
            "Imaging every eight weeks in year one and twelve thereafter, independent of chemotherapy cycles",
        ),
        req(
            "image_anchor",
            22,
            "w8",
            "The follow-up week-zero anchor is not sufficiently explicit in the reviewed sections",
            state="DOUBT",
            question="What source-approved date anchors F1 at Week 8 and the later imaging grid: enrollment, randomization, or first chemotherapy?",
        ),
        req(
            "follow_end",
            84,
            "96-weeks - 18 months",
            "The F10 heading, 18-month imaging text and 24-month duration disagree",
            state="DOUBT",
            question="Resolve Week 96 versus 18 months versus up to 24 months, and whether subsequent survival calls extend participation.",
            extra=[(43, "up to 24 months"), (80, "up to 18 months")],
        ),
        req(
            "phone",
            84,
            "6 and 12 months following Visit F10",
            "Survival phone calls use an actual F10 date when available, not a guessed endpoint",
        ),
        req(
            "reuse",
            23,
            "within 30 days",
            "Do not repeat qualifying recent examinations without indication",
        ),
        req(
            "reuse_t2",
            79,
            "within 28 days",
            "T2 examination reuse differs between the table footnote and narrative",
            state="DOUBT",
            question="Does T2 use the 28-day narrative threshold or the 30-day table-footnote threshold?",
            extra=[(23, "within 30 days")],
        ),
        req(
            "labs",
            47,
            "Day 8 & 15 of each cycle",
            "Weekly-regimen safety tests and Day-1 assessments remain separate",
        ),
        req(
            "cardiac",
            48,
            "every 12 week basis",
            "Anthracycline regimens require baseline and twelve-week LVEF monitoring",
        ),
        req(
            "hearing",
            48,
            "baseline and periodically",
            "Cisplatin audiometry recurs only at an unstated/clinician-selected interval",
            state="JUDGMENT",
        ),
        req(
            "withdraw",
            85,
            "Follow-up Visit 12",
            "Early termination names Follow-up Visit 12 although the table ends at F10",
            state="DOUBT",
            question="Which assessment package and timing does the early-termination reference to Follow-up Visit 12 mean?",
        ),
    ]
    inputs = [
        inp("first", "date", ["cycles", "tamoxifen", "window", "labs"]),
        inp("regimen", "choice", ["cycles"], options=[str(n) for n in range(1, 14)]),
        inp("arm", "choice", ["t3", "t4"], options=["physician", "assay"]),
        inp("viable", "boolean", ["t3"]),
        inp("preview_cycles", "number", ["count"], minimum=1, maximum=12, integer=True),
        inp("imaging_reference", "date", ["imaging"], required=False),
        inp("f10_actual", "date", ["phone"], required=False),
        inp("last_exam", "date", ["reuse"], required=False),
        *[inp(t, "date", [t], required=False) for t in ["t1", "t2", "t3", "t4"]],
        history("events", ["stop", "withdraw"], {"type": "string", "date": "date"}),
        history("actual_cycles", ["late_cycles"], {"date": "date"}, required=False),
    ]
    v = {
        "first": "2026-01-02",
        "regimen": "3",
        "arm": "assay",
        "viable": True,
        "preview_cycles": 2,
        "imaging_reference": "2026-01-02",
        "t1": "2025-12-10",
        "t2": "2025-12-15",
        "t3": "2025-12-20",
        "t4": "2025-12-23",
        "last_exam": "2025-12-01",
        "events": [],
        "actual_cycles": [],
    }
    ids = [x["id"] for x in r]
    cases = [
        scenario(
            "weekly-regimen-and-workflow",
            v,
            [
                e("dose.c1.d1.0", "date", "2026-01-02"),
                e("dose.c1.d8.0", "date", "2026-01-09"),
                e("dose.c1.d15.0", "date", "2026-01-16"),
                e("cycle.2", "date", "2026-01-30"),
                e("cycle.1", "latest", "2026-01-05"),
                e("tamoxifen.stop", "date", "2026-01-01"),
                e("t1.exam", "details.reused", True),
                e("assay.release", "category", "task"),
                e("F1", "status", "pending"),
                e("candidate.F1", "date", "2026-02-27"),
                e("F10", "status", "pending"),
                e("call.6m", "status", "pending"),
            ],
            ids,
            questions=[
                "protocol.image_anchor",
                "protocol.follow_end",
                "protocol.reg13",
                "protocol.reg9",
                "protocol.reg1",
                "protocol.reuse_t2",
                "protocol.late_cycles",
                "protocol.withdraw",
            ],
        ),
        scenario(
            "control-arm-does-not-reveal-assay",
            {**v, "arm": "physician"},
            [e("t3", "date", "2025-12-20")],
            ids,
            absent=["assay.release", "assay.review"],
        ),
        scenario(
            "nonviable-sample",
            {**v, "viable": False},
            [e("t3", "status", "pending"), e("dose.c1.d1.0", "status", "pending")],
            ids,
        ),
        scenario(
            "ca125-alone-not-progression",
            {
                **v,
                "events": [{"key": "ca", "type": "ca125_rise", "date": "2026-01-10"}],
            },
            [e("dose.c2.d1.0", "status", "planned")],
            ids,
        ),
        scenario(
            "confirmed-progression",
            {
                **v,
                "events": [{"key": "p", "type": "progression", "date": "2026-01-10"}],
            },
            [e("dose.c1.d15.0", "status", "cancelled"), e("F1", "status", "cancelled")],
            ids,
        ),
        scenario(
            "toxicity-stop-keeps-imaging-question",
            {
                **v,
                "events": [{"key": "t", "type": "toxicity_stop", "date": "2026-01-10"}],
            },
            [e("dose.c1.d15.0", "status", "cancelled"), e("F1", "status", "pending")],
            ids,
        ),
        scenario(
            "actual-f10-anchors-calendar-month-calls",
            {**v, "f10_actual": "2026-08-31"},
            [e("call.6m", "date", "2027-02-28"), e("call.12m", "date", "2027-08-31")],
            ids,
        ),
        scenario(
            "delayed-cycle-does-not-move-imaging-candidate",
            {**v, "actual_cycles": [{"key": "1", "date": "2026-01-05"}]},
            [
                e("dose.c1.d8.0", "date", "2026-01-12"),
                e("cycle.2", "status", "pending"),
                e("candidate.F1", "date", "2026-02-27"),
            ],
            ids,
        ),
    ]
    day_counts = {
        1: 1,
        2: 1,
        3: 3,
        4: 1,
        5: 1,
        6: 2,
        7: 5,
        8: 3,
        9: 4,
        10: 2,
        11: 2,
        12: 2,
        13: 2,
    }
    for n in range(1, 14):
        expect = [e("dose.c1.d1.0", "date", "2026-01-02")]
        if n == 7:
            expect.append(e("dose.c1.d5.0", "date", "2026-01-06"))
        if n == 13:
            expect.append(e("cycle.2", "status", "pending"))
        cases.append(
            scenario(
                "regimen-" + str(n),
                {**v, "regimen": str(n)},
                expect,
                ids,
                counts=[("dose.c1.", day_counts[n])],
            )
        )
    return {
        "requirements": r,
        "inputs": inputs,
        "oracle": oracle(
            cases,
            "CG03-EOC source Sections 6.5,7.2–7.5,9 and Tables 3.1/3.2 reviewed; all thirteen regimen calendars separately exercised",
        ),
        "notes": [
            "Imaging dates are candidate calculations only until the source-approved anchor is clarified.",
            "F10 is not silently converted from 96 weeks to 18 months.",
            "Drug-specific toxicity tables remain clinician-reviewed instructions outside this tested scheduling subset; no dose amount is prescribed.",
        ],
    }
