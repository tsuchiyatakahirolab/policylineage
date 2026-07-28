import os
import secrets
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from policylineage.demo import DEMO_POLICY_TEXT, demo_catalog, remediated_demo_catalog
from policylineage.domain import CatalogSnapshot, DecisionBundle, DecisionStatus
from policylineage.engine import PolicyCompiler
from policylineage.integrations.datahub_mcp import (
    DataHubCapabilityError,
    DataHubContextCollector,
)
from policylineage.integrations.mcp_client import connect_datahub_mcp
from policylineage.integrations.writeback import ApprovalError, WritebackExecutor
from policylineage.policy_parser import (
    ExtractedPolicyPack,
    PolicyExtractionError,
    PolicyTextCompiler,
)
from policylineage.store import (
    DEFAULT_WORKSPACE_ID,
    AuthenticationError,
    DecisionNotFoundError,
    DecisionStore,
    WritebackConflictError,
)

STATIC_DIR = Path(__file__).parent / "static"
ASSETS_DIR = Path(__file__).parents[2] / "docs" / "assets"

app = FastAPI(
    title="PolicyLineage",
    version="0.2.0",
    description="Compile policy change into evidence-backed action across DataHub lineage.",
)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
if ASSETS_DIR.is_dir():
    app.mount("/assets", StaticFiles(directory=ASSETS_DIR), name="assets")


class AnalyzeRequest(BaseModel):
    query: str = Field(default="/q tag:ControlledTechnicalData", min_length=1, max_length=500)
    policy_text: str = Field(default=DEMO_POLICY_TEXT, min_length=1, max_length=50_000)


class ApprovalRequest(BaseModel):
    approved_by: str = Field(min_length=2, max_length=200)
    digest: str = Field(pattern=r"^sha256:[a-f0-9]{64}$")
    approval_secret: str | None = Field(default=None, max_length=500)


class RemediationRequest(BaseModel):
    digest: str = Field(pattern=r"^sha256:[a-f0-9]{64}$")
    policy_text: str = Field(default=DEMO_POLICY_TEXT, min_length=1, max_length=50_000)
    remediation: str = Field(pattern="^replace_with_public_benchmark$")


class AccessContext(BaseModel):
    workspace_id: str
    role: Literal["viewer", "analyst", "approver", "admin"]
    actor: str
    key_id: str | None = None


class WorkspaceBootstrapRequest(BaseModel):
    workspace_id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,62}$")
    name: str = Field(min_length=2, max_length=200)
    key_label: str = Field(default="Bootstrap admin", min_length=2, max_length=120)


class ApiKeyCreateRequest(BaseModel):
    label: str = Field(min_length=2, max_length=120)
    role: Literal["viewer", "analyst", "approver", "admin"]


class RevalidationRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


@lru_cache(maxsize=1)
def get_store() -> DecisionStore:
    database_url = os.getenv("POLICYLINEAGE_DATABASE_URL")
    if database_url:
        return DecisionStore(database_url=database_url)
    path = Path(os.getenv("POLICYLINEAGE_AUDIT_DB", ".policylineage/audit.db"))
    return DecisionStore(path)


def _enabled(name: str) -> bool:
    return os.getenv(name, "false").lower() in {"1", "true", "yes", "on"}


def require_datahub_access(
    authorization: Annotated[str | None, Header()] = None,
) -> AccessContext:
    """Resolve a workspace principal while preserving the public synthetic demo."""

    if _enabled("POLICYLINEAGE_CONTROL_PLANE_ENABLED"):
        scheme, _, credential = (authorization or "").partition(" ")
        if scheme.lower() != "bearer" or not credential:
            raise HTTPException(status_code=401, detail="Control Plane API key required")
        try:
            return AccessContext(**get_store().authenticate_api_key(credential))
        except AuthenticationError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc

    if os.getenv("POLICYLINEAGE_CATALOG_MODE", "demo") != "datahub":
        return AccessContext(
            workspace_id=DEFAULT_WORKSPACE_ID,
            role="admin",
            actor="synthetic-demo",
        )
    expected = os.getenv("POLICYLINEAGE_API_TOKEN")
    if not expected:
        raise HTTPException(status_code=503, detail="Live API authentication is not configured")
    scheme, _, credential = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not secrets.compare_digest(credential, expected):
        raise HTTPException(status_code=401, detail="Live DataHub access denied")
    workspace_id = os.getenv("POLICYLINEAGE_WORKSPACE_ID", DEFAULT_WORKSPACE_ID)
    get_store().ensure_workspace(workspace_id, name="Legacy live workspace")
    return AccessContext(
        workspace_id=workspace_id,
        role="admin",
        actor=os.getenv("POLICYLINEAGE_APPROVER_ID", "legacy-live-service"),
    )


