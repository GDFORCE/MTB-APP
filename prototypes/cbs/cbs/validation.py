from __future__ import annotations

import copy
import re
from typing import Any

from .contracts import (
    Artifact,
    CBSError,
    Document,
    Input,
    Oracle,
    Question,
    Reading,
    Row,
    Schedule,
    canonical,
    digest,
    validate_inputs,
)
from .runtime import execute, runtime_hash


def verify_reading(document: Document, reading: Reading, *, generated=True) -> None:
    units = {u.id: u for u in document.units}
    ids = [r.id for r in reading.requirements]
    if len(set(ids)) != len(ids):
        raise CBSError("duplicate_rule", "Requirement IDs must be unique")
    rules = set(ids)
    for rule in reading.requirements:
        if generated and (rule.state == "CLARIFIED" or rule.clarification):
            raise CBSError(
                "fabricated_clarification",
                "Only a recorded human answer can clarify a requirement",
            )
        for citation in rule.citations:
            unit = units.get(citation.unit)
            normalize = lambda x: re.sub(r"\s+", " ", x).strip()
            if (
                unit is None
                or citation.page != unit.page
                or normalize(citation.quote) not in normalize(unit.text)
            ):
                raise CBSError(
                    "unverified_quote",
                    "A citation is absent from its declared source unit/page",
                )
        clarified = (
            rule.state == "CLARIFIED"
            and rule.clarification
            and all(
                rule.clarification.get(k, "").strip()
                for k in ("answer", "by", "at", "rationale")
            )
        )
        if rule.state == "CLARIFIED" and not clarified:
            raise CBSError(
                "clarification_evidence",
                "A clarified rule needs a recorded reviewer answer and authority",
            )
        if (
            rule.timed
            and rule.state != "DOUBT"
            and not clarified
            and (
                not rule.anchor_quote
                or not any(rule.anchor_quote in c.quote for c in rule.citations)
            )
        ):
            raise CBSError(
                "missing_anchor_evidence",
                "A timed requirement needs its explicit anchor passage",
            )
        if rule.state == "DOUBT" and not rule.question:
            raise CBSError(
                "missing_question", "An uncertain requirement must have a question"
            )
    covered = [c.unit for c in reading.coverage]
    if len(set(covered)) != len(covered) or set(covered) != set(units):
        raise CBSError(
            "incomplete_coverage", "Every source unit must be classified exactly once"
        )
    cited = {r.id: {c.unit for c in r.citations} for r in reading.requirements}
    mapped_rules = set()
    for coverage in reading.coverage:
        if set(coverage.rules) - rules:
            raise CBSError("unknown_rule", "Coverage references an unknown requirement")
        if (
            coverage.classification not in ("other", "not_reviewed")
            and not coverage.rules
        ):
            raise CBSError(
                "unmapped_requirement",
                "Scheduling/uncertain text cannot be classified without a rule",
            )
        if coverage.classification in ("other", "not_reviewed") and coverage.rules:
            raise CBSError(
                "coverage_conflict",
                "Non-scheduling classification cannot also implement a requirement",
            )
        if any(coverage.unit not in cited[r] for r in coverage.rules):
            raise CBSError(
                "coverage_evidence", "Coverage links must have citations in that unit"
            )
        mapped_rules.update(coverage.rules)
    if mapped_rules != rules:
        raise CBSError(
            "orphan_rule", "Every requirement must be linked to source coverage"
        )
    inputs = [i.id for i in reading.inputs]
    if len(set(inputs)) != len(inputs):
        raise CBSError("duplicate_input", "Input IDs must be unique")
    for item in reading.inputs:
        if (
            item.minimum is not None
            and item.maximum is not None
            and item.minimum > item.maximum
        ):
            raise CBSError("input_bounds", "Input bounds are reversed")
        if item.kind == "history" and (
            item.record_fields.get("key") != "string"
            or set(item.required_record_fields) - item.record_fields.keys()
        ):
            raise CBSError(
                "history_schema",
                "History inputs must declare typed fields, including their stable key",
            )
        if set(item.rules) - rules:
            raise CBSError("unknown_rule", "Input references an unknown requirement")
        if item.kind == "choice" and (
            not item.options or len(set(item.options)) != len(item.options)
        ):
            raise CBSError(
                "invalid_options", "Choice input needs unique explicit options"
            )


