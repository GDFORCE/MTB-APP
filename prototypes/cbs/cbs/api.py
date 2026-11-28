from __future__ import annotations

import hmac
import os
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .contracts import CBSError, Oracle
from .documents import read
from .fixtures import FIXTURES
from .pipeline import OpenAIClient
from .service import Service
from .store import Store


class Values(BaseModel):
    model_config = ConfigDict(extra="forbid")
    values: dict


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answer: str = Field(min_length=1, max_length=4000)
    rationale: str = Field(min_length=1, max_length=4000)


def create_app(path, token: str, reviewer: str) -> FastAPI:
    if len(token) < 16 or not reviewer.strip():
        raise ValueError("CBS needs an access token and named reviewer")
    app = FastAPI(
        title="CBS experimental lab",
        version="0.1.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    service = Service(Store(path))
    app.state.service = service

    @app.middleware("http")
    async def limits(request: Request, call_next):
        if request.headers.get("host", "").split(":")[0] not in (
            "localhost",
            "127.0.0.1",
            "testserver",
        ):
            return JSONResponse({"error": "local_only"}, status_code=403)
        if request.url.path.startswith("/api/") and not hmac.compare_digest(
            request.headers.get("authorization", ""), "Bearer " + token
        ):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        # Count actual bytes, including chunked uploads, before handing the body to form/JSON parsers.
        limit = (
            26 * 1024 * 1024 if request.url.path == "/api/analyze" else 2 * 1024 * 1024
        )
        chunks, size = [], 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > limit:
                return JSONResponse({"error": "request_limit"}, status_code=413)
            chunks.append(chunk)
        request._body = b"".join(chunks)
        return await call_next(request)

    def authorized(request: Request):
        expected = "Bearer " + token
        if not hmac.compare_digest(request.headers.get("authorization", ""), expected):
            raise HTTPException(401, "CBS access token required")
        return reviewer

    def provider():
        return OpenAIClient(model=os.environ.get("CBS_MODEL", ""), max_calls=4)

    @app.exception_handler(CBSError)
    async def cbs_error(request, exc):
        return JSONResponse(
            {"error": exc.code, "detail": str(exc)},
            status_code=(
                409 if exc.code.endswith(("conflict", "blocked", "required")) else 422
            ),
        )

    @app.exception_handler(ValidationError)
    async def contract_error(request, exc):
        return JSONResponse(
            {
                "error": "invalid_contract",
                "detail": "Generated or submitted data did not meet the CBS contract; no fields were silently repaired",
            },
            status_code=422,
        )

    @app.get("/")
    def home():
        return FileResponse(Path(__file__).resolve().parents[1] / "web/index.html")

    @app.get("/api/artifacts", dependencies=[Depends(authorized)])
    def artifacts():
        return service.store.list()

    @app.post("/api/demo", dependencies=[Depends(authorized)])
    def demo(fixture: str = "calendar"):
        if fixture not in FIXTURES:
            raise CBSError("unknown_fixture", "Unknown constructed fixture")
        make, oracle = FIXTURES[fixture]
        artifact = service.store.add(make())
        return {
            "artifact": artifact.model_dump(),
            "oracle": oracle().model_dump(),
            "sample": oracle().scenarios[0].input,
            "notice": "Hand-authored constructed fixture; this does not measure LLM extraction accuracy",
        }

    @app.post("/api/analyze", dependencies=[Depends(authorized)])
    def analyze(
        protocol_id: str = Form(..., min_length=1, max_length=80),
        file: UploadFile = File(...),
    ):
        document = read(file.file.read(25 * 1024 * 1024 + 1), file.filename or "")
        return service.analyze(document, protocol_id, provider()).model_dump()

    @app.get("/api/artifacts/{artifact_id}", dependencies=[Depends(authorized)])
    def artifact(artifact_id: str):
        return {
            "artifact": service.store.get(artifact_id).model_dump(),
            "verification": service.store.report(artifact_id),
            "release": service.store.released(artifact_id),
        }

    @app.post(
        "/api/artifacts/{artifact_id}/preview", dependencies=[Depends(authorized)]
    )
    def preview(artifact_id: str, body: Values):
        return service.preview(artifact_id, body.values)

    @app.post(
        "/api/artifacts/{artifact_id}/questions/{question_id}",
        dependencies=[Depends(authorized)],
    )
    def answer(artifact_id: str, question_id: str, body: Answer):
        return service.clarify(
            artifact_id, question_id, body.answer, reviewer, body.rationale
        ).model_dump()

    @app.post(
        "/api/artifacts/{artifact_id}/rebuild", dependencies=[Depends(authorized)]
    )
    def rebuild(artifact_id: str):
        return service.rebuild(artifact_id, provider()).model_dump()

    @app.post("/api/artifacts/{artifact_id}/verify", dependencies=[Depends(authorized)])
    def verify(artifact_id: str, body: Oracle):
        return service.verify(artifact_id, body, reviewer)

    @app.post(
        "/api/artifacts/{artifact_id}/release", dependencies=[Depends(authorized)]
    )
    def release(artifact_id: str, body: Answer):
        # The explicit sign-off text is required in addition to a named server-side reviewer.
        if body.answer != "REVIEWED FOR EXPERIMENTAL TESTING":
            raise CBSError(
                "signoff_required", "Explicit experimental sign-off text required"
            )
        return service.release(artifact_id, reviewer, body.rationale)

    @app.put("/api/records/{record_id}", dependencies=[Depends(authorized)])
    def save_record(record_id: str, artifact_id: str, revision: int, body: Values):
        return {
            "revision": service.save_record(
                record_id, artifact_id, body.values, revision, reviewer
            )
        }

    @app.get("/api/records/{record_id}", dependencies=[Depends(authorized)])
    def record(record_id: str):
        return service.schedule_record(record_id)

    return app
