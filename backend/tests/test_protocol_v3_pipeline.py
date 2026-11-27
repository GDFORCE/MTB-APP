"""Protocol markdown -> schema v3 pipeline, with a scripted model (no network, no credits)."""

import copy
import json
from pathlib import Path

import pytest

from app.protocol_v3 import checks
from app.protocol_v3.parse import split_pages
from app.protocol_v3.pipeline import Pipeline, ReplayClient

ROOT = Path(__file__).resolve().parents[2]
SHOWCASE = json.loads((ROOT / "docs/schemas/examples/v3/showcase-protocol.json").read_text(encoding="utf-8"))


class ScriptedModel:
    model = "scripted"

    def __init__(self, replies):
        self.replies = list(replies)
        self.prompts = []

    def json(self, prompt):
        self.prompts.append(prompt)
        if not self.replies:
            raise AssertionError("the pipeline asked more often than expected")
        return copy.deepcopy(self.replies.pop(0))


def markdown_for(evidence):
    """Pages that hold each showcase quote, one as a table row, with some filler text."""
    pages = {n: [f"Filler paragraph on page {n}."] for n in range(1, 13)}
    for evidence_id, item in evidence.items():
        quote = item["quote"]
        if evidence_id == "e_schedule":
            quote = f"| **Cycle visits** | {quote} |\n|---|---|"
        pages[item["page"]].append(quote)
    return "\n\n".join(f"<!-- Page {n} -->\n" + "\n\n".join(parts) for n, parts in pages.items())


def stage_replies(doc=SHOWCASE):
    doc = copy.deepcopy(doc)
    protocol = {k: v for k, v in doc["protocol"].items() if k != "primaryDocument"}
    evidence = {k: {f: v for f, v in e.items() if f not in ("document", "verification")} for k, e in doc["evidence"].items()}
    anchors = dict(doc["anchors"])
    day1 = anchors.pop("day1")
    frame = {"protocol": protocol, "calendars": doc["calendars"], "conventions": doc["conventions"], "tracks": doc["tracks"],
             "anchors": anchors, "facts": doc["facts"], "evidence": evidence, "openItems": {}}
    activities = {"activities": doc["activities"], "anchors": {"day1": day1}, "facts": {}, "evidence": {},
                  "openItems": doc["openItems"]}
    rules = {"rules": doc["rules"], "doses": doc["doses"], "precedence": doc["precedence"],
             "calculations": doc["calculations"], "activities": {}, "facts": {}, "evidence": {}, "openItems": {}}
    coverage = {"coverage": doc["coverage"], "openItems": {}, "evidence": {}}
    return [frame, activities, rules, coverage]


def run(replies, tmp_path=None, max_repairs=2, markdown=None):
    model = ScriptedModel(replies)
    pipeline = Pipeline(model, calls_dir=(tmp_path / "calls") if tmp_path else None, max_repairs=max_repairs)
    document, report = pipeline.run(markdown or markdown_for(SHOWCASE["evidence"]), source_name="syn.pdf", source_bytes=b"%PDF-1.7 synthetic")
    return document, report, model


def test_split_pages():
    pages = split_pages("<!-- Page 1 -->\nalpha\n\n<!-- Page 2 -->\nbeta\n")
    assert pages == {1: "alpha", 2: "beta"}
    assert split_pages("no markers") == {1: "no markers"}


def test_quotes_match_through_markdown_tables_and_symbols():
    page = "| **ANC** | ≥ 1.5 × 10^9/L – before dosing |\n|---|---|"
    assert checks.quote_found("ANC >= 1.5 x 10^9/L - before dosing", page)
    assert checks.quote_found("ANC ... before dosing", page)
    assert not checks.quote_found("ANC >= 2.0", page)
    assert checks.locate_quote("beta", 1, {1: "alpha", 2: "beta"}) == 2
    # Comparison signs are text, not tags (a "<" ... ">" stretch must not disappear).
    page = ("7. Screening systolic blood pressure < 110.\n8. eGFR of < 30 ml/min\n"
            "9. AST and/or ALT > 3 times the upper limit of normal<br>")
    assert checks.quote_found("Screening systolic blood pressure < 110.", page)
    assert checks.quote_found("AST and/or ALT > 3 times the upper limit of normal", page)


def test_full_run_gives_a_valid_document(tmp_path):
    document, report, model = run(stage_replies(), tmp_path)
    assert report["valid"], report["errors"]
    assert len(model.prompts) == 4
    for kind in ("activities", "rules", "tracks", "facts", "anchors"):
        assert set(document[kind]) == set(SHOWCASE[kind])
    assert report["quotes"]["found"] == report["quotes"]["checked"] == len(SHOWCASE["evidence"])
    assert all(e["verification"] == "exact_text" for e in document["evidence"].values())
    assert {c["topic"] for c in document["coverage"]} == set(checks.topics())
    assert report["coverageStates"]["unreviewed"] == len(checks.topics()) - len(SHOWCASE["coverage"]) + 1
    assert document["protocol"]["primaryDocument"] == "protocol_pdf"
    assert len(list((tmp_path / "calls").glob("*.reply.json"))) == 4
    # The protocol text is left out of saved prompts.
    assert "Filler paragraph" not in (tmp_path / "calls" / "01-frame-0.prompt.txt").read_text(encoding="utf-8")
    # The stage 2 prompt lists what stage 1 used but did not define.
    assert "anchors: day1" in model.prompts[1]


