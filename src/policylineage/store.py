from __future__ import annotations

import json
import re
import secrets
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlalchemy import (
    Column,
    ForeignKeyConstraint,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
    create_engine,
    delete,
    event,
    insert,
    inspect,
    select,
    text,
    update,
)
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError

from policylineage.domain import DecisionBundle, DecisionStatus

DEFAULT_WORKSPACE_ID = "demo"
WORKSPACE_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
VALID_ROLES = {"viewer", "analyst", "approver", "admin"}
CONTROL_PLANE_SCHEMA_VERSION = 1


class DecisionNotFoundError(KeyError):
    pass


class WorkspaceNotFoundError(KeyError):
    pass


class AuthenticationError(PermissionError):
    pass


class WritebackConflictError(RuntimeError):
    pass


metadata = MetaData()

schema_migrations = Table(
    "cp_schema_migrations",
    metadata,
    Column("version", Integer, primary_key=True),
    Column("applied_at", String(40), nullable=False),
)

workspaces = Table(
    "cp_workspaces",
    metadata,
    Column("id", String(63), primary_key=True),
    Column("name", String(200), nullable=False),
    Column("created_at", String(40), nullable=False),
)

decisions = Table(
    "cp_decisions",
    metadata,
    Column("workspace_id", String(63), primary_key=True),
    Column("id", String(100), primary_key=True),
    Column("digest", String(80), nullable=False),
    Column("bundle_json", Text, nullable=False),
    Column("created_at", String(40), nullable=False),
    ForeignKeyConstraint(["workspace_id"], ["cp_workspaces.id"]),
    UniqueConstraint("workspace_id", "digest", name="uq_cp_decision_digest"),
)

analysis_contexts = Table(
    "cp_analysis_contexts",
    metadata,
    Column("workspace_id", String(63), primary_key=True),
    Column("decision_id", String(100), primary_key=True),
    Column("query", Text, nullable=False),
    Column("policy_text", Text, nullable=False),
    ForeignKeyConstraint(
        ["workspace_id", "decision_id"],
        ["cp_decisions.workspace_id", "cp_decisions.id"],
    ),
)

writebacks = Table(
    "cp_writebacks",
    metadata,
    Column("workspace_id", String(63), primary_key=True),
    Column("digest", String(80), primary_key=True),
    Column("decision_id", String(100), nullable=False),
    Column("approved_by", String(200), nullable=False),
    Column("state", String(40), nullable=False),
    Column("results_json", Text),
    Column("updated_at", String(40), nullable=False),
    ForeignKeyConstraint(
        ["workspace_id", "decision_id"],
        ["cp_decisions.workspace_id", "cp_decisions.id"],
    ),
)

supersessions = Table(
    "cp_supersessions",
    metadata,
    Column("workspace_id", String(63), primary_key=True),
    Column("prior_digest", String(80), primary_key=True),
    Column("prior_decision_id", String(100), nullable=False),
    Column("next_digest", String(80), nullable=False),
    Column("next_decision_id", String(100), nullable=False),
    Column("reason", Text, nullable=False),
    Column("created_at", String(40), nullable=False),
    ForeignKeyConstraint(
        ["workspace_id", "prior_decision_id"],
        ["cp_decisions.workspace_id", "cp_decisions.id"],
    ),
    ForeignKeyConstraint(
        ["workspace_id", "next_decision_id"],
        ["cp_decisions.workspace_id", "cp_decisions.id"],
    ),
)

api_keys = Table(
    "cp_api_keys",
    metadata,
    Column("id", String(50), primary_key=True),
    Column("workspace_id", String(63), nullable=False),
    Column("key_hash", String(64), nullable=False, unique=True),
    Column("prefix", String(16), nullable=False),
    Column("label", String(120), nullable=False),
    Column("role", String(20), nullable=False),
    Column("created_at", String(40), nullable=False),
    Column("last_used_at", String(40)),
    Column("revoked_at", String(40)),
    ForeignKeyConstraint(["workspace_id"], ["cp_workspaces.id"]),
)

