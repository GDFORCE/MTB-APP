"""Condition inventory (app/protocol_v3/conditions) on a protocol PDF built here, with a scripted model.

No network and no cost: the scripted model answers each task with a saved reply and provider-shaped usage.
These tests prove the plumbing (sections, identical cached prefix, quotation checks and fixes, cut-short
handling, reuse of saved replies, review, consolidation, usage and cost); not the model's judgement.
"""

import json
from pathlib import Path

import fitz
import pytest

from app.protocol_v3 import parse
from app.protocol_v3.conditions import requests as rq
from app.protocol_v3.conditions import sections as sec_mod
from app.protocol_v3.conditions import usage as us
from app.protocol_v3.conditions import verify
from app.protocol_v3.conditions.run import Run, Settings, StopRun

TOX = "Participants experiencing Grade 3 treatment-related toxicity must interrupt study treatment."
RESUME = "Treatment may resume when toxicity resolves to Grade 1 or below."
LABS = "An additional laboratory assessment must be performed within 48 hours of treatment interruption."
PREG_A = "A participant who becomes pregnant must stop study treatment and the pregnancy must be reported"
PREG_B = "to the sponsor within 24 hours of the site becoming aware of it."
EXCEPTION = "In Cohort B, treatment interruption is not required for Grade 3 rash."
FILLER = ("This section describes the study in general terms for the investigators and the site staff, "
          "including background information that is useful for understanding the trial design. ")


def _lines(sentence, width=80):
    out, line = [], ""
    for word in sentence.split():
        if len(line) + len(word) + 1 > width:
            out.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    return out + [line]


def page(*parts):
    """parts: ("h", text) for a bold heading, ("t", text) for body text."""
    def draw(p):
        y = 72
        for kind, text in parts:
            for line in _lines(text):
                p.insert_text((72, y), line, fontsize=13 if kind == "h" else 10,
                              fontname="hebo" if kind == "h" else "helv")
                y += 16
            y += 6
    return draw


def protocol_pdf(with_headings=True):
    h = (lambda t: ("h", t)) if with_headings else (lambda t: ("t", t))
    pages = [
        page(("t", "CLINICAL PROTOCOL XYZ-01"), ("t", FILLER * 2)),
        page(h("1. STUDY TREATMENT"), ("t", FILLER), h("1.1 Dose Modification"), ("t", TOX),
             h("1. Patients must be 18 years or older"), ("t", FILLER)),
        page(h("2. SAFETY"), ("t", RESUME), ("t", LABS), ("t", FILLER)),
        page(h("3. PREGNANCY"), ("t", FILLER), ("t", PREG_A)),
        page(("t", PREG_B), h("APPENDIX A"), ("t", EXCEPTION)),
    ]
    doc = fitz.open()
    for draw in pages:
        draw(doc.new_page(width=612, height=792))
    data = doc.tobytes()
    doc.close()
    return data


@pytest.fixture
def step1(tmp_path):
    data = protocol_pdf()
    folder = tmp_path / "step1"
    folder.mkdir()
    pages, markdown, summary = parse.build(data, None)
    assert summary["delivery"]["ok"]
    (folder / "source.pdf").write_bytes(data)
    (folder / "pages.json").write_text(json.dumps(pages), encoding="utf-8")
    (folder / "protocol.md").write_text(markdown, encoding="utf-8")
    return folder