def test_schema_problems_go_back_to_the_model(tmp_path):
    replies = stage_replies()
    broken = copy.deepcopy(replies[0])
    del broken["tracks"]["cycle"]["repeat"]["count"]
    document, report, model = run([broken] + replies, tmp_path)
    assert report["valid"], report["errors"]
    assert len(model.prompts) == 5
    assert "PROBLEMS FOUND" in model.prompts[1] and "tracks.cycle" in model.prompts[1]
    assert report["stages"][0]["attempts"][0]["fatal"] == 1
    assert report["stages"][0]["attempts"][1]["fatal"] == 0
    assert "cycle" in document["tracks"]


def test_what_never_fits_is_left_out_and_flagged():
    replies = stage_replies()
    bad = copy.deepcopy(replies[1])
    bad["activities"]["mystery_visit"] = {"label": "Mystery", "kind": "visit", "schedule": {"kind": "sometimes"}, "source": ["e_schedule"]}
    document, report, model = run([replies[0], bad, bad, bad, replies[2], replies[3]])
    assert report["valid"], report["errors"]
    assert "mystery_visit" not in document["activities"]
    flagged = document["openItems"]["oi_not_saved_activities_mystery_visit"]
    assert flagged["blocking"] and flagged["source"] == ["e_schedule"]
    assert report["stages"][1]["rejected"][0]["id"] == "mystery_visit"
    assert len(report["stages"][1]["attempts"]) == 3
    assert "survival_call" in document["activities"]  # the rest of the stage is kept


def test_quotes_are_checked_and_pages_corrected():
    replies = stage_replies()
    replies[0]["evidence"]["e_cycles"]["page"] = 3  # really on page 5
    made_up = copy.deepcopy(replies[0])
    made_up["evidence"]["e_cycles"]["page"] = 3
    made_up["evidence"]["e_extra"] = {"page": 2, "quote": "A sentence the protocol does not contain.", "kind": "text"}
    made_up["facts"]["consent"]["source"] = ["e_screening", "e_extra"]
    document, report, model = run([made_up, made_up, made_up] + replies[1:])
    assert report["valid"], report["errors"]
    assert "quote is not on page 2" in model.prompts[1]
    assert document["evidence"]["e_cycles"]["page"] == 5
    assert {"evidence": "e_cycles", "from": 3, "to": 5} in report["quotes"]["pageCorrected"]
    assert document["evidence"]["e_extra"]["verification"] == "awaiting_review"
    assert report["quotes"]["notFound"][0]["evidence"] == "e_extra"


def test_ids_never_defined_are_resolved_at_the_end():
    replies = stage_replies()
    replies[2]["doses"] = {}
    replies[2]["calculations"] = {}
    replies[2]["rules"] = {k: v for k, v in replies[2]["rules"].items() if k not in ("r_tox_limit", "r_restart")}
    document, report, model = run(replies)
    assert report["valid"], report["errors"]
    assert "allocationCalculation" not in document["protocol"]["design"]
    for gone in ("dose", "day8_dose"):
        assert gone not in document["activities"]
        assert f"oi_not_saved_activities_{gone}" in document["openItems"]
    assert {d["missing"] for d in report["dropped"]} >= {"drug_a_levels"}


def test_unexpected_keys_and_non_objects_are_reported():
    replies = stage_replies()
    odd = copy.deepcopy(replies[3])
    odd["notes"] = ["something"]
    document, report, model = run(replies[:3] + [odd, odd, odd])
    assert "Unexpected key 'notes'" in report["stages"][3]["attempts"][0]["problems"][0]
    assert report["valid"]
    # A stage 1 reply that is not an object: later stages then refer to things nobody defined,
    # are asked to fix them, and what still does not resolve is left out and flagged.
    document, report, model = run([[]] * 3 + [replies[1]] * 3 + [replies[2]] * 3 + [replies[3]] * 3)
    assert report["stages"][0]["unplacedProblems"]
    assert "oi_not_saved_protocol_stage_frame" in document["openItems"]
    assert report["valid"], report["errors"]


def test_replay_reuses_saved_replies(tmp_path):
    first, _, _ = run(stage_replies(), tmp_path)
    replay = Pipeline(ReplayClient(tmp_path / "calls"))
    second, report = replay.run(markdown_for(SHOWCASE["evidence"]), source_name="syn.pdf", source_bytes=b"%PDF-1.7 synthetic")
    assert report["valid"] and second == first


@pytest.mark.parametrize("stage", ["frame", "activities", "rules", "coverage"])
def test_prompts_carry_schema_rules_and_reply_keys(stage):
    from app.protocol_v3.prompts import STAGES, stage_prompt

    prompt = stage_prompt(stage, "<!-- Page 1 -->\ntext", checks.schema(), {"evidence": {}}, [])
    assert prompt.startswith("PROTOCOL TEXT")
    assert '"$defs"' in prompt and "RULES FOR EVERY STAGE" in prompt
    assert prompt.rstrip().endswith(", ".join(STAGES[stage]["keys"]) + ".")
