"""Constructed CBS fixtures. Reference programs are hand-authored, not evidence of LLM accuracy."""

from __future__ import annotations

import uuid
from pathlib import Path

from .contracts import Artifact, Citation, Coverage, Input, Oracle, Reading, Requirement
from .documents import from_pages

ROOT = Path(__file__).resolve().parents[1] / "fixtures"


def _stated(rid, statement, unit, anchor):
    return Requirement(
        id=rid,
        statement=statement,
        state="STATED",
        timed=anchor is not None,
        anchor_quote=anchor,
        citations=[Citation(unit=unit.id, page=unit.page, quote=statement)],
    )


def calendar_fixture() -> Artifact:
    anchors = {
        "R1": "Day 1",
        "R2": "after each infusion",
        "R3": "Day 210",
        "R6": "after each infusion",
    }
    statements = [
        (
            "R1",
            "Infusion occurs on Day 1 and on the same calendar day in each of the next six months; use the last day when that day does not exist. Monthly windows are plus or minus five days.",
        ),
        (
            "R2",
            "Within three business days after each infusion, telephone the participant. Saturdays, Sundays and the supplied national holiday calendar are not business days.",
        ),
        (
            "R3",
            "The final visit is on the first Monday on or after Day 210, where the first infusion is Day 1.",
        ),
        (
            "R4",
            "A missed infusion is not made up. Collect its extra safety sample only at the next attended infusion; subsequent infusions keep their original calendar dates.",
        ),
        (
            "R5",
            "After two consecutive missed infusions, stop treatment visits. The final safety visit still happens.",
        ),
        (
            "R6",
            "For participants living more than 50 km away, conduct a home visit three days after each infusion. Omit the home visit and results call belonging to a missed infusion.",
        ),
        (
            "R7",
            "Record preparation instructions separately from assessments. Before every attended infusion, collect one standard safety sample.",
        ),
    ]
    doc = from_pages([s for _, s in statements], "CBS-CALENDAR constructed fixture")
    requirements = [
        _stated(rid, s, u, anchors.get(rid))
        for (rid, s), u in zip(statements, doc.units)
    ]
    inputs = [
        Input(
            id="start",
            label="First infusion date",
            kind="date",
            scope="enrollment",
            rules=[r.id for r in requirements],
        ),
        Input(
            id="history",
            label="Confirm infusion history (an empty list explicitly confirms none)",
            kind="history",
            record_fields={"key": "string", "status": "string", "date": "date"},
            required_record_fields=["key", "status"],
            scope="runtime",
            rules=["R4", "R5", "R6", "R7"],
        ),
        Input(
            id="far",
            label="Lives more than 50 km away?",
            kind="boolean",
            scope="enrollment",
            rules=["R6"],
        ),
        Input(
            id="calendar",
            label="Supply the applicable holiday calendar and version",
            kind="calendar",
            scope="site",
            rules=["R2"],
            required=False,
        ),
    ]
    reading = Reading(
        requirements=requirements,
        inputs=inputs,
        coverage=[
            Coverage(
                unit=u.id,
                classification="scheduling",
                rules=[r.id],
                reason="Explicit constructed schedule requirement",
            )
            for u, r in zip(doc.units, requirements)
        ],
    )
    return Artifact(
        id=str(uuid.uuid4()),
        protocol_id="CBS-CALENDAR",
        version=1,
        document=doc,
        reading=reading,
        program=(ROOT / "calendar.js").read_text(encoding="utf-8"),
        checks={
            "origin": "hand_authored_reference",
            "second_reading_complete": False,
            "comparison_passed": False,
        },
    )