ROLE_LEVEL = {"viewer": 0, "analyst": 1, "approver": 2, "admin": 3}


def _require_role(access: AccessContext, minimum: str) -> None:
    if ROLE_LEVEL[access.role] < ROLE_LEVEL[minimum]:
        raise HTTPException(status_code=403, detail=f"Role {minimum} or higher is required")


def require_platform_admin(
    x_policylineage_admin_secret: Annotated[str | None, Header()] = None,
) -> None:
    if not _enabled("POLICYLINEAGE_CONTROL_PLANE_ENABLED"):
        raise HTTPException(status_code=503, detail="Control Plane is not enabled")
    expected = os.getenv("POLICYLINEAGE_CONTROL_PLANE_ADMIN_SECRET")
    if not expected:
        raise HTTPException(status_code=503, detail="Control Plane bootstrap is not configured")
    if not x_policylineage_admin_secret or not secrets.compare_digest(
        x_policylineage_admin_secret, expected
    ):
        raise HTTPException(status_code=403, detail="Control Plane bootstrap denied")


def _response(
    catalog: CatalogSnapshot,
    decision: DecisionBundle,
    *,
    policy_text: str,
    extraction: ExtractedPolicyPack,
) -> dict:
    return {
        "scenario": {
            "name": "Operation Kintsugi",
            "policy_text": policy_text,
            "disclaimer": "Synthetic policy and organization data; not legal advice.",
        },
        "runtime": {
            "catalog_source": catalog.source,
            "graph_complete": catalog.complete,
            "context_calls": catalog.context_calls,
            "policy_source_digest": extraction.source_digest,
            "extraction_trace": extraction.trace,
        },
        "catalog": catalog.model_dump(mode="json"),
        "decision": decision.model_dump(mode="json"),
    }


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
def ready() -> dict[str, str]:
    try:
        healthy = get_store().health()
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Persistence backend unavailable") from exc
    if not healthy:
        raise HTTPException(status_code=503, detail="Persistence backend unavailable")
    return {"status": "ready"}


@app.get("/api/status")
def status() -> dict[str, str | bool]:
    mode = os.getenv("POLICYLINEAGE_CATALOG_MODE", "demo")
    return {
        "catalog_mode": mode,
        "mcp_configured": bool(os.getenv("DATAHUB_MCP_URL")),
        "writeback_enabled": _enabled("POLICYLINEAGE_WRITEBACK_ENABLED"),
        "approval_guard_configured": bool(os.getenv("POLICYLINEAGE_APPROVAL_SECRET")),
        "control_plane_enabled": _enabled("POLICYLINEAGE_CONTROL_PLANE_ENABLED"),
        "database_backend": "postgresql"
        if os.getenv("POLICYLINEAGE_DATABASE_URL", "").startswith(("postgres://", "postgresql://"))
        else "sqlite",
    }


@app.post("/api/control-plane/workspaces/bootstrap")
def bootstrap_workspace(
    request: WorkspaceBootstrapRequest,
    _admin: Annotated[None, Depends(require_platform_admin)],
) -> dict:
    store = get_store()
    try:
        workspace, key = store.bootstrap_workspace(
            request.workspace_id,
            name=request.name,
            key_label=request.key_label,
        )
    except WritebackConflictError as exc:
        raise HTTPException(status_code=409, detail="Workspace already exists") from exc
    return {"workspace": workspace, "api_key": key}


