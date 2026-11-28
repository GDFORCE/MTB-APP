from case_support import req, inp, history, e, scenario, oracle

VISUAL = {
    10: "GENERAL INFORMATION. Protocol CLR_10_13, Version01 April30 2010, Amendment02 June19 2010. Sponsor and monitor details and sponsor signature. [Assistant visual administrative review; no full OCR.]"
}


def definition():
    r = [
        req(
            "screen",
            22,
            "Screening Visit (Day -7 to -1)",
            "Screening within7days before first dose",
        ),
        req(
            "cycle",
            24,
            "every 3-weekly",
            "Cycle starts approximately three-weekly but require reviewed lab reports",
        ),
        req(
            "ic",
            23,
            "7-days after this visit",
            "Three weekly intra-cycle visits chained to actual previous visit",
        ),
        req(
            "next",
            24,
            "within 3 days after intra-cycle visit 3",
            "Next-cycle start needs actual appointment and laboratory review",
        ),
        req(
            "overlap",
            24,
            "within 3 days after intra-cycle visit 3",
            "Three-weekly dosing coincides with IC3; after-IC3 allowance may shift dose",
            state="DOUBT",
            question="Can next-cycle dosing share the IC3 date once reports arrive, or must it be1–3 days later? Confirm how this affects the three-weekly cycle anchor.",
        ),
        req(
            "imaging",
            30,
            "after cycles 2, 4 and 6 at intra-cycle visit-",
            "Imaging at IC3 of cycles2,4,6; six is not a treatment maximum",
        ),
        req(
            "hold",
            24,
            "ANC count is ≥ 1.5",
            "No subsequent administration until ANC≥1.5 and platelets≥100 plus PI eligibility review",
        ),
        req(
            "reduction",
            21,
            "more than 2 dose reductions",
            "PICN295→260→220;PICN260→220→175; beyondtwo requires withdrawal",
        ),
        req(
            "first_anc",
            21,
            "No action will be taken for the first incidence",
            "First afebrile severe ANC episode alone does not require reduction",
        ),
        req(
            "microscopy",
            24,
            "protein or blood would be positive",
            "Positive urine protein or blood prompts sediment microscopy",
        ),
        req(
            "csf",
            29,
            "24 to 72 hours after",
            "PI-selected CSF from cycle2 onward uses24–72h postadministration",
        ),
        req(
            "stop",
            25,
            "all examinations scheduled for the final study visit",
            "Recorded treatment termination cancels future administrations and requests final assessment",
        ),
    ]
    ids = [x["id"] for x in r]
    inputs = [
        inp("first", "date", ["cycle", "ic"]),
        inp(
            "arm",
            "choice",
            ["reduction"],
            options=["PICN295", "PICN260", "Abraxane260"],
        ),
        inp("preview", "number", ["cycle"], minimum=1, maximum=10, integer=True),
        history("actual", ["cycle", "ic", "next"], {"date": "date"}),
        inp("anc", "number", ["hold"], required=False, minimum=0),
        inp("platelets", "number", ["hold"], required=False, minimum=0),
        inp("pi_approved", "boolean", ["hold"]),
        inp("reductions", "number", ["reduction"], minimum=0, maximum=3, integer=True),
        inp("afebrile_first", "boolean", ["first_anc"]),
        inp("urine_positive", "boolean", ["microscopy"]),
        inp("csf_selected", "boolean", ["csf"]),
        inp("stop", "date", ["stop"], required=False),
    ]
    v = {
        "first": "2026-01-01",
        "arm": "PICN295",
        "preview": 8,
        "actual": [{"key": "c2", "date": "2026-01-24"}],
        "anc": 1.5,
        "platelets": 100,
        "pi_approved": True,
        "reductions": 0,
        "afebrile_first": False,
        "urine_positive": False,
        "csf_selected": False,
    }
    cases = [
        scenario(
            "cycle-and-open-horizon",
            v,
            [
                e("c1.ic1", "date", "2026-01-08"),
                e("c1.ic3", "date", "2026-01-22"),
                e("c2", "date", "2026-01-24"),
                e("c2.dose", "details.level", 295),
                e("c2.ic3.imaging", "category", "assessment"),
                e("c3", "status", "pending"),
                e("c8", "status", "pending"),
            ],
            ids,
            absent=["c1.ic3.imaging", "c8.ic3.imaging"],
            questions=["protocol.overlap"],
        ),
        scenario(
            "actual-intracycle-chain",
            {**v, "actual": [{"key": "c1.ic1", "date": "2026-01-10"}]},
            [e("c1.ic2", "date", "2026-01-17"), e("c1.ic3", "date", "2026-01-24")],
            ids,
        ),
        scenario(
            "below-anc-threshold",
            {**v, "anc": 1.49},
            [e("c2.dose", "status", "pending")],
            ids,
        ),
        scenario(
            "below-platelet-threshold",
            {**v, "platelets": 99.9},
            [e("c2.dose", "status", "pending")],
            ids,
        ),
        scenario(
            "missing-labs",
            {k: x for k, x in v.items() if k != "anc"},
            [e("c2.dose", "status", "pending")],
            ids,
            questions=["anc"],
        ),
        scenario(
            "first-afebrile-no-reduction",
            {**v, "afebrile_first": True},
            [e("c2.dose", "details.level", 295)],
            ids,
        ),
        scenario(
            "two-picn-reductions",
            {**v, "reductions": 2},
            [e("c2.dose", "details.level", 220)],
            ids,
        ),
        scenario(
            "other-picn-ladder",
            {**v, "arm": "PICN260", "reductions": 2},
            [e("c2.dose", "details.level", 175)],
            ids,
        ),
        scenario(
            "third-picn-reduction",
            {**v, "reductions": 3},
            [e("c2.dose", "status", "cancelled"), e("final", "status", "pending")],
            ids,
        ),
        scenario(
            "positive-urine-and-selected-csf",
            {**v, "urine_positive": True, "csf_selected": True},
            [
                e("urine.microscopy", "category", "assessment"),
                e("c2.csf", "earliest", "2026-01-25"),
                e("c2.csf", "latest", "2026-01-27"),
            ],
            ids,
            absent=["c1.csf"],
        ),
        scenario(
            "actual-stop",
            {**v, "stop": "2026-01-15"},
            [e("c2.dose", "status", "cancelled"), e("final", "status", "pending")],
            ids,
        ),
    ]
    return {
        "requirements": r,
        "inputs": inputs,
        "oracle": oracle(
            cases,
            "CLR_10_13 Amendment02 Sections4.5,4.7,4.8,6,7; exact ANC/platelet boundaries and source conflict",
        ),
        "notes": [
            "PI records reduction decisions; program does not diagnose toxicity or choose chemotherapy. CSF bounds shown as dates because actual administration clock is absent. Latest lab values alone do not establish validity/recency; staff eligibility approval remains necessary."
        ],
    }
