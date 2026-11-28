from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
from pathlib import Path

from .contracts import CBSError, Oracle, canonical
from .documents import read
from .fixtures import calendar_fixture, calendar_oracle
from .pipeline import OpenAIClient
from .service import Service
from .store import Store


def main():
    parser = argparse.ArgumentParser(
        description="Standalone CBS experimental lab. Synthetic records only."
    )
    default = Path(__file__).resolve().parents[3] / ".tmp/cbs-lab"
    parser.add_argument("--data", type=Path, default=default)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("demo")
    live = sub.add_parser("analyze")
    live.add_argument("file", type=Path)
    live.add_argument("--protocol", required=True)
    live.add_argument("--model", default=os.getenv("CBS_MODEL"))
    preview = sub.add_parser("preview")
    preview.add_argument("artifact")
    preview.add_argument("values", type=Path)
    verify = sub.add_parser("verify")
    verify.add_argument("artifact")
    verify.add_argument("oracle", type=Path)
    verify.add_argument("--reviewer", required=True)
    answer = sub.add_parser("answer")
    answer.add_argument("artifact")
    answer.add_argument("question")
    answer.add_argument("answer")
    answer.add_argument("--reviewer", required=True)
    answer.add_argument("--rationale", required=True)
    rebuild = sub.add_parser("rebuild")
    rebuild.add_argument("artifact")
    rebuild.add_argument("--model", default=os.getenv("CBS_MODEL"))
    serve = sub.add_parser("serve")
    serve.add_argument("--port", type=int, default=8510)
    serve.add_argument("--reviewer", required=True)
    sub.add_parser("list")
    args = parser.parse_args()
    args.data.mkdir(parents=True, exist_ok=True)
    service = Service(Store(args.data / "cbs.sqlite3"))
    try:
        if args.command == "demo":
            artifact = service.store.add(calendar_fixture())
            oracle = calendar_oracle()
            report = service.verify(artifact.id, oracle, "CBS fixture author")
            (args.data / "demo-values.json").write_text(
                canonical(oracle.scenarios[0].input), encoding="utf-8"
            )
            (args.data / "demo-oracle.json").write_text(
                canonical(oracle), encoding="utf-8"
            )
            result = {
                "artifact_id": artifact.id,
                "state": "DRAFT",
                "program_origin": "hand_authored_reference",
                "verification": report,
                "sample_values": str(args.data / "demo-values.json"),
                "notice": "Offline runtime/guardrail demonstration, not a model extraction accuracy claim",
            }
        elif args.command == "analyze":
            result = service.analyze(
                read(args.file.read_bytes(), args.file.name),
                args.protocol,
                OpenAIClient(model=args.model),
            ).model_dump()
        elif args.command == "preview":
            result = service.preview(
                args.artifact, json.loads(args.values.read_text(encoding="utf-8"))
            )
        elif args.command == "verify":
            result = service.verify(
                args.artifact,
                Oracle.model_validate_json(args.oracle.read_text(encoding="utf-8")),
                args.reviewer,
            )
        elif args.command == "answer":
            result = service.clarify(
                args.artifact, args.question, args.answer, args.reviewer, args.rationale
            ).model_dump()
        elif args.command == "rebuild":
            result = service.rebuild(
                args.artifact, OpenAIClient(model=args.model)
            ).model_dump()
        elif args.command == "list":
            result = service.store.list()
        else:
            from .api import create_app
            import uvicorn

            token_path = args.data / "access-token.txt"
            if not token_path.exists():
                token_path.write_text(secrets.token_urlsafe(32), encoding="utf-8")
            print(
                f"CBS lab: http://127.0.0.1:{args.port}\nAccess token file: {token_path}",
                flush=True,
            )
            uvicorn.run(
                create_app(
                    args.data / "cbs.sqlite3",
                    token_path.read_text(encoding="utf-8").strip(),
                    args.reviewer,
                ),
                host="127.0.0.1",
                port=args.port,
                access_log=False,
            )
            return
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except CBSError as e:
        print(json.dumps({"error": e.code, "detail": str(e)}))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
