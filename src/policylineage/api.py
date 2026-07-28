import os
import secrets
from functools import lru_cache
from pathlib import Path
from typing import Annotated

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
    DecisionNotFoundError,
    DecisionStore,
    WritebackConflictError,
)

STATIC_DIR = Path(__file__).parent / "static"

app = FastAPI(
    title="PolicyLineage",
    version="0.1.0",
    description="Compile policy change into evidence-backed action across DataHub lineage.",
)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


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


@lru_cache(maxsize=1)
def get_store() -> DecisionStore:
    path = Path(os.getenv("POLICYLINEAGE_AUDIT_DB", ".policylineage/audit.db"))
    return DecisionStore(path)


def _enabled(name: str) -> bool:
    return os.getenv(name, "false").lower() in {"1", "true", "yes", "on"}


def require_datahub_access(
    authorization: Annotated[str | None, Header()] = None,
) -> None:
    """Protect live catalog reads and writes; synthetic demo mode remains public."""

    if os.getenv("POLICYLINEAGE_CATALOG_MODE", "demo") != "datahub":
        return
    expected = os.getenv("POLICYLINEAGE_API_TOKEN")
    if not expected:
        raise HTTPException(status_code=503, detail="Live API authentication is not configured")
    scheme, _, credential = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not secrets.compare_digest(credential, expected):
        raise HTTPException(status_code=401, detail="Live DataHub access denied")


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


@app.get("/api/status")
def status() -> dict[str, str | bool]:
    mode = os.getenv("POLICYLINEAGE_CATALOG_MODE", "demo")
    return {
        "catalog_mode": mode,
        "mcp_configured": bool(os.getenv("DATAHUB_MCP_URL")),
        "writeback_enabled": _enabled("POLICYLINEAGE_WRITEBACK_ENABLED"),
        "approval_guard_configured": bool(os.getenv("POLICYLINEAGE_APPROVAL_SECRET")),
    }


@app.get("/api/demo")
def demo() -> dict:
    catalog = demo_catalog()
    extraction = PolicyTextCompiler().compile(DEMO_POLICY_TEXT, observed_at=catalog.observed_at)
    decision = PolicyCompiler().compile(
        rules=extraction.rules, evidence=extraction.evidence, catalog=catalog
    )
    store = get_store()
    store.put(decision)
    store.put_context(
        decision.id,
        query="/q tag:ControlledTechnicalData",
        policy_text=DEMO_POLICY_TEXT,
    )
    return _response(catalog, decision, policy_text=DEMO_POLICY_TEXT, extraction=extraction)


@app.post("/api/analyze")
async def analyze(
    request: AnalyzeRequest,
    _access: Annotated[None, Depends(require_datahub_access)],
) -> dict:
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
    store.put(decision)
    store.put_context(decision.id, query=request.query, policy_text=request.policy_text)
    return _response(
        catalog,
        decision,
        policy_text=request.policy_text,
        extraction=extraction,
    )


@app.get("/api/decisions")
def list_decisions(
    _access: Annotated[None, Depends(require_datahub_access)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    status: DecisionStatus | None = None,
) -> dict:
    """List durable decision records; this endpoint never mutates DataHub."""

    records = get_store().list_decisions(limit=limit, status=status)
    return {"decisions": records, "count": len(records)}


@app.get("/api/decisions/{decision_id}")
def decision_audit_record(
    decision_id: str,
    _access: Annotated[None, Depends(require_datahub_access)],
) -> dict:
    """Return one decision with its analysis, writeback, and supersession trail."""

    try:
        return get_store().audit_record(decision_id)
    except DecisionNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Decision not found") from exc


@app.post("/api/decisions/{decision_id}/remediate")
def remediate(
    decision_id: str,
    request: RemediationRequest,
    _access: Annotated[None, Depends(require_datahub_access)],
) -> dict:
    store = get_store()
    try:
        prior = store.get(decision_id)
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
    store.put(decision)
    store.put_context(
        decision.id,
        query="/q tag:ControlledTechnicalData",
        policy_text=request.policy_text,
    )
    try:
        store.supersede(
            prior,
            decision,
            reason="Controlled source replaced with approved public benchmark fixture",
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
    return response


@app.post("/api/decisions/{decision_id}/approve")
async def approve(
    decision_id: str,
    request: ApprovalRequest,
    _access: Annotated[None, Depends(require_datahub_access)],
) -> dict:
    store = get_store()
    try:
        decision = store.get(decision_id)
    except DecisionNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Decision not found") from exc

    if request.digest != decision.digest:
        raise HTTPException(status_code=400, detail="Approval digest mismatch")

    writeback_enabled = _enabled("POLICYLINEAGE_WRITEBACK_ENABLED")
    try:
        if not writeback_enabled:
            store.record_preview_approval(decision, request.approved_by)
            return {
                "decision_id": decision.id,
                "state": "APPROVED_PREVIEW",
                "message": "Approval recorded. Live DataHub writeback remains disabled.",
            }

        expected_secret = os.getenv("POLICYLINEAGE_APPROVAL_SECRET")
        if not expected_secret or request.approval_secret != expected_secret:
            raise HTTPException(status_code=403, detail="Live writeback approval denied")
        approved_by = os.getenv("POLICYLINEAGE_APPROVER_ID")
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
                context = store.context(decision_id)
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