class Scripted:
    """Answers tasks from a function; records every request; usage shaped like the provider's."""

    model = "gpt-6-sol"
    reasoning_effort = "medium"
    cache_ttl = "12h"

    def __init__(self, respond, prewarm_supported=True):
        self.respond = respond
        self.prewarm_supported = prewarm_supported
        self.requests = []
        self.breakpoints = []
        self.prewarmed = 0
        self.notes = []

    def _usage(self, messages, cached):
        total = sum(len(m["content"]) for m in messages) // 4
        prefix = sum(len(m["content"]) for m in messages[:2]) // 4
        return {"input_tokens": total, "input_tokens_details": {"cached_tokens": prefix if cached else 0,
                                                                "cache_write_tokens": 0},
                "output_tokens": 120, "output_tokens_details": {"reasoning_tokens": 40}}

    def prewarm(self, prefix, breakpoints=()):
        if not self.prewarm_supported:
            return None
        self.prewarmed += 1
        self.prewarm_breakpoints = breakpoints
        size = sum(len(m["content"]) for m in prefix) // 4
        return {"text": "", "status": "complete", "usage": {
            "input_tokens": size, "input_tokens_details": {"cached_tokens": 0, "cache_write_tokens": size},
            "output_tokens": 0}, "latency": 0.0}

    def call(self, messages, breakpoints=()):
        self.requests.append(messages)
        self.breakpoints.append(tuple(breakpoints))
        answer = self.respond(messages[-1]["content"])
        status = "complete"
        if isinstance(answer, tuple):
            answer, status = answer
        return {"text": json.dumps(answer) if status == "complete" else "{\"conditions\": [", "status": status,
                "usage": self._usage(messages, cached=self.prewarmed > 0 or len(self.requests) > 1), "latency": 0.01}


def section_of(task):
    for line in task.splitlines():
        if line.startswith("TARGET: section "):
            return line.split()[2].rstrip(",")
    return None


def condition(cid, title, primary, actions, supporting=(), related=()):
    return {"id": cid, "title": title, "trigger": {"s": "stated", "v": title, "ev": [primary]},
            "population": {"s": "not_specified"}, "period": {"s": "not_specified"}, "criteria": {"s": "na"},
            "timing": {"s": "not_specified"}, "actions": actions,
            "ev": {"primary": primary, "supporting": list(supporting)}, "related": list(related), "status": "identified"}


def action(text, modality="must", ev="e1"):
    return {"text": text, "role": "required", "modality": modality, "kind": "treatment", "ev": [ev]}


def find_section(run, title):
    return next(s for s in run.sections if any(title in h for h in s.headings))


def default_responder(run_holder):
    def respond(task):
        if task.startswith("TASK: EXTRACT"):
            sid = section_of(task)
            run = run_holder["run"]
            titles = next(s.headings for s in run.sections if s.id == sid) if sid in {s.id for s in run.sections} else []
            if any("Dose Modification" in t for t in titles) or any("STUDY TREATMENT" in t for t in titles):
                return {"conditions": [condition("c1", "Interrupt treatment for grade 3 toxicity", "e1",
                                                 [action("interrupt study treatment")], supporting=["e2"],
                                                 related=[{"rel": "resumes_after", "ev": ["e2"]}])],
                        "evidence": {"e1": {"page": 2, "part": "pdf_text", "quote": TOX},
                                     "e2": {"page": 3, "part": "pdf_text", "quote": RESUME}}}
            if any("SAFETY" in t for t in titles):
                return {"conditions": [condition("c1", "Resume after toxicity resolves", "e1",
                                                 [action("resume treatment", "may")]),
                                       condition("c2", "Labs within 48 hours of interruption", "e2",
                                                 [action("perform a laboratory assessment", ev="e2")])],
                        "evidence": {"e1": {"page": 3, "part": "pdf_text", "quote": RESUME},
                                     "e2": {"page": 3, "part": "pdf_text", "quote": LABS}}}
            return {"conditions": [], "evidence": {}, "none": "no condition"}
        if task.startswith("TASK: REVIEW"):
            return {"conditions": [], "evidence": {}}
        if task.startswith("TASK: CONSOLIDATE"):
            return {"duplicates": [], "related": [], "conflicts": []}
        if task.startswith("TASK: REPAIR"):
            return {"evidence": {}}
        raise AssertionError(task[:80])
    return respond


def make_run(step1, tmp_path, respond=None, settings=None, prewarm_supported=True, holder=None):
    holder = holder if holder is not None else {}
    client = Scripted(respond or default_responder(holder), prewarm_supported=prewarm_supported)
    run = Run(step1, tmp_path / "out", client, settings or Settings(parallel=2, per_minute=6000), log=lambda m: None)
    holder["run"] = run
    return run, client


# --------------------------------------------------------------------------------------------

