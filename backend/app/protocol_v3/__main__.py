"""python -m app.protocol_v3 <protocol.pdf | protocol.md> --out <folder> [options]

For a PDF, writes to <folder>:
  source.pdf         a copy of the PDF (checked byte for byte)
  llamaparse.json    LlamaParse's complete reply, reused on the next run unless --reparse
  pages.json         one record per physical page: the PDF's own text, tables, text read from
                     pictures or page images, and any problem with the page
  page-images/       pictures of pages whose text was read from an image, or could not be read
  protocol.md        the text the model reads, built from pages.json, one section per page
Then, unless --pages-only:
  protocol.v3.json   the schema v3 document
  report.json        what each stage returned, what was fixed or left out, quote checks, validity,
                     and the page check
  calls/             every prompt (protocol text left out) and reply, for review or --replay

Every page is checked before any model call: all words of each page record must be in that page's
section of protocol.md. The run stops if one is not.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
from typing import Any

from . import parse
from .pipeline import Pipeline, ReplayClient

BACKEND = Path(__file__).resolve().parents[2]


def _load_reply(path: Path, digest: str) -> dict[str, Any]:
    """A reply saved by this command ({sourceSha256, reply}) or a raw LlamaParse reply."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict) and "reply" in data and "sourceSha256" in data:
        if data["sourceSha256"] != digest:
            raise parse.ParseError(f"{path} was made from a different PDF (SHA-256 {data['sourceSha256'][:12]}...).")
        return data["reply"]
    return data  # raw: read_pages checks that it matches the PDF


def _save_reply(out: Path, digest: str, reply: dict[str, Any], options: Any) -> None:
    saved = {"sourceSha256": digest, "options": options, "reply": reply}
    (out / "llamaparse.json").write_text(json.dumps(saved, ensure_ascii=False), encoding="utf-8")


def _reply_for(source: Path, out: Path, digest: str, args: argparse.Namespace) -> tuple[dict[str, Any] | None, bool]:
    """(reply, keep it in llamaparse.json once the pages are built from it)."""
    if args.no_llamaparse:
        print("Not using LlamaParse: PDF text only (text inside pictures and scanned pages are not read).")
        return None, False
    cached = out / "llamaparse.json"
    if args.llamaparse_json:
        print(f"Using the LlamaParse reply in {args.llamaparse_json}")
        return _load_reply(args.llamaparse_json, digest), True
    if cached.is_file() and not args.reparse:
        print(f"Using {cached} (add --reparse to call LlamaParse again)")
        return _load_reply(cached, digest), False
    print(f"Parsing {source.name} with LlamaParse ...")
    reply = parse.llamaparse_reply(source)
    _save_reply(out, digest, reply, parse.LLAMAPARSE_OPTIONS)  # paid for: kept even if the pages fail
    return reply, False


def _print_pages(summary: dict[str, Any]) -> None:
    print(f"Pages delivered in full: {summary['deliveredInFull']} of {summary['pages']}"
          f" (PDF text {summary['textFromPdf']}, read from a page image {len(summary['textFromPageImage'])},"
          f" blank {len(summary['blank'])}, unreadable {len(summary['unreadable'])})")
    if summary["diagrams"]:
        print(f"  Diagrams (boxes and arrows) read on pages {summary['diagrams']}")
    if summary["pictureText"]:
        print(f"  Text read from pictures on pages {summary['pictureText']}")
    if summary["hiddenByCrop"]:
        print(f"  Cropped pages read whole: {summary['hiddenByCrop']}")
    for warning in summary["warnings"]:
        print(f"  Page {warning['page']}: {warning['message']}")
    for problem in summary["problems"]:
        print(f"  {problem}")
    for problem in summary["delivery"]["markerProblems"]:
        print(f"  {problem}")
    for entry in summary["delivery"]["incomplete"]:
        print(f"  Page {entry['page']}: {entry['missingWords']} words did not reach protocol.md, e.g. {entry['examples']}")