@app.get("/api/control-plane/workspace")
def get_workspace(
    access: Annotated[AccessContext, Depends(require_datahub_access)],
) -> dict:
    workspace = get_store().workspace(access.workspace_id)
    return {"workspace": workspace, "principal": access.model_dump()}


@app.get("/api/control-plane/api-keys")
def list_api_keys(
    access: Annotated[AccessContext, Depends(require_datahub_access)],
) -> dict:
    _require_role(access, "admin")
    keys = get_store().list_api_keys(access.workspace_id)
    return {"api_keys": keys, "count": len(keys)}


@app.post("/api/control-plane/api-keys")
def create_api_key(
    request: ApiKeyCreateRequest,
    access: Annotated[AccessContext, Depends(require_datahub_access)],
) -> dict:
    _require_role(access, "admin")
    store = get_store()
    key = store.create_api_key(
        access.workspace_id,
        label=request.label,
        role=request.role,
    )
    store.append_event(
        access.workspace_id,
        actor=access.actor,
        action="API_KEY_CREATED",
        target_type="api_key",
        target_id=key["id"],
        details={"label": key["label"], "role": key["role"], "prefix": key["prefix"]},
    )
    return key


@app.delete("/api/control-plane/api-keys/{key_id}")
def revoke_api_key(
    key_id: str,
    access: Annotated[AccessContext, Depends(require_datahub_access)],
) -> dict:
    _require_role(access, "admin")
    if key_id == access.key_id:
        raise HTTPException(status_code=409, detail="An API key cannot revoke itself")
    store = get_store()
    if not store.revoke_api_key(access.workspace_id, key_id):
        raise HTTPException(status_code=404, detail="Active API key not found")
    store.append_event(
        access.workspace_id,
        actor=access.actor,
        action="API_KEY_REVOKED",
        target_type="api_key",
        target_id=key_id,
    )
    return {"id": key_id, "state": "REVOKED"}


