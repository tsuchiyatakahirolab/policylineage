from contextlib import asynccontextmanager

import pytest
from fastapi.testclient import TestClient

import policylineage.api as api_module
from policylineage.api import app, get_store
from policylineage.demo import remediated_demo_catalog

client = TestClient(app)


@pytest.fixture(autouse=True)
def isolated_audit_store(tmp_path, monkeypatch):
    monkeypatch.setenv("POLICYLINEAGE_AUDIT_DB", str(tmp_path / "audit.db"))
    monkeypatch.setenv("POLICYLINEAGE_CATALOG_MODE", "demo")
    monkeypatch.setenv("POLICYLINEAGE_WRITEBACK_ENABLED", "false")
    get_store.cache_clear()
    yield
    get_store.cache_clear()


def test_health() -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_demo_exposes_complete_decision_bundle() -> None:
    response = client.get("/api/demo")

    assert response.status_code == 200
    body = response.json()
    assert body["decision"]["status"] == "BLOCK"
    assert len(body["decision"]["affected_assets"]) == 5
    assert body["decision"]["supporting_evidence"]
    assert body["decision"]["challenging_evidence"]
    assert all(action["requires_approval"] for action in body["decision"]["writeback_plan"])
    assert body["runtime"]["catalog_source"] == "demo"


def test_analyze_and_preview_approval_are_a_real_audited_flow() -> None:
    policy_text = client.get("/api/demo").json()["scenario"]["policy_text"]
    analysis = client.post(
        "/api/analyze",
        json={"query": "/q tag:ControlledTechnicalData", "policy_text": policy_text},
    )
    assert analysis.status_code == 200
    decision = analysis.json()["decision"]

    approval = client.post(
        f"/api/decisions/{decision['id']}/approve",
        json={
            "approved_by": "responsible.officer",
            "digest": decision["digest"],
        },
    )

    assert approval.status_code == 200
    assert approval.json()["state"] == "APPROVED_PREVIEW"
    assert get_store().writeback(decision["digest"])["state"] == "APPROVED_PREVIEW"


def test_analyze_rejects_policy_text_that_cannot_be_mapped_safely() -> None:
    response = client.post(
        "/api/analyze",
        json={"query": "/q tag:ControlledTechnicalData", "policy_text": "Unrelated memo"},
    )

    assert response.status_code == 422
    assert "Section 4" in response.json()["detail"]


