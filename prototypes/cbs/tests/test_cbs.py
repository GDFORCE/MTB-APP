from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from cbs.api import create_app
from cbs.contracts import (
    CBSError,
    Citation,
    Input,
    Oracle,
    Question,
    Requirement,
    canonical,
    digest,
    validate_inputs,
)
from cbs.documents import from_pages, read
from cbs.fixtures import (
    calendar_fixture,
    calendar_oracle,
    crossover_fixture,
    crossover_oracle,
    cycles_fixture,
    cycles_oracle,
)
from cbs.pipeline import OpenAIClient, build
from cbs.runtime import execute
from cbs.service import Service
from cbs.store import Store
from cbs.validation import (
    check_schedule,
    evaluate,
    release_problems,
    trace_diagram,
    verify_oracle,
    verify_reading,
)


@pytest.fixture
def artifact():
    return calendar_fixture()


@pytest.fixture
def values():
    return calendar_oracle().scenarios[0].input


class Replay:
    origin = "offline_fixture_replay"

    def __init__(self, artifact, *, mismatch=False):
        self.a = artifact
        self.seen = []
        self.mismatch = mismatch

    def json(self, stage, instruction, payload):
        self.seen.append((stage, copy.deepcopy(payload)))
        if stage.startswith("reader_"):
            return self.a.reading.model_dump()
        if stage == "compare_readings":
            return {
                "pairs": [
                    {
                        "left": r.id,
                        "right": r.id,
                        "equivalent": not self.mismatch,
                        "reason": "Replay comparison",
                    }
                    for r in self.a.reading.requirements
                ],
                "inputs_equivalent": True,
                "coverage_equivalent": True,
                "reason": "Replay only",
            }
        return {"program": self.a.program}


def test_full_independent_calendar_oracle(artifact):
    report = verify_oracle(artifact, calendar_oracle())
    assert report["passed"], report
    assert report["count"] >= 30


def test_crossover_sample_totals_and_independent_cutoffs():
    a = crossover_fixture()
    oracle = crossover_oracle()
    assert verify_oracle(a, oracle)["passed"]
    s = evaluate(a, oracle.scenarios[0].input)
    assert len([r for r in s.rows if r.key.startswith("pk.")]) == 40
    assert (
        next(r for r in s.rows if r.key == "site15.1").at
        < next(r for r in s.rows if r.key == "infusion_end.1").at
    )


def test_crossover_minimum_gap_rejects_instead_of_moving_date():
    a = crossover_fixture()
    values = crossover_oracle().scenarios[0].input
    with pytest.raises(CBSError):
        evaluate(a, {**values, "second": "2026-01-21T10:00:00Z"})


def test_cycle_lab_dose_and_hold_boundaries():
    report = verify_oracle(cycles_fixture(), cycles_oracle())
    assert report["passed"], report


def test_two_readers_do_not_see_each_other(artifact):
    client = Replay(artifact)
    a = build(artifact.document, "synthetic", client)
    assert [s for s, _ in client.seen] == [
        "reader_one",
        "reader_two",
        "compare_readings",
        "generate_program",
    ]
    assert set(client.seen[1][1]) == {"source", "schema"}
    assert (
        client.seen[1][1]["source"]["units"][0]["id"] == artifact.document.units[-1].id
    )
    assert a.checks["origin"] == "offline_fixture_replay"


def test_reader_disagreement_blocks_actions_and_release(artifact, values):
    a = build(artifact.document, "synthetic", Replay(artifact, mismatch=True))
    assert a.questions and release_problems(a, None)
    with pytest.raises(CBSError, match="unresolved"):
        evaluate(a, values)


@pytest.mark.parametrize(
    "program",
    [
        "function schedule(){ while(true){} }",
        "function schedule(){ function again(){return again()} return again(); }",
        'function schedule(){ let x=[]; for(;;) x.push("x".repeat(100000)); }',
        'function schedule(){ return "x".repeat(2000000); }',
    ],
)
def test_resource_and_output_limits(program):
    with pytest.raises(CBSError):
        execute(program, {}, timeout_ms=60)


@pytest.mark.parametrize(
    "source",
    [
        "function schedule(){ return process.env; }",
        'function schedule(){ return require("node:fs"); }',
        'function schedule(){ return fetch("https://example.com"); }',
        "function schedule(){ return Date.now(); }",
        "function schedule(){ return Math.random(); }",
        "async function schedule(){ return 1; }",
        'function schedule(){ return import("node:fs"); }',
        "function schedule(){ return ({}).constructor; }",
        'function schedule(){ return eval("1"); }',
    ],
)
def test_forbidden_language_and_host_access(source):
    with pytest.raises(CBSError):
        execute(source, {})