def test_sections_follow_the_numbered_headings_and_own_every_character(step1, tmp_path):
    run, _ = make_run(step1, tmp_path)
    run.build_sections(allow_ai_outline=False)
    headings = [h for s in run.sections for h in s.headings]
    assert {"1. STUDY TREATMENT", "1.1 Dose Modification", "2. SAFETY", "3. PREGNANCY", "APPENDIX A"} <= set(headings)
    assert "1. Patients must be 18 years or older" not in headings  # breaks the numbering: a list item
    assert sec_mod.check_ownership(run.sections, run.pages_doc) == []
    safety = find_section(run, "2. SAFETY")
    assert "Grade 1 or below" in sec_mod.target_text(safety, run.records)


def test_every_request_shares_one_prefix_and_ends_with_its_task(step1, tmp_path):
    run, client = make_run(step1, tmp_path)
    result = run.execute()
    assert client.prewarmed == 1
    prefixes = {json.dumps(m[:2], sort_keys=True) for m in client.requests}
    assert len(prefixes) == 1
    assert all(m[0]["role"] == "developer" and m[1]["content"].startswith("PROTOCOL\n") for m in client.requests)
    assert all(m[-1]["content"].startswith("TASK: ") for m in client.requests)
    stages = {m[-1]["content"].split("\n", 1)[0] for m in client.requests}
    assert stages == {"TASK: EXTRACT", "TASK: REVIEW", "TASK: CONSOLIDATE"}
    assert result["conditions"] == 3


def test_quotations_are_checked_and_fixed_by_the_program_and_failures_go_back_once(step1, tmp_path):
    holder = {}
    base = default_responder(holder)

    def respond(task):
        if task.startswith("TASK: EXTRACT") and any("SAFETY" in h for h in find_section(holder["run"], "2. SAFETY").headings) \
                and section_of(task) == find_section(holder["run"], "2. SAFETY").id:
            return {"conditions": [condition("c1", "Resume", "e1", [action("resume", "may")],
                                             supporting=["e2", "e3", "e4", "e5"])],
                    "evidence": {
                        "e1": {"page": 3, "part": "pdf_text", "quote": RESUME},                       # exact
                        "e2": {"page": 3, "part": "pdf_text", "quote": TOX},                          # wrong page
                        "e3": {"page": 3, "part": "pdf_text", "quote": "Treatment must resume at once"},  # invented
                        "e4": {"page": 4, "part": "pdf_text", "quote": PREG_A + " " + PREG_B},        # runs over p4-p5
                        "e5": {"page": 3, "part": "pdf_text", "quote": "Treatment ... Grade 1"},        # stitched
                    }}
        if task.startswith("TASK: REPAIR"):
            assert '"e3"' in task and '"e5"' in task and '"e2"' not in task and '"e4"' not in task
            return {"evidence": {"e3": {"page": 3, "part": "pdf_text", "quote": LABS}, "e5": {"drop": True}}}
        return base(task)

    run, client = make_run(step1, tmp_path, respond, holder=holder)
    run.execute()
    inventory = json.loads((tmp_path / "out" / "inventory.json").read_text(encoding="utf-8"))
    states = {ev["quote"][:20]: ev["check"]["state"] for ev in inventory["evidence"].values()}
    assert states[RESUME[:20]] == "exact"
    tox = next(ev for ev in inventory["evidence"].values() if ev["quote"] == TOX and ev["section"] != "S02"
               and ev["check"]["state"] == "page_corrected")
    assert tox["page"] == 2 and tox["check"]["from"]["page"] == 3
    assert states[LABS[:20]] == "exact"  # repaired, then verified
    split = [ev for ev in inventory["evidence"].values() if ev["check"]["state"] == "split"]
    assert sorted(ev["page"] for ev in split) == [4, 5]
    assert any(ev["check"]["state"] == "dropped_by_model" for ev in inventory["evidence"].values())
    repairs = [m for m in client.requests if m[-1]["content"].startswith("TASK: REPAIR")]
    assert len(repairs) == 1


def test_a_reply_cut_short_splits_the_section_and_runs_both_halves(step1, tmp_path):
    holder = {}
    base = default_responder(holder)
    calls = {"n": 0}

    def respond(task):
        if task.startswith("TASK: EXTRACT") and section_of(task) == find_section(holder["run"], "3. PREGNANCY").id:
            calls["n"] += 1
            return {}, "cut_short"
        return base(task)

    run, _ = make_run(step1, tmp_path, respond, holder=holder)
    run.execute()
    coverage = json.loads((tmp_path / "out" / "reports" / "coverage.json").read_text(encoding="utf-8"))
    ids = [s["id"] for s in coverage["sections"]]
    preg = find_section(run, "3. PREGNANCY").id
    assert f"{preg}a" in ids and f"{preg}b" in ids and preg not in ids


