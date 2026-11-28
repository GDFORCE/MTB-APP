"""Readiness checks before a real run, and seeding saved replies (app/flowmap/preflight.py). Nothing is called."""

import hashlib
import json

import pytest

from app.flowmap import preflight


def by_id(checks):
    return {c["id"]: c for c in checks}


def test_a_server_without_the_key_or_the_switch_is_not_ready_and_says_why(tmp_path):
    checks = by_id(preflight.readiness({"FLOWMAP_WORK_DIR": str(tmp_path / "work")}))
    assert checks["upload_switch"]["blocking"] and checks["ai_key"]["blocking"]
    assert not checks["llamaparse"]["blocking"] and "PDF's own text only" in checks["llamaparse"]["detail"]
    assert checks["work_dir"]["ok"] and checks["pdf_reader"]["ok"]
    assert not preflight.ready(list(checks.values()))
    # A command-line run does not need Add Trial's switch.
    assert "upload_switch" not in by_id(preflight.readiness({"FLOWMAP_WORK_DIR": str(tmp_path)}, for_upload=False))


def test_a_configured_server_is_ready_and_no_secret_is_echoed(tmp_path):
    env = {"FLOWMAP_UPLOAD": "1", "OPENAI_API_KEY": "sk-secret-value", "LLAMA_CLOUD_API_KEY": "llx-secret",
           "KIT_EXTRACTION_MODEL": "'gpt-6-sol'", "FLOWMAP_WORK_DIR": str(tmp_path / "lasting")}
    checks = preflight.readiness(env)
    assert preflight.ready(checks)
    assert by_id(checks)["model_prices"]["ok"] and preflight.model_name(env) == "gpt-6-sol"
    assert "secret" not in json.dumps(checks)


def test_an_unpriced_model_and_a_temporary_work_folder_are_warnings(tmp_path, monkeypatch):
    monkeypatch.setattr(preflight.tempfile, "gettempdir", lambda: str(tmp_path))
    env = {"FLOWMAP_UPLOAD": "1", "OPENAI_API_KEY": "k", "PROTOCOL_V3_MODEL": "some-other-model",
           "FLOWMAP_WORK_DIR": str(tmp_path / "work")}
    checks = by_id(preflight.readiness(env))
    assert not checks["model_prices"]["ok"] and not checks["model_prices"]["blocking"]
    assert not checks["work_dir_lasting"]["ok"] and "may be cleared" in checks["work_dir_lasting"]["detail"]
    assert preflight.ready(list(checks.values()))


def test_seeding_copies_an_earlier_runs_replies_for_the_same_pdf_and_never_overwrites(tmp_path):
    step1 = tmp_path / "run" / "step1"
    (step1 / "conditions" / "calls").mkdir(parents=True)
    (step1 / "page-images").mkdir()
    (step1 / "source.pdf").write_bytes(b"%PDF-1.7 example")
    (step1 / "conditions" / "calls" / "S1.json").write_text("{}", encoding="utf-8")
    (step1 / "page-images" / "p1.png").write_bytes(b"png")
    env = {"FLOWMAP_WORK_DIR": str(tmp_path / "work")}
    target = preflight.seed(step1, env)
    assert target.name == hashlib.sha256(b"%PDF-1.7 example").hexdigest()
    assert (target / "source.pdf").read_bytes() == b"%PDF-1.7 example"
    assert (target / "step1" / "conditions" / "calls" / "S1.json").is_file()
    assert not (target / "step1" / "page-images").exists()  # rebuilt on demand, not worth copying
    with pytest.raises(FileExistsError):
        preflight.seed(step1, env)
    with pytest.raises(FileNotFoundError):
        preflight.seed(tmp_path / "nothing", env)


def test_a_dry_run_may_not_write_into_the_upload_work_folder(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FLOWMAP_WORK_DIR", str(tmp_path / "work"))
    pdf = tmp_path / "p.pdf"
    pdf.write_bytes(b"%PDF")
    assert preflight.main(["--pdf", str(pdf), "--out", str(tmp_path / "work" / "dry")]) == 2
    assert "must not be inside the upload work folder" in capsys.readouterr().out
