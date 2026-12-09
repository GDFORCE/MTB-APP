"""Visit and path map (app/protocol_v3/visits) on a protocol PDF built here, with a scripted model.

No network and no cost. These tests prove the plumbing and the program's own work: the second table reader (group
rows, glued footnotes), the partial-document check, merging replies without dropping or renaming anything, open
labels, every check, the paths the program builds, the review fixing what the checks found, and rebuilding from
saved replies. They do not prove the model's judgement.
"""

import copy
import json

import pytest

from app.protocol_v3 import parse
from app.protocol_v3.conditions.run import Run as ConditionRun, Settings
from app.protocol_v3.document import printed_pages
from app.protocol_v3.visits import model as mdl
from app.protocol_v3.visits.paths import Checker
from app.protocol_v3.visits.run import VisitRun, VisitSettings
from app.protocol_v3.visits.tables import read_tables, split_glued_marker, tables_text

from kit_bench.pdfgen import Pdf
from test_protocol_v3_conditions import Scripted

SCREEN = "Participants are screened up to 28 days before the implant procedure."
IMPLANT = "Eligible participants have the implant procedure on Day 0."
FAIL = "A participant who fails screening leaves the study."
FOLLOW = "Follow-up visits are at 1 month (±7 days) and 6 months (±14 days) after the implant."
ANNUAL = "After the 6-month visit, follow-up visits are annual until 3 years after the implant."
NEURO = "A neurological change at any time after the implant adds a neurological exam at each later visit."
FOOT = "1 Only after a neurological change."
WITHDRAW = "A participant who withdraws has an early termination visit within 30 days of withdrawal."
RECORDS = "The site keeps all study records for 15 years."


def protocol_pdf(total_pages_printed=3, first_printed=1):
    pdf = Pdf(header="PROTOCOL VX-01")
    pdf.h1("1 STUDY DESIGN")
    for text in (SCREEN, IMPLANT + " " + FAIL, FOLLOW, ANNUAL):
        pdf.p(text)
    pdf.new_page()
    pdf.h1("2 SCHEDULE OF ASSESSMENTS")
    pdf.table([["Assessment", "Screening", "Procedure", "Month 1", "Month 6", "Annual"],
               ["Informed consent", "X", None, None, None, None],
               ["Physical exam", "X", "X", "X", "X", "X"],
               ["CT scan", "X", None, "X", "X", "X"],
               [("IF A NEUROLOGICAL CHANGE OCCURS", 6), "<", "<", "<", "<", "<"],
               ["Neurological exam1", None, None, "X", "X", "X"]], [150, 64, 64, 64, 64, 64])
    pdf.p(FOOT)
    pdf.p(NEURO)
    pdf.new_page()
    pdf.h1("3 EARLY WITHDRAWAL")
    pdf.p(WITHDRAW)
    pdf.h1("4 RECORDS")
    pdf.p(RECORDS)
    for i, page in enumerate(pdf.doc):
        page.insert_text((300, 820), f"Page {first_printed + i} of {total_pages_printed}", fontname="helv", fontsize=7)
    data = pdf.doc.tobytes()
    pdf.doc.close()
    return data


def build_step1(folder, data):
    folder.mkdir(parents=True)
    pages, markdown, summary = parse.build(data, None)
    assert summary["delivery"]["ok"]
    (folder / "source.pdf").write_bytes(data)
    (folder / "pages.json").write_text(json.dumps(pages), encoding="utf-8")
    (folder / "protocol.md").write_text(markdown, encoding="utf-8")
    return folder


def condition_list(step1, out):
    """A finished condition list with real sections (built by the condition list's own code; no calls)."""
    run = ConditionRun(step1, out, None, Settings(per_minute=6000))
    run.build_sections(allow_ai_outline=False)

    def section(word):
        return next(s.id for s in run.sections if any(word in h for h in s.headings))

    conditions = {
        "C001": {"title": "Screen failure leaves the study", "section": section("STUDY DESIGN")},
        "C002": {"title": "Follow-up counted from the implant", "section": section("STUDY DESIGN")},
        "C003": {"title": "Neurological exam after a neurological change", "section": section("SCHEDULE")},
        "C004": {"title": "Early termination visit after withdrawal", "section": section("WITHDRAWAL")},
        "C005": {"title": "Keep study records for 15 years", "section": section("RECORDS")},
    }
    inventory = {"run": {"complete": True, "instructions": "ci-3"}, "sections": [s.as_dict() for s in run.sections],
                 "conditions": conditions}
    path = step1 / "conditions" / "inventory.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(inventory), encoding="utf-8")
    return inventory


@pytest.fixture
def step1(tmp_path):
    folder = build_step1(tmp_path / "step1", protocol_pdf())
    condition_list(folder, tmp_path / "cond")
    return folder


