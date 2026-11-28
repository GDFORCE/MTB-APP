from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class CBSError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def canonical(value: Any) -> str:
    if isinstance(value, BaseModel):
        value = value.model_dump(mode="json")
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    )


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Unit(Strict):
    id: str
    page: int = Field(ge=1)
    text: str = Field(min_length=1, max_length=16000)


class Document(Strict):
    sha256: str
    title: str
    pages: list[str] = Field(min_length=1, max_length=500)
    units: list[Unit]
    warnings: list[str] = Field(default_factory=list)


class Citation(Strict):
    unit: str
    page: int = Field(ge=1)
    quote: str = Field(min_length=1, max_length=4000)


class Requirement(Strict):
    id: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_.-]{0,79}$")
    statement: str = Field(min_length=1, max_length=4000)
    state: Literal["STATED", "DOUBT", "JUDGMENT", "CLARIFIED"]
    citations: list[Citation] = Field(min_length=1)
    timed: bool
    anchor_quote: str | None = None
    question: str | None = None
    # Only the host may populate clarification; generated readers cannot mark a rule CLARIFIED.
    clarification: dict[str, str] | None = None


class Input(Strict):
    id: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_.-]{0,79}$")
    label: str = Field(min_length=1, max_length=500)
    kind: Literal[
        "boolean",
        "number",
        "string",
        "choice",
        "date",
        "instant",
        "calendar",
        "history",
    ]
    scope: Literal["site", "enrollment", "runtime"]
    rules: list[str] = Field(min_length=1)
    required: bool = True
    options: list[str] = Field(default_factory=list)
    minimum: float | None = None
    maximum: float | None = None
    unit: str | None = Field(default=None, max_length=80)
    integer: bool = False
    record_fields: dict[
        str, Literal["string", "number", "boolean", "date", "instant"]
    ] = Field(default_factory=dict)
    required_record_fields: list[str] = Field(default_factory=list)


class Coverage(Strict):
    unit: str
    classification: Literal["scheduling", "other", "uncertain", "not_reviewed"]
    rules: list[str]
    reason: str = Field(min_length=1, max_length=2000)


class Reading(Strict):
    requirements: list[Requirement] = Field(min_length=1, max_length=2000)
    inputs: list[Input] = Field(default_factory=list, max_length=200)
    coverage: list[Coverage]


class Question(Strict):
    id: str
    text: str
    scope: Literal["protocol", "site", "enrollment", "runtime"]
    rules: list[str]
    citations: list[Citation] = Field(default_factory=list)
    kind: str = "string"
    options: list[str] = Field(default_factory=list)
    answer: Any = None
    answered_by: str | None = None
    answered_at: str | None = None
    rationale: str | None = None


class Row(Strict):
    key: str = Field(pattern=r"^[A-Za-z0-9_.:#-]{1,128}$")
    label: str = Field(min_length=1, max_length=1000)
    category: Literal[
        "visit", "assessment", "preparation", "instruction", "task", "dose"
    ]
    status: Literal["planned", "pending", "done", "cancelled"] = "planned"
    date: str | None = None
    at: str | None = None
    earliest: str | None = None
    latest: str | None = None
    parent: str | None = None
    rules: list[str] = Field(min_length=1, max_length=40)
    required_inputs: list[str] = Field(default_factory=list)
    explanation: str = Field(min_length=1, max_length=4000)
    details: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def valid_time(self):
        if self.date is not None:
            check_date(self.date)
        if self.at is not None:
            check_instant(self.at)
        if self.date and self.at:
            raise ValueError("A row has either a date or an instant, never both")
        kinds = set()
        for value in (self.earliest, self.latest):
            if value is not None:
                if len(value) == 10:
                    check_date(value)
                    kinds.add("date")
                else:
                    check_instant(value)
                    kinds.add("instant")
        if (
            len(kinds) > 1
            or (self.date and "instant" in kinds)
            or (self.at and "date" in kinds)
        ):
            raise ValueError("Mixed date/instant boundaries")

        def instant(value):
            return (
                datetime.fromisoformat(value.replace("Z", "+00:00"))
                if len(value) > 10
                else date.fromisoformat(value)
            )

        if (
            self.earliest
            and self.latest
            and instant(self.earliest) > instant(self.latest)
        ):
            raise ValueError("Window is reversed")
        target = self.at or self.date
        if target and (
            (self.earliest and instant(target) < instant(self.earliest))
            or (self.latest and instant(target) > instant(self.latest))
        ):
            raise ValueError("Target lies outside its window")
        if self.status == "pending" and (
            self.date or self.at or self.earliest or self.latest
        ):
            raise ValueError("Pending rows cannot present assumed dates")
        return self