def test_saved_replies_are_reused_and_successful_sections_are_not_called_again(step1, tmp_path):
    run, client = make_run(step1, tmp_path)
    run.execute()
    first_calls = len(client.requests)
    run2, client2 = make_run(step1, tmp_path)
    result = run2.execute()
    assert first_calls > 0 and client2.requests == [] and client2.prewarmed == 0
    assert result["usage"]["calls"] == 0 and result["usage"]["reusedSavedReplies"] == first_calls


def test_review_additions_and_consolidation_keep_every_condition(step1, tmp_path):
    holder = {}
    base = default_responder(holder)

    def respond(task):
        if task.startswith("TASK: REVIEW") and section_of(task) == find_section(holder["run"], "APPENDIX A").id:
            return {"conditions": [condition("n1", "Cohort B exception for rash", "e1", [action("continue treatment", "may")])],
                    "add": [{"to": "C001", "actions": [action("record the interruption", "must", "e2")]}],
                    "related": [{"a": "C001", "b": "C004", "rel": "exception_to"}],
                    "evidence": {"e1": {"page": 5, "part": "pdf_text", "quote": EXCEPTION},
                                 "e2": {"page": 2, "part": "pdf_text", "quote": TOX}}}
        if task.startswith("TASK: CONSOLIDATE"):
            assert "C004" in task
            return {"duplicates": [{"keep": "C002", "merge": ["C001"], "why": "test merge"}],
                    "related": [], "conflicts": [{"a": "C002", "b": "C004", "why": "test conflict"}]}
        return base(task)

    run, _ = make_run(step1, tmp_path, respond, holder=holder)
    result = run.execute()
    inventory = json.loads((tmp_path / "out" / "inventory.json").read_text(encoding="utf-8"))
    assert set(inventory["conditions"]) == {"C001", "C002", "C003", "C004"}  # nothing deleted
    assert inventory["conditions"]["C004"]["provenance"] == "review"
    assert any(a["text"] == "record the interruption" for a in inventory["conditions"]["C001"]["actions"])
    assert inventory["conditions"]["C001"]["mergedInto"] == "C002"
    assert {"a": "C002", "b": "C004", "why": "test conflict"} in inventory["conflicts"]
    sources = {(l["a"], l["b"], l["source"]) for l in inventory["links"]}
    assert ("C001", "C004", "review") in sources
    assert ("C001", "C002", "program") in sources  # C001 cites C002's main passage as supporting evidence
    assert result["reviewAdded"] == 1 and result["merged"] == 1


def test_usage_and_cost_are_recorded_per_call_with_estimate_and_actual_apart(step1, tmp_path):
    run, client = make_run(step1, tmp_path)
    run.execute()
    report = json.loads((tmp_path / "out" / "reports" / "usage.json").read_text(encoding="utf-8"))
    assert report["estimated"]["cost"]["total"] > 0 and "reasoning" in report["estimated"]["assumptions"]
    actual = report["actual"]
    assert actual["calls"] == len(client.requests) + 1  # + prewarm
    assert actual["cacheWrites"] == 1 and actual["tokens"]["reasoning"] == 40 * len(client.requests)
    prewarm = next(r for r in report["calls"] if r["stage"] == "prewarm")
    rate = us.prices()["models"]["gpt-6-sol"]["standard"]["cache_write_12h"]
    assert prewarm["cost"]["cacheWrite"] == pytest.approx(prewarm["usage"]["cacheWrite"] * rate / 1e6, rel=1e-6)
    assert actual["cacheHitRate"] is not None and 0 < actual["cacheHitRate"] <= 1