def prepare_pdf(source: Path, out: Path, args: argparse.Namespace) -> tuple[bytes, str, dict[str, Any]]:
    source_bytes = source.read_bytes()
    digest = hashlib.sha256(source_bytes).hexdigest()
    copy = out / "source.pdf"
    if source.resolve() != copy.resolve():
        copy.write_bytes(source_bytes)
    if hashlib.sha256(copy.read_bytes()).hexdigest() != digest:
        raise parse.ParseError(f"The copy {copy} does not match {source}.")
    reply, keep = _reply_for(source, out, digest, args)
    pages, markdown, summary = parse.build(source_bytes, reply, image_dir=out / "page-images")
    if keep and reply is not None:
        _save_reply(out, digest, reply, "as supplied")
    (out / "pages.json").write_text(json.dumps(pages, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "protocol.md").write_text(markdown, encoding="utf-8", newline="")
    _print_pages(summary)
    return source_bytes, markdown, summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.protocol_v3", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", type=Path, help="protocol PDF, or markdown already made from it")
    parser.add_argument("--out", type=Path, required=True, help="output folder")
    parser.add_argument("--replay", type=Path, help="answer with the replies saved in this calls folder instead of the model")
    parser.add_argument("--reparse", action="store_true", help="call LlamaParse again even if llamaparse.json exists")
    parser.add_argument("--llamaparse-json", type=Path, help="use this saved LlamaParse reply instead of calling LlamaParse")
    parser.add_argument("--no-llamaparse", action="store_true", help="use the PDF's own text only (no LlamaParse)")
    parser.add_argument("--pages-only", action="store_true", help="build and check the pages, then stop (no model calls)")
    parser.add_argument("--max-repairs", type=int, default=int(os.getenv("PROTOCOL_V3_MAX_REPAIRS") or 2))
    parser.add_argument("--model", help="model name (default PROTOCOL_V3_MODEL, then KIT_EXTRACTION_MODEL)")
    args = parser.parse_args(argv)

    try:
        from dotenv import load_dotenv

        load_dotenv(BACKEND / ".env")
    except ImportError:
        pass

    out: Path = args.out
    out.mkdir(parents=True, exist_ok=True)
    source: Path = args.source
    source_bytes = None
    summary = None
    if source.suffix.lower() == ".pdf":
        try:
            source_bytes, markdown, summary = prepare_pdf(source, out, args)
        except parse.ParseError as error:
            print(f"Stopped: {error}")
            return 2
        if not summary["delivery"]["ok"]:
            print("Stopped: not every page reached protocol.md (see above). No model call was made.")
            return 2
        if args.pages_only:
            print(f"Wrote {out / 'pages.json'} and {out / 'protocol.md'}")
            return 0
    else:
        if args.pages_only:
            print("--pages-only needs a PDF.")
            return 2
        markdown = source.read_text(encoding="utf-8")

    if args.replay:
        client = ReplayClient(args.replay)
        calls = None
    else:
        from app.kit.llm import OpenAIKitClient

        client = OpenAIKitClient(model=args.model or os.getenv("PROTOCOL_V3_MODEL") or None)
        client.on_status = lambda message: print(f"  {message}")
        calls = out / "calls"

    pipeline = Pipeline(client, calls_dir=calls, max_repairs=args.max_repairs, on_status=lambda m: print(m))
    document, report = pipeline.run(markdown, source_name=source.name, source_bytes=source_bytes, page_summary=summary)
    (out / "protocol.v3.json").write_text(json.dumps(document, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")

    quotes = report["quotes"]
    print(f"Valid: {report['valid']}")
    print("Counts: " + ", ".join(f"{k} {v}" for k, v in report["counts"].items() if v))
    print(f"Quotes found {quotes['found']} of {quotes['checked']}; page corrected {len(quotes['pageCorrected'])}")
    print(f"Open items {report['counts']['openItems']} ({report['blockingOpenItems']} blocking); "
          f"left out {sum(len(s['rejected']) for s in report['stages']) + len(report['dropped'])}")
    print(f"Coverage: {report['coverageStates']}")
    print(f"Wrote {out / 'protocol.v3.json'} and {out / 'report.json'}")
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    sys.exit(main())