def ev(page, quote):
    return {"page": page, "part": "pdf_text", "quote": quote}


FRAME = {
    "visits": [
        {"id": "V01", "name": "Screening", "label": "clinic visit", "seq": 1, "forEveryone": True, "entry": True,
         "table": [{"page": 2, "column": "Screening"}], "ev": {"primary": "f1"}},
        {"id": "V02", "name": "Implant procedure", "aliases": ["Procedure"], "label": "procedure day", "seq": 2,
         "forEveryone": True, "table": [{"page": 2, "column": "Procedure"}], "ev": {"primary": "f2"}},
        {"id": "V03", "name": "Month 1", "label": "follow-up visit", "seq": 3, "forEveryone": True,
         "table": [{"page": 2, "column": "Month 1"}], "ev": {"primary": "f3"}},
        {"id": "V04", "name": "Month 6", "label": "follow-up visit", "seq": 4, "forEveryone": True,
         "table": [{"page": 2, "column": "Month 6"}], "ev": {"primary": "f3"}},
        {"id": "V05", "name": "Annual follow-up", "label": "follow-up visit", "seq": 5, "forEveryone": True,
         "table": [{"page": 2, "column": "Annual"}], "ev": {"primary": "f4"}},
        {"id": "V06", "name": "Early termination", "label": "early-termination visit", "seq": 6, "forEveryone": False,
         "ev": {"primary": "f5"}},
    ],
    "events": [
        {"id": "E01", "name": "Neurological change", "label": "clinical finding", "canHappen": {"from": "V02", "to": "V05"},
         "ev": {"primary": "f6"}},
        {"id": "E02", "name": "Withdrawal", "label": "participant decision", "canHappen": {"from": "V01", "to": "V05"},
         "ev": {"primary": "f5"}},
    ],
    "branches": [
        {"id": "B01", "name": "Eligibility", "label": "screening outcome", "decided": {"at": "V01"}, "exclusive": True,
         "options": [{"id": "o1", "label": "eligible", "then": {}},
                     {"id": "o2", "label": "screen failure", "if": "fails screening", "then": {"ends": True}}],
         "conditions": ["C001"], "ev": {"primary": "f7"}},
        {"id": "B02", "name": "Withdrawal", "label": "leaving early", "decided": {"event": "E02", "from": "V01", "to": "V05"},
         "exclusive": True, "options": [{"id": "o1", "label": "withdraws", "then": {"ends": True, "adds": ["V06"]}}],
         "otherwise": {"label": "stays", "then": {}}, "ev": {"primary": "f5"}},
        {"id": "B03", "name": "Neurological change", "label": "clinical event",
         "decided": {"event": "E01", "from": "V02", "to": "V05"}, "exclusive": False,
         "options": [{"id": "o1", "label": "change occurs", "then": {}}], "otherwise": {"label": "no change", "then": {}},
         "ev": {"primary": "f6"}},
    ],
    "evidence": {"f1": ev(1, SCREEN), "f2": ev(1, IMPLANT), "f3": ev(1, FOLLOW), "f4": ev(1, ANNUAL),
                 "f5": ev(3, WITHDRAW), "f6": ev(2, NEURO), "f7": ev(1, FAIL)},
}


