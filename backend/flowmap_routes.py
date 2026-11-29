"""Flow map preview API (stage B).

It is **off unless `FLOWMAP_PREVIEW=1`**: every route answers 404 otherwise. It is **stateless**: no database read or
write, and nothing about kit trials or patients changes. It lets the dev preview screen check a map, show its
flowchart, list the inputs the app must collect, and follow a participant record that the screen holds in memory.
Storing maps and records for real trials is stage D, which needs approval.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Callable, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from app.flowmap import KEYWORDS, check_map, follow, required_inputs
from app.flowmap.graph import graph

EXAMPLES = Path(__file__).resolve().parent / "app" / "flowmap" / "examples"
STAFF_ROLES = ("admin", "sponsor", "cro", "smo", "site", "pi", "crc")


def _enabled() -> None:
    if os.getenv("FLOWMAP_PREVIEW") != "1":
        raise HTTPException(404, "Not found")


class MapIn(BaseModel):
    map: dict[str, Any]


class FollowIn(BaseModel):
    map: dict[str, Any]
    record: dict[str, Any] = Field(default_factory=dict)
    asOf: str
    site: Optional[dict[str, Any]] = None
    study: Optional[dict[str, Any]] = None


def _examples() -> dict[str, Path]:
    return {p.name[: -len(".map.json")]: p for p in sorted(EXAMPLES.glob("*.map.json"))}


def create_router(user_dependency: Callable) -> APIRouter:
    router = APIRouter(prefix="/api/flowmap", dependencies=[Depends(_enabled), Depends(user_dependency)])

    @router.get("/examples")
    async def list_examples() -> list[dict[str, Any]]:
        out = []
        for name, path in _examples().items():
            m = json.loads(path.read_text(encoding="utf-8"))
            out.append({"id": name, "title": (m.get("protocol") or {}).get("title") or name})
        return out

    @router.get("/examples/{name}")
    async def get_example(name: str) -> dict[str, Any]:
        path = _examples().get(name)  # only names listed above: no paths from the request
        if path is None:
            raise HTTPException(404, "No such example map")
        return json.loads(path.read_text(encoding="utf-8"))

    @router.get("/keywords")
    async def keywords() -> list[dict[str, Any]]:
        return [{"name": k.name, "group": k.group, "roles": list(k.roles), "note": k.note} for k in KEYWORDS.values()]

    @router.post("/check")
    async def check(body: MapIn) -> dict[str, Any]:
        problems = [p.as_dict() for p in await run_in_threadpool(check_map, body.map)]
        return {"blocking": sum(p["blocking"] for p in problems), "problems": problems,
                "requiredInputs": required_inputs(body.map), "graph": graph(body.map)}

    @router.post("/graph")
    async def flowchart(body: MapIn) -> dict[str, Any]:
        return graph(body.map)

    @router.post("/follow")
    async def follow_record(body: FollowIn) -> dict[str, Any]:
        try:
            return await run_in_threadpool(follow, body.map, body.record, body.asOf, body.site, body.study)
        except (KeyError, ValueError, TypeError) as exc:
            raise HTTPException(422, f"The map or record could not be followed: {type(exc).__name__}: {exc}")

    return router
