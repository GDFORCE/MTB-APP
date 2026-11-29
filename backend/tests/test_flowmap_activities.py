"""What to do at each visit: read from the protocol's schedule table (no AI), linked to the map's visits, shown when a
visit is tapped. Grids are in the shape kit's table reader returns ("←" merged with the cell to the left, "↑" with
the cell above)."""

from app.flowmap import check_map
from app.flowmap.activities import attach, link_columns, table_from_grid
from app.flowmap.graph import graph

# ChemoID's Table 3.1 shape: a phase row with merged cells, visit codes, week numbers, then activity rows with marks
# and footnote markers.
GRID = [
    ["Study Phase", "Screening", "Treatment", "←", "Follow-up", "←", "←", "Calls"],
    ["Visit Number", "", "T1*", "T2", "F1", "F2", "F10", "C1"],
    ["Week Number", "", "", "", "w8", "w16", "w96", ""],
    ["Informed Consent", "X", "", "", "", "", "", ""],
    ["Physical Examination", "X", "X*", "X", "X", "X", "X", ""],
    ["CT scan", "X", "", "", "X", "←", "X", ""],
    ["Phone call", "", "", "", "", "", "", "X"],
]
NOTES = ["* Physical exam and Vital signs only if they haven't been performed within 30 days. ** See section 6.5.1."]
SRC = {"page": 22, "quote": "TABLE 3.1: SCHEDULE OF STUDY PROCEDURES"}


def _map():
    def step(sid, name, **more):
        return {"id": sid, "kind": "VISIT", "name": name, "source": SRC,
                "timing": {"anchor": {"kind": "ANCHOR-EVENT", "input": "start"}}, **more}

    return {
        "protocol": {"id": "T", "title": "t", "version": "1"},
        "inputs": [{"id": "start", "kind": "INPUT-EVENT", "name": "Start", "dates": ["effective"],
                    "recordedBy": ["crc"], "source": SRC}],
        "lanes": [], "arrows": [], "questions": [],
        "steps": [step("screen", "Screening and eligibility"), step("t1", "T1 · Pre-biopsy"), step("t2", "T2 · Pathology"),
                  step("f1", "F1 · Week 8 follow-up"), step("f2", "F2 · Week 16 follow-up"),
                  step("f10", "F10 · Week 96 end of study"), step("call6", "Survival call · 6 months after F10")],
    }


def test_a_schedule_table_is_read_into_visit_columns_and_marked_activities():
    t = table_from_grid(GRID, 22, NOTES)
    labels = [c["label"] for c in t["columns"]]
    assert labels[:3] == ["Screening", "Treatment · T1*", "Treatment · T2"]
    assert "F1 · w8" in labels[3] and "C1" in labels[-1]
    rows = {r["name"]: r["cells"] for r in t["rows"]}
    # "X*" carries its footnote; a mark merged over two visits ("X", "←") counts for both.
    assert rows["Physical Examination"][2] == "Physical exam and Vital signs only if they haven't been performed within 30 days."
    assert set(rows["CT scan"]) == {1, 4, 5, 6}
    assert set(rows["Informed Consent"]) == {1}


def test_columns_link_to_the_visit_named_by_their_code_and_unlinked_ones_are_reported():
    t = table_from_grid(GRID, 22, NOTES)
    links = {lk["label"]: lk["steps"] for lk in link_columns(_map(), [t])}
    assert links["Screening"] == ["screen"] and links["Treatment · T1*"] == ["t1"]
    # "F10" is the visit called F10, not the survival call counted from it.
    assert [v for k, v in links.items() if "F10" in k] == [["f10"]]
    assert [v for k, v in links.items() if k.endswith("C1")] == [[]]  # no step is the C1 phone call

    out = attach(_map(), [t], trace=[{"requirement": "C001.A01", "status": "implemented", "text": "Gate T1 on consent.",
                                      "by": ["steps.t1"]}])
    steps = {s["id"]: s for s in out["steps"]}
    assert [a["name"] for a in steps["f1"]["activities"]] == ["Physical Examination", "CT scan"]
    assert steps["t1"]["activities"][0]["note"].startswith("Physical exam and Vital signs only if")
    assert steps["t1"]["requirements"] == [{"id": "C001.A01", "text": "Gate T1 on consent."}]
    assert steps["call6"]["activities"] == []
    problems = {(p.code, p.where) for p in check_map(out)}
    assert ("table_visit_not_drawn", "scheduleTables.p22") in problems
    # The flowchart carries the list, so a tap on the visit can show it.
    node = next(n for n in graph(out)["nodes"] if n["id"] == "steps.f1")
    assert [a["name"] for a in node["activities"]] == ["Physical Examination", "CT scan"]


def test_a_step_can_name_its_column_and_one_column_can_be_several_visits():
    grid = [["Procedure", "Screening", "1-Month FU", "2 - 5 Year FU"],
            ["Physical Examination", "✓", "✓", "✓"],
            ["Duplex ultrasound", "", "✓", "✓"],
            ["Pregnancy test", "✓", "", ""]]
    m = _map()
    m["steps"] += [{"id": f"m{n}", "kind": "VISIT", "name": f"{n}-month follow-up", "source": SRC,
                    "timing": {"anchor": {"kind": "ANCHOR-EVENT", "input": "start"}},
                    "table": [{"page": 10, "column": "2 - 5 Year FU"}]} for n in (24, 36)]
    m["steps"].append({"id": "m1", "kind": "VISIT", "name": "1-month follow-up", "source": SRC,
                       "timing": {"anchor": {"kind": "ANCHOR-EVENT", "input": "start"}}})
    out = attach(m, [table_from_grid(grid, 10)])
    steps = {s["id"]: s for s in out["steps"]}
    assert [a["name"] for a in steps["m1"]["activities"]] == ["Physical Examination", "Duplex ultrasound"]  # "FU"
    assert [a["name"] for a in steps["m36"]["activities"]] == ["Physical Examination", "Duplex ultrasound"]
    assert not [p for p in check_map(out) if p.code.startswith("table_")]


def test_a_table_that_lists_no_visit_of_the_map_is_reported_once():
    grid = [["CTCAE Grade", "Grade 3", "Grade 4"], ["Paclitaxel", "X", "X"], ["Carboplatin", "X", "X"],
            ["Radiation", "X", ""]]
    out = attach(_map(), [table_from_grid(grid, 36), table_from_grid(grid, 37)])
    codes = [p.code for p in check_map(out) if p.code.startswith("table_")]
    assert codes == ["table_not_linked"]  # the copy on page 37 is the same table continued
