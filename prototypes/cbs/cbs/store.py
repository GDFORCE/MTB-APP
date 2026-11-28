from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .contracts import Artifact, CBSError, canonical, digest


def now():
    return datetime.now(timezone.utc).isoformat()


class Store:
    """Local experimental SQLite only. No Mongo, patient-plane or kit collection is accessed."""

    def __init__(self, path: str | Path):
        self.path = Path(path).resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript("""
              CREATE TABLE IF NOT EXISTS artifacts(id TEXT PRIMARY KEY, protocol TEXT NOT NULL, version INTEGER NOT NULL,
                payload TEXT NOT NULL, hash TEXT NOT NULL, UNIQUE(protocol,version));
              CREATE TABLE IF NOT EXISTS reports(artifact TEXT PRIMARY KEY, payload TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS releases(artifact TEXT PRIMARY KEY, payload TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS records(id TEXT PRIMARY KEY, artifact TEXT NOT NULL, revision INTEGER NOT NULL, payload TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, at TEXT NOT NULL, action TEXT NOT NULL, entity TEXT NOT NULL, actor TEXT NOT NULL, hash TEXT NOT NULL);
            """)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def audit(self, db, action, entity, actor, value):
        db.execute(
            "INSERT INTO audit(at,action,entity,actor,hash) VALUES(?,?,?,?,?)",
            (now(), action, entity, actor, digest(value)),
        )

    def add(self, artifact: Artifact, actor="builder") -> Artifact:
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            version = db.execute(
                "SELECT COALESCE(MAX(version),0)+1 FROM artifacts WHERE protocol=?",
                (artifact.protocol_id,),
            ).fetchone()[0]
            artifact = artifact.model_copy(
                deep=True, update={"id": str(uuid.uuid4()), "version": version}
            )
            db.execute(
                "INSERT INTO artifacts VALUES(?,?,?,?,?)",
                (
                    artifact.id,
                    artifact.protocol_id,
                    version,
                    canonical(artifact),
                    digest(artifact),
                ),
            )
            self.audit(db, "artifact_created", artifact.id, actor, artifact)
        return artifact

    def get(self, artifact_id) -> Artifact:
        with self.connect() as db:
            row = db.execute(
                "SELECT payload,hash FROM artifacts WHERE id=?", (artifact_id,)
            ).fetchone()
        if not row:
            raise CBSError("not_found", "CBS artifact not found")
        artifact = Artifact.model_validate_json(row[0])
        if digest(artifact) != row[1]:
            raise CBSError("integrity_failure", "Stored artifact hash does not match")
        return artifact

    def list(self):
        with self.connect() as db:
            return [
                {
                    "id": r[0],
                    "protocol_id": r[1],
                    "version": r[2],
                    "released": bool(r[3]),
                }
                for r in db.execute(
                    "SELECT a.id,a.protocol,a.version,r.artifact FROM artifacts a LEFT JOIN releases r ON a.id=r.artifact ORDER BY a.protocol,a.version"
                )
            ]

    def save_report(self, artifact_id, report, actor):
        with self.connect() as db:
            if db.execute(
                "SELECT 1 FROM releases WHERE artifact=?", (artifact_id,)
            ).fetchone():
                raise CBSError(
                    "immutable_release", "Released verification cannot be replaced"
                )
            db.execute(
                "INSERT OR REPLACE INTO reports VALUES(?,?)",
                (artifact_id, canonical(report)),
            )
            self.audit(db, "verified", artifact_id, actor, report)

    def report(self, artifact_id):
        with self.connect() as db:
            row = db.execute(
                "SELECT payload FROM reports WHERE artifact=?", (artifact_id,)
            ).fetchone()
        return json.loads(row[0]) if row else None

    def release(self, artifact: Artifact, report: dict, actor: str, rationale: str):
        stamp = {
            "artifact_hash": digest(artifact),
            "verification_hash": digest(report),
            "reviewer": actor,
            "at": now(),
            "rationale": rationale,
            "experimental": True,
            "runtime_hash": report["runtime_hash"],
        }
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT payload FROM reports WHERE artifact=?", (artifact.id,)
            ).fetchone()
            if not row or digest(json.loads(row[0])) != digest(report):
                raise CBSError(
                    "stale_verification", "Verification changed during release"
                )
            if db.execute(
                "SELECT 1 FROM releases WHERE artifact=?", (artifact.id,)
            ).fetchone():
                raise CBSError("immutable_release", "Artifact is already released")
            db.execute(
                "INSERT INTO releases VALUES(?,?)", (artifact.id, canonical(stamp))
            )
            self.audit(db, "experimental_release", artifact.id, actor, stamp)
        return stamp

    def released(self, artifact_id):
        with self.connect() as db:
            row = db.execute(
                "SELECT payload FROM releases WHERE artifact=?", (artifact_id,)
            ).fetchone()
        return json.loads(row[0]) if row else None

    def record(self, record_id, artifact_id, values, revision, actor):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute(
                "SELECT artifact,revision FROM records WHERE id=?", (record_id,)
            ).fetchone()
            if old and (old[0] != artifact_id or old[1] != revision):
                raise CBSError(
                    "record_conflict",
                    "Record is pinned to another version or has changed",
                )
            if not old and revision != 0:
                raise CBSError("record_conflict", "New record must start at revision 0")
            next_revision = revision + 1
            db.execute(
                "INSERT OR REPLACE INTO records VALUES(?,?,?,?)",
                (record_id, artifact_id, next_revision, canonical(values)),
            )
            self.audit(
                db,
                "synthetic_record_saved",
                record_id,
                actor,
                {"revision": next_revision, "values": values},
            )
        return next_revision

    def get_record(self, record_id):
        with self.connect() as db:
            row = db.execute(
                "SELECT artifact,revision,payload FROM records WHERE id=?", (record_id,)
            ).fetchone()
        if not row:
            raise CBSError("not_found", "Synthetic record not found")
        return {"artifact_id": row[0], "revision": row[1], "values": json.loads(row[2])}
