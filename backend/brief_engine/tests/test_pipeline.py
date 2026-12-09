import asyncio
import json
import re
import shutil
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import render  # noqa: E402
from checks import check  # noqa: E402
from eval_gold import compare  # noqa: E402
from output import to_yaml  # noqa: E402
from run_extract import run_pipeline  # noqa: E402
from schema import (Brief, BriefA, BriefB1, BriefB2, DecisionStub, Dropped, Edit, Edits, ScheduleStub,  # noqa: E402
                    EventStub, NotScheduling, PeriodStub, RuleOut, Skeleton, SweepOut, TableResult, VisitStub)

GOLD = Brief.model_validate_json((ROOT / "gold/BP11-301.brief.json").read_text(encoding="utf-8"))
DOC = ROOT / "runs/bp11_301/01_parse.json"   # built by tools/pypdf_to_llamaparse.py


def _stand_in_doc() -> Path:
    """No real BP11-301 parse on this machine: write a LlamaParse-shaped stand-in that contains every
    block id the gold brief cites (text is filler). Enough for the pipeline/checks tests, which test
    the flow, not text understanding."""
    import tempfile
    cited = set(re.findall(r'"(p\d+_b\d+)"', GOLD.model_dump_json()))
    last = {}
    for b in cited:
        p, n = map(int, re.match(r"p(\d+)_b(\d+)", b).groups())
        last[p] = max(last.get(p, 1), n)
    pages = range(1, max(last) + 2)
    items = {"pages": [{"page_number": p, "success": True, "items": [
        {"type": "text", "value": f"stand-in text page {p} block {n} visit schedule window days"}
        for n in range(1, last.get(p, 1) + 1)]} for p in pages]}
    text = {"pages": [{"page_number": p, "text": " ".join(
        f"stand-in text page {p} block {n} visit schedule window days" for n in range(1, last.get(p, 1) + 1))}
        for p in pages]}
    out = Path(tempfile.mkdtemp(prefix="bp11_standin_")) / "01_parse.json"
    out.write_text(json.dumps({"items": items, "text": text, "_request": {"version": "test"}}), encoding="utf-8")
    return out


if not DOC.exists():
    DOC = _stand_in_doc()

LOST_EVENT = EventStub(id="E91", name="Rescue therapy", trigger="flare needing rescue")   # B1 forgets it -> fix-up restores it
REPORTING_EVENT = EventStub(id="E90", name="SUSAR", trigger="expedited reporting")      # B1 leaves it out -> B2 drops it


