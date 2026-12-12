"""brief.md is the full description, brief.json only an index, and the template writer works from the text
(2026-12-09, docs/brief-full-detail-coder-prompt-2026-12-09.md).

A synthetic protocol whose logic does not fit the JSON fields:
- the response question is asked at Week 4 in arm A but at Week 8 in arm B (brief.json's input `stage` holds one visit);
- the follow-up visit is 30 days after treatment stop or withdrawal, whichever comes first (a relation holds one `frm`).
A template written from the JSON's shape alone fails the check; one written from the text passes; a disagreement whose
quote is not on its page fails."""
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import template_runner as tr  # noqa: E402
import template_writer as tw  # noqa: E402

BRIEF = {
    "time_convention": {"anchor_visit": "SCR", "day_zero_exists": True},
    "schedules": [{"id": "A", "name": "Arm A"}, {"id": "B", "name": "Arm B"}],
    "visits": [{"id": "SCR", "name": "Screening", "day": 0, "anchor": "SCR", "period": "S"},
               {"id": "A_W4", "name": "Arm A Week 4", "day": 28, "anchor": "SCR", "period": "T", "schedule": "A"},
               {"id": "B_W8", "name": "Arm B Week 8", "day": 56, "anchor": "SCR", "period": "T", "schedule": "B"},
               {"id": "EXT", "name": "Extension", "day": 84, "anchor": "SCR", "period": "X"},
               {"id": "FU", "name": "Follow-up", "day": None, "anchor": "E1", "period": "F"}],
    "inputs": [{"id": "start_date", "type": "date", "stage": "initial", "triggers": []},
               {"id": "arm", "type": "choice", "stage": "SCR", "choices": ["A", "B"], "triggers": ["D1"]},
               # the JSON can only say one visit; the protocol asks it at Week 4 (A) or Week 8 (B)
               {"id": "resp", "type": "choice", "stage": "A_W4", "choices": ["yes", "no"], "triggers": ["D2"],
                "more": [{"what": "asked per arm", "text": "assessed at Week 4 in Arm A and at Week 8 in Arm B",
                          "pages": [2]}]}],
    "decisions": [{"id": "D1", "what": "arm", "at": "SCR", "values": ["A", "B"], "changes_dates": True},
                  {"id": "D2", "what": "response", "at": "A_W4", "values": ["yes", "no"], "changes_dates": True}],
    "events": [{"id": "E1", "name": "Treatment stop", "inputs": [], "changes_dates": True},
               {"id": "E2", "name": "Withdrawal", "inputs": [], "changes_dates": True}],
    # the JSON can only say one source; the protocol says whichever comes first
    "relations": [{"frm": "E1", "to": "FU", "rule": "FU = E1 + 30 days",
                   "more": [{"what": "whichever first", "text": "30 days after treatment stop or withdrawal, whichever "
                             "comes first", "pages": [3]}]}],
}
MD = """### Scheduling rules for the programmer
S1 [SCR, A_W4, B_W8] WHEN always -> SCR = start_date; A_W4 = SCR + 28 days; B_W8 = SCR + 56 days | inputs: start_date | source: p1
S2 [D1, A_W4, B_W8] WHEN arm = A -> A_W4 kept, B_W8 not applicable; arm = B -> B_W8 kept, A_W4 not applicable | inputs: arm | source: p1
S3 [D2, A_W4, B_W8, EXT] WHEN resp = no -> EXT cancelled, participation ends at that visit (asked at A_W4 in arm A, B_W8 in arm B) | inputs: resp | source: p2
S4 [FU] WHEN E1 or E2 happens -> FU = 30 days after the earlier of E1 and E2 | inputs: events | source: p3
### All patient paths
P1 arm A: SCR, A_W4 (resp asked there), EXT.
P2 arm B: SCR, B_W8 (resp asked there), EXT.
"""
PAGES = {
    "1": {"md": "=== PAGE 1 ===\n[p1_b1] Visits are counted from screening.", "text": ""},
    "2": {"md": "=== PAGE 2 ===\n[p2_b1] Response is assessed at Week 4 in Arm A and at Week 8 in Arm B.", "text": ""},
    "3": {"md": "=== PAGE 3 ===\n[p3_b1] The follow-up visit takes place 30 days after the end of treatment or "
                "withdrawal, whichever comes first.", "text": ""},
}

