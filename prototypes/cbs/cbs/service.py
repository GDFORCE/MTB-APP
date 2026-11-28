from __future__ import annotations

import uuid

from .contracts import Artifact, CBSError, Oracle, digest, validate_inputs
from .pipeline import Client, build, generate
from .runtime import runtime_hash
from .store import Store, now
from .validation import (
    evaluate,
    release_problems,
    trace_diagram,
    verify_oracle,
    verify_reading,
)


class Service:
    def __init__(self, store: Store):
        self.store = store

    def analyze(self, document, protocol_id, client: Client):
        artifact = build(document, protocol_id, client)
        return self.store.add(artifact)

    def clarify(
        self, artifact_id, question_id, answer: str, actor: str, rationale: str
    ):
        if not actor.strip() or not rationale.strip() or not answer.strip():
            raise CBSError(
                "answer_evidence",
                "An answer needs a named reviewer and rationale/authority",
            )
        old = self.store.get(artifact_id)
        artifact = old.model_copy(deep=True)
        q = next((q for q in artifact.questions if q.id == question_id), None)
        if q is None or q.answer is not None:
            raise CBSError(
                "question_conflict", "Question is absent or already answered"
            )
        q.answer, q.answered_by, q.answered_at, q.rationale = (
            answer,
            actor,
            now(),
            rationale,
        )
        for r in artifact.reading.requirements:
            if r.id in q.rules and not any(
                other.answer is None and r.id in other.rules
                for other in artifact.questions
            ):
                r.state = "CLARIFIED"
                r.clarification = {
                    "answer": answer,
                    "by": actor,
                    "at": q.answered_at,
                    "rationale": rationale,
                }
        artifact.parent, artifact.program = old.id, ""
        artifact.checks = {
            **old.checks,
            "comparison_passed": not any(q.answer is None for q in artifact.questions),
            "rebuild_required": True,
        }
        return self.store.add(artifact, actor)

    def rebuild(self, artifact_id, client: Client):
        old = self.store.get(artifact_id)
        artifact = generate(old.model_copy(deep=True), client)
        artifact.parent = old.id
        artifact.checks = {**artifact.checks, "rebuild_required": False}
        return self.store.add(artifact)

    def verify(self, artifact_id, oracle: Oracle, actor: str):
        artifact = self.store.get(artifact_id)
        report = verify_oracle(artifact, oracle)
        self.store.save_report(artifact_id, report, actor)
        return report

    def release(self, artifact_id, actor: str, rationale: str):
        if not actor.strip() or not rationale.strip():
            raise CBSError(
                "signoff_required",
                "A named reviewer and sign-off rationale are required",
            )
        artifact = self.store.get(artifact_id)
        report = self.store.report(artifact_id)
        problems = release_problems(artifact, report)
        if problems:
            raise CBSError("release_blocked", "; ".join(problems))
        return self.store.release(artifact, report, actor, rationale)

    def preview(self, artifact_id, values):
        artifact = self.store.get(artifact_id)
        schedule = evaluate(artifact, values)
        stamp = self.store.released(artifact_id)
        return {
            "experimental": True,
            "state": "EXPERIMENTAL_RELEASED" if stamp else "DRAFT",
            "artifact_id": artifact_id,
            "artifact_hash": digest(artifact),
            "schedule": schedule.model_dump(),
            "trace_mermaid": trace_diagram(artifact, schedule),
        }

    def save_record(self, record_id, artifact_id, values, revision, actor):
        artifact = self.store.get(artifact_id)
        stamp = self.store.released(artifact_id)
        if (
            not stamp
            or stamp["artifact_hash"] != digest(artifact)
            or stamp["runtime_hash"] != runtime_hash()
        ):
            raise CBSError(
                "release_required",
                "A current experimental release is required for saved test records",
            )
        # The caller must explicitly label synthetic IDs; CBS is not a real-patient enrollment route.
        if not record_id.startswith("synthetic."):
            raise CBSError(
                "synthetic_only", "CBS accepts only synthetic.* test record identifiers"
            )
        evaluate(artifact, values)
        return self.store.record(record_id, artifact_id, values, revision, actor)

    def schedule_record(self, record_id):
        record = self.store.get_record(record_id)
        artifact = self.store.get(record["artifact_id"])
        stamp = self.store.released(artifact.id)
        if (
            not stamp
            or stamp["artifact_hash"] != digest(artifact)
            or stamp["runtime_hash"] != runtime_hash()
        ):
            raise CBSError(
                "release_required",
                "Stored test record requires revalidation for this runtime",
            )
        return {**record, **self.preview(artifact.id, record["values"])}