audit_events = Table(
    "cp_audit_events",
    metadata,
    Column("id", String(50), primary_key=True),
    Column("workspace_id", String(63), nullable=False),
    Column("actor", String(200), nullable=False),
    Column("action", String(100), nullable=False),
    Column("target_type", String(60), nullable=False),
    Column("target_id", String(120), nullable=False),
    Column("details_json", Text, nullable=False),
    Column("created_at", String(40), nullable=False),
    ForeignKeyConstraint(["workspace_id"], ["cp_workspaces.id"]),
)

revalidation_jobs = Table(
    "cp_revalidation_jobs",
    metadata,
    Column("id", String(50), primary_key=True),
    Column("workspace_id", String(63), nullable=False),
    Column("decision_id", String(100), nullable=False),
    Column("prior_digest", String(80), nullable=False),
    Column("state", String(30), nullable=False),
    Column("reason", Text, nullable=False),
    Column("requested_by", String(200), nullable=False),
    Column("attempts", Integer, nullable=False, default=0),
    Column("result_json", Text),
    Column("created_at", String(40), nullable=False),
    Column("updated_at", String(40), nullable=False),
    ForeignKeyConstraint(
        ["workspace_id", "decision_id"],
        ["cp_decisions.workspace_id", "cp_decisions.id"],
    ),
)

Index("ix_cp_decisions_workspace_created", decisions.c.workspace_id, decisions.c.created_at)
Index("ix_cp_events_workspace_created", audit_events.c.workspace_id, audit_events.c.created_at)
Index("ix_cp_jobs_workspace_state", revalidation_jobs.c.workspace_id, revalidation_jobs.c.state)


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _key_digest(token: str) -> str:
    return sha256(token.encode("utf-8")).hexdigest()


def _database_url(path: Path | None, database_url: str | None) -> str:
    if database_url:
        if database_url.startswith("postgres://"):
            return "postgresql+psycopg://" + database_url.removeprefix("postgres://")
        if database_url.startswith("postgresql://"):
            return "postgresql+psycopg://" + database_url.removeprefix("postgresql://")
        return database_url
    if path is None:
        raise ValueError("DecisionStore requires a path or database_url")
    return f"sqlite+pysqlite:///{path.resolve().as_posix()}"


def _enable_sqlite_foreign_keys(dbapi_connection: Any, _connection_record: Any) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