# A template written from the text: the question moves with the arm, FU counts from the earlier event.
FROM_TEXT = '''from datetime import date, timedelta
RULES = ("S1", "S2", "S3", "S4")


def nominal_dates(a):
    return {"SCR": a.isoformat(), "A_W4": (a + timedelta(days=28)).isoformat(), "B_W8": (a + timedelta(days=56)).isoformat(),
            "EXT": (a + timedelta(days=84)).isoformat()}


def _fu_from(events):
    days = [e["date"] for e in events if e.get("id") in FOLLOW_UP_FROM]
    return min(days) if days else None


FOLLOW_UP_FROM = ("E1", "E2")
COUNTED_FROM = {"SCR": "start_date", "A_W4": "SCR", "B_W8": "SCR", "EXT": "SCR"}


def generate_schedule(inp, today):
    a = date.fromisoformat(inp["start_date"])
    arm, resp = inp.get("arm"), inp.get("resp")
    done = inp.get("actual_visit_dates") or {}
    missed = inp.get("missed_visits") or {}
    ask_at = {"A": "A_W4", "B": "B_W8"}.get(arm)
    nominal = nominal_dates(a)
    ended = None
    rows = []
    for v in ("SCR", "A_W4", "B_W8", "EXT"):
        other = arm is not None and v in ("A_W4", "B_W8") and v != ask_at
        status = ("done" if v in done else "missed" if v in missed else "not_applicable" if other
                  else "cancelled" if v == "EXT" and resp == "no" else "planned")
        conds = [{"rule": "S1", "state": "always"},
                 {"rule": "S2", "state": "waiting" if arm is None else "met"},
                 {"rule": "S3", "state": "waiting" if resp is None else ("met" if resp == "no" else "not_met")}]
        rows.append({"id": v, "visit": v, "n": 1, "status": status, "target": None if other else nominal[v],
                     "actual": done.get(v), "rules": ["S1"], "conditions": conds, "counted_from": COUNTED_FROM[v]})
    if resp == "no" and ask_at:
        ended = {"date": done.get(ask_at) or nominal[ask_at], "why": "no response", "rules": ["S3"]}
    first = _fu_from(inp.get("events") or [])
    if first:
        fu = (date.fromisoformat(first) + timedelta(days=30)).isoformat()
        source = min((e for e in inp.get("events") or [] if e.get("id") in FOLLOW_UP_FROM), key=lambda e: e["date"])["id"]
        rows.append({"id": "FU", "visit": "FU", "n": 1, "status": "done" if "FU" in done else "planned", "target": fu,
                     "counted_from": source,
                     "actual": done.get("FU"), "rules": ["S4"], "conditions": [{"rule": "S4", "state": "met"}]})
    for r in rows:
        if first and r["visit"] != "FU" and r["status"] == "planned" and r["target"] and r["target"] > first:
            r["status"] = "cancelled"
    out = {"visits": rows, "ended": ended, "flags": [], "pending_inputs": []}
    if arm == "B":
        out["inputs_at"] = {"resp": "B_W8"}
    return out


PATH_EXAMPLES = {"P1": {"start_date": "2027-01-04", "arm": "A", "today": "2027-01-05"},
                 "P2": {"start_date": "2027-01-04", "arm": "B", "today": "2027-01-05"}}
RULE_EXAMPLES = {"S3": {"start_date": "2027-01-04", "arm": "A", "resp": "no", "today": "2027-02-02"},
                 "S4": {"start_date": "2027-01-04", "arm": "A", "events": [{"id": "E2", "date": "2027-01-10"},
                                                                          {"id": "E1", "date": "2027-01-20"}],
                        "today": "2027-01-21"}}
BRIEF_DISAGREEMENTS = [
    {"item": "resp", "json_says": "asked at A_W4", "text_says": "Week 4 in Arm A, Week 8 in Arm B", "page": 2,
     "quote": "Response is assessed at Week 4 in Arm A and at Week 8 in Arm B", "used": "text"},
    {"item": "FU", "json_says": "FU = E1 + 30 days", "text_says": "30 days after the earlier of E1 and E2", "page": 3,
     "quote": "30 days after the end of treatment or withdrawal, whichever comes first", "used": "text"},
]
'''