def test_computed_global_names_do_not_reveal_host_capabilities():
    result = execute(
        'function schedule(){ return [typeof globalThis["pro"+"cess"],typeof globalThis["re"+"quire"],typeof globalThis["Da"+"te"],typeof globalThis["fe"+"tch"]]; }',
        {},
    )
    assert result == ["undefined"] * 4


def test_core_calendar_timestamp_and_unknown_boundaries():
    source = """function schedule(ctx,c){return [c.months('2024-01-31',1),c.months('2024-01-31',2),
      c.months('2026-12-31',2),c.months('2026-03-31',-1),c.weekdayOnOrAfter('2026-08-28',1),
      c.minutes('2026-03-08T01:30:00-05:00',120),c.earliest(['2026-01-01',null]),
      c.earliest(['2026-01-01T09:00:00+05:30','2026-01-01T04:00:00Z'])];}"""
    assert execute(source, {}) == [
        "2024-02-29",
        "2024-03-31",
        "2027-02-28",
        "2026-02-28",
        "2026-08-31",
        "2026-03-08T08:30:00.000Z",
        None,
        "2026-01-01T09:00:00+05:30",
    ]


def test_record_and_core_are_not_mutable():
    with pytest.raises(CBSError):
        execute(
            "function schedule(ctx,c){ctx.values.x=9;return 1;}", {"values": {"x": 1}}
        )
    with pytest.raises(CBSError):
        execute(
            'function schedule(ctx,c){c.days=()=>"wrong";return 1;}', {"values": {}}
        )


@pytest.mark.parametrize(
    "mutation,code",
    [
        (
            lambda a: setattr(
                a.reading.requirements[0].citations[0], "quote", "invented passage"
            ),
            "unverified_quote",
        ),
        (
            lambda a: setattr(a.reading.requirements[0].citations[0], "page", 2),
            "unverified_quote",
        ),
        (lambda a: a.reading.coverage.pop(), "incomplete_coverage"),
        (
            lambda a: a.reading.requirements.append(a.reading.requirements[0]),
            "duplicate_rule",
        ),
        (
            lambda a: setattr(a.reading.requirements[0], "anchor_quote", None),
            "missing_anchor_evidence",
        ),
        (
            lambda a: setattr(a.reading.requirements[0], "state", "CLARIFIED"),
            "fabricated_clarification",
        ),
    ],
)
def test_source_completeness_and_anchor_guards(artifact, mutation, code):
    mutation(artifact)
    with pytest.raises(CBSError) as e:
        verify_reading(artifact.document, artifact.reading)
    assert e.value.code == code


def test_judgment_is_not_a_dosing_instruction(artifact, values):
    artifact.reading.requirements[0].state = "JUDGMENT"
    with pytest.raises(CBSError) as e:
        evaluate(artifact, values)
    assert e.value.code == "automated_judgment"


def test_unanswered_input_cannot_produce_plausible_dates(artifact, values):
    raw = execute(artifact.program, {"values": values})
    with pytest.raises(CBSError) as e:
        check_schedule(artifact, raw, {k: v for k, v in values.items() if k != "start"})
    assert e.value.code == "unanswered_dependency"


def test_unknown_rule_duplicate_keys_and_unaccounted_rules(artifact, values):
    raw = execute(artifact.program, {"values": values})
    for change, code in [
        (lambda r: r["rows"][0].update(rules=["unknown"]), "unknown_rule"),
        (lambda r: r["rows"].append(r["rows"][0]), "duplicate_key"),
        (lambda r: r["accounted"].pop("R1"), "unaccounted_rules"),
    ]:
        candidate = copy.deepcopy(raw)
        change(candidate)
        with pytest.raises(CBSError) as e:
            check_schedule(artifact, candidate, values)
        assert e.value.code == code


def test_parent_cycles_and_unknown_parent_rejected(artifact, values):
    raw = execute(artifact.program, {"values": values})
    raw["rows"][0]["parent"] = raw["rows"][0]["key"]
    with pytest.raises(CBSError) as e:
        check_schedule(artifact, raw, values)
    assert e.value.code == "output_cycle"
    raw["rows"][0]["parent"] = "missing"
    with pytest.raises(CBSError) as e:
        check_schedule(artifact, raw, values)
    assert e.value.code == "orphan_output"


@pytest.mark.parametrize(
    "field,value",
    [
        ("start", "2026-02-30"),
        ("far", "yes"),
        ("history", [{"key": "x"}, {"key": "x"}]),
        (
            "calendar",
            {"id": "x", "version": "1", "weekend": list(range(7)), "holidays": []},
        ),
    ],
)
def test_strict_inputs(artifact, values, field, value):
    with pytest.raises((CBSError, ValueError)):
        validate_inputs(artifact.reading.inputs, {**values, field: value})