def check_schedule(artifact: Artifact, raw: dict, values: dict[str, Any]) -> Schedule:
    schedule = Schedule.model_validate(raw)
    rules = {r.id: r for r in artifact.reading.requirements}
    manifest = {i.id: i for i in artifact.reading.inputs}
    missing = validate_inputs(artifact.reading.inputs, values)
    unresolved = {r.id for r in rules.values() if r.state == "DOUBT"}
    unresolved.update(
        r for q in artifact.questions if q.answer is None for r in q.rules
    )
    if set(schedule.accounted) != set(rules) or any(
        not v.strip() for v in schedule.accounted.values()
    ):
        raise CBSError(
            "unaccounted_rules", "Every requirement needs an execution explanation"
        )
    keys = [r.key for r in schedule.rows]
    if len(set(keys)) != len(keys):
        raise CBSError("duplicate_key", "Output keys must be unique and stable")
    by_key = {r.key: r for r in schedule.rows}
    question_ids = []
    for q in schedule.questions:
        item = manifest.get(q.id)
        if (
            item is None
            or not q.rules
            or set(q.rules) - set(item.rules)
            or q.answer is not None
            or q.scope != item.scope
            or q.kind != item.kind
            or q.options != item.options
        ):
            raise CBSError(
                "undeclared_question",
                "Runtime questions must use declared inputs and cannot supply answers",
            )
        question_ids.append(q.id)
    if len(set(question_ids)) != len(question_ids):
        raise CBSError("duplicate_question", "Question IDs must be unique")
    # Add unanswered always-required inputs even if the generated program forgot to ask.
    for item in missing:
        if item.id not in question_ids:
            schedule.questions.append(
                Question(
                    id=item.id,
                    text=item.label,
                    scope=item.scope,
                    rules=item.rules,
                    kind=item.kind,
                    options=item.options,
                )
            )
            question_ids.append(item.id)
    affected = unresolved | {r for q in schedule.questions for r in q.rules}
    for row in schedule.rows:
        if set(row.rules) - set(rules):
            raise CBSError("unknown_rule", "Output cites an unknown requirement")
        if set(row.required_inputs) - set(manifest):
            raise CBSError("unknown_input", "Output depends on an undeclared input")
        blocked = bool(set(row.rules) & affected) or any(
            values.get(i) is None for i in row.required_inputs
        )
        if blocked and row.status not in ("pending", "cancelled"):
            # Reject plausible invented dates rather than silently changing a generated result.
            raise CBSError(
                "unanswered_dependency",
                "An unresolved requirement/input produced an executable item",
            )
        if row.status == "cancelled" and set(row.rules) & affected:
            raise CBSError(
                "unanswered_dependency",
                "An unresolved requirement cannot cancel an item",
            )
        if (
            any(rules[r].state == "JUDGMENT" for r in row.rules)
            and row.category != "instruction"
            and row.status != "pending"
        ):
            raise CBSError(
                "automated_judgment",
                "Investigator judgment must remain a human instruction or pending item",
            )
        if row.parent and row.parent not in by_key:
            raise CBSError("orphan_output", "Output parent is missing")
        path, current = set(), row
        while current.parent:
            if current.key in path:
                raise CBSError("output_cycle", "Output parent graph contains a cycle")
            path.add(current.key)
            current = by_key[current.parent]
    return schedule


def evaluate(artifact: Artifact, values: dict, *, repeat=True) -> Schedule:
    verify_reading(artifact.document, artifact.reading, generated=False)
    validate_inputs(artifact.reading.inputs, values)
    if not artifact.program:
        raise CBSError("no_program", "Generate a program before evaluation")
    context = {"values": values}
    raw = execute(artifact.program, context)
    if repeat and canonical(raw) != canonical(execute(artifact.program, context)):
        raise CBSError(
            "nondeterministic", "Repeated evaluation returned different results"
        )
    return check_schedule(artifact, raw, values)