def test_cost_tiers_and_unknown_models():
    counts = us.normalize({"input_tokens": 300_000, "input_tokens_details": {"cached_tokens": 290_000,
                                                                              "cache_write_tokens": 0},
                           "output_tokens": 1000, "output_tokens_details": {"reasoning_tokens": 600}})
    cost = us.cost("gpt-6-sol", counts, "12h")
    assert cost["longContext"] is True
    assert cost["cached"] == pytest.approx(290_000 * 0.40 / 1e6) and cost["output"] == pytest.approx(1000 * 15 / 1e6)
    assert us.cost("some-other-model", counts, "12h") is None
    assert us.normalize({"input_tokens": 10, "output_tokens": 2})["cacheWrite"] is None  # not reported, not guessed


def test_the_plan_makes_no_model_calls(step1, tmp_path):
    def never(task):
        raise AssertionError("the plan called the model")

    run, client = make_run(step1, tmp_path, never)
    run.check_size()
    run.build_sections(allow_ai_outline=False)
    plan = run.plan()
    assert plan["totals"]["calls"] >= 2 * len(run.sections) + 1 and client.requests == []


def test_the_full_text_limit_stops_the_run_instead_of_cutting_text(step1, tmp_path):
    run, _ = make_run(step1, tmp_path, settings=Settings(full_text_max_tokens=50, per_minute=6000))
    with pytest.raises(StopRun, match="above full_text_max_tokens"):
        run.execute()


def test_without_prewarm_the_first_section_writes_the_cache_before_the_others(step1, tmp_path):
    run, client = make_run(step1, tmp_path, prewarm_supported=False)
    run.execute()
    assert client.prewarmed == 0
    first = client.requests[0][-1]["content"]
    assert first.startswith("TASK: EXTRACT") and section_of(first) == run.sections[0].id


def test_an_outline_from_the_model_is_used_only_when_the_document_has_no_usable_headings(tmp_path):
    data = protocol_pdf(with_headings=False)
    folder = tmp_path / "step1"
    folder.mkdir()
    pages, markdown, _ = parse.build(data, None)
    (folder / "source.pdf").write_bytes(data)
    (folder / "pages.json").write_text(json.dumps(pages), encoding="utf-8")
    (folder / "protocol.md").write_text(markdown, encoding="utf-8")
    seen = {}

    def respond(task):
        assert task.startswith("TASK: OUTLINE")
        lines = [l.split("\t") for l in task.splitlines()[1:]]
        seen["lines"] = lines
        return {"headings": [int(i) for i, _, text in lines if text in ("1. STUDY TREATMENT", "2. SAFETY", "3. PREGNANCY")]}

    run, client = make_run(folder, tmp_path, respond)
    run.build_sections()
    assert run.section_report["aiOutline"] is True
    assert [s.headings[0] for s in run.sections if s.headings[0] != "Front matter"][:3] == \
        ["1. STUDY TREATMENT", "2. SAFETY", "3. PREGNANCY"]
    assert sec_mod.check_ownership(run.sections, run.pages_doc) == []


def test_the_verifier_rejects_stitched_quotations_and_corrects_parts():
    pages_doc = {"pages": [{"page": 1, "text": "Alpha beta gamma delta epsilon zeta eta theta.", "ocrText": None,
                            "tables": [{"markdown": "| Visit | Day |\n|---|---|\n| V3 | 14 |"}], "pictureText": []}]}
    index = verify.PageIndex(pages_doc)
    assert verify.check({"page": 1, "part": "pdf_text", "quote": "beta gamma delta"}, index)["state"] == "exact"
    assert verify.check({"page": 1, "part": "pdf_text", "quote": "V3 | 14"}, index)["state"] == "part_corrected"
    assert verify.check({"page": 1, "quote": "Alpha ... theta"}, index)["state"] == "bad_pieces"
    assert verify.check({"page": 9, "quote": "beta gamma delta"}, index)["state"] == "page_corrected"
    assert verify.check({"page": 1, "quote": "omega"}, index)["state"] == "not_found"