class FakeLLM:
    """Plays every stage with canned answers built from the gold brief."""

    def __init__(self, fail_ref=None, omit_ref=None):
        self.calls = {}
        self.last_prefix = None
        self.fail_ref = fail_ref
        self.omit_ref = omit_ref
        self.narrative_requests = []

    async def call(self, *, stage, model, system, prefix, payload, out):
        self.calls[stage] = self.calls.get(stage, 0) + 1
        if stage == "merge_b1":
            self.last_prefix = prefix
        if stage == "skeleton":
            return Skeleton(protocol=GOLD.protocol, time_convention_hint="Day 1 = V3",
                            schedules=[ScheduleStub(id="main", name="Table 3", table_ids=["p49_b2"], who="all")],
                            periods=[PeriodStub(id=p.id, name=p.name, description="") for p in GOLD.periods],
                            visits=[VisitStub(id=v.id, name=v.name, schedule="main", timing_text="") for v in GOLD.visits],
                            decisions=[DecisionStub(id=d.id, what=d.what, at_visit=d.at) for d in GOLD.decisions],
                            events=[EventStub(id=e.id, name=e.name, trigger=e.trigger) for e in GOLD.events]
                            + [REPORTING_EVENT, LOST_EVENT],
                            schedule_table_ids=[])
        if stage == "table":
            return TableResult(table_id="p49_b2", schedule="main", visits=[], activities=[], footnotes_used=[], notes=[])
        if stage == "sweep":   # one rule per chunk, citing a real block id from the payload
            ids = re.findall(r"\[(p\d+_b\d+)\]", payload)
            return SweepOut(rules=[RuleOut(blocks=ids[:1], kind="timing", applies_to=["V3"], when="always",
                                           then="x", changes_dates="unknown", new_entity=None)] if ids else [])
        rule_ids = sorted(set(re.findall(r"r_p\d+_\d+", payload)))
        if stage == "merge_a":
            return BriefA(**{k: getattr(GOLD, k) for k in BriefA.model_fields})
        if stage == "merge_b1":
            assert "STRUCTURE (part A, final)" in prefix and "TASK (merge part B1" in payload
            return BriefB1(**{k: getattr(GOLD, k) for k in BriefB1.model_fields})
        if stage == "merge_b2":  # code must hand over the leftovers; leave the last rule + E91 unaccounted
            assert prefix == self.last_prefix                     # same leading block as B1 -> prompt cache
            left = sorted(set(re.findall(r"r_p\d+_\d+", payload.split("SKELETON IDS NOT IN THE BRIEF")[0])))
            lost = re.findall(r'"id":"(E9\d)"', payload)
            assert lost == ["E90", "E91"], lost
            return BriefB2(conflicts=GOLD.conflicts,
                           not_scheduling=[NotScheduling(rule_id=r, reason="fake") for r in left[:-1]],
                           dropped=[Dropped(id="E90", reason="reporting only")])
        if stage == "fixup":     # issues: last rule unplaced, E91 lost; plus one forbidden edit
            refs = {i["ref"] for i in json.loads(payload.split("ISSUES:\n")[1].split("\n\nRULES NAMED")[0])}
            rule = sorted(r for r in refs if r.startswith("r_p"))
            assert "E91" in refs and len(rule) == 1, refs
            e91 = GOLD.events[0].model_copy(update={"id": "E91", "name": "Rescue therapy"})
            return Edits(edits=[
                Edit(path="not_scheduling[+]", value_json=json.dumps({"rule_id": rule[0], "reason": "fake"}),
                     decision=rule[0], reason="place it"),
                Edit(path="events[+]", value_json=e91.model_dump_json(), decision="E91", reason="restore"),
                Edit(path="conflicts[id=C1].question", value_json=json.dumps("changed"), decision="C1", reason="no")])
        if stage == "apply_decisions":    # one good edit + one with a path that doesn't exist (must be rejected)
            return Edits(edits=[Edit(path="conflicts[id=C1].assumption", value_json=json.dumps("per reviewer"),
                                     decision="C1", reason="answer"),
                                Edit(path="visits[id=V99].day", value_json="5", decision="C1", reason="bad")])
        if stage in {"narrative_rules", "narrative_paths"}:
            records = json.loads(payload.split("ASSIGNED RECORDS:\n")[1].split("\n\nYOUR LAST REPLY")[0])
            self.narrative_requests.append((stage, tuple(records)))
            if self.fail_ref in records:
                raise TimeoutError("scripted narrative timeout")
            if self.omit_ref in records:
                del records[self.omit_ref]
                self.omit_ref = None
            if stage == "narrative_rules":
                return out(items=[{"ref": ref, "lines": [f"[{fact.get('id', ref)}] WHEN condition -> effect"]
                                   + [f"WHEN {term} -> effect" for term in fact.get("must_name", [])]}
                                  for ref, fact in records.items()])
            assert "\nS1 " in prefix and "NUMBERED RULES:" in prefix
            return out(items=[{"ref": ref, "lines": ["Normal path uses S1"] if ref.startswith("routine/") else []}
                              for ref in records])
        if stage == "narrative_where":    # where each input is asked, what dates each visit, what each event changes
            records = json.loads(payload.split("ASSIGNED RECORDS:\n")[1].split("\n\nYOUR LAST REPLY")[0])
            self.narrative_requests.append((stage, tuple(records)))
            return out(items=[{"ref": ref, "lines": [f"{fact['must_name'][0]}: as stated, the same on every schedule (p1)"]}
                              for ref, fact in records.items()])
        raise AssertionError(stage)


def _fresh_run(tmp_path):
    run = tmp_path / "bp11_301"
    run.mkdir()
    shutil.copy(DOC, run / "01_parse.json")
    return run


