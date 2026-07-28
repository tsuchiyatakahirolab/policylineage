from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from policylineage.api import app, get_store
from policylineage.demo import DEMO_POLICY_TEXT, demo_catalog
from policylineage.engine import PolicyCompiler
from policylineage.policy_parser import PolicyTextCompiler
from policylineage.store import DecisionStore

client = TestClient(app)


@pytest.fixture(autouse=True)
def control_plane_store(tmp_path, monkeypatch):
    monkeypatch.setenv("POLICYLINEAGE_AUDIT_DB", str(tmp_path / "control-plane.db"))
    monkeypatch.setenv("POLICYLINEAGE_CATALOG_MODE", "demo")
    monkeypatch.setenv("POLICYLINEAGE_WRITEBACK_ENABLED", "false")
    monkeypatch.setenv("POLICYLINEAGE_CONTROL_PLANE_ENABLED", "true")
    monkeypatch.setenv("POLICYLINEAGE_CONTROL_PLANE_ADMIN_SECRET", "platform-secret")
    get_store.cache_clear()
    yield
    get_store.cache_clear()


def bootstrap(workspace_id: str) -> str:
    response = client.post(
        "/api/control-plane/workspaces/bootstrap",
        json={"workspace_id": workspace_id, "name": workspace_id.title()},
        headers={"X-PolicyLineage-Admin-Secret": "platform-secret"},
    )
    assert response.status_code == 200
    return response.json()["api_key"]["token"]


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def analyze(token: str) -> dict:
    response = client.post(
        "/api/analyze",
        json={
            "query": "/q tag:ControlledTechnicalData",
            "policy_text": DEMO_POLICY_TEXT,
        },
        headers=auth(token),
    )
    assert response.status_code == 200
    return response.json()["decision"]


def test_workspace_bootstrap_is_guarded_and_returns_secret_once() -> None:
    assert client.get("/api/demo").status_code == 401
    denied = client.post(
        "/api/control-plane/workspaces/bootstrap",
        json={"workspace_id": "acme", "name": "Acme Research"},
    )
    assert denied.status_code == 403

    token = bootstrap("acme")
    assert token.startswith("plk_")
    workspace = client.get("/api/control-plane/workspace", headers=auth(token))
    assert workspace.status_code == 200
    assert workspace.json()["workspace"]["id"] == "acme"
    assert workspace.json()["principal"]["role"] == "admin"

    repeated = client.post(
        "/api/control-plane/workspaces/bootstrap",
        json={"workspace_id": "acme", "name": "Acme Research"},
        headers={"X-PolicyLineage-Admin-Secret": "platform-secret"},
    )
    assert repeated.status_code == 409


