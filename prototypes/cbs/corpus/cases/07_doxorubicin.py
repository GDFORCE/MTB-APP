from case_support import req, inp, history, e, scenario, oracle

VISUAL = {
    13: "SIGNATURE PAGE. Authored, reviewed and approved by AXIS personnel. [Assistant visually reviewed administrative page; no full OCR.]",
    76: "APPENDIX 1: SIGNATURE OF SPONSOR. Protocol CR150-16. [Assistant visually reviewed sponsor declaration; no schedule text.]",
}


def definition():
    r = [
        req(
            "screen",
            36,
            "20 days of screening period before randomization",
            "Screening before Day0 within20 days",
        ),
        req(
            "doses",
            36,
            "difference of 28 days between two dosages",
            "Two infusion periods separated by28 days",
        ),
        req("housing", 36, "Day 28-30", "Day0 and28 housing with clinician extensions"),
        req("pk", 44, "0.25, 0.50, 0.75", "Twenty-two specified draws per period"),
        req(
            "pre",
            44,
            "approximately 30 minutes prior",
            "Predose sample approximately30 minutes before actual infusion start",
        ),
        req("window", 44, "window period ± 2 hours", "Ambulatory±2h, ordinary+3min"),
        req(
            "eoi",
            44,
            "± 5 minutes",
            "One-hour/end-infusion sample has competing timing descriptions",
            state="DOUBT",
            question="For the one-hour/end-infusion sample, does actual infusion end govern when it differs from nominal one hour, and does ±5 supersede +3 minutes?",
            extra=[(34, "1.00 (End of Drug Infusion)")],
        ),
        req(
            "endpoint",
            34,
            "504.00 (Day 21)",
            "504h is21 elapsed days after Day1, which is Day22; the source labels it Day21",
            state="DOUBT",
            question="Should the final draw be504h after dose or the source-labelled Day21/Day49? These differ by one day.",
        ),
        req(
            "calc504",
            44,
            "504 hours post dose",
            "Preserve504-hour candidate calculation without hiding the conflicting day label",
        ),
        req(
            "food",
            34,
            "2 hours after a standard",
            "PI-approved non-high-fat breakfast exception",
        ),
        req(
            "withdraw",
            39,
            "Withdrawal Visit",
            "Early termination assessment includes exam, vitals,labs,ECG,AEs,conmeds",
        ),
        req(
            "ecg",
            46,
            "screening, Day 21 and Day 49",
            "ECGs use the labelled study days independently of PK conflict",
        ),
    ]
    ids = [x["id"] for x in r]
    inputs = [
        inp("day1", "date", ["doses", "housing", "ecg"]),
        inp("sequence", "choice", ["doses"], options=["TR", "RT"]),
        history("actual_doses", ["pk", "pre", "window", "calc504"], {"at": "instant"}),
        inp("fed_exception", "boolean", ["food"]),
        inp("withdrawal", "instant", ["withdraw"], required=False),
    ]
    v = {
        "day1": "2026-01-01",
        "sequence": "TR",
        "actual_doses": [
            {"key": "1", "at": "2026-01-01T08:00:00+05:30"},
            {"key": "2", "at": "2026-01-29T08:00:00+05:30"},
        ],
        "fed_exception": False,
    }
    cases = [
        scenario(
            "nominal-two-period",
            v,
            [
                e("dose.2", "date", "2026-01-29"),
                e("dose.2", "details.product", "R"),
                e("pk.1.0", "at", "2026-01-01T02:00:00.000Z"),
                e("pk.1.1", "at", "2026-01-01T02:45:00.000Z"),
                e("pk.1.1", "latest", "2026-01-01T02:48:00.000Z"),
                e("pk.1.16", "at", "2026-01-03T03:30:00.000Z"),
                e("pk.1.16", "earliest", "2026-01-03T01:30:00.000Z"),
                e("pk.1.21", "status", "pending"),
                e("candidate.1.504", "at", "2026-01-22T02:30:00.000Z"),
                e("ecg.49", "date", "2026-02-18"),
            ],
            ids,
            counts=[("pk.1.", 22), ("pk.2.", 22)],
            questions=["protocol.eoi", "protocol.endpoint"],
        ),
        scenario(
            "missing-actual-times",
            {**v, "actual_doses": []},
            [e("pk.1.1", "status", "pending"), e("pk.2.16", "status", "pending")],
            ids,
        ),
        scenario(
            "fed-reverse",
            {**v, "sequence": "RT", "fed_exception": True},
            [
                e("dose.1", "details.product", "R"),
                e("food", "details.breakfast_gap_hours", 2),
            ],
            ids,
        ),
        scenario(
            "withdraw-before-second-period",
            {**v, "withdrawal": "2026-01-10T12:00:00+05:30"},
            [
                e("dose.2", "status", "cancelled"),
                e("early.eos", "at", "2026-01-10T06:30:00.000Z"),
                e("pk.2.1", "status", "cancelled"),
            ],
            ids,
        ),
    ]
    return {
        "requirements": r,
        "inputs": inputs,
        "oracle": oracle(
            cases,
            "CR150-16 Sections3,4,7; hours versus nominal study-day inconsistency explicitly tested",
        ),
        "notes": [
            "No guessed BSA-based dose recommendation or infusion-rate escalation. The conflicting final sampling endpoint remains pending."
        ],
    }
