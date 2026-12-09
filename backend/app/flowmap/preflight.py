"""Before a real run: is this server ready to draw a protocol's flow map with paid calls?

    python -m app.flowmap.preflight                       the checks (no call, nothing paid)
    python -m app.flowmap.preflight --pdf <file> --out <dir>
                                                          plus a free dry run on that PDF: the pages are read from the
                                                          PDF's own text and the condition list is only estimated
    python -m app.flowmap.preflight --seed <step-1 folder>
                                                          copy an earlier run's saved replies into the upload work
                                                          folder, so uploading the same PDF in Add Trial reuses them

The same checks are served to the Add Trial screen (``GET /api/flowmap/readiness``). A check is ``blocking`` when a
real run cannot work without it; the others only make the run slower, dearer or less complete."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Any, Mapping

from app.kit.offline import offline_folder
from app.protocol_v3.conditions.usage import TIER_ENV, service_tier

PRICES = Path(__file__).resolve().parents[1] / "protocol_v3" / "conditions" / "prices.json"
DEFAULT_MODEL = "gpt-6-sol"


def model_name(env: Mapping[str, str]) -> str:
    """The model the condition list and the drawing stage call (their own default when nothing is set)."""
    return (env.get("PROTOCOL_V3_MODEL") or env.get("KIT_EXTRACTION_MODEL") or DEFAULT_MODEL).strip().strip("'\"")


def default_work_root() -> Path:
    return Path(__file__).resolve().parents[3] / ".tmp" / "flowmap-uploads"


def work_root(env: Mapping[str, str]) -> Path:
    return Path(env.get("FLOWMAP_WORK_DIR") or default_work_root())


def llama_client_installed() -> bool:
    """Whether the LlamaParse client (``llama_cloud``, used by app/protocol_v3/parse.py) can be imported."""
    import importlib.util

    try:
        return importlib.util.find_spec("llama_cloud") is not None
    except (ImportError, ValueError):
        return False


def _check(cid: str, ok: bool, blocking: bool, detail: str) -> dict[str, Any]:
    return {"id": cid, "ok": bool(ok), "blocking": bool(blocking) and not ok, "detail": detail}


def readiness(env: Mapping[str, str] | None = None) -> list[dict[str, Any]]:
    """Every check, in the order a person would fix them. Secrets are never echoed, only whether they are set."""
    env = os.environ if env is None else env
    out: list[dict[str, Any]] = []
    if offline_folder(env) is not None:
        out.append(_check("offline_mode", False, True, "Turn off Kit offline mode for live flow-map analysis."))
    key = (env.get("OPENAI_API_KEY") or "").strip()
    out.append(_check("ai_key", bool(key), True, "OPENAI_API_KEY is set" if key else
                      "OPENAI_API_KEY is not set: the condition list and the map are drawn by the model."))
    model = model_name(env)
    try:
        priced = model in (json.loads(PRICES.read_text(encoding="utf-8")).get("models") or {})
    except (OSError, ValueError):
        priced = False
    out.append(_check("model_prices", priced, False, f"Model {model}, with prices for cost estimates" if priced else
                      f"Model {model} has no prices in {PRICES.name}: runs work, but costs cannot be estimated."))
    flex = service_tier(env) == "flex"
    out.append(_check("service_tier", flex, False, "Flex processing: half the Standard price, same model and answers, "
                      "slower" if flex else f"Standard tier ({TIER_ENV} is set): twice the Flex price for the same "
                      "answers. Remove it to use Flex."))
    llama = (env.get("LLAMA_CLOUD_API_KEY") or "").strip()
    if llama and not llama_client_installed():
        out.append(_check("llamaparse", False, True, "LLAMA_CLOUD_API_KEY is set but the llama-cloud package is not "
                          "installed, so the run would stop at its first step. Install it (pip install -r "
                          "requirements.txt) or remove the key to read pages from the PDF's own text only."))
    else:
        out.append(_check("llamaparse", bool(llama), False, "LLAMA_CLOUD_API_KEY is set: tables and pictures are read "
                          "too" if llama else "LLAMA_CLOUD_API_KEY is not set: pages are read from the PDF's own text "
                          "only, so table layout and text inside pictures or scanned pages are missed."))
    root = work_root(env)
    problem = ""
    try:
        root.mkdir(parents=True, exist_ok=True)
        probe = root / f".write-test-{uuid.uuid4().hex}"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        writable = True
    except OSError as error:
        writable, problem = False, str(error)
    out.append(_check("work_dir", writable, True, f"Work folder {root} is writable" if writable else
                      f"Work folder {root} cannot be written ({problem}). Set FLOWMAP_WORK_DIR to a lasting folder."))
    temp = Path(tempfile.gettempdir()).resolve()
    lasting = writable and temp not in root.resolve().parents and root.resolve() != temp
    out.append(_check("work_dir_lasting", lasting, False, "The work folder is not a temporary folder" if lasting else
                      f"{root} is inside the system temp folder, which may be cleared: saved replies (paid for) would "
                      "be lost. Set FLOWMAP_WORK_DIR to a lasting folder."))
    if writable:
        free = shutil.disk_usage(root).free
        out.append(_check("disk_space", free >= 1 << 30, False, f"{free / (1 << 30):.1f} GB free in the work folder"
                          + ("" if free >= 1 << 30 else ": page images and replies need about 1 GB per protocol")))
    try:
        import fitz  # noqa: F401
        pdf = True
    except ImportError:
        pdf = False
    out.append(_check("pdf_reader", pdf, True, "PyMuPDF reads the PDF" if pdf else "PyMuPDF (fitz) is not installed"))
    try:
        import tiktoken
        tiktoken.get_encoding("o200k_base")
        tokens = True
    except Exception:  # noqa: BLE001 - any failure only makes estimates rougher
        tokens = False
    out.append(_check("tokenizer", tokens, False, "tiktoken counts tokens" if tokens else
                      "tiktoken did not load: token counts fall back to characters ÷ 4, so estimates are rougher."))
    return out


def ready(checks: list[dict[str, Any]]) -> bool:
    return not any(c["blocking"] for c in checks)


def seed(step1: Path, env: Mapping[str, str] | None = None) -> Path:
    """Copy an earlier run's step-1 folder (its pages, LlamaParse reply, condition replies and map) into the upload
    work folder for the same PDF. Uploading that PDF then resumes from it instead of paying again. Nothing in an
    existing work folder is overwritten."""
    env = os.environ if env is None else env
    step1 = Path(step1)
    pdf = step1 / "source.pdf"
    if not pdf.is_file():
        raise FileNotFoundError(f"{pdf} is missing: seed from a step-1 folder made by the pipeline")
    sha = hashlib.sha256(pdf.read_bytes()).hexdigest()
    target = work_root(env) / sha
    if (target / "step1").exists():
        raise FileExistsError(f"{target / 'step1'} already exists; nothing was copied")
    target.mkdir(parents=True, exist_ok=True)
    if not (target / "source.pdf").is_file():
        shutil.copyfile(pdf, target / "source.pdf")
    shutil.copytree(step1, target / "step1", ignore=shutil.ignore_patterns("page-images"))
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.flowmap.preflight", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pdf", type=Path, help="also dry-run the pipeline on this PDF (no paid call)")
    parser.add_argument("--out", type=Path, help="where the dry run writes (required with --pdf; not the work folder)")
    parser.add_argument("--seed", type=Path, help="copy this step-1 folder's saved replies into the work folder")
    from_shell = argv is None
    args = parser.parse_args(argv)
    if from_shell:  # the server's settings, as the server reads them (a shell variable wins)
        try:
            from dotenv import load_dotenv
            load_dotenv(Path(__file__).resolve().parents[2] / ".env")
        except ImportError:
            pass
    if args.seed:
        try:
            target = seed(args.seed)
        except (FileNotFoundError, FileExistsError) as error:
            print(f"Not seeded: {error}")
            return 1
        print(f"Seeded {target}. Upload the same PDF in Add Trial to resume from its saved replies.")
        return 0
    checks = readiness()
    for c in checks:
        mark = "OK  " if c["ok"] else ("STOP" if c["blocking"] else "WARN")
        print(f"[{mark}] {c['id']}: {c['detail']}")
    if args.pdf:
        if not args.out:
            print("--out is required with --pdf")
            return 2
        root = work_root(os.environ).resolve()
        if root == args.out.resolve() or root in args.out.resolve().parents:
            print("--out must not be inside the upload work folder: a dry run reads pages without LlamaParse, and a "
                  "real upload would reuse those pages")
            return 2
        from .pipeline import run_pipeline
        result = run_pipeline(args.pdf, args.out, live=False, no_llamaparse=True, log=lambda message: None)
        print("Dry run (nothing paid):")
        for s in result["stages"]:
            print(f"  {s['stage']}: {s['status']} - {str(s['detail'])[:300]}")
        estimates = result.get("estimatesUsd") or {}
        print(f"  estimates (USD): condition list {estimates.get('conditions')}, flow map {estimates.get('flowmap')}")
    print("Ready for a real run." if ready(checks) else "Not ready: fix the STOP lines first.")
    return 0 if ready(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