def detail_parts(neuro_at_month6=True, ct_at_month6=False):
    design = {
        "visits": [
            {"id": "V01", "timing": {"from": {"s": "stated", "v": "V02", "ev": ["d1"]},
                                     "offset": {"s": "stated", "v": "up to 28 days before", "ev": ["d1"]}}},
            {"id": "V03", "timing": {"from": "V02", "offset": "1 month", "window": "±7 days"}, "ev": {"primary": "d2"}},
            {"id": "V04", "timing": {"from": "V02", "offset": "6 months", "window": "±14 days"}, "ev": {"primary": "d2"}},
            {"id": "V05", "timing": {"from": "V02", "repeat": "annual", "until": "3 years after the implant"},
             "fasting": {"v": "not stated by the protocol"}, "ev": {"primary": "d3"}},
        ],
        "links": [
            {"id": "new:L1", "name": "COUNTED_FROM", "from": "V02", "to": "V03", "changes": ["when"],
             "plain": "Month 1 is counted from the implant.", "numbers": [{"value": "1", "unit": "month", "means": "offset"}],
             "conditions": ["C002"], "ev": {"primary": "d2"}},
            {"id": "new:L2", "name": "COUNTED_FROM", "from": "V02", "to": "V04", "changes": ["when"],
             "ev": {"primary": "d2"}},
            {"id": "new:L3", "name": "REPEATS_UNTIL_YEARS_AFTER_IMPLANT", "from": "V02", "to": "V05",
             "changes": ["how_many", "series_end"], "plain": "Annual visits stop 3 years after the implant.",
             "ev": {"primary": "d3"}},
        ],
        "account": {"C001": {"items": ["B01"]}, "C002": {"items": ["V03", "V04", "V05"]}},
        "evidence": {"d1": ev(1, SCREEN), "d2": ev(1, FOLLOW), "d3": ev(1, ANNUAL)},
    }

    def act(name, row=None, cond=False):
        out = {"name": name, "table": {"page": 2, "row": row or name}, "ev": ["s1"]}
        if cond:
            out.update({"if": "after a neurological change", "conditions": ["C003"],
                        "table": {"page": 2, "row": name, "group": "IF A NEUROLOGICAL CHANGE OCCURS"}})
        return out

    month6 = [act("Physical exam")] + ([act("CT scan")] if ct_at_month6 else []) + \
        ([act("Neurological exam", cond=True)] if neuro_at_month6 else [])
    schedule = {
        "visits": [
            {"id": "V01", "activities": [act("Informed consent"), act("Physical exam"), act("CT scan")]},
            {"id": "V02", "activities": [act("Physical exam")]},
            {"id": "V03", "activities": [act("Physical exam"), act("CT scan"), act("Neurological exam", cond=True)]},
            {"id": "V04", "activities": month6},
            {"id": "V05", "activities": [act("Physical exam"), act("CT scan"), act("Neurological exam", cond=True)]},
        ],
        "links": [{"id": "new:L4", "name": "ADDS_ACTIVITY_AFTER_EVENT", "from": "E01", "to": "V03/Neurological exam",
                   "changes": ["what"], "if": {"text": "after a neurological change"}, "conditions": ["C003"],
                   "ev": {"primary": "s2"}}],
        "account": {"C003": {"items": ["L999-not-real", "E01"]}},
        "evidence": {"s1": ev(2, "2 SCHEDULE OF ASSESSMENTS"), "s2": ev(2, NEURO)},
    }
    withdrawal = {
        "visits": [{"id": "V06", "timing": {"from": "E02", "offset": "within 30 days"}, "ev": {"primary": "w1"}}],
        "account": {"C004": {"items": ["B02", "V06"]}},
        "evidence": {"w1": ev(3, WITHDRAW)},
    }
    records = {"account": {"C005": {"none": "Record keeping: no visit, timing or route."}}}
    return {"STUDY DESIGN": design, "SCHEDULE": schedule, "WITHDRAWAL": withdrawal, "RECORDS": records}


def headings_of(task):
    for line in task.splitlines():
        if line.startswith("TARGET: section "):
            return line
    return ""


def combine(parts, task):
    out = {"visits": [], "events": [], "branches": [], "links": [], "account": {}, "evidence": {}}
    for word, part in parts.items():
        if word in headings_of(task):
            for key in ("visits", "events", "branches", "links"):
                out[key] += part.get(key, [])
            out["account"].update(part.get("account", {}))
            out["evidence"].update(part.get("evidence", {}))
    return out


def responder(parts=None, review_fix=True):
    parts = parts or detail_parts()

    def respond(task):
        if task.startswith("TASK: FRAME"):
            return copy.deepcopy(FRAME)
        if task.startswith("TASK: DETAIL"):
            return combine(copy.deepcopy(parts), task)
        if task.startswith("TASK: REVIEW"):
            if review_fix and "SCHEDULE" in headings_of(task) and "CT scan" in task and "Month 6" in task:
                return {"visits": [{"id": "V04", "activities": [
                    {"name": "CT scan", "table": {"page": 2, "row": "CT scan"}, "ev": ["r1"]}]}],
                    "answers": [{"problem": "table mark", "answer": "added the CT scan at Month 6"}],
                    "evidence": {"r1": ev(2, "2 SCHEDULE OF ASSESSMENTS")}}
            return {"visits": [], "evidence": {}}
        if task.startswith("TASK: REPAIR"):
            return {"evidence": {}}
        raise AssertionError(task[:80])
    return respond


def make_run(step1, tmp_path, respond=None, name="visits"):
    client = Scripted(respond or responder())
    run = VisitRun(step1, tmp_path / name, client, VisitSettings(parallel=2, per_minute=6000, instructions="vi-1"),
                   log=lambda m: None)
    return run, client


# ------------------------------------------------------------------------------------------------
# The program's second table reader and the document check