def test_no_silent_unknown_inputs(artifact, values):
    with pytest.raises(CBSError):
        validate_inputs(artifact.reading.inputs, {**values, "undeclared": 42})


def test_review_questions_rebuild_and_pinned_records(tmp_path, artifact, values):
    store = Store(tmp_path / "cbs.db")
    service = Service(store)
    a = store.add(build(artifact.document, "experiment", Replay(artifact)))
    with pytest.raises(CBSError):
        service.release(a.id, "Reviewer", "Reviewed")
    report = service.verify(a.id, calendar_oracle(), "Independent reviewer")
    assert report["passed"]
    service.release(
        a.id, "Reviewer A", "Checked the source and independent expected scenarios"
    )
    assert service.save_record("synthetic.one", a.id, values, 0, "Reviewer A") == 1
    assert service.schedule_record("synthetic.one")["artifact_id"] == a.id
    newer = store.add(build(artifact.document, "experiment", Replay(artifact)))
    service.verify(newer.id, calendar_oracle(), "Independent reviewer")
    service.release(newer.id, "Reviewer A", "New version reviewed")
    with pytest.raises(CBSError):
        service.save_record("synthetic.one", newer.id, values, 1, "Reviewer A")
    with pytest.raises(CBSError):
        service.save_record("synthetic.one", a.id, values, 0, "Reviewer A")
    with pytest.raises(CBSError):
        service.save_record("real-person", a.id, values, 0, "Reviewer A")
    with pytest.raises(CBSError):
        service.verify(a.id, calendar_oracle(), "Another reviewer")
    assert store.get(a.id).version == 1 and store.get(newer.id).version == 2


def test_clarification_creates_new_immutable_version_and_invalidates_program(
    tmp_path, artifact
):
    artifact.questions = [
        Question(
            id="conflict",
            scope="protocol",
            text="Two sections disagree",
            rules=["R1"],
            citations=artifact.reading.requirements[0].citations,
        )
    ]
    artifact.reading.requirements[0].state = "DOUBT"
    artifact.reading.requirements[0].question = "Which approved reading?"
    service = Service(Store(tmp_path / "cbs.db"))
    old = service.store.add(artifact)
    new = service.clarify(
        old.id,
        "conflict",
        "Calendar anniversaries",
        "Named reviewer",
        "Sponsor clarification reference ABC",
    )
    assert new.parent == old.id and not new.program
    assert new.reading.requirements[0].state == "CLARIFIED"
    assert service.store.get(old.id).questions[0].answer is None
    assert new.questions[0].answered_by == "Named reviewer"
    with pytest.raises(CBSError):
        service.clarify(new.id, "conflict", "Other", "Reviewer", "Reason")


def test_verification_binds_exact_content_and_runtime(artifact):
    report = verify_oracle(artifact, calendar_oracle())
    artifact.second_reading = artifact.reading.model_copy(deep=True)
    artifact.checks = {"second_reading_complete": True, "comparison_passed": True}
    assert "Verification is stale for this artifact/runtime" in release_problems(
        artifact, report
    )


def test_bad_independent_expectation_fails(artifact):
    oracle = calendar_oracle()
    oracle.scenarios[0].covers = [r.id for r in artifact.reading.requirements]
    oracle.scenarios = oracle.scenarios[:1]
    oracle.scenarios[0].expect[0].equals = "2099-01-01"
    assert verify_oracle(artifact, oracle)["passed"] is False


def test_trace_is_derived_and_escapes_document_labels(artifact, values):
    artifact.reading.requirements[0].statement = 'Text <script> " unsafe'
    trace = trace_diagram(artifact, evaluate(artifact, values))
    assert "<script>" not in trace and "p.1" in trace and "Infusion 1" in trace


def test_document_input_guards_and_cropped_pdf():
    assert len(read(b"First page\fSecond page", "source.txt").pages) == 2
    with pytest.raises(CBSError):
        read(b"not a pdf", "x.pdf")
    with pytest.raises(CBSError):
        read(b"\xff", "x.txt")
    with pytest.raises(CBSError):
        from_pages(["x" * 120001], "oversized")
    import fitz

    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((50, 700), "Follow-up 30 days after the last dose.")
    page.set_cropbox(fitz.Rect(0, 0, 595, 600))
    data = doc.tobytes()
    doc.close()
    source = read(data, "cropped.pdf")
    assert "Follow-up" in source.pages[0] and source.warnings
    blank = fitz.open()
    blank.new_page()
    data = blank.tobytes()
    blank.close()
    with pytest.raises(CBSError) as e:
        read(data, "scan.pdf")
    assert e.value.code == "ocr_required"