def test_readiness_checks_persistence() -> None:
    response = client.get("/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_identical_decisions_and_approvals_are_isolated_by_workspace() -> None:
    alpha_token = bootstrap("alpha-lab")
    beta_token = bootstrap("beta-lab")
    alpha_decision = analyze(alpha_token)
    beta_decision = analyze(beta_token)
    assert alpha_decision["id"] == beta_decision["id"]
    assert alpha_decision["digest"] == beta_decision["digest"]

    approval = client.post(
        f"/api/decisions/{alpha_decision['id']}/approve",
        json={"approved_by": "untrusted.request.value", "digest": alpha_decision["digest"]},
        headers=auth(alpha_token),
    )
    assert approval.status_code == 200

    alpha_registry = client.get("/api/decisions", headers=auth(alpha_token)).json()
    beta_registry = client.get("/api/decisions", headers=auth(beta_token)).json()
    assert alpha_registry["decisions"][0]["workspace_id"] == "alpha-lab"
    assert alpha_registry["decisions"][0]["writeback_state"] == "APPROVED_PREVIEW"
    assert beta_registry["decisions"][0]["workspace_id"] == "beta-lab"
    assert beta_registry["decisions"][0]["writeback_state"] == "NOT_STARTED"

    alpha_audit = client.get(
        f"/api/decisions/{alpha_decision['id']}", headers=auth(alpha_token)
    ).json()
    assert alpha_audit["writeback"]["approved_by"].startswith("api-key:key-")
    assert alpha_audit["writeback"]["approved_by"] != "untrusted.request.value"


def test_roles_key_rotation_and_revocation_are_enforced() -> None:
    admin_token = bootstrap("roles-lab")
    viewer_response = client.post(
        "/api/control-plane/api-keys",
        json={"label": "Audit viewer", "role": "viewer"},
        headers=auth(admin_token),
    )
    analyst_response = client.post(
        "/api/control-plane/api-keys",
        json={"label": "Policy analyst", "role": "analyst"},
        headers=auth(admin_token),
    )
    assert viewer_response.status_code == analyst_response.status_code == 200
    viewer = viewer_response.json()
    analyst = analyst_response.json()

    assert client.get("/api/decisions", headers=auth(viewer["token"])).status_code == 200
    denied_analysis = client.post(
        "/api/analyze",
        json={"policy_text": DEMO_POLICY_TEXT},
        headers=auth(viewer["token"]),
    )
    assert denied_analysis.status_code == 403

    decision = analyze(analyst["token"])
    denied_approval = client.post(
        f"/api/decisions/{decision['id']}/approve",
        json={"approved_by": "analyst", "digest": decision["digest"]},
        headers=auth(analyst["token"]),
    )
    assert denied_approval.status_code == 403

    listed = client.get("/api/control-plane/api-keys", headers=auth(admin_token)).json()
    assert listed["count"] == 3
    assert all("token" not in item and "key_hash" not in item for item in listed["api_keys"])

    revoked = client.delete(
        f"/api/control-plane/api-keys/{viewer['id']}", headers=auth(admin_token)
    )
    assert revoked.status_code == 200
    assert client.get("/api/decisions", headers=auth(viewer["token"])).status_code == 401


def test_revalidation_queue_is_attributable_and_single_execution() -> None:
    token = bootstrap("revalidation-lab")
    decision = analyze(token)
    queued = client.post(
        f"/api/decisions/{decision['id']}/revalidation-jobs",
        json={"reason": "Scheduled policy and lineage freshness check"},
        headers=auth(token),
    )
    assert queued.status_code == 200
    assert queued.json()["state"] == "QUEUED"

    completed = client.post(
        f"/api/revalidation-jobs/{queued.json()['id']}/run",
        headers=auth(token),
    )
    assert completed.status_code == 200
    body = completed.json()
    assert body["state"] == "COMPLETED"
    assert body["attempts"] == 1
    assert body["result"]["outcome"] == "UNCHANGED"
    assert body["result"]["digest"] == decision["digest"]

    replay = client.post(
        f"/api/revalidation-jobs/{queued.json()['id']}/run",
        headers=auth(token),
    )
    assert replay.status_code == 409
    events = client.get("/api/control-plane/events", headers=auth(token)).json()["events"]
    actions = {event["action"] for event in events}
    assert {"DECISION_COMPILED", "REVALIDATION_QUEUED", "REVALIDATION_COMPLETED"} <= actions


def test_legacy_sqlite_records_are_migrated_into_demo_workspace(tmp_path: Path) -> None:
    legacy_path = tmp_path / "legacy.db"
    catalog = demo_catalog()
    extraction = PolicyTextCompiler().compile(DEMO_POLICY_TEXT, observed_at=catalog.observed_at)
    decision = PolicyCompiler().compile(
        rules=extraction.rules,
        evidence=extraction.evidence,
        catalog=catalog,
    )
    with sqlite3.connect(legacy_path) as connection:
        connection.execute(
            "CREATE TABLE decisions (id TEXT PRIMARY KEY, digest TEXT NOT NULL, "
            "bundle_json TEXT NOT NULL, created_at TEXT NOT NULL)"
        )
        connection.execute(
            "INSERT INTO decisions VALUES (?, ?, ?, ?)",
            (
                decision.id,
                decision.digest,
                decision.model_dump_json(),
                decision.generated_at.isoformat(),
            ),
        )

    migrated = DecisionStore(legacy_path)
    restored = migrated.get(decision.id)
    assert restored.digest == decision.digest
    assert migrated.list_decisions()[0]["workspace_id"] == "demo"
