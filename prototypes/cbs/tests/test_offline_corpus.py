"""Guards for assistant-authored protocol tests; never calls a provider."""

import copy

import fitz
import pytest

from cbs import documents
from cbs.contracts import CBSError, Coverage, Unit, digest
from cbs.fixtures import calendar_fixture
from cbs.pipeline import OpenAIClient
from cbs.runtime import runtime_hash
from cbs.validation import release_problems, verify_reading


def test_offline_flag_blocks_client_creation_and_preexisting_client(monkeypatch):
    class ForbiddenProvider:
        def __getattr__(self, name):
            pytest.fail("Offline execution touched provider transport")

    monkeypatch.setenv("CBS_OFFLINE_ONLY", "1")
    with pytest.raises(CBSError) as error:
        OpenAIClient(model="unused", client=ForbiddenProvider())
    assert error.value.code == "offline_only"
    monkeypatch.delenv("CBS_OFFLINE_ONLY")
    client = OpenAIClient(model="unused", client=ForbiddenProvider())
    monkeypatch.setenv("CBS_OFFLINE_ONLY", "1")
    with pytest.raises(CBSError) as error:
        client.json("reader", "unused", {})
    assert error.value.code == "offline_only"
    assert client.calls == []


def test_partial_coverage_cannot_be_released_as_complete():
    artifact = calendar_fixture()
    unit = Unit(
        id="unreviewed", page=1, text="An additional assessment not yet reviewed."
    )
    artifact.document.units.append(unit)
    artifact.reading.coverage.append(
        Coverage(
            unit=unit.id, classification="not_reviewed", rules=[], reason="Not reviewed"
        )
    )
    verify_reading(artifact.document, artifact.reading)
    assert "Source coverage is not fully reviewed" in release_problems(artifact, None)


def test_same_assistant_expectations_block_release_even_if_other_gates_pass():
    artifact = calendar_fixture()
    artifact.second_reading = copy.deepcopy(artifact.reading)
    artifact.checks.update(second_reading_complete=True, comparison_passed=True)
    report = {
        "passed": True,
        "count": 1,
        "artifact_hash": digest(artifact),
        "runtime_hash": runtime_hash(),
        "provenance": "assistant_source_review",
    }
    assert release_problems(artifact, report) == [
        "Assistant-authored expectations need independent human review"
    ]


def test_review_path_retains_long_document_without_relaxing_native_limit():
    doc = fitz.open()
    text = "\n".join(
        f"Assessment {i}: source text retained on this page, including additional study conditions."
        for i in range(60)
    )
    for _ in range(30):
        page = doc.new_page()
        assert page.insert_textbox(fitz.Rect(20, 20, 570, 820), text, fontsize=5) > 0
    raw = doc.tobytes()
    doc.close()
    with pytest.raises(CBSError) as error:
        documents.read(raw, "long.pdf")
    assert error.value.code == "document_limit"
    source = documents.read_for_review(raw, "long.pdf")
    assert len(source.pages) == 30
    assert sum(map(len, source.pages)) > documents.MAX_TEXT
    assert {u.page for u in source.units} == set(range(1, 31))
    assert "Assessment 59" in source.pages[-1]


def test_image_only_pages_need_explicit_visual_review():
    doc = fitz.open()
    doc.new_page().insert_text((20, 30), "Study schedule on page one")
    doc.new_page()
    raw = doc.tobytes()
    doc.close()
    with pytest.raises(CBSError) as error:
        documents.read_for_review(raw, "scan.pdf")
    assert error.value.code == "visual_review_required"
    reviewed = documents.read_for_review(
        raw, "scan.pdf", {2: "Explicit assistant visual review of blank page."}
    )
    assert len(reviewed.pages) == 2
    assert "independent verification" in reviewed.warnings[-1]
