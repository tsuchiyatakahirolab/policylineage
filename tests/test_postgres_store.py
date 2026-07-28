from __future__ import annotations

import os
from uuid import uuid4

import pytest

from policylineage.demo import DEMO_POLICY_TEXT, demo_catalog
from policylineage.engine import PolicyCompiler
from policylineage.policy_parser import PolicyTextCompiler
from policylineage.store import DecisionStore

POSTGRES_URL = os.getenv("POLICYLINEAGE_TEST_POSTGRES_URL")


@pytest.mark.skipif(not POSTGRES_URL, reason="PostgreSQL integration URL is not configured")
def test_postgres_workspace_audit_and_queue_round_trip() -> None:
    store = DecisionStore(database_url=POSTGRES_URL)
    workspace_id = f"ci-{uuid4().hex[:16]}"
    store.ensure_workspace(workspace_id, name="CI Isolated Workspace")
    try:
        catalog = demo_catalog()
        extraction = PolicyTextCompiler().compile(
            DEMO_POLICY_TEXT,
            observed_at=catalog.observed_at,
        )
        decision = PolicyCompiler().compile(
            rules=extraction.rules,
            evidence=extraction.evidence,
            catalog=catalog,
        )
        store.put(decision, workspace_id=workspace_id)
        store.put_context(
            decision.id,
            query="/q tag:ControlledTechnicalData",
            policy_text=DEMO_POLICY_TEXT,
            workspace_id=workspace_id,
        )
        created_key = store.create_api_key(
            workspace_id,
            label="CI operator",
            role="admin",
        )
        principal = store.authenticate_api_key(created_key["token"])
        store.append_event(
            workspace_id,
            actor=principal["actor"],
            action="DECISION_COMPILED",
            target_type="decision",
            target_id=decision.id,
            details={"digest": decision.digest},
        )
        job = store.enqueue_revalidation(
            workspace_id,
            decision=decision,
            reason="PostgreSQL integration check",
            requested_by=principal["actor"],
        )
        running = store.start_revalidation_job(workspace_id, job["id"])
        completed = store.finish_revalidation_job(
            workspace_id,
            job["id"],
            state="COMPLETED",
            result={"outcome": "UNCHANGED", "digest": decision.digest},
        )

        assert store.get(decision.id, workspace_id=workspace_id).digest == decision.digest
        assert store.audit_record(decision.id, workspace_id=workspace_id)["workspace_id"] == (
            workspace_id
        )
        assert principal["workspace_id"] == workspace_id
        assert running["attempts"] == 1
        assert completed["result"]["outcome"] == "UNCHANGED"
    finally:
        store.delete_workspace(workspace_id)