def test_a_failure_mid_run_stops_further_calls_and_still_writes_every_report(step1, tmp_path):
    from app.protocol_v3.conditions.client import CallError

    holder = {}
    base = default_responder(holder)

    def respond(task):
        if task.startswith("TASK: REVIEW"):
            raise CallError("no_credits", "The model account has no credits or quota left: insufficient_quota")
        return base(task)

    run, client = make_run(step1, tmp_path, respond, holder=holder, settings=Settings(parallel=1, per_minute=6000))
    result = run.execute()
    assert result["complete"] is False and result["failedCalls"][0]["code"] == "no_credits"
    reviews = [m for m in client.requests if m[-1]["content"].startswith("TASK: REVIEW")]
    assert len(reviews) == 1  # stopped calling after the first failure
    assert not any(m[-1]["content"].startswith("TASK: CONSOLIDATE") for m in client.requests)
    inventory = json.loads((tmp_path / "out" / "inventory.json").read_text(encoding="utf-8"))
    assert inventory["run"]["complete"] is False and len(inventory["conditions"]) == 3
    for name in ("reports/usage.json", "reports/coverage.json", "reports/quotes.json", "inventory.md"):
        assert (tmp_path / "out" / name).is_file()


def test_explicit_breakpoints_sit_on_the_shared_blocks_and_the_task_stays_plain():
    from app.protocol_v3.conditions.client import ResponsesClient

    client = ResponsesClient(model="gpt-6-sol", cache_ttl="12h", api_key="test")
    messages = rq.with_task(rq.prefix("<!-- Page 1 -->\ntext") + [rq.titles_message(["C001 (S01): x"])], "TASK: REVIEW")
    body, extra = client.body(messages, (1, 2))
    assert body["input"][0] == messages[0]  # developer message: plain, before the first breakpoint
    for i in (1, 2):
        part = body["input"][i]["content"][0]
        assert part["type"] == "input_text" and part["text"] == messages[i]["content"]
        assert part["prompt_cache_breakpoint"] == {"mode": "explicit", "ttl": "12h"}
    assert body["input"][3] == messages[3]  # the task: after the last breakpoint, billed as ordinary input
    assert extra == {"prompt_cache_options": {"ttl": "12h", "mode": "explicit"}}
    _, warm = client.body(messages[:2], (1,), prewarm=True)
    assert warm["prompt_cache_options"]["prewarm"] is True
    client.cache_mode = "implicit"
    body, extra = client.body(messages, (1, 2))
    assert body["input"] == messages and extra == {"prompt_cache_options": {"ttl": "12h"}}


def test_the_client_steps_down_when_the_provider_rejects_cache_options(monkeypatch):
    from app.protocol_v3.conditions import client as client_mod

    client = client_mod.ResponsesClient(model="gpt-6-sol", api_key="test")
    seen = []

    def fake_create(body, extra):
        seen.append((json.dumps(body["input"]), json.dumps(extra)))
        if len(seen) < 3:
            raise client_mod.CacheOptionsRejected("unsupported prompt_cache option")
        return {"status": "completed", "output": [{"type": "message", "content": [{"type": "output_text", "text": "{}"}]}],
                "usage": {"input_tokens": 10, "output_tokens": 1}}

    monkeypatch.setattr(client, "_create", fake_create)
    reply = client.call(rq.with_task(rq.prefix("p"), "TASK: EXTRACT"), (1,))
    assert reply["status"] == "complete" and len(seen) == 3
    assert "explicit" in seen[0][1] and "explicit" not in seen[1][1] and seen[2][1] == "{}"
    assert client.cache_mode == "implicit" and client.cache_options is False and len(client.notes) == 2
    # a rejected prewarm is never resent as an ordinary (paid) call
    warm = client_mod.ResponsesClient(model="gpt-6-sol", api_key="test")
    monkeypatch.setattr(warm, "_create", lambda b, e: (_ for _ in ()).throw(client_mod.CacheOptionsRejected("no prewarm")))
    assert warm.prewarm(rq.prefix("p"), (1,)) is None


def test_flex_is_requested_by_default_and_standard_turns_it_off(monkeypatch):
    from app.protocol_v3.conditions.client import ResponsesClient

    messages = rq.with_task(rq.prefix("p"), "TASK: EXTRACT")
    monkeypatch.delenv(us.TIER_ENV, raising=False)
    body, _ = ResponsesClient(model="gpt-6-sol", api_key="test").body(messages, (1,))
    assert body["service_tier"] == "flex"
    warm_body, _ = ResponsesClient(model="gpt-6-sol", api_key="test").body(messages[:2], (1,), prewarm=True)
    assert warm_body["service_tier"] == "flex"
    monkeypatch.setenv(us.TIER_ENV, "standard")
    body, _ = ResponsesClient(model="gpt-6-sol", api_key="test").body(messages, (1,))
    assert "service_tier" not in body