def test_end_to_end(tmp_path):
    import resolve
    run = _fresh_run(tmp_path)
    llm = FakeLLM()

    # run 1: extraction stops before the final output because questions are open
    assert asyncio.run(run_pipeline(run, llm)) is None
    st = json.loads((run / "review_status.json").read_text(encoding="utf-8"))
    assert st["status"] == "awaiting_review" and st["pending"] == ["C1", "C2", "C3", "C5"]
    assert not llm.narrative_requests and not (run / "handoff").exists()
    assert llm.calls["fixup"] == 1                                       # unplaced rule + lost event caught and fixed
    assert llm.calls["merge_b1"] == 1 and llm.calls["merge_b2"] == 1
    fixed = Brief.model_validate_json((run / "45_brief_fixed.json").read_text(encoding="utf-8"))
    assert "E91" in {e.id for e in fixed.events} and [d.id for d in fixed.dropped] == ["E90"]
    assert fixed.conflicts[0].question == GOLD.conflicts[0].question    # protected edit was refused
    flog = json.loads((run / "45_fix_log.json").read_text(encoding="utf-8"))
    assert [x["status"] for x in flog] == ["applied", "applied", "rejected"] and "protected" in flog[2]["why"]

    # reviewer answers as MCQ (what the UI does)
    qs = resolve.questions(run)
    assert [q["id"] for q in qs] == ["C1", "C2", "C3", "C5"] and qs[0]["options"][0]["recommended"]
    assert resolve.apply(run, {"C1": {"option": 2}, "C2": {"option": 0}}) == ["C3", "C5"]
    assert asyncio.run(run_pipeline(run, FakeLLM())) is None             # still open -> still waiting
    assert resolve.apply(run, {"C3": {"text": "ET within 7 days of withdrawal"}, "C5": {"option": 0}}) == []

    # A failed batch leaves the other batches and the reviewed JSON available for resume.
    interrupted = FakeLLM(fail_ref="time_convention")
    with pytest.raises(TimeoutError, match="scripted narrative timeout"):
        asyncio.run(run_pipeline(run, interrupted))
    assert interrupted.calls["apply_decisions"] == 1 and interrupted.calls["narrative_rules"] > 1
    assert "narrative_paths" not in interrupted.calls and not (run / "60_narrative.md").exists()

    # Resume the failed batch. Its first reply omits one entry, so only that entry is requested again.
    llm2 = FakeLLM(omit_ref="time_convention")
    brief = asyncio.run(run_pipeline(run, llm2))
    assert "apply_decisions" not in llm2.calls and llm2.calls["narrative_rules"] == 2
    assert llm2.narrative_requests[1] == ("narrative_rules", ("time_convention",))
    assert "narrative_missing" not in (run / "handoff" / "report.md").read_text(encoding="utf-8")
    assert brief.conflicts[0].assumption == "per reviewer"
    log = json.loads((run / "handoff" / "applied_decisions.json").read_text(encoding="utf-8"))
    assert [x["status"] for x in log] == ["applied", "rejected"]
    h = run / "handoff"
    for f in ("brief.json", "brief.md", "blocks.json", "decisions.json", "report.md"):
        assert (h / f).exists(), f
    md = (h / "brief.md").read_text(encoding="utf-8")
    assert "## Part A — Narrative" in md and "## Part B — YAML" in md
    rule_ids = [int(n) for n in re.findall(r"^S(\d+) ", md, re.M)]
    assert rule_ids == list(range(1, len(rule_ids) + 1)) and "P1 Normal path uses S1" in md
    yaml.safe_load(md.split("```yaml\n")[1].split("```")[0])
    assert "Reviewer decisions (already applied" in md and "**Always EOS at Week 40 (Day 281)**" in md
    dec = json.loads((h / "decisions.json").read_text(encoding="utf-8"))
    assert dec["C3"]["answer"] == "ET within 7 days of withdrawal" and dec["C1"]["resolved_by"] == "human"
    assert json.loads((run / "review_status.json").read_text(encoding="utf-8"))["status"] == "done"
    rep = compare(brief, GOLD)
    assert rep["visits"]["missing"] == [] and rep["activities"]["pair_recall"] == 1.0

    # run 3: nothing to do
    llm3 = FakeLLM()
    asyncio.run(run_pipeline(run, llm3))
    assert llm3.calls == {}

    # changing an answer makes the final output stale -> narrative rewritten
    resolve.apply(run, {"C1": {"option": 0}})
    assert not (run / "handoff").exists() and not (run / "60_narrative.md").exists()
    assert not (run / "55_brief_final.json").exists()
    llm4 = FakeLLM()
    asyncio.run(run_pipeline(run, llm4))
    assert llm4.calls["apply_decisions"] == 1
    assert llm4.calls["narrative_rules"] == interrupted.calls["narrative_rules"]