def calendar_oracle() -> Oracle:
    calendar = {
        "id": "IN-test",
        "version": "constructed-2026-v1",
        "weekend": [0, 6],
        "holidays": ["2026-02-02"],
    }
    values = {"start": "2026-01-31", "history": [], "far": True, "calendar": calendar}
    e = lambda key, field, value: {"key": key, "field": field, "equals": value}
    scenarios = [
        {
            "id": "month-end-and-holiday",
            "input": values,
            "expect": [
                e("inf.1", "date", "2026-02-28"),
                e("inf.2", "date", "2026-03-31"),
                e("inf.3", "date", "2026-04-30"),
                e("inf.6", "date", "2026-07-31"),
                e("final", "date", "2026-08-31"),
                e("call.0", "latest", "2026-02-05"),
                e("call.0", "date", None),
                e("home.1", "date", "2026-03-03"),
                e("prep.0", "category", "preparation"),
                e("lab.0", "category", "assessment"),
            ],
        },
        {
            "id": "leap-year",
            "input": {**values, "start": "2024-01-31"},
            "expect": [
                e("inf.1", "date", "2024-02-29"),
                e("inf.2", "date", "2024-03-31"),
            ],
        },
        {
            "id": "one-missed",
            "input": {**values, "history": [{"key": "inf.1", "status": "missed"}]},
            "expect": [
                e("carry.2", "category", "assessment"),
                e("inf.2", "date", "2026-03-31"),
            ],
            "absent": ["home.1", "call.1", "carry.3"],
        },
        {
            "id": "two-consecutive",
            "input": {
                **values,
                "history": [
                    {"key": "inf.1", "status": "missed"},
                    {"key": "inf.2", "status": "missed"},
                ],
            },
            "expect": [
                e("inf.3", "status", "cancelled"),
                e("final", "date", "2026-08-31"),
            ],
            "absent": ["home.3", "call.3"],
        },
        {
            "id": "two-nonconsecutive",
            "input": {
                **values,
                "history": [
                    {"key": "inf.1", "status": "missed"},
                    {"key": "inf.3", "status": "missed"},
                ],
            },
            "expect": [
                e("inf.4", "status", "planned"),
                e("carry.2", "category", "assessment"),
                e("carry.4", "category", "assessment"),
            ],
        },
        {
            "id": "late-actual",
            "input": {
                **values,
                "history": [{"key": "inf.1", "status": "done", "date": "2026-03-02"}],
            },
            "expect": [
                e("home.1", "date", "2026-03-05"),
                e("inf.2", "date", "2026-03-31"),
            ],
        },
        {
            "id": "near-site",
            "input": {**values, "far": False},
            "expect": [e("inf.0", "date", "2026-01-31")],
            "absent": ["home.0", "home.1"],
        },
        {
            "id": "missing-calendar",
            "input": {k: v for k, v in values.items() if k != "calendar"},
            "expect": [e("call.0", "status", "pending"), e("call.0", "latest", None)],
            "question_ids": ["calendar"],
        },
        {
            "id": "missing-start",
            "input": {"history": [], "far": True},
            "expect": [e("pending.R1", "status", "pending")],
            "question_ids": ["start"],
        },
    ]
    coverage = [
        ["R1", "R2", "R3", "R6", "R7"],
        ["R1"],
        ["R1", "R4", "R6"],
        ["R3", "R5", "R6"],
        ["R4", "R5"],
        ["R1", "R6"],
        ["R6"],
        ["R2"],
        ["R1"],
    ]
    for case, covered in zip(scenarios, coverage):
        case["covers"] = covered
    return Oracle.model_validate(
        {
            "authored_by": "CBS fixture author",
            "basis": "Dates and outcomes independently enumerated from the constructed source, not computed by its program",
            "provenance": "independent_fixture",
            "scenarios": scenarios,
        }
    )


def crossover_fixture() -> Artifact:
    anchors = {
        "R1": "recorded first administration timestamp",
        "R2": "after the first infusion",
        "R3": "after the start",
        "R4": "before the start of infusion",
        "R5": "after the last study administration",
        "R6": "after the last administration",
    }
    statements = [
        (
            "R1",
            "The first infusion occurs at the recorded first administration timestamp.",
        ),
        (
            "R2",
            "The second infusion is at least 21 days after the first infusion. A treatment stop before Period 2 cancels Period 2; it does not cancel safety follow-up.",
        ),
        (
            "R3",
            "Each period has 20 PK samples: within five minutes before the start of infusion, then 5, 10, 20, 25, 30, 35, 45, 60, 75, 90, 120, 150, 180, 240, 360, 480, 720, 1440 and 2880 minutes after the start. Post-start samples allow two minutes late. The infusion-site check is 15 minutes after the start, during the 30-minute infusion.",
        ),
        (
            "R4",
            "Check-in is at least 12 hours before the start of infusion in each period; no exact appointment is specified.",
        ),
        (
            "R5",
            "Telephone safety follow-up occurs 30 days after the last study administration, including after a treatment stop.",
        ),
        (
            "R6",
            "Routine AE recording ends at the earlier of 30 days after the last administration and the next chemotherapy timestamp. Existing adverse events continue to their stated outcome.",
        ),
    ]
    doc = from_pages(
        [s for _, s in statements], "CBS-CROSSOVER constructed fixture, not CRD/09"
    )
    rules = [
        _stated(rid, s, u, anchors.get(rid))
        for (rid, s), u in zip(statements, doc.units)
    ]
    inputs = [
        Input(
            id="first",
            label="First actual infusion timestamp",
            kind="instant",
            scope="enrollment",
            rules=["R1", "R3", "R4", "R5", "R6"],
        ),
        Input(
            id="second",
            label="Planned second infusion timestamp",
            kind="instant",
            scope="runtime",
            rules=["R2"],
            required=False,
        ),
        Input(
            id="history",
            label="Confirmed treatment-stop history",
            kind="history",
            record_fields={"key": "string", "type": "string", "at": "instant"},
            required_record_fields=["key", "type", "at"],
            scope="runtime",
            rules=["R2", "R5", "R6"],
        ),
        Input(
            id="next_chemo",
            label="Next chemotherapy timestamp, if known",
            kind="instant",
            scope="runtime",
            rules=["R6"],
            required=False,
        ),
    ]
    reading = Reading(
        requirements=rules,
        inputs=inputs,
        coverage=[
            Coverage(
                unit=u.id,
                classification="scheduling",
                rules=[r.id],
                reason="Constructed requirement",
            )
            for u, r in zip(doc.units, rules)
        ],
    )
    return Artifact(
        id=str(uuid.uuid4()),
        protocol_id="CBS-CROSSOVER",
        version=1,
        document=doc,
        reading=reading,
        program=(ROOT / "crossover.js").read_text(encoding="utf-8"),
        checks={
            "origin": "hand_authored_reference",
            "second_reading_complete": False,
            "comparison_passed": False,
        },
    )