class DecisionStore:
    """Workspace-scoped audit store for SQLite development or PostgreSQL production."""

    def __init__(self, path: Path | None = None, *, database_url: str | None = None) -> None:
        self.path = path
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
        url = _database_url(path, database_url)
        connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
        self.engine: Engine = create_engine(
            url,
            connect_args=connect_args,
            future=True,
            pool_pre_ping=True,
        )
        if url.startswith("sqlite"):
            event.listen(self.engine, "connect", _enable_sqlite_foreign_keys)
        metadata.create_all(self.engine)
        self._record_schema_version()
        self.ensure_workspace(DEFAULT_WORKSPACE_ID, name="Synthetic Demo")
        self._migrate_legacy_sqlite()

    def _record_schema_version(self) -> None:
        with self.engine.begin() as connection:
            if connection.execute(
                select(schema_migrations.c.version).where(
                    schema_migrations.c.version == CONTROL_PLANE_SCHEMA_VERSION
                )
            ).first():
                return
            connection.execute(
                insert(schema_migrations).values(
                    version=CONTROL_PLANE_SCHEMA_VERSION,
                    applied_at=_now(),
                )
            )

    def ensure_workspace(self, workspace_id: str, *, name: str | None = None) -> dict[str, str]:
        if not WORKSPACE_PATTERN.fullmatch(workspace_id):
            raise ValueError(
                "Workspace id must start with a lowercase letter or digit and contain only "
                "lowercase letters, digits, and hyphens"
            )
        existing = self.workspace(workspace_id, required=False)
        if existing:
            return existing
        values = {
            "id": workspace_id,
            "name": name or workspace_id.replace("-", " ").title(),
            "created_at": _now(),
        }
        try:
            with self.engine.begin() as connection:
                connection.execute(insert(workspaces).values(**values))
        except IntegrityError:
            existing = self.workspace(workspace_id, required=False)
            if existing:
                return existing
            raise
        return values

    def workspace(self, workspace_id: str, *, required: bool = True) -> dict[str, str] | None:
        with self.engine.connect() as connection:
            row = (
                connection.execute(select(workspaces).where(workspaces.c.id == workspace_id))
                .mappings()
                .first()
            )
        if row is None and required:
            raise WorkspaceNotFoundError(workspace_id)
        return dict(row) if row else None

    def list_workspaces(self) -> list[dict[str, str]]:
        with self.engine.connect() as connection:
            rows = connection.execute(
                select(workspaces).order_by(workspaces.c.created_at)
            ).mappings()
            return [dict(row) for row in rows]

    def bootstrap_workspace(
        self,
        workspace_id: str,
        *,
        name: str,
        key_label: str,
    ) -> tuple[dict[str, str], dict[str, str]]:
        if not WORKSPACE_PATTERN.fullmatch(workspace_id):
            raise ValueError("Invalid workspace id")
        now = _now()
        token = f"plk_{secrets.token_urlsafe(32)}"
        key_id = f"key-{uuid4().hex}"
        workspace_values = {"id": workspace_id, "name": name, "created_at": now}
        key_values = {
            "id": key_id,
            "workspace_id": workspace_id,
            "key_hash": _key_digest(token),
            "prefix": token[:12],
            "label": key_label,
            "role": "admin",
            "created_at": now,
        }
        try:
            with self.engine.begin() as connection:
                connection.execute(insert(workspaces).values(**workspace_values))
                connection.execute(insert(api_keys).values(**key_values))
                connection.execute(
                    insert(audit_events).values(
                        id=f"evt-{uuid4().hex}",
                        workspace_id=workspace_id,
                        actor="platform-admin",
                        action="WORKSPACE_BOOTSTRAPPED",
                        target_type="workspace",
                        target_id=workspace_id,
                        details_json=json.dumps({"api_key_id": key_id}, sort_keys=True),
                        created_at=now,
                    )
                )
        except IntegrityError as exc:
            raise WritebackConflictError(f"Workspace {workspace_id} already exists") from exc
        key_output = {
            "id": key_id,
            "workspace_id": workspace_id,
            "label": key_label,
            "role": "admin",
            "prefix": key_values["prefix"],
            "token": token,
            "created_at": now,
        }
        return workspace_values, key_output

    def health(self) -> bool:
        with self.engine.connect() as connection:
            return connection.execute(text("SELECT 1")).scalar_one() == 1

    def create_api_key(
        self,
        workspace_id: str,
        *,
        label: str,
        role: str,
    ) -> dict[str, str]:
        self.workspace(workspace_id)
        if role not in VALID_ROLES:
            raise ValueError(f"Unsupported role: {role}")
        token = f"plk_{secrets.token_urlsafe(32)}"
        key_id = f"key-{uuid4().hex}"
        values = {
            "id": key_id,
            "workspace_id": workspace_id,
            "key_hash": _key_digest(token),
            "prefix": token[:12],
            "label": label,
            "role": role,
            "created_at": _now(),
        }
        with self.engine.begin() as connection:
            connection.execute(insert(api_keys).values(**values))
        return {
            "id": key_id,
            "workspace_id": workspace_id,
            "label": label,
            "role": role,
            "prefix": values["prefix"],
            "token": token,
            "created_at": values["created_at"],
        }

    def authenticate_api_key(self, token: str) -> dict[str, str]:
        digest = _key_digest(token)
        with self.engine.begin() as connection:
            row = (
                connection.execute(
                    select(api_keys).where(
                        api_keys.c.key_hash == digest,
                        api_keys.c.revoked_at.is_(None),
                    )
                )
                .mappings()
                .first()
            )
            if row is None:
                raise AuthenticationError("Invalid or revoked API key")
            used_at = _now()
            connection.execute(
                update(api_keys).where(api_keys.c.id == row["id"]).values(last_used_at=used_at)
            )
        return {
            "key_id": row["id"],
            "workspace_id": row["workspace_id"],
            "label": row["label"],
            "role": row["role"],
            "actor": f"api-key:{row['id']}",
        }

    def list_api_keys(self, workspace_id: str) -> list[dict[str, Any]]:
        with self.engine.connect() as connection:
            rows = connection.execute(
                select(
                    api_keys.c.id,
                    api_keys.c.workspace_id,
                    api_keys.c.prefix,
                    api_keys.c.label,
                    api_keys.c.role,
                    api_keys.c.created_at,
                    api_keys.c.last_used_at,
                    api_keys.c.revoked_at,
                )
                .where(api_keys.c.workspace_id == workspace_id)
                .order_by(api_keys.c.created_at.desc())
            ).mappings()
            return [dict(row) for row in rows]

    def revoke_api_key(self, workspace_id: str, key_id: str) -> bool:
        with self.engine.begin() as connection:
            result = connection.execute(
                update(api_keys)
                .where(
                    api_keys.c.workspace_id == workspace_id,
                    api_keys.c.id == key_id,
                    api_keys.c.revoked_at.is_(None),
                )
                .values(revoked_at=_now())
            )
        return bool(result.rowcount)

    def put(self, decision: DecisionBundle, *, workspace_id: str = DEFAULT_WORKSPACE_ID) -> None:
        if not decision.has_valid_integrity():
            raise WritebackConflictError("Refusing to store an invalid evidence bundle")
        self.ensure_workspace(workspace_id)
        values = {
            "workspace_id": workspace_id,
            "id": decision.id,
            "digest": decision.digest,
            "bundle_json": decision.model_dump_json(),
            "created_at": decision.generated_at.isoformat(),
        }
        try:
            with self.engine.begin() as connection:
                connection.execute(insert(decisions).values(**values))
            return
        except IntegrityError:
            pass
        existing = self.get(decision.id, workspace_id=workspace_id)
        if existing.digest != decision.digest:
            raise WritebackConflictError(
                f"Decision id collision for immutable record {decision.id}"
            )

    def get(
        self,
        decision_id: str,
        *,
        workspace_id: str = DEFAULT_WORKSPACE_ID,
    ) -> DecisionBundle:
        with self.engine.connect() as connection:
            row = connection.execute(
                select(decisions.c.bundle_json).where(
                    decisions.c.workspace_id == workspace_id,
                    decisions.c.id == decision_id,
                )
            ).first()
        if row is None:
            raise DecisionNotFoundError(decision_id)
        return DecisionBundle.model_validate_json(row.bundle_json)

    def list_decisions(
        self,
        *,
        workspace_id: str = DEFAULT_WORKSPACE_ID,
        limit: int = 50,
        status: DecisionStatus | None = None,
        query: str | None = None,
    ) -> list[dict[str, Any]]:
        statement = (
            select(decisions.c.bundle_json)
            .where(decisions.c.workspace_id == workspace_id)
            .order_by(decisions.c.created_at.desc())
        )
        with self.engine.connect() as connection:
            rows = connection.execute(statement).mappings().all()

        summaries: list[dict[str, Any]] = []
        normalized_query = query.casefold().strip() if query else None
        for row in rows:
            decision = DecisionBundle.model_validate_json(row["bundle_json"])
            if status is not None and decision.status != status:
                continue
            if normalized_query and normalized_query not in (
                f"{decision.id} {decision.policy_title} {decision.digest}".casefold()
            ):
                continue
            writeback = self.writeback(decision.digest, workspace_id=workspace_id)
            supersession = self.supersession(decision.digest, workspace_id=workspace_id)
            summaries.append(
                {
                    "workspace_id": workspace_id,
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

    def audit_record(
        self,
        decision_id: str,
        *,
        workspace_id: str = DEFAULT_WORKSPACE_ID,
    ) -> dict[str, Any]:
        decision = self.get(decision_id, workspace_id=workspace_id)
        try:
            context: dict[str, str] | None = self.context(decision_id, workspace_id=workspace_id)
        except DecisionNotFoundError:
            context = None
        return {
            "workspace_id": workspace_id,
            "decision": decision.model_dump(mode="json"),
            "analysis_context": context,
            "writeback": self.writeback(decision.digest, workspace_id=workspace_id),
            "supersession": self.supersession(decision.digest, workspace_id=workspace_id),
            "events": self.list_events(
                workspace_id,
                target_id=decision_id,
                limit=100,
            ),
        }

    def put_context(
        self,
        decision_id: str,
        *,
        query: str,
        policy_text: str,
        workspace_id: str = DEFAULT_WORKSPACE_ID,
    ) -> None:
        values = {
            "workspace_id": workspace_id,
            "decision_id": decision_id,
            "query": query,
            "policy_text": policy_text,
        }
        try:
            with self.engine.begin() as connection:
                connection.execute(insert(analysis_contexts).values(**values))
            return
        except IntegrityError:
            pass
        existing = self.context(decision_id, workspace_id=workspace_id)
        if existing["query"] != query or existing["policy_text"] != policy_text:
            raise WritebackConflictError(f"Analysis context for {decision_id} is immutable")

    def context(
        self,
        decision_id: str,
        *,
        workspace_id: str = DEFAULT_WORKSPACE_ID,
    ) -> dict[str, str]:
        with self.engine.connect() as connection:
            row = (
                connection.execute(
                    select(analysis_contexts.c.query, analysis_contexts.c.policy_text).where(
                        analysis_contexts.c.workspace_id == workspace_id,
                        analysis_contexts.c.decision_id == decision_id,
                    )
                )
                .mappings()
                .first()
            )
        if row is None:
            raise DecisionNotFoundError(f"Analysis context for {decision_id}")
        return dict(row)

    def supersede(
        self,
        prior: DecisionBundle,
        next_decision: DecisionBundle,
        *,
        reason: str,
        workspace_id: str = DEFAULT_WORKSPACE_ID,
    ) -> None:
        values = {
            "workspace_id": workspace_id,
            "prior_digest": prior.digest,
            "prior_decision_id": prior.id,
            "next_digest": next_decision.digest,
            "next_decision_id": next_decision.id,
            "reason": reason,
            "created_at": _now(),
        }
        try:
            with self.engine.begin() as connection:
                connection.execute(insert(supersessions).values(**values))
        except IntegrityError:
            existing = self.supersession(prior.digest, workspace_id=workspace_id)
            if existing and existing["next_digest"] != next_decision.digest:
                raise WritebackConflictError(
                    f"Decision {prior.id} was already superseded by another evidence bundle"
                ) from None

    def supersession(
        self,
        prior_digest: str,
        *,
        workspace_id: str = DEFAULT_WORKSPACE_ID,
    ) -> dict[str, Any] | None:
        with self.engine.connect() as connection:
            row = (
                connection.execute(
                    select(supersessions).where(
                        supersessions.c.workspace_id == workspace_id,
                        supersessions.c.prior_digest == prior_digest,
                    )
                )
                .mappings()
                .first()
            )
        return dict(row) if row else None

    def reserve_writeback(
        self,
        decision: DecisionBundle,
        approved_by: str,
        *,
        workspace_id: str = DEFAULT_WORKSPACE_ID,
    ) -> None:
        values = {
            "workspace_id": workspace_id,
            "digest": decision.digest,
            "decision_id": decision.id,
            "approved_by": approved_by,
            "state": "RUNNING",
            "results_json": None,
            "updated_at": _now(),
        }
        try:
            with self.engine.begin() as connection:
                connection.execute(insert(writebacks).values(**values))
        except IntegrityError as exc:
            existing = self.writeback(decision.digest, workspace_id=workspace_id)
            state = existing["state"] if existing else "UNKNOWN"
            raise WritebackConflictError(
                f"Decision {decision.id} already has a writeback in state {state}"
            ) from exc

    def finish_writeback(
        self,
        digest: str,
        *,
        state: str,
        results: list[dict[str, Any]],
        workspace_id: str = DEFAULT_WORKSPACE_ID,
    ) -> None:
        with self.engine.begin() as connection:
            connection.execute(
                update(writebacks)
                .where(
                    writebacks.c.workspace_id == workspace_id,
                    writebacks.c.digest == digest,
                )
                .values(
                    state=state,
                    results_json=json.dumps(results, sort_keys=True, default=str),
                    updated_at=_now(),
                )
            )

    def record_preview_approval(
        self,
        decision: DecisionBundle,
        approved_by: str,
        *,
        workspace_id: str = DEFAULT_WORKSPACE_ID,
    ) -> None:
        self.reserve_writeback(decision, approved_by, workspace_id=workspace_id)
        self.finish_writeback(
            decision.digest,
            state="APPROVED_PREVIEW",
            results=[
                {
                    "mode": "preview",
                    "message": "Approval recorded; external DataHub mutations are disabled.",
                }
            ],
            workspace_id=workspace_id,
        )

    def writeback(
        self,
        digest: str,
        *,
        workspace_id: str = DEFAULT_WORKSPACE_ID,
    ) -> dict[str, Any] | None:
        with self.engine.connect() as connection:
            row = (
                connection.execute(
                    select(writebacks).where(
                        writebacks.c.workspace_id == workspace_id,
                        writebacks.c.digest == digest,
                    )
                )
                .mappings()
                .first()
            )
        if row is None:
            return None
        output = dict(row)
        results_json = output.pop("results_json")
        output["results"] = json.loads(results_json) if results_json else []
        return output

    def append_event(
        self,
        workspace_id: str,
        *,
        actor: str,
        action: str,
        target_type: str,
        target_id: str,
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self.workspace(workspace_id)
        values = {
            "id": f"evt-{uuid4().hex}",
            "workspace_id": workspace_id,
            "actor": actor,
            "action": action,
            "target_type": target_type,
            "target_id": target_id,
            "details_json": json.dumps(details or {}, sort_keys=True, default=str),
            "created_at": _now(),
        }
        with self.engine.begin() as connection:
            connection.execute(insert(audit_events).values(**values))
        return {**values, "details": details or {}}

    def list_events(
        self,
        workspace_id: str,
        *,
        target_id: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        statement = select(audit_events).where(audit_events.c.workspace_id == workspace_id)
        if target_id:
            statement = statement.where(audit_events.c.target_id == target_id)
        statement = statement.order_by(audit_events.c.created_at.desc()).limit(limit)
        with self.engine.connect() as connection:
            rows = connection.execute(statement).mappings().all()
        output = []
        for row in rows:
            item = dict(row)
            item["details"] = json.loads(item.pop("details_json"))
            output.append(item)
        return output

    def enqueue_revalidation(
        self,
        workspace_id: str,
        *,
        decision: DecisionBundle,
        reason: str,
        requested_by: str,
    ) -> dict[str, Any]:
        now = _now()
        values = {
            "id": f"job-{uuid4().hex}",
            "workspace_id": workspace_id,
            "decision_id": decision.id,
            "prior_digest": decision.digest,
            "state": "QUEUED",
            "reason": reason,
            "requested_by": requested_by,
            "attempts": 0,
            "result_json": None,
            "created_at": now,
            "updated_at": now,
        }
        with self.engine.begin() as connection:
            connection.execute(insert(revalidation_jobs).values(**values))
        return {**values, "attempts": 0, "result": None}

    def get_revalidation_job(self, workspace_id: str, job_id: str) -> dict[str, Any]:
        with self.engine.connect() as connection:
            row = (
                connection.execute(
                    select(revalidation_jobs).where(
                        revalidation_jobs.c.workspace_id == workspace_id,
                        revalidation_jobs.c.id == job_id,
                    )
                )
                .mappings()
                .first()
            )
        if row is None:
            raise DecisionNotFoundError(job_id)
        return self._job_output(row)

    def list_revalidation_jobs(
        self,
        workspace_id: str,
        *,
        state: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        statement = select(revalidation_jobs).where(
            revalidation_jobs.c.workspace_id == workspace_id
        )
        if state:
            statement = statement.where(revalidation_jobs.c.state == state)
        statement = statement.order_by(revalidation_jobs.c.created_at.desc()).limit(limit)
        with self.engine.connect() as connection:
            rows = connection.execute(statement).mappings().all()
        return [self._job_output(row) for row in rows]

    def start_revalidation_job(self, workspace_id: str, job_id: str) -> dict[str, Any]:
        with self.engine.begin() as connection:
            claimed = connection.execute(
                update(revalidation_jobs)
                .where(
                    revalidation_jobs.c.workspace_id == workspace_id,
                    revalidation_jobs.c.id == job_id,
                    revalidation_jobs.c.state == "QUEUED",
                )
                .values(
                    state="RUNNING",
                    attempts=revalidation_jobs.c.attempts + 1,
                    updated_at=_now(),
                )
            )
            if not claimed.rowcount:
                row = connection.execute(
                    select(revalidation_jobs.c.state).where(
                        revalidation_jobs.c.workspace_id == workspace_id,
                        revalidation_jobs.c.id == job_id,
                    )
                ).first()
                if row is None:
                    raise DecisionNotFoundError(job_id)
                raise WritebackConflictError(
                    f"Revalidation job {job_id} is already in state {row.state}"
                )
        return self.get_revalidation_job(workspace_id, job_id)

    def finish_revalidation_job(
        self,
        workspace_id: str,
        job_id: str,
        *,
        state: str,
        result: dict[str, Any],
    ) -> dict[str, Any]:
        if state not in {"COMPLETED", "FAILED"}:
            raise ValueError("Revalidation job may finish only as COMPLETED or FAILED")
        with self.engine.begin() as connection:
            update_result = connection.execute(
                update(revalidation_jobs)
                .where(
                    revalidation_jobs.c.workspace_id == workspace_id,
                    revalidation_jobs.c.id == job_id,
                    revalidation_jobs.c.state == "RUNNING",
                )
                .values(
                    state=state,
                    result_json=json.dumps(result, sort_keys=True, default=str),
                    updated_at=_now(),
                )
            )
        if not update_result.rowcount:
            raise WritebackConflictError(f"Revalidation job {job_id} is not RUNNING")
        return self.get_revalidation_job(workspace_id, job_id)

    @staticmethod
    def _job_output(row: Any) -> dict[str, Any]:
        output = dict(row)
        output["attempts"] = int(output["attempts"])
        result_json = output.pop("result_json")
        output["result"] = json.loads(result_json) if result_json else None
        return output

    def _migrate_legacy_sqlite(self) -> None:
        if self.engine.dialect.name != "sqlite":
            return
        legacy_tables = set(inspect(self.engine).get_table_names())
        if "decisions" not in legacy_tables:
            return
        with self.engine.connect() as connection:
            current_count = connection.execute(
                select(decisions.c.id).where(decisions.c.workspace_id == DEFAULT_WORKSPACE_ID)
            ).first()
        if current_count is not None:
            return

        with self.engine.begin() as connection:
            for row in connection.execute(
                text("SELECT id, digest, bundle_json, created_at FROM decisions")
            ).mappings():
                connection.execute(
                    insert(decisions).values(
                        workspace_id=DEFAULT_WORKSPACE_ID,
                        **dict(row),
                    )
                )
            if "analysis_contexts" in legacy_tables:
                for row in connection.execute(
                    text("SELECT decision_id, query, policy_text FROM analysis_contexts")
                ).mappings():
                    connection.execute(
                        insert(analysis_contexts).values(
                            workspace_id=DEFAULT_WORKSPACE_ID,
                            **dict(row),
                        )
                    )
            if "writebacks" in legacy_tables:
                for row in connection.execute(text("SELECT * FROM writebacks")).mappings():
                    connection.execute(
                        insert(writebacks).values(
                            workspace_id=DEFAULT_WORKSPACE_ID,
                            **dict(row),
                        )
                    )
            if "supersessions" in legacy_tables:
                for row in connection.execute(text("SELECT * FROM supersessions")).mappings():
                    connection.execute(
                        insert(supersessions).values(
                            workspace_id=DEFAULT_WORKSPACE_ID,
                            **dict(row),
                        )
                    )

    def delete_workspace(self, workspace_id: str) -> None:
        """Test-only helper; production deletion needs a retention workflow."""

        if workspace_id == DEFAULT_WORKSPACE_ID:
            raise WritebackConflictError("The demo workspace cannot be deleted")
        with self.engine.begin() as connection:
            for table in (
                revalidation_jobs,
                audit_events,
                api_keys,
                supersessions,
                writebacks,
                analysis_contexts,
                decisions,
            ):
                connection.execute(delete(table).where(table.c.workspace_id == workspace_id))
            connection.execute(delete(workspaces).where(workspaces.c.id == workspace_id))