def test_sweep_dedupes_overlap(tmp_path):
    run = _fresh_run(tmp_path)
    asyncio.run(run_pipeline(run, FakeLLM()))
    rules = json.loads((run / "30_rules.json").read_text(encoding="utf-8"))
    keys = [tuple(r["blocks"]) for r in rules]
    assert len(keys) == len(set(keys))
    assert all(re.fullmatch(r"r_p\d+_\d+", r["rule_id"]) for r in rules)


def test_checks_catch_errors():
    doc = render.load(json.loads(DOC.read_text(encoding="utf-8")))
    b = GOLD.model_copy(deep=True)
    b.inputs = [i for i in b.inputs if i.id != "last_dose_date"]
    b.visits[4].anchor = "V99"
    b.visits[5].day = 58
    b.activities[0].visits = ["V13"]
    types = {(i["type"], i["ref"]) for i in check(b, [], doc)}
    assert ("missing_input", "last_dose_date") in types
    assert ("dangling_ref", "V99") in types
    assert ("dangling_ref", "V13") in types
    assert ("day_week_mismatch", "V6") in types


def test_gold_is_clean_and_yaml_roundtrips():
    doc = render.load(json.loads(DOC.read_text(encoding="utf-8")))
    errs = [i for i in check(GOLD, [], doc) if i["severity"] == "error"]
    assert errs == [], errs
    y = yaml.safe_load(to_yaml(GOLD))
    assert [v["id"] for v in y["visits"]] == [f"V{i}" for i in range(1, 13)]
    assert y["activities"]["physical_exam"]["full"] == ["V1"]


def test_multi_schedule_checks_and_yaml():
    """APD334-style brief: two substudy schedules."""
    from schema import Schedule, Src
    doc = render.load(json.loads(DOC.read_text(encoding="utf-8")))
    b = GOLD.model_copy(deep=True)
    S = Src(pages=[168], blocks=[], rules=[])
    b.schedules = [Schedule(id="SS1", name="Substudy 1", table_ids=["p168_b2"], who="SS1 subjects", selected_by="substudy", src=S),
                   Schedule(id="SS2", name="Substudy 2", table_ids=["p174_b2"], who="SS2 subjects", selected_by="substudy", src=S)]
    b.inputs.append(b.inputs[0].model_copy(update={"id": "substudy", "type": "choice", "choices": ["SS1", "SS2"]}))
    for i, v in enumerate(b.visits):
        v.schedule = "SS1" if i < 6 else "SS2"
    for a in b.activities:
        a.schedule = "SS1"
    errs = {(i["type"], i["ref"]) for i in check(b, [], doc) if i["severity"] == "error"}
    assert ("schedule_mix", "vital_signs") in errs            # SS1 row lists SS2 visits -> caught
    for a in b.activities:
        a.visits = [x for x in a.visits if x in {"V1", "V2", "V3", "V4", "V5", "V6"}]
    assert not [i for i in check(b, [], doc) if i["severity"] == "error" and i["type"] == "schedule_mix"]
    y = yaml.safe_load(to_yaml(b))
    assert set(y["activities"]) == {"SS1"} and y["visits"][0]["schedule"] == "SS1"
    assert [x["id"] for x in y["schedules"]] == ["SS1", "SS2"]
    b.schedules[1].selected_by = None
    assert ("missing_input", "SS2.selected_by") in {(i["type"], i["ref"]) for i in check(b, [], doc)}


def test_sweep_drops_block_ids_outside_the_chunk():
    import stages
    from schema import SweepOut, RuleOut
    doc = render.load(json.loads(DOC.read_text(encoding="utf-8")))

    class OneRule:
        async def call(self, *, stage, model, system, prefix, payload, out):
            # cite one real block from this chunk + one real block from a page the call never saw
            own = re.findall(r"\[(p\d+_b\d+)\]", payload)[:1]
            return SweepOut(rules=[RuleOut(blocks=own + ["p99_b1"], kind="timing", applies_to=["V3"], when="w",
                                           then="t", changes_dates="no", new_entity=None)] if own else [])
    sk = FakeLLM()
    skel = asyncio.run(sk.call(stage="skeleton", model="", system="", prefix="", payload="", out=None))
    rules = asyncio.run(stages.sweep(OneRule(), doc, skel))
    assert rules and all("p99_b1" not in r.blocks for r in rules if 99 not in r.pages)