def crossover_oracle() -> Oracle:
    values = {
        "first": "2026-01-01T10:00:00Z",
        "second": "2026-01-22T10:00:00Z",
        "history": [],
    }
    e = lambda key, field, value: {"key": key, "field": field, "equals": value}
    cases = [
        {
            "id": "both-periods",
            "input": values,
            "expect": [
                e("pk.1.19", "at", "2026-01-03T10:00:00.000Z"),
                e("pk.2.19", "at", "2026-01-24T10:00:00.000Z"),
                e("pk.1.0", "earliest", "2026-01-01T09:55:00.000Z"),
                e("pk.1.1", "latest", "2026-01-01T10:07:00.000Z"),
                e("site15.1", "at", "2026-01-01T10:15:00.000Z"),
                e("infusion_end.1", "at", "2026-01-01T10:30:00.000Z"),
                e("checkin.1", "at", None),
                e("checkin.1", "latest", "2025-12-31T22:00:00.000Z"),
                e("safety.call", "at", "2026-02-21T10:00:00.000Z"),
            ],
        },
        {
            "id": "stop-between-periods",
            "input": {
                **values,
                "history": [
                    {
                        "key": "stop.1",
                        "type": "treatment_stop",
                        "at": "2026-01-10T10:00:00Z",
                    }
                ],
            },
            "expect": [
                e("period.2", "status", "cancelled"),
                e("safety.call", "at", "2026-01-31T10:00:00.000Z"),
            ],
            "absent": ["pk.2.1"],
        },
        {
            "id": "independent-cutoffs",
            "input": {**values, "next_chemo": "2026-01-25T10:00:00Z"},
            "expect": [
                e("ae.cutoff", "at", "2026-01-25T10:00:00.000Z"),
                e("safety.call", "at", "2026-02-21T10:00:00.000Z"),
            ],
        },
        {
            "id": "second-not-selected",
            "input": {"first": values["first"], "history": []},
            "expect": [
                e("period.2", "status", "pending"),
                e("pk.1.19", "at", "2026-01-03T10:00:00.000Z"),
                e("safety.call", "status", "pending"),
            ],
            "question_ids": ["second"],
        },
    ]
    for c, covered in zip(
        cases,
        [
            ["R1", "R2", "R3", "R4", "R5"],
            ["R2", "R5"],
            ["R5", "R6"],
            ["R2", "R3", "R5"],
        ],
    ):
        c["covers"] = covered
    cases[0]["counts"] = [{"prefix": "pk.", "count": 40}]
    cases[1]["counts"] = [{"prefix": "pk.", "count": 20}]
    return Oracle.model_validate(
        {
            "authored_by": "CBS fixture author",
            "basis": "Independent enumerated timestamp cases for constructed crossover rules",
            "provenance": "independent_fixture",
            "scenarios": cases,
        }
    )