@app.get("/api/control-plane/events")
def list_audit_events(
    access: Annotated[AccessContext, Depends(require_datahub_access)],
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> dict:
    events = get_store().list_events(access.workspace_id, limit=limit)
    return {"events": events, "count": len(events)}


@app.get("/api/demo")
def demo(access: Annotated[AccessContext, Depends(require_datahub_access)]) -> dict:
    _require_role(access, "analyst")
    catalog = demo_catalog()
    extraction = PolicyTextCompiler().compile(DEMO_POLICY_TEXT, observed_at=catalog.observed_at)
    decision = PolicyCompiler().compile(
        rules=extraction.rules, evidence=extraction.evidence, catalog=catalog
    )
    store = get_store()
    store.put(decision, workspace_id=access.workspace_id)
    store.put_context(
        decision.id,
        query="/q tag:ControlledTechnicalData",
        policy_text=DEMO_POLICY_TEXT,
        workspace_id=access.workspace_id,
    )
    return _response(catalog, decision, policy_text=DEMO_POLICY_TEXT, extraction=extraction)


@app.post("/api/analyze")
async def analyze(
    request: AnalyzeRequest,
    access: Annotated[AccessContext, Depends(require_datahub_access)],
) -> dict:
    _require_role(access, "analyst")
    mode = os.getenv("POLICYLINEAGE_CATALOG_MODE", "demo")
    if mode == "demo":
        catalog = demo_catalog()
    elif mode == "datahub":
        mcp_url = os.getenv("DATAHUB_MCP_URL")
        if not mcp_url:
            raise HTTPException(status_code=503, detail="DATAHUB_MCP_URL is not configured")
        async with connect_datahub_mcp(
            url=mcp_url, token=os.getenv("DATAHUB_MCP_TOKEN") or None
        ) as session:
            catalog = await DataHubContextCollector().collect(session, query=request.query)
    else:
        raise HTTPException(status_code=500, detail=f"Unsupported catalog mode: {mode}")

    try:
        extraction = PolicyTextCompiler().compile(
            request.policy_text, observed_at=catalog.observed_at
        )
    except PolicyExtractionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    decision = PolicyCompiler().compile(
        rules=extraction.rules, evidence=extraction.evidence, catalog=catalog
    )
    store = get_store()
    store.put(decision, workspace_id=access.workspace_id)
    store.put_context(
        decision.id,
        query=request.query,
        policy_text=request.policy_text,
        workspace_id=access.workspace_id,
    )
    store.append_event(
        access.workspace_id,
        actor=access.actor,
        action="DECISION_COMPILED",
        target_type="decision",
        target_id=decision.id,
        details={"digest": decision.digest, "status": decision.status},
    )
    return _response(
        catalog,
        decision,
        policy_text=request.policy_text,
        extraction=extraction,
    )


@app.get("/api/decisions")
def list_decisions(
    access: Annotated[AccessContext, Depends(require_datahub_access)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    status: DecisionStatus | None = None,
    query: Annotated[str | None, Query(max_length=200)] = None,
) -> dict:
    """List durable decision records; this endpoint never mutates DataHub."""

    records = get_store().list_decisions(
        workspace_id=access.workspace_id,
        limit=limit,
        status=status,
        query=query,
    )
    return {"decisions": records, "count": len(records)}


@app.get("/api/decisions/{decision_id}")
def decision_audit_record(
    decision_id: str,
    access: Annotated[AccessContext, Depends(require_datahub_access)],
) -> dict:
    """Return one decision with its analysis, writeback, and supersession trail."""

    try:
        return get_store().audit_record(decision_id, workspace_id=access.workspace_id)
    except DecisionNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Decision not found") from exc


@app.post("/api/decisions/{decision_id}/remediate")
def remediate(
    decision_id: str,
    request: RemediationRequest,
    access: Annotated[AccessContext, Depends(require_datahub_access)],
) -> dict:
    _require_role(access, "analyst")
    store = get_store()
    try:
        prior = store.get(decision_id, workspace_id=access.workspace_id)
    except DecisionNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Decision not found") from exc
    if prior.digest != request.digest:
        raise HTTPException(status_code=400, detail="Remediation digest mismatch")
    if os.getenv("POLICYLINEAGE_CATALOG_MODE", "demo") != "demo":
        raise HTTPException(
            status_code=409,
            detail="Live remediation requires an approved external change; demo simulation denied",
        )

    catalog = remediated_demo_catalog()
    try:
        extraction = PolicyTextCompiler().compile(
            request.policy_text, observed_at=catalog.observed_at
        )
    except PolicyExtractionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    decision = PolicyCompiler().compile(
        rules=extraction.rules,
        evidence=extraction.evidence,
        catalog=catalog,
    )
    store.put(decision, workspace_id=access.workspace_id)
    store.put_context(
        decision.id,
        query="/q tag:ControlledTechnicalData",
        policy_text=request.policy_text,
        workspace_id=access.workspace_id,
    )
    try:
        store.supersede(
            prior,
            decision,
            reason="Controlled source replaced with approved public benchmark fixture",
            workspace_id=access.workspace_id,
        )
    except WritebackConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    response = _response(
        catalog,
        decision,
        policy_text=request.policy_text,
        extraction=extraction,
    )
    response["revalidation"] = {
        "prior_decision_id": prior.id,
        "prior_digest": prior.digest,
        "prior_status": prior.status,
        "superseded": True,
        "reason": "Controlled source replaced with approved public benchmark fixture",
        "status_transition": f"{prior.status.value} → {decision.status.value}",
    }
    store.append_event(
        access.workspace_id,
        actor=access.actor,
        action="DECISION_SUPERSEDED",
        target_type="decision",
        target_id=prior.id,
        details={
            "prior_digest": prior.digest,
            "next_decision_id": decision.id,
            "next_digest": decision.digest,
            "reason": response["revalidation"]["reason"],
        },
    )
    return response


@app.post("/api/decisions/{decision_id}/revalidation-jobs")
def enqueue_revalidation(
    decision_id: str,
    request: RevalidationRequest,
    access: Annotated[AccessContext, Depends(require_datahub_access)],
) -> dict:
    _require_role(access, "analyst")
    store = get_store()
    try:
        decision = store.get(decision_id, workspace_id=access.workspace_id)
    except DecisionNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Decision not found") from exc
    job = store.enqueue_revalidation(
        access.workspace_id,
        decision=decision,
        reason=request.reason,
        requested_by=access.actor,
    )
    store.append_event(
        access.workspace_id,
        actor=access.actor,
        action="REVALIDATION_QUEUED",
        target_type="decision",
        target_id=decision.id,
        details={"job_id": job["id"], "prior_digest": decision.digest},
    )
    return job


@app.get("/api/revalidation-jobs")
def list_revalidation_jobs(
    access: Annotated[AccessContext, Depends(require_datahub_access)],
    state: Annotated[str | None, Query(pattern="^(QUEUED|RUNNING|COMPLETED|FAILED)$")] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> dict:
    jobs = get_store().list_revalidation_jobs(
        access.workspace_id,
        state=state,
        limit=limit,
    )
    return {"jobs": jobs, "count": len(jobs)}


@app.post("/api/revalidation-jobs/{job_id}/run")
async def run_revalidation_job(
    job_id: str,
    access: Annotated[AccessContext, Depends(require_datahub_access)],
) -> dict:
    _require_role(access, "analyst")
    store = get_store()
    try:
        job = store.start_revalidation_job(access.workspace_id, job_id)
        prior = store.get(job["decision_id"], workspace_id=access.workspace_id)
        context = store.context(job["decision_id"], workspace_id=access.workspace_id)
    except DecisionNotFoundError as exc:
        raise HTTPException(
            status_code=404, detail="Revalidation job or decision not found"
        ) from exc
    except WritebackConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    try:
        mode = os.getenv("POLICYLINEAGE_CATALOG_MODE", "demo")
        if mode == "demo":
            fresh_catalog = demo_catalog()
        elif mode == "datahub":
            mcp_url = os.getenv("DATAHUB_MCP_URL")
            if not mcp_url:
                raise DataHubCapabilityError("DATAHUB_MCP_URL is not configured")
            async with connect_datahub_mcp(
                url=mcp_url,
                token=os.getenv("DATAHUB_MCP_TOKEN") or None,
            ) as session:
                fresh_catalog = await DataHubContextCollector().collect(
                    session,
                    query=context["query"],
                )
        else:
            raise DataHubCapabilityError(f"Unsupported catalog mode: {mode}")

        fresh_extraction = PolicyTextCompiler().compile(
            context["policy_text"],
            observed_at=fresh_catalog.observed_at,
        )
        fresh_decision = PolicyCompiler().compile(
            rules=fresh_extraction.rules,
            evidence=fresh_extraction.evidence,
            catalog=fresh_catalog,
        )
        changed = fresh_decision.digest != prior.digest
        if changed:
            store.put(fresh_decision, workspace_id=access.workspace_id)
            store.put_context(
                fresh_decision.id,
                query=context["query"],
                policy_text=context["policy_text"],
                workspace_id=access.workspace_id,
            )
            store.supersede(
                prior,
                fresh_decision,
                reason=f"Automated revalidation: {job['reason']}",
                workspace_id=access.workspace_id,
            )
        result = {
            "outcome": "SUPERSEDED" if changed else "UNCHANGED",
            "prior_decision_id": prior.id,
            "prior_digest": prior.digest,
            "decision_id": fresh_decision.id,
            "digest": fresh_decision.digest,
            "status": fresh_decision.status,
            "graph_complete": fresh_decision.graph_complete,
        }
        completed = store.finish_revalidation_job(
            access.workspace_id,
            job_id,
            state="COMPLETED",
            result=result,
        )
        store.append_event(
            access.workspace_id,
            actor=access.actor,
            action="REVALIDATION_COMPLETED",
            target_type="decision",
            target_id=prior.id,
            details={"job_id": job_id, **result},
        )
        return completed
    except (DataHubCapabilityError, PolicyExtractionError, WritebackConflictError) as exc:
        failed = store.finish_revalidation_job(
            access.workspace_id,
            job_id,
            state="FAILED",
            result={"error_type": type(exc).__name__, "message": str(exc)},
        )
        store.append_event(
            access.workspace_id,
            actor=access.actor,
            action="REVALIDATION_FAILED",
            target_type="decision",
            target_id=job["decision_id"],
            details={"job_id": job_id, "error_type": type(exc).__name__},
        )
        raise HTTPException(status_code=409, detail=failed["result"]["message"]) from exc


@app.post("/api/decisions/{decision_id}/approve")
async def approve(
    decision_id: str,
    request: ApprovalRequest,
    access: Annotated[AccessContext, Depends(require_datahub_access)],
) -> dict:
    _require_role(access, "approver")
    store = get_store()
    try:
        decision = store.get(decision_id, workspace_id=access.workspace_id)
    except DecisionNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Decision not found") from exc

    if request.digest != decision.digest:
        raise HTTPException(status_code=400, detail="Approval digest mismatch")

    writeback_enabled = _enabled("POLICYLINEAGE_WRITEBACK_ENABLED")
    try:
        if not writeback_enabled:
            approved_by = (
                access.actor
                if _enabled("POLICYLINEAGE_CONTROL_PLANE_ENABLED")
                else request.approved_by
            )
            store.record_preview_approval(
                decision,
                approved_by,
                workspace_id=access.workspace_id,
            )
            store.append_event(
                access.workspace_id,
                actor=approved_by,
                action="APPROVAL_RECORDED",
                target_type="decision",
                target_id=decision.id,
                details={"digest": decision.digest, "mode": "preview"},
            )
            return {
                "decision_id": decision.id,
                "state": "APPROVED_PREVIEW",
                "message": "Approval recorded. Live DataHub writeback remains disabled.",
            }

        expected_secret = os.getenv("POLICYLINEAGE_APPROVAL_SECRET")
        if not expected_secret or request.approval_secret != expected_secret:
            raise HTTPException(status_code=403, detail="Live writeback approval denied")
        approved_by = (
            access.actor
            if _enabled("POLICYLINEAGE_CONTROL_PLANE_ENABLED")
            else os.getenv("POLICYLINEAGE_APPROVER_ID")
        )
        if not approved_by:
            raise HTTPException(
                status_code=503,
                detail="Server-derived live approver identity is not configured",
            )
        mcp_url = os.getenv("DATAHUB_MCP_URL")
        if not mcp_url:
            raise HTTPException(status_code=503, detail="DATAHUB_MCP_URL is not configured")
        async with connect_datahub_mcp(
            url=mcp_url, token=os.getenv("DATAHUB_MCP_TOKEN") or None
        ) as session:
            try:
                context = store.context(decision_id, workspace_id=access.workspace_id)
            except DecisionNotFoundError as exc:
                raise HTTPException(
                    status_code=409,
                    detail="Original analysis context is unavailable; re-analyze before writeback",
                ) from exc
            fresh_catalog = await DataHubContextCollector().collect(session, query=context["query"])
            fresh_extraction = PolicyTextCompiler().compile(
                context["policy_text"], observed_at=fresh_catalog.observed_at
            )
            fresh_decision = PolicyCompiler().compile(
                rules=fresh_extraction.rules,
                evidence=fresh_extraction.evidence,
                catalog=fresh_catalog,
            )
            if fresh_decision.digest != decision.digest:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "Evidence bundle is stale because policy or DataHub context changed; "
                        "re-analyze before writeback"
                    ),
                )
            results = await WritebackExecutor(store).execute(
                session,
                decision=fresh_decision,
                approved_by=approved_by,
                approved_digest=request.digest,
                workspace_id=access.workspace_id,
            )
        store.append_event(
            access.workspace_id,
            actor=approved_by,
            action="WRITEBACK_COMPLETED",
            target_type="decision",
            target_id=decision.id,
            details={"digest": decision.digest, "result_count": len(results)},
        )
        return {
            "decision_id": decision.id,
            "state": "COMPLETED",
            "results": results,
        }
    except ApprovalError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except WritebackConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except DataHubCapabilityError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
