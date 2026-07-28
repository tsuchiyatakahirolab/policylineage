from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from policylineage.domain import DecisionBundle, DecisionStatus


class DecisionNotFoundError(KeyError):
    pass


class WritebackConflictError(RuntimeError):
    pass


class DecisionStore:
    """Small durable audit store; DataHub remains the shared organization record."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 5000")
        return connection

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS decisions (
                    id TEXT PRIMARY KEY,
                    digest TEXT NOT NULL,
                    bundle_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS writebacks (
                    digest TEXT PRIMARY KEY,
                    decision_id TEXT NOT NULL,
                    approved_by TEXT NOT NULL,
                    state TEXT NOT NULL,
                    results_json TEXT,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY(decision_id) REFERENCES decisions(id)
                );
                CREATE TABLE IF NOT EXISTS supersessions (
                    prior_digest TEXT PRIMARY KEY,
                    prior_decision_id TEXT NOT NULL,
                    next_digest TEXT NOT NULL,
                    next_decision_id TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(prior_decision_id) REFERENCES decisions(id),
                    FOREIGN KEY(next_decision_id) REFERENCES decisions(id)
                );
                CREATE TABLE IF NOT EXISTS analysis_contexts (
                    decision_id TEXT PRIMARY KEY,
                    query TEXT NOT NULL,
                    policy_text TEXT NOT NULL,
                    FOREIGN KEY(decision_id) REFERENCES decisions(id)
                );
                """
            )

    def put(self, decision: DecisionBundle) -> None:
        if not decision.has_valid_integrity():
            raise WritebackConflictError("Refusing to store an invalid evidence bundle")
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO decisions (id, digest, bundle_json, created_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(id) DO NOTHING
                """,
                (
                    decision.id,
                    decision.digest,
                    decision.model_dump_json(),
                    decision.generated_at.isoformat(),
                ),
            )
            existing = connection.execute(
                "SELECT digest FROM decisions WHERE id = ?", (decision.id,)
            ).fetchone()
        if existing is not None and existing["digest"] != decision.digest:
            raise WritebackConflictError(
                f"Decision id collision for immutable record {decision.id}"
            )

    def get(self, decision_id: str) -> DecisionBundle:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT bundle_json FROM decisions WHERE id = ?", (decision_id,)
            ).fetchone()
        if row is None:
            raise DecisionNotFoundError(decision_id)
        return DecisionBundle.model_validate_json(row["bundle_json"])

    def list_decisions(
        self,
        *,
        limit: int = 50,
        status: DecisionStatus | None = None,
    ) -> list[dict[str, Any]]:
        """Return newest-first audit summaries without mutating the catalog."""

        with self._connect() as connection:
            rows = connection.execute(
                "SELECT bundle_json, created_at FROM decisions ORDER BY created_at DESC"
            ).fetchall()

        summaries: list[dict[str, Any]] = []
        for row in rows:
            decision = DecisionBundle.model_validate_json(row["bundle_json"])
            if status is not None and decision.status != status:
                continue
            writeback = self.writeback(decision.digest)
            supersession = self.supersession(decision.digest)
            summaries.append(
                {
                    "id": decision.id,
                    "digest": decision.digest,
                    "status": decision.status,
                    "generated_at": decision.generated_at,
                    "policy_title": decision.policy_title,
                    "affected_asset_count": len(decision.affected_assets),
                    "exposure_score": decision.exposure_score,
                    "evidence_confidence": decision.evidence_confidence,
                    "graph_complete": decision.graph_complete,
                    "writeback_state": writeback["state"] if writeback else "NOT_STARTED",
                    "superseded_by": supersession["next_decision_id"] if supersession else None,
                }
            )
            if len(summaries) >= limit:
                break
        return summaries

    def audit_record(self, decision_id: str) -> dict[str, Any]:
        """Assemble the immutable bundle and its attributable lifecycle records."""

        decision = self.get(decision_id)
        try:
            context: dict[str, str] | None = self.context(decision_id)
        except DecisionNotFoundError:
            context = None
        return {
            "decision": decision.model_dump(mode="json"),
            "analysis_context": context,
            "writeback": self.writeback(decision.digest),
            "supersession": self.supersession(decision.digest),
        }

    def put_context(self, decision_id: str, *, query: str, policy_text: str) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO analysis_contexts (decision_id, query, policy_text)
                VALUES (?, ?, ?)
                ON CONFLICT(decision_id) DO NOTHING
                """,
                (decision_id, query, policy_text),
            )
            existing = connection.execute(
                "SELECT query, policy_text FROM analysis_contexts WHERE decision_id = ?",
                (decision_id,),
            ).fetchone()
        if existing is not None and (
            existing["query"] != query or existing["policy_text"] != policy_text
        ):
            raise WritebackConflictError(f"Analysis context for {decision_id} is immutable")

    def context(self, decision_id: str) -> dict[str, str]:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT query, policy_text FROM analysis_contexts WHERE decision_id = ?",
                (decision_id,),
            ).fetchone()
        if row is None:
            raise DecisionNotFoundError(f"Analysis context for {decision_id}")
        return dict(row)

    def supersede(
        self,
        prior: DecisionBundle,
        next_decision: DecisionBundle,
        *,
        reason: str,
    ) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO supersessions
                    (prior_digest, prior_decision_id, next_digest, next_decision_id,
                     reason, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(prior_digest) DO NOTHING
                """,
                (
                    prior.digest,
                    prior.id,
                    next_decision.digest,
                    next_decision.id,
                    reason,
                    datetime.now(UTC).isoformat(),
                ),
            )
        existing = self.supersession(prior.digest)
        if existing and existing["next_digest"] != next_decision.digest:
            raise WritebackConflictError(
                f"Decision {prior.id} was already superseded by another evidence bundle"
            )

    def supersession(self, prior_digest: str) -> dict[str, Any] | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM supersessions WHERE prior_digest = ?", (prior_digest,)
            ).fetchone()
        return dict(row) if row else None

    def reserve_writeback(self, decision: DecisionBundle, approved_by: str) -> None:
        now = datetime.now(UTC).isoformat()
        try:
            with self._connect() as connection:
                connection.execute(
                    """
                    INSERT INTO writebacks
                        (digest, decision_id, approved_by, state, results_json, updated_at)
                    VALUES (?, ?, ?, 'RUNNING', NULL, ?)
                    """,
                    (decision.digest, decision.id, approved_by, now),
                )
        except sqlite3.IntegrityError as exc:
            existing = self.writeback(decision.digest)
            state = existing["state"] if existing else "UNKNOWN"
            raise WritebackConflictError(
                f"Decision {decision.id} already has a writeback in state {state}"
            ) from exc

    def finish_writeback(self, digest: str, *, state: str, results: list[dict[str, Any]]) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE writebacks
                SET state = ?, results_json = ?, updated_at = ?
                WHERE digest = ?
                """,
                (
                    state,
                    json.dumps(results, sort_keys=True, default=str),
                    datetime.now(UTC).isoformat(),
                    digest,
                ),
            )

    def record_preview_approval(self, decision: DecisionBundle, approved_by: str) -> None:
        self.reserve_writeback(decision, approved_by)
        self.finish_writeback(
            decision.digest,
            state="APPROVED_PREVIEW",
            results=[
                {
                    "mode": "preview",
                    "message": "Approval recorded; external DataHub mutations are disabled.",
                }
            ],
        )

    def writeback(self, digest: str) -> dict[str, Any] | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM writebacks WHERE digest = ?", (digest,)
            ).fetchone()
        if row is None:
            return None
        output = dict(row)
        results_json = output.pop("results_json")
        output["results"] = json.loads(results_json) if results_json else []
        return output