def cycles_fixture() -> Artifact:
    anchors = {
        "R1": "after the preceding actual administration",
        "R2": "after the cycle assessment",
        "R4": "after the last actual administration",
    }
    statements = [
        (
            "R1",
            "The next cycle assessment occurs 21 days after the preceding actual administration, even when it was delayed.",
        ),
        (
            "R2",
            "Give the synthetic study dose only when ANC is at least 1.5. Otherwise hold dosing and repeat counts seven days after the cycle assessment.",
        ),
        (
            "R3",
            "The constructed dose levels are 100, 75 and 50 units. For grade 3 or higher toxicity use the next lower level; the current level is entered by staff.",
        ),
        (
            "R4",
            "More than 14 held days or a required reduction below the lowest level stops treatment. Keep safety follow-up 30 days after the last actual administration.",
        ),
    ]
    doc = from_pages(
        [s for _, s in statements],
        "CBS-CYCLES constructed fixture; not prescribing guidance",
    )
    rules = [
        _stated(rid, s, u, anchors.get(rid))
        for (rid, s), u in zip(statements, doc.units)
    ]
    inputs = [
        Input(
            id="history",
            label="Confirmed preceding actual administrations",
            kind="history",
            record_fields={"key": "string", "status": "string", "date": "date"},
            required_record_fields=["key", "status", "date"],
            scope="runtime",
            rules=["R1", "R4"],
        ),
        Input(
            id="anc",
            label="Current ANC",
            kind="number",
            scope="runtime",
            rules=["R2"],
            required=False,
            minimum=0,
        ),
        Input(
            id="grade",
            label="Current toxicity grade",
            kind="number",
            integer=True,
            scope="runtime",
            rules=["R3"],
            required=False,
            minimum=0,
            maximum=5,
        ),
        Input(
            id="level",
            label="Staff-recorded current level",
            kind="choice",
            options=["100", "75", "50"],
            scope="runtime",
            rules=["R3"],
            required=False,
        ),
        Input(
            id="held_days",
            label="Consecutive days held",
            kind="number",
            integer=True,
            scope="runtime",
            rules=["R4"],
            required=False,
            minimum=0,
        ),
    ]
    reading = Reading(
        requirements=rules,
        inputs=inputs,
        coverage=[
            Coverage(
                unit=u.id,
                classification="scheduling",
                rules=[r.id],
                reason="Explicit constructed requirement",
            )
            for u, r in zip(doc.units, rules)
        ],
    )
    return Artifact(
        id=str(uuid.uuid4()),
        protocol_id="CBS-CYCLES",
        version=1,
        document=doc,
        reading=reading,
        program=(ROOT / "cycles.js").read_text(encoding="utf-8"),
        checks={
            "origin": "hand_authored_reference",
            "second_reading_complete": False,
            "comparison_passed": False,
        },
    )


def cycles_oracle() -> Oracle:
    v = {
        "history": [{"key": "dose.1", "status": "given", "date": "2026-01-01"}],
        "anc": 2,
        "grade": 0,
        "level": "100",
        "held_days": 0,
    }
    e = lambda key, field, value: {"key": key, "field": field, "equals": value}
    cases = [
        {
            "id": "eligible",
            "input": v,
            "expect": [
                e("cycle.2", "date", "2026-01-22"),
                e("dose.2", "details.level", 100),
            ],
        },
        {
            "id": "late-prior-actual",
            "input": {
                **v,
                "history": [{"key": "dose.1", "status": "given", "date": "2026-01-08"}],
            },
            "expect": [e("cycle.2", "date", "2026-01-29")],
        },
        {
            "id": "low-count",
            "input": {**v, "anc": 1.4},
            "expect": [
                e("dose.2", "status", "pending"),
                e("dose.2", "date", None),
                e("recheck.2", "date", "2026-01-29"),
            ],
        },
        {
            "id": "reduction",
            "input": {**v, "grade": 3},
            "expect": [e("dose.2", "details.level", 75)],
        },
        {
            "id": "below-lowest",
            "input": {**v, "grade": 3, "level": "50"},
            "expect": [
                e("dose.2", "status", "cancelled"),
                e("safety.call", "date", "2026-01-31"),
            ],
        },
        {
            "id": "held-at-limit",
            "input": {**v, "held_days": 14},
            "expect": [e("dose.2", "status", "planned")],
        },
        {
            "id": "held-beyond-limit",
            "input": {**v, "held_days": 15},
            "expect": [
                e("dose.2", "status", "cancelled"),
                e("safety.call", "date", "2026-01-31"),
            ],
        },
        {
            "id": "missing-baseline-facts",
            "input": {"history": v["history"]},
            "expect": [e("dose.2", "status", "pending")],
            "question_ids": ["anc", "grade", "level", "held_days"],
        },
    ]
    for c, covered in zip(
        cases,
        [
            ["R1", "R2", "R3"],
            ["R1"],
            ["R2"],
            ["R3"],
            ["R3", "R4"],
            ["R4"],
            ["R4"],
            ["R2", "R3", "R4"],
        ],
    ):
        c["covers"] = covered
    return Oracle.model_validate(
        {
            "authored_by": "CBS fixture author",
            "basis": "Independently enumerated count, level, delay and stop boundaries from the constructed source",
            "provenance": "independent_fixture",
            "scenarios": cases,
        }
    )


FIXTURES = {
    "calendar": (calendar_fixture, calendar_oracle),
    "crossover": (crossover_fixture, crossover_oracle),
    "cycles": (cycles_fixture, cycles_oracle),
}