class Schedule(Strict):
    rows: list[Row] = Field(max_length=3000)
    questions: list[Question] = Field(default_factory=list, max_length=200)
    # Every rule is accounted for, including inapplicable and investigator-judgment requirements.
    accounted: dict[str, str]


class Expectation(Strict):
    key: str
    field: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_.]*$")
    equals: Any


class CountExpectation(Strict):
    prefix: str
    count: int = Field(ge=0, le=3000)


class Scenario(Strict):
    id: str
    covers: list[str] = Field(min_length=1)
    input: dict[str, Any]
    expect: list[Expectation] = Field(min_length=1)
    absent: list[str] = Field(default_factory=list)
    question_ids: list[str] = Field(default_factory=list)
    counts: list[CountExpectation] = Field(default_factory=list)


class Oracle(Strict):
    authored_by: str = Field(min_length=1)
    basis: str = Field(min_length=1)
    provenance: Literal["reviewer", "independent_fixture", "assistant_source_review"]
    scenarios: list[Scenario] = Field(min_length=1, max_length=100)


class Artifact(Strict):
    id: str
    protocol_id: str
    version: int = Field(ge=1)
    parent: str | None = None
    document: Document
    reading: Reading
    second_reading: Reading | None = None
    questions: list[Question] = Field(default_factory=list)
    program: str = ""
    # Host-populated evidence. Neither LLM self-tests nor a quote hit are a release certificate.
    checks: dict[str, Any] = Field(default_factory=dict)
    experimental: Literal[True] = True


def check_date(value: str) -> None:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("An ISO date is required")
    date.fromisoformat(value)


def check_instant(value: str) -> None:
    if not isinstance(value, str) or not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})", value
    ):
        raise ValueError("An ISO timestamp with explicit offset is required")
    datetime.fromisoformat(value.replace("Z", "+00:00"))


def validate_inputs(manifest: list[Input], values: dict[str, Any]) -> list[Input]:
    by_id = {i.id: i for i in manifest}
    if values.keys() - by_id.keys():
        raise CBSError("unknown_input", "The record contains undeclared inputs")
    missing = []
    for item in manifest:
        value = values.get(item.id)
        if value is None:
            if item.required:
                missing.append(item)
            continue
        kind = item.kind
        ok = True
        if kind == "boolean":
            ok = type(value) is bool
        elif kind == "number":
            ok = type(value) in (int, float) and math.isfinite(value)
            if ok and item.integer:
                ok = float(value).is_integer()
            if ok and item.minimum is not None:
                ok = value >= item.minimum
            if ok and item.maximum is not None:
                ok = value <= item.maximum
        elif kind in ("string", "choice", "date", "instant"):
            ok = isinstance(value, str) and len(value) <= 16000
            if ok and kind == "choice":
                ok = value in item.options
            if ok and kind == "date":
                check_date(value)
            if ok and kind == "instant":
                check_instant(value)
        elif kind == "calendar":
            ok = isinstance(value, dict) and set(value) == {
                "id",
                "version",
                "weekend",
                "holidays",
            }
            if ok:
                ok = (
                    isinstance(value["id"], str)
                    and bool(value["id"])
                    and isinstance(value["version"], str)
                    and bool(value["version"])
                    and isinstance(value["weekend"], list)
                    and isinstance(value["holidays"], list)
                )
                if ok:
                    ok = (
                        all(type(n) is int and 0 <= n <= 6 for n in value["weekend"])
                        and len(set(value["weekend"])) < 7
                    )
                    if len(value["holidays"]) > 4000:
                        ok = False
                    for d in value["holidays"]:
                        check_date(d)
        elif kind == "history":
            ok = (
                isinstance(value, list)
                and len(value) <= 3000
                and all(isinstance(x, dict) for x in value)
            )
            if ok:
                keys = [x.get("key") for x in value]
                ok = all(isinstance(x, str) and x for x in keys) and len(
                    set(keys)
                ) == len(keys)
                if ok and item.record_fields:
                    for record in value:
                        if record.keys() - item.record_fields.keys() or any(
                            k not in record for k in item.required_record_fields
                        ):
                            ok = False
                            break
                        for key, field_value in record.items():
                            t = item.record_fields[key]
                            if t == "number" and not (
                                type(field_value) in (int, float)
                                and math.isfinite(field_value)
                            ):
                                ok = False
                            elif t == "boolean" and type(field_value) is not bool:
                                ok = False
                            elif t in ("string", "date", "instant"):
                                if not isinstance(field_value, str):
                                    ok = False
                                    continue
                                if t == "date":
                                    check_date(field_value)
                                if t == "instant":
                                    check_instant(field_value)
        if not ok:
            raise CBSError("invalid_input", f"Invalid value for {item.id}")
    return missing