def test_the_table_reader_keeps_group_rows_and_splits_glued_footnotes(step1):
    reading = read_tables((step1 / "source.pdf").read_bytes())
    [table] = reading["tables"]
    assert [c["label"] for c in table["columns"]] == ["Screening", "Procedure", "Month 1", "Month 6", "Annual"]
    rows = {r["name"]: r for r in table["rows"]}
    assert set(rows["CT scan"]["marks"]) == {"c1", "c3", "c4", "c5"}
    neuro = rows["Neurological exam"]  # "Neurological exam1": footnote 1 split off and attached
    assert neuro["group"] == "IF A NEUROLOGICAL CHANGE OCCURS" and neuro["footnotes"] == ["1"]
    assert neuro["notes"] == ["Only after a neurological change."]
    assert rows["Physical exam"]["group"] is None
    text = tables_text(reading)
    assert "group: IF A NEUROLOGICAL CHANGE OCCURS" in text and "Neurological exam [Only after" in text


def test_a_number_glued_to_a_name_stays_unless_it_is_a_footnote():
    assert split_glued_marker("Neurological Evaluation80", ["80 Refer to section 9.4 for the testing."]) == \
        ("Neurological Evaluation", ["80"])
    assert split_glued_marker("Day 14", ["14 days after dosing"]) == ("Day 14", [])  # a space: part of the name
    assert split_glued_marker("Vital signs**", []) == ("Vital signs", ["**"])


def test_a_pdf_holding_part_of_the_document_is_reported():
    partial = {"pages": [{"page": i + 1, "text": f"Header\nPage {50 + i} of 200\nbody"} for i in range(10)]}
    found = printed_pages(partial)
    assert found["partial"] and found["first"] == 50 and found["missing"] == [[1, 49], [60, 200]]
    whole = {"pages": [{"page": i + 1, "text": f"Page {i + 1} of 3"} for i in range(3)]}
    assert printed_pages(whole)["partial"] is False
    assert printed_pages({"pages": [{"page": 1, "text": "no numbers"}]})["partial"] is False


# ------------------------------------------------------------------------------------------------
# A whole run

def test_a_run_maps_visits_links_and_paths_and_the_review_fixes_what_the_checks_found(step1, tmp_path):
    run, client = make_run(step1, tmp_path)
    result = run.execute()
    inv = json.loads((tmp_path / "visits" / "visits.json").read_text(encoding="utf-8"))
    counts = inv["counts"]
    assert (counts["visits"], counts["events"], counts["branches"]) == (6, 2, 3)
    assert counts["blockingBeforeReview"] >= 1 and counts["blocking"] == 0, inv["problems"]
    assert result["complete"] and inv["run"]["complete"]
    assert not inv["document"]["partial"]
    # Timing and anchors from the text, activities from the table, merged on the frame's items.
    v03 = inv["visits"]["V03"]
    assert v03["timing"]["from"]["v"] == "V02" and v03["timing"]["window"]["v"] == "±7 days"
    assert {a["name"] for a in v03["activities"]} == {"Physical exam", "CT scan", "Neurological exam"}
    assert any(a["name"] == "CT scan" and a.get("provenance") is None for a in inv["visits"]["V04"]["activities"])
    # Paths are the program's: everyone eligible runs to the annual repeat's stated end; a screen failure ends at V01.
    paths = {tuple(c["option"] for c in p["choices"]): p for p in inv["paths"]}
    assert paths[("B01.o1",)]["visits"] == ["V01", "V02", "V03", "V04", "V05"]
    assert paths[("B01.o1",)]["end"] == {"how": "repeats_until", "visit": "V05", "until": "3 years after the implant"}
    assert paths[("B01.o2",)]["visits"] == ["V01"] and paths[("B01.o2",)]["end"]["how"] == "ended_by_option"
    # Withdrawal and the neurological change are overlays, not multiplied into paths; V06 is reached through one.
    overlays = {o["option"] for o in inv["overlays"]}
    assert {"B02.o1", "B02.otherwise", "B03.o1", "B03.otherwise"} <= overlays
    assert "B02.o1" in paths[("B01.o1",)]["overlays"]
    # The table check: every column has its visit and every mark is carried after the review.
    [table] = inv["tableCheck"]["tables"]
    assert table["marks"] == table["marksCarried"] == 13  # consent 1, physical exam 5, CT 4, neurological exam 3
    assert inv["conditionCoverage"]["notAccounted"] == [] and inv["conditionCoverage"]["notAboutVisits"] == 1
    md = (tmp_path / "visits" / "visits.md").read_text(encoding="utf-8")
    assert "```mermaid" in md and "B01" in md and "V05" in md


