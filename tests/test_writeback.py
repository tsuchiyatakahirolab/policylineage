from typing import Any

import pytest

from policylineage.demo import demo_catalog, demo_evidence, demo_rules
from policylineage.engine import PolicyCompiler
from policylineage.integrations.datahub_mcp import WRITE_TOOLS, DataHubCapabilityError
from policylineage.integrations.writeback import ApprovalError, WritebackExecutor
from policylineage.store import DecisionStore, WritebackConflictError


def decision_bundle():
    return PolicyCompiler().compile(
        rules=demo_rules(), evidence=demo_evidence(), catalog=demo_catalog()
    )


class WriteSession:
    def __init__(self, *, tools: set[str] | None = None, fail_tool: str | None = None) -> None:
        self.tools = tools or WRITE_TOOLS
        self.fail_tool = fail_tool
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def list_tools(self) -> set[str]:
        return self.tools

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        self.calls.append((name, arguments))
        if name == self.fail_tool:
            raise RuntimeError(f"Synthetic failure in {name}")
        return {"success": True, "tool": name}


def test_decision_store_round_trips_bundle(tmp_path) -> None:
    store = DecisionStore(tmp_path / "audit.db")
    decision = decision_bundle()

    store.put(decision)
    restored = store.get(decision.id)

    assert restored.digest == decision.digest
    assert restored.status == decision.status
    assert len(restored.affected_assets) == len(decision.affected_assets)


def test_store_rejects_mutated_bundle_and_preserves_first_context(tmp_path) -> None:
    store = DecisionStore(tmp_path / "audit.db")
    decision = decision_bundle()
    store.put(decision)
    store.put_context(decision.id, query="original", policy_text="original policy")

    mutated = decision.model_copy(deep=True)
    mutated.writeback_plan[0].payload["entity_urns"] = ["unreviewed"]
    with pytest.raises(WritebackConflictError, match="invalid evidence bundle"):
        store.put(mutated)
    with pytest.raises(WritebackConflictError, match="immutable"):
        store.put_context(decision.id, query="changed", policy_text="changed policy")

    assert store.context(decision.id) == {
        "query": "original",
        "policy_text": "original policy",
    }


@pytest.mark.anyio
async def test_writeback_requires_approval_of_exact_digest(tmp_path) -> None:
    store = DecisionStore(tmp_path / "audit.db")
    decision = decision_bundle()
    store.put(decision)
    session = WriteSession()

    with pytest.raises(ApprovalError, match="digest"):
        await WritebackExecutor(store).execute(
            session,
            decision=decision,
            approved_by="responsible.officer",
            approved_digest="sha256:not-the-reviewed-bundle",
        )

    assert session.calls == []
    assert store.writeback(decision.digest) is None


@pytest.mark.anyio
async def test_writeback_rejects_plan_changed_after_approval(tmp_path) -> None:
    store = DecisionStore(tmp_path / "audit.db")
    decision = decision_bundle()
    store.put(decision)
    approved_digest = decision.digest
    decision.writeback_plan[0].payload["entity_urns"] = [
        "urn:li:dataset:(urn:li:dataPlatform:s3,unreviewed_target,PROD)"
    ]
    session = WriteSession()

    with pytest.raises(ApprovalError, match="integrity"):
        await WritebackExecutor(store).execute(
            session,
            decision=decision,
            approved_by="responsible.officer",
            approved_digest=approved_digest,
        )

    assert session.calls == []
    assert store.writeback(approved_digest) is None


@pytest.mark.anyio
async def test_writeback_executes_official_tools_once_and_records_results(tmp_path) -> None:
    store = DecisionStore(tmp_path / "audit.db")
    decision = decision_bundle()
    store.put(decision)
    session = WriteSession()
    executor = WritebackExecutor(store)

    results = await executor.execute(
        session,
        decision=decision,
        approved_by="responsible.officer",
        approved_digest=decision.digest,
    )

    assert [name for name, _ in session.calls] == [
        "add_tags",
        "add_structured_properties",
        "save_document",
    ]
    assert len(results) == 3
    assert store.writeback(decision.digest)["state"] == "COMPLETED"
    with pytest.raises(WritebackConflictError, match="COMPLETED"):
        await executor.execute(
            session,
            decision=decision,
            approved_by="responsible.officer",
            approved_digest=decision.digest,
        )


@pytest.mark.anyio
async def test_writeback_fails_before_mutation_when_server_lacks_tool(tmp_path) -> None:
    store = DecisionStore(tmp_path / "audit.db")
    decision = decision_bundle()
    store.put(decision)
    session = WriteSession(tools={"add_tags"})

    with pytest.raises(DataHubCapabilityError, match="save_document"):
        await WritebackExecutor(store).execute(
            session,
            decision=decision,
            approved_by="responsible.officer",
            approved_digest=decision.digest,
        )

    assert session.calls == []
    assert store.writeback(decision.digest) is None


@pytest.mark.anyio
async def test_partial_failure_is_durable_and_never_silently_retried(tmp_path) -> None:
    store = DecisionStore(tmp_path / "audit.db")
    decision = decision_bundle()
    store.put(decision)
    session = WriteSession(fail_tool="add_structured_properties")
    executor = WritebackExecutor(store)

    with pytest.raises(RuntimeError, match="Synthetic failure"):
        await executor.execute(
            session,
            decision=decision,
            approved_by="responsible.officer",
            approved_digest=decision.digest,
        )

    assert store.writeback(decision.digest)["state"] == "FAILED"
    with pytest.raises(WritebackConflictError, match="FAILED"):
        await executor.execute(
            session,
            decision=decision,
            approved_by="responsible.officer",
            approved_digest=decision.digest,
        )