def verify_oracle(artifact: Artifact, oracle: Oracle) -> dict:
    covered = {rid for case in oracle.scenarios for rid in case.covers}
    if covered != {r.id for r in artifact.reading.requirements}:
        raise CBSError(
            "oracle_coverage",
            "Independent scenarios must explicitly cover every requirement and no unknown IDs",
        )
    ids = [case.id for case in oracle.scenarios]
    if len(ids) != len(set(ids)):
        raise CBSError("duplicate_scenario", "Independent scenario IDs must be unique")
    checks = []
    identities = {}
    for case in oracle.scenarios:
        schedule = evaluate(artifact, case.input)
        rows = {r.key: r.model_dump() for r in schedule.rows}
        for expected in case.expect:
            value = rows.get(expected.key)
            exists = value is not None
            for part in expected.field.split("."):
                exists = exists and isinstance(value, dict) and part in value
                value = value.get(part) if isinstance(value, dict) else None
            ok = exists and value == expected.equals
            checks.append(
                {
                    "scenario": case.id,
                    "key": expected.key,
                    "field": expected.field,
                    "passed": ok,
                }
            )
        for key in case.absent:
            checks.append(
                {
                    "scenario": case.id,
                    "key": key,
                    "field": "absent",
                    "passed": key not in rows,
                }
            )
        for qid in case.question_ids:
            checks.append(
                {
                    "scenario": case.id,
                    "key": qid,
                    "field": "question",
                    "passed": any(
                        q.id == qid and q.answer is None
                        for q in [*schedule.questions, *artifact.questions]
                    ),
                }
            )
        for total in case.counts:
            checks.append(
                {
                    "scenario": case.id,
                    "key": total.prefix,
                    "field": "count",
                    "passed": sum(key.startswith(total.prefix) for key in rows)
                    == total.count,
                }
            )
        for key, row in rows.items():
            # A conditional action may have different causal rules in different scenarios.
            # Its stable identity is the item/category/group, not whichever branch fired.
            identity = (row["category"], row["parent"])
            if key in identities and identities[key] != identity:
                raise CBSError(
                    "unstable_key",
                    "A key changes its category/group identity between scenarios",
                )
            identities[key] = identity
    return {
        "passed": all(c["passed"] for c in checks),
        "count": len(checks),
        "checks": checks,
        "oracle_hash": digest(oracle),
        "artifact_hash": digest(artifact),
        "runtime_hash": runtime_hash(),
        "provenance": oracle.provenance,
        "authored_by": oracle.authored_by,
        "basis": oracle.basis,
    }


def release_problems(artifact: Artifact, report: dict | None) -> list[str]:
    problems = []
    verify_reading(artifact.document, artifact.reading, generated=False)
    if any(c.classification == "not_reviewed" for c in artifact.reading.coverage):
        problems.append("Source coverage is not fully reviewed")
    if report and report.get("provenance") == "assistant_source_review":
        problems.append("Assistant-authored expectations need independent human review")
    if any(r.state == "DOUBT" for r in artifact.reading.requirements) or any(
        q.answer is None for q in artifact.questions
    ):
        problems.append("Unanswered protocol clarification")
    if not artifact.second_reading or not artifact.checks.get(
        "second_reading_complete"
    ):
        problems.append("Independent second reading is missing")
    if artifact.checks.get("comparison_passed") is not True:
        problems.append("Independent reading comparison is unresolved")
    if not artifact.program:
        problems.append("No generated program")
    if not report or not report.get("passed") or not report.get("count"):
        problems.append("Independent expected scenarios have not passed")
    elif (
        report.get("artifact_hash") != digest(artifact)
        or report.get("runtime_hash") != runtime_hash()
    ):
        problems.append("Verification is stale for this artifact/runtime")
    return problems


def trace_diagram(artifact: Artifact, schedule: Schedule | None = None) -> str:
    # A requirement/output trace, not an invented claim to recover arbitrary program control flow.
    def safe(s):
        return re.sub(r'["<>\[\]{}|`\n\r\\]', " ", s)[:140]

    lines = ["flowchart TD"]
    names = {}
    for n, r in enumerate(artifact.reading.requirements):
        name = f"r{n}"
        names[r.id] = name
        lines.append(
            f'  {name}["{safe(r.id + ": " + r.statement)} — p.{r.citations[0].page} ({r.state})"]'
        )
    for n, q in enumerate(artifact.questions):
        lines.append(f'  q{n}{{"{safe(q.text)}"}}')
        lines.extend(f"  {names[r]} --> q{n}" for r in q.rules if r in names)
    if schedule:
        for n, row in enumerate(schedule.rows):
            lines.append(
                f'  o{n}["{safe(row.label)}: {safe(row.date or row.at or row.status)}"]'
            )
            lines.extend(f"  {names[r]} --> o{n}" for r in row.rules)
    return "\n".join(lines)