def test_model_call_budget_is_enforced_without_a_network_call():
    client = OpenAIClient(model="test", max_calls=1, client=object())
    client.calls.append({"stage": "earlier"})
    with pytest.raises(CBSError) as e:
        client.json("more", "instruction", {})
    assert e.value.code == "model_budget"


def test_api_auth_demo_preview_and_draft_release(tmp_path):
    app = create_app(tmp_path / "api.db", "0123456789abcdef-test", "Test reviewer")
    with TestClient(app) as client:
        assert client.get("/").status_code == 200
        assert client.get("/api/artifacts").status_code == 401
        headers = {"Authorization": "Bearer 0123456789abcdef-test"}
        demo = client.post("/api/demo", headers=headers).json()
        aid = demo["artifact"]["id"]
        preview = client.post(
            f"/api/artifacts/{aid}/preview",
            headers=headers,
            json={"values": demo["sample"]},
        )
        assert preview.status_code == 200, preview.text
        assert preview.json()["state"] == "DRAFT"
        verify = client.post(
            f"/api/artifacts/{aid}/verify", headers=headers, json=demo["oracle"]
        )
        assert verify.json()["passed"]
        release = client.post(
            f"/api/artifacts/{aid}/release",
            headers=headers,
            json={"answer": "REVIEWED FOR EXPERIMENTAL TESTING", "rationale": "Review"},
        )
        assert (
            release.status_code == 409
        )  # No independent second reading in a hand-authored demo.
        assert (
            client.get(
                "/api/artifacts", headers={**headers, "Host": "evil.example"}
            ).status_code
            == 403
        )


def test_unknown_timing_basis_becomes_a_question_then_recorded_clarification(
    tmp_path, artifact
):
    r = artifact.reading.requirements[0]
    r.timed = True
    r.anchor_quote = None
    r.state = "DOUBT"
    r.question = "Which timing basis has been approved?"
    artifact.questions = [
        Question(
            id="anchor",
            scope="protocol",
            text=r.question,
            rules=[r.id],
            citations=r.citations,
        )
    ]
    verify_reading(artifact.document, artifact.reading)
    service = Service(Store(tmp_path / "cbs.db"))
    old = service.store.add(artifact)
    new = service.clarify(
        old.id,
        "anchor",
        "Count from first infusion start",
        "Reviewer",
        "Sponsor clarification ABC",
    )
    verify_reading(new.document, new.reading, generated=False)
    assert (
        not new.program
        and new.reading.requirements[0].clarification["rationale"]
        == "Sponsor clarification ABC"
    )


def test_generated_helper_can_declare_a_new_input_without_changing_existing_ones(
    artifact,
):
    class MoreInputs(Replay):
        def json(self, stage, instruction, payload):
            result = super().json(stage, instruction, payload)
            if stage == "generate_program":
                result["additional_inputs"] = [
                    {
                        "id": "extra_fact",
                        "label": "Protocol-specific fact",
                        "kind": "boolean",
                        "scope": "runtime",
                        "rules": ["R7"],
                    }
                ]
            return result

    a = build(artifact.document, "synthetic", MoreInputs(artifact))
    assert a.reading.inputs[-1].id == "extra_fact"

    class Overwrite(Replay):
        def json(self, stage, instruction, payload):
            result = super().json(stage, instruction, payload)
            if stage == "generate_program":
                result["additional_inputs"] = [artifact.reading.inputs[0].model_dump()]
            return result

    with pytest.raises(CBSError) as e:
        build(artifact.document, "synthetic", Overwrite(artifact))
    assert e.value.code == "input_identity"


def test_false_zero_and_explicit_offset_are_not_missing():
    manifest = [
        Input(id="zero", label="Zero", kind="number", scope="runtime", rules=["R"]),
        Input(id="false", label="False", kind="boolean", scope="runtime", rules=["R"]),
    ]
    assert validate_inputs(manifest, {"zero": 0, "false": False}) == []
    instant = [
        Input(
            id="time", label="Actual time", kind="instant", scope="runtime", rules=["R"]
        )
    ]
    with pytest.raises(ValueError):
        validate_inputs(instant, {"time": "2026-01-01T10:00:00"})


def test_independent_oracle_cannot_ignore_a_requirement_or_confuse_absent_with_null(
    artifact,
):
    oracle = calendar_oracle()
    for c in oracle.scenarios:
        c.covers = [r for r in c.covers if r != "R4"]
    with pytest.raises(CBSError) as e:
        verify_oracle(artifact, oracle)
    assert e.value.code == "oracle_coverage"
    oracle = calendar_oracle()
    oracle.scenarios[0].expect[0].field = "nonexistent"
    oracle.scenarios[0].expect[0].equals = None
    assert verify_oracle(artifact, oracle)["passed"] is False