def test_remediation_supersedes_blocked_bundle_and_revalidates_to_allow() -> None:
    first = client.get("/api/demo").json()
    prior = first["decision"]

    response = client.post(
        f"/api/decisions/{prior['id']}/remediate",
        json={
            "digest": prior["digest"],
            "policy_text": first["scenario"]["policy_text"],
            "remediation": "replace_with_public_benchmark",
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["decision"]["status"] == "ALLOW"
    assert body["decision"]["digest"] != prior["digest"]
    assert body["decision"]["affected_assets"] == []
    assert body["revalidation"]["status_transition"] == "BLOCK → ALLOW"
    link = get_store().supersession(prior["digest"])
    assert link is not None
    assert link["next_digest"] == body["decision"]["digest"]


def test_remediation_requires_exact_prior_digest() -> None:
    prior = client.get("/api/demo").json()["decision"]

    response = client.post(
        f"/api/decisions/{prior['id']}/remediate",
        json={
            "digest": f"sha256:{'0' * 64}",
            "remediation": "replace_with_public_benchmark",
        },
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Remediation digest mismatch"


def test_live_approval_refuses_stale_datahub_context(monkeypatch) -> None:
    prior = client.get("/api/demo").json()["decision"]
    monkeypatch.setenv("POLICYLINEAGE_CATALOG_MODE", "datahub")
    monkeypatch.setenv("POLICYLINEAGE_WRITEBACK_ENABLED", "true")
    monkeypatch.setenv("POLICYLINEAGE_APPROVAL_SECRET", "test-secret")
    monkeypatch.setenv("POLICYLINEAGE_API_TOKEN", "test-api-token")
    monkeypatch.setenv("POLICYLINEAGE_APPROVER_ID", "responsible.officer")
    monkeypatch.setenv("DATAHUB_MCP_URL", "http://synthetic.invalid/mcp")

    @asynccontextmanager
    async def fake_connect(*, url, token=None):
        yield object()

    async def changed_catalog(self, session, *, query):
        return remediated_demo_catalog()

    monkeypatch.setattr(api_module, "connect_datahub_mcp", fake_connect)
    monkeypatch.setattr(api_module.DataHubContextCollector, "collect", changed_catalog)

    response = client.post(
        f"/api/decisions/{prior['id']}/approve",
        json={
            "approved_by": "responsible.officer",
            "digest": prior["digest"],
            "approval_secret": "test-secret",
        },
        headers={"Authorization": "Bearer test-api-token"},
    )

    assert response.status_code == 409
    assert "Evidence bundle is stale" in response.json()["detail"]
    assert get_store().writeback(prior["digest"]) is None


def test_live_datahub_mode_requires_bearer_authentication(monkeypatch) -> None:
    monkeypatch.setenv("POLICYLINEAGE_CATALOG_MODE", "datahub")
    monkeypatch.setenv("POLICYLINEAGE_API_TOKEN", "test-api-token")

    response = client.post(
        "/api/analyze",
        json={"query": "/q *", "policy_text": "synthetic"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Live DataHub access denied"


def test_approval_rejects_a_different_valid_digest() -> None:
    decision = client.get("/api/demo").json()["decision"]

    response = client.post(
        f"/api/decisions/{decision['id']}/approve",
        json={
            "approved_by": "responsible.officer",
            "digest": f"sha256:{'0' * 64}",
        },
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Approval digest mismatch"


def test_decision_registry_exposes_auditable_lifecycle() -> None:
    first = client.get("/api/demo").json()
    prior = first["decision"]
    approval = client.post(
        f"/api/decisions/{prior['id']}/approve",
        json={"approved_by": "responsible.officer", "digest": prior["digest"]},
    )
    assert approval.status_code == 200
    remediated = client.post(
        f"/api/decisions/{prior['id']}/remediate",
        json={
            "digest": prior["digest"],
            "policy_text": first["scenario"]["policy_text"],
            "remediation": "replace_with_public_benchmark",
        },
    ).json()["decision"]

    registry = client.get("/api/decisions")
    assert registry.status_code == 200
    records = {record["id"]: record for record in registry.json()["decisions"]}
    assert registry.json()["count"] == 2
    assert records[prior["id"]]["writeback_state"] == "APPROVED_PREVIEW"
    assert records[prior["id"]]["superseded_by"] == remediated["id"]
    assert records[prior["id"]]["exposure_score"] != records[prior["id"]]["evidence_confidence"]

    audit = client.get(f"/api/decisions/{prior['id']}")
    assert audit.status_code == 200
    assert audit.json()["decision"]["digest"] == prior["digest"]
    assert audit.json()["analysis_context"]["query"] == "/q tag:ControlledTechnicalData"
    assert audit.json()["writeback"]["approved_by"] == "responsible.officer"
    assert audit.json()["supersession"]["next_decision_id"] == remediated["id"]


def test_decision_registry_filters_status_and_rejects_unknown_id() -> None:
    first = client.get("/api/demo").json()
    prior = first["decision"]
    client.post(
        f"/api/decisions/{prior['id']}/remediate",
        json={
            "digest": prior["digest"],
            "policy_text": first["scenario"]["policy_text"],
            "remediation": "replace_with_public_benchmark",
        },
    )

    allowed = client.get("/api/decisions", params={"status": "ALLOW"})
    assert allowed.status_code == 200
    assert allowed.json()["count"] == 1
    assert allowed.json()["decisions"][0]["status"] == "ALLOW"
    assert client.get("/api/decisions/missing").status_code == 404


def test_decision_registry_requires_authentication_in_live_mode(monkeypatch) -> None:
    monkeypatch.setenv("POLICYLINEAGE_CATALOG_MODE", "datahub")
    monkeypatch.setenv("POLICYLINEAGE_API_TOKEN", "test-api-token")

    response = client.get("/api/decisions")

    assert response.status_code == 401