# The same template written from the JSON's shape alone: resp only where its `stage` says, FU only from E1, and no
# account of where the JSON was narrower than the text.
FROM_JSON = (FROM_TEXT.replace('FOLLOW_UP_FROM = ("E1", "E2")', 'FOLLOW_UP_FROM = ("E1",)')
             .replace('    if arm == "B":\n        out["inputs_at"] = {"resp": "B_W8"}\n', '')
             .split("BRIEF_DISAGREEMENTS = [")[0])


def _check(code, pages=PAGES):
    return tr.check_detail(code, MD, BRIEF, pages)


def test_the_template_written_from_the_text_passes_and_lists_where_it_followed_the_text():
    ok, lines, cov = _check(FROM_TEXT)
    assert ok, "\n".join(lines)
    assert [d["item"] for d in cov["disagreements"]] == ["resp", "FU"]
    assert all(d["quote_found"] is True for d in cov["disagreements"])
    assert {(x["kind"], x["id"], x["what"]) for x in cov["more"]} == {("inputs", "resp", "asked per arm"),
                                                                      ("relations", "E1", "whichever first")}
    # the follow-up really counts from the earlier event
    out = tr.load(FROM_TEXT).generate_schedule(FROM_TEXT and {"start_date": "2027-01-04", "arm": "A", "events": [
        {"id": "E2", "date": "2027-01-10"}, {"id": "E1", "date": "2027-01-20"}]}, "2027-01-21")
    assert [r["target"] for r in out["visits"] if r["visit"] == "FU"] == ["2027-02-09"]


def test_the_template_written_from_the_json_shape_alone_fails():
    ok, lines, _ = _check(FROM_JSON)
    text = "\n".join(lines)
    assert not ok
    # arm B's patients would never be asked the response: the question sits at another arm's visit
    assert "D2 (resp) changes this patient's schedule but is asked at A_W4, which is not_applicable" in text
    assert "BRIEF_DISAGREEMENTS is not defined" in text
    # FU counted from E1 only: a withdrawal (E2) alone changes nothing, which the check lists to review
    assert "E2 (Withdrawal): the brief says it changes dates, but no simulated patient's visits changed" in text


def test_a_disagreement_whose_quote_is_not_on_its_page_fails():
    wrong = FROM_TEXT.replace('"page": 3,', '"page": 1,')
    ok, lines, cov = _check(wrong)
    assert not ok and any("the quote is not on page 1" in line for line in lines)
    assert [d["quote_found"] for d in cov["disagreements"]] == [True, False]
    incomplete = FROM_TEXT.replace('"used": "text"},\n]', '"used": ""},\n]')
    ok, lines, _ = _check(incomplete)
    assert not ok and any("FU: missing used" in line for line in lines)


def test_quotes_are_matched_by_whole_words_across_markup():
    page = {"md": "=== PAGE 9 ===\n[p9_b1] Week 14 (±3 days) visit.", "text": ""}
    assert tr.quote_on_page("Week 14 (±3 days)", page)
    assert tr.quote_on_page("Week 14 ... visit", page)
    assert not tr.quote_on_page("Week 1", page)