def test_nothing_the_ai_writes_is_dropped_or_renamed(step1, tmp_path):
    run, _ = make_run(step1, tmp_path)
    run.execute()
    inv = json.loads((tmp_path / "visits" / "visits.json").read_text(encoding="utf-8"))
    links = {l["name"]: l for l in inv["links"].values()}
    # Its own link name and its own "changes" word are kept; the word the program does not read goes to review.
    assert links["REPEATS_UNTIL_YEARS_AFTER_IMPLANT"]["changes"] == ["how_many", "series_end"]
    flagged = [p for p in inv["problems"] if p["code"] == "changes_not_understood"]
    assert flagged and flagged[0]["level"] == "review" and "series_end" in flagged[0]["message"]
    assert inv["labels"]["links.changes"]["series_end"] == 1
    # A field no shape names stays on its item and is counted.
    assert inv["visits"]["V05"]["fasting"] == {"v": "not stated by the protocol"}
    assert inv["labels"]["visits.ownFields"]["fasting"] == 1
    # "new:L1" ids became global ids and every reference to them was rewritten; nothing kept a "new:" id.
    assert all(not k.startswith("new:") for k in inv["links"])
    assert "new:" not in json.dumps({k: inv[k] for k in ("visits", "events", "branches", "links", "paths")})


def test_saved_replies_rebuild_the_same_map_without_any_call(step1, tmp_path):
    run, client = make_run(step1, tmp_path)
    run.execute()
    first = json.loads((tmp_path / "visits" / "visits.json").read_text(encoding="utf-8"))

    def refuse(task):
        raise AssertionError("no call may be made")

    again, quiet = make_run(step1, tmp_path, respond=refuse)
    again.no_calls = True
    again.execute()
    second = json.loads((tmp_path / "visits" / "visits.json").read_text(encoding="utf-8"))
    assert quiet.requests == []
    for key in ("visits", "events", "branches", "links", "paths", "overlays", "problems", "counts"):
        assert second[key] == first[key], key


def test_requests_share_one_prefix_and_each_stage_one_shared_block(step1, tmp_path):
    run, client = make_run(step1, tmp_path)
    run.execute()
    by_task = {}
    for messages, breakpoints in zip(client.requests, client.breakpoints):
        by_task.setdefault(messages[-1]["content"].split("\n")[0], []).append((messages, breakpoints))
    prefixes = {json.dumps(m[:2]) for m, _ in sum(by_task.values(), [])}
    assert len(prefixes) == 1  # the protocol prefix is byte-identical for every request
    assert all(len(m) == 3 and b == (1,) for m, b in by_task["TASK: FRAME"])
    for stage in ("TASK: DETAIL", "TASK: REVIEW"):
        shared = {m[2]["content"] for m, _ in by_task[stage]}
        assert len(shared) == 1 and all(b == (1, 2) for _, b in by_task[stage])
        assert next(iter(shared)).startswith("CURRENT MAP")
        assert "PROGRAM READING OF THE RULED SCHEDULE TABLES" in next(iter(shared))


def test_without_the_review_fix_the_unmatched_table_mark_stays_blocking(step1, tmp_path):
    run, _ = make_run(step1, tmp_path, respond=responder(review_fix=False))
    result = run.execute()
    inv = json.loads((tmp_path / "visits" / "visits.json").read_text(encoding="utf-8"))
    blocking = [p for p in inv["problems"] if p["level"] == "blocking"]
    assert [p["code"] for p in blocking] == ["table_mark_not_carried"]
    assert "CT scan" in blocking[0]["message"] and "V04" in blocking[0]["message"]
    assert not result["complete"]


def test_an_unfinished_condition_list_is_refused(step1, tmp_path):
    from app.protocol_v3.conditions.run import StopRun

    path = step1 / "conditions" / "inventory.json"
    inv = json.loads(path.read_text(encoding="utf-8"))
    inv["run"]["complete"] = False
    path.write_text(json.dumps(inv), encoding="utf-8")
    with pytest.raises(StopRun):
        make_run(step1, tmp_path)


def test_the_plan_makes_no_call(step1, tmp_path):
    run, client = make_run(step1, tmp_path)
    run.read_inputs()
    plan = run.plan()
    assert client.requests == [] and plan["totals"]["calls"] >= 1 + 2 * len(run.sections)
    assert plan["calls"][1]["stage"] == "frame"


# ------------------------------------------------------------------------------------------------
# Checks, one by one, on a hand-made store

def store_with(frame, extra=None):
    store = mdl.new_store()
    evidence = {k: {**v, "check": {"state": "exact"}} for k, v in frame.get("evidence", {}).items()}
    mdl.merge_reply(store, copy.deepcopy(frame), evidence, "S1", "frame", frame=True)
    if extra:
        evidence = {k: {**v, "check": {"state": "exact"}} for k, v in extra.get("evidence", {}).items()}
        mdl.merge_reply(store, copy.deepcopy(extra), evidence, "S2", "detail")
    return store


def codes(store, inventory=None):
    result = Checker(store, inventory or {}, {"tables": [], "note": "none"}, {}).run()
    return {p["code"]: p for p in result["problems"]}, result