def _done(tier=None):
    data = {"status": "completed", "output": [{"type": "message", "content": [{"type": "output_text", "text": "{}"}]}],
            "usage": {"input_tokens": 10, "output_tokens": 1}}
    if tier:
        data["service_tier"] = tier
    return data


def test_flex_rejected_switches_to_standard_and_flex_unavailable_sends_only_that_call_at_standard(monkeypatch):
    from app.protocol_v3.conditions import client as client_mod

    monkeypatch.delenv(us.TIER_ENV, raising=False)
    messages = rq.with_task(rq.prefix("p"), "TASK: EXTRACT")
    rejected = client_mod.ResponsesClient(model="gpt-6-sol", api_key="test")
    sent = []

    def reject_flex(body, extra):
        sent.append(body.get("service_tier"))
        if body.get("service_tier") == "flex":
            raise client_mod.ServiceTierRejected("service_tier 'flex' is not supported")
        return _done("default")

    monkeypatch.setattr(rejected, "_create", reject_flex)
    assert rejected.call(messages, (1,))["serviceTier"] == "default"
    assert rejected.call(messages, (1,))["serviceTier"] == "default"
    assert sent == ["flex", None, None]  # nothing billed for the rejected request; Standard from then on
    assert rejected.service_tier == "standard" and len(rejected.notes) == 1

    busy = client_mod.ResponsesClient(model="gpt-6-sol", api_key="test")
    sent.clear()

    def flex_busy_once(body, extra):
        sent.append(body.get("service_tier"))
        if body.get("service_tier") == "flex" and sent.count("flex") == 1:
            raise client_mod.CallError("unavailable", "429 resource unavailable")
        return _done("flex" if body.get("service_tier") == "flex" else "default")

    monkeypatch.setattr(busy, "_create", flex_busy_once)
    first, second = busy.call(messages, (1,)), busy.call(messages, (1,))
    assert sent == ["flex", None, "flex"]  # only the call Flex could not serve went at Standard
    assert first["serviceTier"] == "default" and second["serviceTier"] == "flex" and busy.service_tier == "flex"

    # other failures are not retried at a dearer tier
    broke = client_mod.ResponsesClient(model="gpt-6-sol", api_key="test")
    monkeypatch.setattr(broke, "_create", lambda b, e: (_ for _ in ()).throw(client_mod.CallError("no_credits", "x")))
    with pytest.raises(client_mod.CallError):
        broke.call(messages, (1,))

    # a prewarm Flex refuses is sent at Standard without moving the run off Flex
    warm = client_mod.ResponsesClient(model="gpt-6-sol", api_key="test")
    sent.clear()
    monkeypatch.setattr(warm, "_create", reject_flex)
    assert warm.prewarm(rq.prefix("p"), (1,))["serviceTier"] == "default"
    assert sent == ["flex", None] and warm.service_tier == "flex"


def test_flex_costs_half_and_replies_saved_before_flex_keep_standard_prices(monkeypatch):
    counts = us.normalize({"input_tokens": 50_000, "input_tokens_details": {"cached_tokens": 44_000,
                                                                             "cache_write_tokens": 1_000},
                           "output_tokens": 9_000})
    standard = us.cost("gpt-6-sol", counts, "12h", tier=us.tier_of({}))  # an old saved reply: no tier recorded
    flex = us.cost("gpt-6-sol", counts, "12h", tier=us.tier_of({"serviceTier": "flex"}))
    assert standard["tier"] == "standard" and flex["tier"] == "flex"
    assert flex["total"] == pytest.approx(standard["total"] / 2, rel=1e-4)
    assert us.tier_of({"serviceTier": "default"}) == "standard"
    monkeypatch.delenv(us.TIER_ENV, raising=False)
    assert us.plan_rates("gpt-6-sol")[0] == "flex" and us.plan_rates("gpt-6-sol")[1]["output"] == 5.00
    assert us.plan_rates("some-other-model") == ("standard", None)
    monkeypatch.setenv(us.TIER_ENV, "standard")
    assert us.plan_rates("gpt-6-sol")[0] == "standard" and us.plan_rates("gpt-6-sol")[1]["output"] == 10.00