def test_api_questions_answers_finish(tmp_path, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    import api, llm as llm_mod
    run = _fresh_run(tmp_path)
    asyncio.run(run_pipeline(run, FakeLLM()))                      # stops at review
    monkeypatch.setattr(api, "RUNS_DIR", tmp_path)
    monkeypatch.setattr(llm_mod, "LLM", lambda run_dir: FakeLLM())   # /finish without a real API key
    app = FastAPI(); app.include_router(api.router)
    c = TestClient(app)
    assert c.get("/protocols/bp11_301/status").json()["status"] == "awaiting_review"
    r = c.get("/protocols/bp11_301/questions").json()
    assert r["pending"] == 4 and r["questions"][0]["question"].startswith("When is the EOS visit")
    assert c.post("/protocols/bp11_301/finish").status_code == 409          # can't finish with open questions
    r = c.post("/protocols/bp11_301/answers", json={"answers": {"C1": {"option": 0}, "C2": {"option": 1},
                                                              "C3": {"text": "ASAP"}, "C5": {"option": 0}}}).json()
    assert r == {"pending": [], "ready_to_finish": True}
    r = c.post("/protocols/bp11_301/finish").json()
    assert r["status"] == "done" and "brief.md" in r["handoff"]
    assert c.post("/protocols/bp11_301/answers", json={"answers": {"C1": {"option": 9}}}).status_code == 422
    assert c.get("/protocols/..%2Fetc/questions").status_code in (400, 404)


def test_yaml_keeps_base_row_and_per_variant_conditions():
    """S-103 bug: a base row + a variant row of the same activity -> the base row vanished from the YAML,
    and one variant's condition was shown for all of them."""
    from schema import Activity, Src
    S = Src(pages=[49], blocks=[], rules=[])
    b = GOLD.model_copy(deep=True)
    b.activities = [
        Activity(schedule="main", activity="hematology", variant=None, visits=["V1", "V3"], condition=None, note=None, src=S),
        Activity(schedule="main", activity="hematology", variant="coagulation", visits=["V1"], condition=None, note=None, src=S),
        Activity(schedule="main", activity="pregnancy_test", variant="serum", visits=["V1"], condition="WOCBP", note=None, src=S),
        Activity(schedule="main", activity="pregnancy_test", variant="serum_confirmation", visits=[], condition="if urine +", note=None, src=S),
        Activity(schedule="main", activity="vitals", variant=None, visits=["V1"], condition=None, note=None, src=S)]
    y = yaml.safe_load(to_yaml(b))["activities"]
    assert y["hematology"] == {"default": ["V1", "V3"], "coagulation": ["V1"]}
    assert y["pregnancy_test"] == {"serum": {"visits": ["V1"], "condition": "WOCBP"},
                                   "serum_confirmation": {"visits": [], "condition": "if urine +"}}
    assert y["vitals"] == ["V1"]


def test_rule_placement_and_skeleton_accounting():
    from schema import RuleRecord, Dropped
    doc = render.load(json.loads(DOC.read_text(encoding="utf-8")))
    b = GOLD.model_copy(deep=True)
    v = b.visits[4]
    unrelated = next(d for d in b.decisions if v.id not in (d.at, d.effect) and v.id not in d.effect)
    mk = lambda rid, dates: RuleRecord(blocks=[], kind="timing", applies_to=[v.id], when="w", then="t",  # noqa: E731
                                       changes_dates=dates, new_entity=None, rule_id=rid, pages=[1])
    unrelated.src.rules += ["r_p1_1", "r_p1_2"]          # parked on a decision that isn't about that visit
    v.src.rules += ["r_p1_3"]                             # on the right object
    iss = {(i["type"], i["ref"]): i["severity"] for i in check(b, [mk("r_p1_1", "yes"), mk("r_p1_2", "no"), mk("r_p1_3", "yes")], doc)}
    assert iss.get(("misplaced_rule", "r_p1_1")) == "error"     # changes dates -> must be fixed
    assert iss.get(("misplaced_rule", "r_p1_2")) == "warn"
    assert ("misplaced_rule", "r_p1_3") not in iss

    sk = asyncio.run(FakeLLM().call(stage="skeleton", model="", system="", prefix="", payload="", out=None))
    errs = {i["ref"] for i in check(b, [], doc, sk) if i["type"] == "skeleton_id_lost"}
    assert errs == {"E90", "E91"}
    b.dropped = [Dropped(id="E90", reason="reporting only"), Dropped(id=b.events[0].id, reason="x")]
    iss = {(i["type"], i["ref"]) for i in check(b, [], doc, sk)}
    assert ("skeleton_id_lost", "E90") not in iss and ("skeleton_id_lost", "E91") in iss
    assert ("dropped_but_present", b.events[0].id) in iss


class RuleWriter:
    """Scripted narrative writer: names everything asked for, except what `skip` lists on the first `bad` tries."""

    def __init__(self, skip, bad=1):
        self.skip, self.bad, self.requests, self.seen = skip, bad, [], {}

    async def call(self, *, stage, model, system, prefix, payload, out):
        records = json.loads(payload.split("ASSIGNED RECORDS:\n")[1].split("\n\nYOUR LAST REPLY")[0])
        self.requests.append((stage, tuple(records), "YOUR LAST REPLY WAS INCOMPLETE" in payload, payload))
        if stage == "narrative_paths":
            return out(items=[{"ref": ref, "lines": ["Normal path uses S1"] if ref.startswith("routine/") else []}
                              for ref in records])
        items = []
        for ref, fact in records.items():
            self.seen[ref] = self.seen.get(ref, 0) + 1
            drop = self.skip if self.seen[ref] <= self.bad else ()
            items.append({"ref": ref, "lines": [f"[{fact.get('id', ref)}] WHEN x -> y"]
                          + [f"WHEN {t} -> y" for t in fact.get("must_name", []) if t not in drop]})
        return out(items=items)


def test_narrative_names_every_branch_and_input(tmp_path):
    from narrative import rule_sources
    sources = rule_sources(GOLD)
    need = {t for fact in sources.values() for t in fact.get("must_name", [])}
    assert {v.id for v in GOLD.visits} <= need and {d.id for d in GOLD.decisions} <= need
    assert {v for d in GOLD.decisions for v in d.values} <= need
    assert {c.case for e in GOLD.events for c in e.effects} <= need
    assert {i.id for i in GOLD.inputs} <= need                     # every input is owned by some record
    assert all("source_rules" not in fact for fact in sources.values())


def test_incomplete_batch_is_asked_again_with_what_is_missing(tmp_path):
    from narrative import write_narrative
    from checks import narrative_coverage
    decision = next(d for d in GOLD.decisions if d.values)
    llm = RuleWriter(skip={decision.values[-1]})
    narr = asyncio.run(write_narrative(tmp_path, llm, GOLD))
    retried = [r for r in llm.requests if r[2]]
    assert len(retried) == 1 and f"does not name `{decision.values[-1]}`" in retried[0][3]
    assert len(retried[0][1]) == 1                                   # only the incomplete record is asked again
    assert narrative_coverage(GOLD, narr) == []
    for field in GOLD.inputs:
        if field.choices:
            assert " | ".join(field.choices) in narr


def test_document_is_refused_when_a_branch_stays_missing(tmp_path):
    from narrative import write_narrative
    decision = next(d for d in GOLD.decisions if d.values)
    llm = RuleWriter(skip={decision.values[-1]}, bad=99)
    with pytest.raises(ValueError, match="would be incomplete"):
        asyncio.run(write_narrative(tmp_path, llm, GOLD))
    assert not any(r[0] == "narrative_paths" for r in llm.requests)
    # a rerun keeps every finished record and asks only for the one still missing
    again = RuleWriter(skip=set())
    asyncio.run(write_narrative(tmp_path, again, GOLD))
    rules = [r for r in again.requests if r[0] == "narrative_rules"]
    assert len(rules) == 1 and len(rules[0][1]) == 1