def test_checks_find_cycles_unknown_references_open_repeats_and_numbers_not_quoted():
    frame = copy.deepcopy(FRAME)
    frame["visits"][2]["timing"] = {"from": "V04", "offset": "1 month"}
    frame["visits"][3]["timing"] = {"from": "V03", "offset": "6 months"}           # V03 <-> V04: a cycle
    frame["visits"][4]["timing"] = {"from": "V02", "repeat": "annual", "until": {"s": "not_specified"}}
    frame["visits"][1]["timing"] = {"from": "the surgery", "offset": "Day 0"}       # not an id
    frame["visits"][0]["timing"] = {"from": "V02", "offset": "up to 99 days before"}  # 99 is in no quotation
    frame["branches"][0]["options"][0]["then"] = {"adds": ["V77"]}                  # unknown visit
    found, _ = codes(store_with(frame))
    assert found["anchor_cycle"]["level"] == "blocking"
    assert "not_specified" in found["repeat_end_not_stated"]["message"]
    assert "'the surgery'" in found["anchor_not_an_item"]["message"]
    assert "99" in found["number_not_in_quote"]["message"]
    assert "V77" in found["reference_unknown"]["message"]


def test_checks_find_visits_and_options_no_path_reaches_and_paths_with_no_end():
    frame = copy.deepcopy(FRAME)
    frame["visits"][5]["forEveryone"] = False
    frame["branches"][1]["options"][0]["then"] = {"ends": True}  # nothing adds V06 any more
    frame["visits"][4].pop("table")
    frame["branches"][0]["options"][1]["requires"] = ["B09.o1"]  # never met
    found, result = codes(store_with(frame))
    assert "V06" in found["restricted_visit_not_placed"]["message"]
    assert "V06" in found["visit_on_no_path"]["message"]
    assert "unknown" not in found["path_without_end"]["message"] and "V05" in found["path_without_end"]["message"]
    assert found["option_on_no_path"]["where"] == "B01.o2"


def test_a_link_deciding_whether_a_visit_happens_must_be_on_a_branch():
    extra = {"links": [{"id": "new:L1", "name": "SKIPS_VISIT", "from": "E01", "to": "V04", "changes": ["whether"],
                        "ev": {"primary": "x1"}}], "evidence": {"x1": ev(2, NEURO)}}
    found, _ = codes(store_with(copy.deepcopy(FRAME), extra))
    assert found["whether_link_not_on_a_branch"]["level"] == "blocking"
    extra["links"][0]["if"] = {"options": ["B03.o1"]}
    found, _ = codes(store_with(copy.deepcopy(FRAME), extra))
    assert "whether_link_not_on_a_branch" not in found


def test_every_condition_is_on_the_map_or_said_to_be_outside_it():
    inventory = {"conditions": {"C001": {"title": "a", "section": "S1"}, "C009": {"title": "b", "section": "S2"},
                                "C010": {"title": "c", "section": "S2"}}}
    extra = {"account": {"C010": {"none": "pharmacy storage"}}}
    found, result = codes(store_with(copy.deepcopy(FRAME), extra), inventory)
    assert result["conditionCoverage"]["notAccounted"] == ["C009"]
    assert found["condition_not_accounted"]["section"] == "S2"
    assert result["conditionCoverage"]["notAboutVisitsWhy"] == {"C010": ["pharmacy storage"]}


def test_merging_keeps_both_values_when_sections_disagree_and_never_reuses_a_made_up_id():
    frame = copy.deepcopy(FRAME)
    frame["visits"][2]["timing"] = {"from": "V02", "window": "±7 days"}
    extra = {"visits": [{"id": "V03", "timing": {"window": "±5 days"}},
                        {"id": "V40", "name": "Unscheduled visit", "label": "unscheduled visit", "ev": {"primary": "u1"}}],
             "links": [{"id": "new:L1", "name": "MAY_HAPPEN_ANY_TIME", "from": "V02", "to": "V40", "changes": ["when"],
                        "ev": {"primary": "u1"}}],
             "remove": [{"id": "E01", "why": "not an event in this protocol"}],
             "evidence": {"u1": ev(1, FOLLOW)}}
    store = store_with(frame, extra)
    window = store["visits"]["V03"]["timing"]["window"]
    assert window["v"] == "±7 days" and window["also"][0]["v"] == "±5 days"
    assert store["conflicts"][0]["where"] == "V03.timing.window"
    new = store["renamed"][0]
    assert new["given"] == "V40" and new["as"] == "V07" and store["visits"]["V07"]["name"] == "Unscheduled visit"
    assert store["links"]["L001"]["to"] == "V07"  # the reference to the made-up id followed it
    assert store["events"]["E01"]["removed"]["why"] == "not an event in this protocol"
    assert "E01" not in mdl.active(store, "events")


# ------------------------------------------------------------------------------------------------
# The condition list keeps what the AI writes (ci-3)