def test_reviews_share_one_titles_block_after_the_protocol(step1, tmp_path):
    run, client = make_run(step1, tmp_path)
    run.execute()
    reviews = [(m, b) for m, b in zip(client.requests, client.breakpoints) if m[-1]["content"].startswith("TASK: REVIEW")]
    others = [(m, b) for m, b in zip(client.requests, client.breakpoints) if not m[-1]["content"].startswith("TASK: REVIEW")]
    assert reviews and all(len(m) == 4 and b == (1, 2) for m, b in reviews)
    assert len({m[2]["content"] for m, _ in reviews}) == 1  # identical shared block in every review
    assert reviews[0][0][2]["content"].startswith("ALL CONDITIONS FOUND BY EXTRACTION")
    assert all("TITLES OF ALL OTHER CONDITIONS" not in m[-1]["content"] for m, _ in reviews)
    assert all(len(m) == 3 and b == (1,) for m, b in others)
    assert client.prewarm_breakpoints == (1,)


def test_ci2_wording_rules_and_the_test_switches():
    ci2 = rq.instructions("ci-2")
    assert "must = must, shall, will" in ci2 and "Every action keeps its own timing" in ci2
    assert "even when one sentence or paragraph states both" in ci2
    assert "Write the JSON compact: on one line" in ci2 and "Write the JSON compact" not in rq.COMMON
    assert rq.OPTIONS["pathway"] not in ci2 and rq.OPTIONS["summary"] not in ci2  # switches are off by default
    both = rq.instructions("ci-2", ("summary", "pathway"))
    assert rq.OPTIONS["pathway"] in both and rq.OPTIONS["summary"] in both
    assert both.index(rq.OPTIONS["pathway"]) < both.index("\nSHAPES\n")
    assert rq.instructions_id("ci-2", ("summary", "pathway")) == "ci-2+pathway+summary"
    with pytest.raises(ValueError):
        rq.instructions("ci-1", ("pathway",))


def test_ci1_is_kept_word_for_word_so_a_ci1_run_can_be_finished(step1, tmp_path):
    import hashlib

    assert hashlib.sha256(rq.COMMON.encode()).hexdigest() == \
        "689430a1c04f0dbd659c09e05d9a44f2a067dcd0de9393b0cb892edbd411679f"
    run, client = make_run(step1, tmp_path, settings=Settings(instructions="ci-1", parallel=2, per_minute=6000))
    run.execute()
    assert client.requests[0][0]["content"] == rq.COMMON
    reviews = [m for m in client.requests if m[-1]["content"].startswith("TASK: REVIEW")]
    assert reviews and all(len(m) == 3 and "TITLES OF ALL OTHER CONDITIONS" in m[-1]["content"] for m in reviews)
    saved = json.loads(next((tmp_path / "out" / "calls").glob("extract.*.json")).read_text(encoding="utf-8"))
    assert set(saved["meta"]) == {"prefixSha", "instructions", "model", "effort", "taskSha"}
    assert saved["meta"]["instructions"] == "ci-1"


def test_the_estimate_follows_the_cache_mode(step1, tmp_path):
    def plan(mode):
        run, _ = make_run(step1, tmp_path / mode, settings=Settings(cache_mode=mode, per_minute=6000))
        run.build_sections(allow_ai_outline=False)
        return run.plan()

    explicit, implicit = plan("explicit"), plan("implicit")
    assert explicit["totals"]["uncachedTokens"] > 0 and implicit["totals"]["uncachedTokens"] == 0
    assert implicit["totals"]["cacheWriteTokens"] > explicit["totals"]["cacheWriteTokens"]
    assert explicit["cost"]["total"] < implicit["cost"]["total"]


def test_the_prefix_hash_ignores_the_task():
    prefix = rq.prefix("<!-- Page 1 -->\ntext")
    a, b = rq.with_task(prefix, "TASK: EXTRACT\nx"), rq.with_task(prefix, "TASK: REVIEW\ny")
    assert rq.prefix_sha(a) == rq.prefix_sha(b) == rq.prefix_sha(prefix)