def test_the_writer_reads_brief_md_brief_json_and_the_protocol_pages(tmp_path, monkeypatch):
    h = tmp_path / "handoff"
    h.mkdir()
    (h / "brief.md").write_text(MD, encoding="utf-8")
    (h / "brief.json").write_text(json.dumps(BRIEF), encoding="utf-8")
    (h / "protocol_pages.json").write_text(json.dumps(PAGES), encoding="utf-8")
    monkeypatch.setattr(tw, "prompt", lambda name: "PROMPT")
    prefix, sent = tw.request_prefix(tmp_path)
    assert MD in prefix and json.dumps(BRIEF, separators=(",", ":")) in prefix
    assert sent["pages_sent"] == "whole protocol" and sent["pages"] == [1, 2, 3] and "whichever comes first" in prefix
    monkeypatch.setattr(tw, "PROTOCOL_TOKENS", 5)          # too big: only the pages the brief cites (2 and 3)
    prefix, sent = tw.request_prefix(tmp_path)
    assert sent["pages_sent"] == "pages the brief cites" and sent["pages"] == [2, 3]
    assert "Visits are counted from screening" not in prefix and "whichever comes first" in prefix

    class Fake:
        def __init__(self):
            self.prefixes = []

        async def call(self, *, prefix, out, **_):
            self.prefixes.append(prefix)
            return out(code=FROM_TEXT, notes="ok", **({"edits": []} if "edits" in out.model_fields else {}))
    llm = Fake()
    meta = asyncio.run(tw.write_template(tmp_path, llm))
    assert meta["check"]["passed"] is True, meta["check"]["report"]
    assert meta["request"]["pages"] == [2, 3] and "whichever comes first" in llm.prefixes[0]
    saved = json.loads((tmp_path / "template" / "request.json").read_text(encoding="utf-8"))
    assert saved["brief_json_tokens"] > 0 and saved["protocol_tokens_sent"] > 0
    walk = (tmp_path / "template" / "walkthrough.md").read_text(encoding="utf-8")
    assert "BRIEF_DISAGREEMENTS" in walk and "whichever comes first" in walk and "asked per arm" in walk


def test_the_narrative_must_say_where_each_question_is_asked_on_every_schedule():
    import narrative
    problems = narrative._where_problems(["A", "B"])
    fact = {"kind": "input", "must_name": ["resp"]}
    assert problems("where/input/resp", fact, ["resp is asked at A_W4 (p2)"]) == [
        "does not say what happens on schedule `A` (name it, or say it is the same on every schedule)",
        "does not say what happens on schedule `B` (name it, or say it is the same on every schedule)"]
    assert problems("where/input/resp", fact, ["resp: arm A at A_W4, arm B at B_W8 (p2)"]) == []
    assert problems("where/input/resp", fact, ["resp: asked at Week 4 on every arm"]) == []
    assert problems("where/input/resp", fact, ["asked at Week 4 on every arm"]) == ["does not name `resp`"]
    assert problems("where/visit/FU", {"kind": "visit", "must_name": ["FU"]}, ["FU: 30 days after E1 or E2"]) == []


def test_old_briefs_load_and_more_is_required_in_the_schema():
    import schema
    assert "more" in schema.Visit.model_json_schema()["required"]
    assert schema.InputField.model_validate({"id": "x", "type": "bool", "stage": "initial", "choices": None,
                                             "triggers": [], "note": None}).more == []


def test_a_date_counted_from_a_visit_that_will_not_happen_fails():
    """The template says what each row is counted from; counting arm B's Week 8 from arm A's Week 4 (not_applicable for
    arm B) leaves a planned date on nothing."""
    ok, lines, _ = _check(FROM_TEXT.replace('"B_W8": "SCR"', '"B_W8": "A_W4"'))
    assert not ok and any("B_W8 is counted from A_W4, which will not happen for this patient" in line for line in lines)
    ok, lines, _ = _check(FROM_TEXT.replace('"EXT": "SCR"', '"EXT": "E9"'))
    assert not ok and any("EXT is counted from E9, which has not happened for this patient" in line for line in lines)