def test_the_condition_list_keeps_unlisted_values_and_fields():
    from app.protocol_v3.conditions.run import clean_reply, open_values

    parsed = {"conditions": [{"id": "c1", "title": "Hold dosing", "trigger": {"s": "stated", "v": "AST > 3x ULN"},
                              "population": {"s": "depends_on_cohort", "v": "B only"},
                              "actions": [{"text": "hold dose", "modality": "is_expected_to", "role": "optional_extra"}],
                              "related": [{"rel": "resets_clock_of", "ev": ["e1"]}, {"rel": "requires", "ev": ["e1"]}],
                              "status": "partly_stated", "recheck_interval": {"v": "weekly", "ev": ["e1"]},
                              "ev": {"primary": "e1"}}],
              "evidence": {"e1": {"page": 1, "quote": "x"}}}
    conditions, _ = clean_reply(parsed, "S1", "extract")
    c = conditions["c1"]
    assert [r["rel"] for r in c["related"]] == ["resets_clock_of", "requires"]
    assert c["actions"][0]["modality"] == "is_expected_to" and c["actions"][0]["role"] == "optional_extra"
    assert c["status"] == "partly_stated" and c["population"]["s"] == "depends_on_cohort"
    assert c["more"] == {"recheck_interval": {"v": "weekly", "ev": ["e1"]}}
    found = open_values(conditions, [])
    assert found["relation"]["resets_clock_of"]["count"] == 1 and "requires" not in found["relation"]
    assert set(found) == {"relation", "modality", "role", "status", "fieldState", "extraField"}


def test_ci2_is_kept_word_for_word_and_ci3_adds_open_values():
    import hashlib

    from app.protocol_v3.conditions import requests as rq

    # The NCT02365467 list (2026-11-30) was made with ci-2: its saved replies are reused only with this exact text.
    assert hashlib.sha256(rq.instructions("ci-2").encode()).hexdigest() == \
        "90697ad781e04161dbee200c7b00f2e5c3dcd1677a27de6e3a358a572496763f"
    ci3 = rq.instructions("ci-3")
    assert rq.INSTRUCTIONS_VERSION == "ci-3" and rq.OPEN_VALUES in ci3
    assert "never use \"other\" for a relation you can name" in ci3 and '"more":{"name"' in ci3
    assert "| other\n" not in ci3 and "| other\n" in rq.instructions("ci-2")


# ------------------------------------------------------------------------------------------------
# Theory test: the NCT01852942 answer key's own structure, written the way the AI is told to write it, must form
# exactly the key's complete paths (docs/audits/nct01852942-visit-path-reference-2026-12-01.json).

def key_as_map():
    from pathlib import Path

    key = json.loads((Path(__file__).resolve().parents[2] / "docs" / "audits" /
                      "nct01852942-visit-path-reference-2026-12-01.json").read_text(encoding="utf-8"))
    K = {k["id"]: k for k in key["visits"]}
    order = ["KV22", "KV24", "KV01", "KV02", "KV03", "KV04", "KV05", "KV14", "KV06", "KV07", "KV08", "KV09", "KV10",
             "KV11", "KV12", "KV13", "KV15", "KV16", "KV17", "KV18", "KV19", "KV20", "KV23", "KV25", "KV26", "KV27", "KV28"]
    vid = {k: k.replace("KV", "V") for k in order}
    visits = [{"id": vid[k], "name": K[k]["names"][0], "seq": i + 1, "forEveryone": False, "ev": {"primary": "q"},
               **({"entry": True} if K[k].get("entry") else {}), **({"end": True} if K[k].get("end") else {})}
              for i, k in enumerate(order)]
    hiv, ctl, extra = key["paths"][0]["visits"], key["paths"][3]["visits"], key["paths"][5]["visits"]

    def adds(ks):
        return {"adds": [vid[k] for k in ks]}

    def branch(bid, name, decided, options, otherwise=None, exclusive=True):
        b = {"id": bid, "name": name, "decided": decided, "exclusive": exclusive, "ev": {"primary": "q"},
             "options": [{"id": f"o{i + 1}", "label": label, "then": then} for i, (label, then) in enumerate(options)]}
        if otherwise is not None:
            b["otherwise"] = {"label": otherwise, "then": {}}
        return b

    branches = [
        branch("B01", "Cohort", {"at": "start"}, [("HIV infected", adds(hiv)), ("original control", adds(ctl)),
                                                  ("additional control", adds(extra))]),
        branch("B02", "HIV eligibility", {"at": "V01"}, [("eligible", {}), ("does not qualify", {"ends": True})]),
        branch("B03", "Control eligibility", {"at": "V22"}, [("eligible", {}), ("does not qualify", {"ends": True})]),
        branch("B04", "Additional control eligibility", {"at": "V24"}, [("eligible", {}), ("does not qualify", {"ends": True})]),
        branch("B05", "Randomization", {"at": "V03"}, [("losartan", {}), ("placebo", {})]),
        branch("B06", "Two-photon sub-study", {"at": "V01"}, [("in", {}), ("not in", {})]),
        branch("B07", "MRI sub-study", {"at": "V01"}, [("in", adds(["KV02"])), ("not in", {})]),
        branch("B08", "When the dose is increased", {"at": "V05"}, [("at Day 14", adds(["KV14"])), ("at Month 1", adds(["KV14"])),
                                                                     ("at Month 3", adds(["KV14"])), ("stays at 50 mg", {})]),
        branch("B09", "Withdrawal", {"event": "E01", "from": "V01", "to": "V13"},
               [("withdraws", {"ends": True, **adds(["KV16", "KV17"])})], "stays"),
        branch("B10", "Pregnancy", {"from": "V01", "to": "V13"}, [("pregnant", {"ends": True, **adds(["KV18"])})], "no"),
        branch("B11", "Related adverse event", {"from": "V03", "to": "V13"}, [("AE", adds(["KV15"]))], "none", False),
        branch("B12", "Unscheduled visit", {"from": "V01", "to": "V13"}, [("needed", adds(["KV19"]))], "not needed", False),
        branch("B13", "Drug interaction", {"from": "V06", "to": "V13"}, [("found", adds(["KV20"]))], "none", False),
    ]
    store = mdl.new_store()
    evidence = {"q": {"page": 27, "quote": "x", "check": {"state": "exact"}}}
    mdl.merge_reply(store, {"visits": visits, "events": [{"id": "E01", "name": "Withdrawal", "ev": {"primary": "q"}}],
                            "branches": branches}, evidence, "S01", "frame", frame=True)
    return key, vid, store


def test_the_answer_keys_structure_forms_exactly_its_complete_paths():
    key, vid, store = key_as_map()
    result = Checker(store, {}, {"tables": [], "note": ""}, {}).run()
    problems = [p for p in result["problems"] if p["level"] != "info" and p["code"] != "event_not_used"]
    assert problems == []
    got = {tuple(p["visits"]): p for p in result["paths"]["paths"]}
    expected = {tuple(vid[v] for v in p["visits"]) for p in key["paths"]}
    hiv_with_call = [v for v in key["paths"][0]["visits"]]
    hiv_with_call.insert(hiv_with_call.index("KV05") + 1, "KV14")
    mri_with_call = list(hiv_with_call)
    mri_with_call.insert(1, "KV02")
    expected |= {tuple(vid[v] for v in hiv_with_call), tuple(vid[v] for v in mri_with_call)}
    assert set(got) == expected and len(got) == 9
    # The blinded arms and the two-photon sub-study change no visit: one path, several ways to it.
    plain = got[tuple(vid[v] for v in key["paths"][0]["visits"])]
    assert len(plain["ways"]) == 4 and plain["end"] == {"how": "end_visit", "visit": "V13"}
    # A screen failure takes no later decision (no MRI after leaving), and ends at its decision.
    assert got[("V01",)]["end"]["how"] == "ended_by_option"
    # Any-time events are overlays on the paths they can reach, not multiplied into them.
    assert {o["branch"] for o in result["paths"]["overlays"]} == {"B09", "B10", "B11", "B12", "B13"}
    assert "B09.o1" in plain["overlays"] and "B09.o1" not in got[("V22", "V23")]["overlays"]


def test_a_vi1_estimate_needs_no_condition_list_but_a_vi1_run_does(tmp_path):
    from app.protocol_v3.conditions.run import StopRun

    folder = build_step1(tmp_path / "step1", protocol_pdf())  # no condition list at all
    with pytest.raises(StopRun):
        VisitRun(folder, tmp_path / "v", Scripted(responder()), VisitSettings(per_minute=6000, instructions="vi-1"),
                 log=lambda m: None)
    run = VisitRun(folder, tmp_path / "v", None, VisitSettings(per_minute=6000, instructions="vi-1"), log=lambda m: None,
                   plan_only=True)
    run.read_inputs()
    plan = run.plan()
    assert plan["beforeConditionList"] and plan["sections"] == len(run.sections) >= 1
    assert run.tables["tables"] and plan["totals"]["calls"] >= 1 + 2 * len(run.sections)


def test_a_page_whose_number_cannot_be_read_is_not_a_missing_page():
    pages = [{"page": i + 1, "text": f"Page {i + 1} of 5"} for i in range(5)]
    pages[2]["text"] = ""  # a scanned page: its printed number cannot be read
    found = printed_pages({"pages": pages})
    assert found["partial"] is False and "could not be read on 1" in found["note"]
