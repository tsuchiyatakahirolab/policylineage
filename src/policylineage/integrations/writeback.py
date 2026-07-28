from __future__ import annotations

from typing import Any

from policylineage.domain import DecisionBundle
from policylineage.integrations.datahub_mcp import WRITE_TOOLS, DataHubCapabilityError
from policylineage.integrations.mcp_client import ToolSession
from policylineage.store import DEFAULT_WORKSPACE_ID, DecisionStore


class ApprovalError(ValueError):
    pass


class WritebackExecutor:
    def __init__(self, store: DecisionStore) -> None:
        self.store = store

    async def execute(
        self,
        session: ToolSession,
        *,
        decision: DecisionBundle,
        approved_by: str,
        approved_digest: str,
        workspace_id: str = DEFAULT_WORKSPACE_ID,
    ) -> list[dict[str, Any]]:
        if not approved_by.strip():
            raise ApprovalError("A responsible approver is required")
        if not decision.has_valid_integrity():
            raise ApprovalError("Evidence bundle integrity check failed")
        if approved_digest != decision.digest:
            raise ApprovalError("Approval digest does not match the reviewed evidence bundle")

        available = await session.list_tools()
        planned_tools = {action.tool for action in decision.writeback_plan}
        missing = planned_tools - available
        if missing:
            raise DataHubCapabilityError(
                f"DataHub MCP server is missing required mutation tools: {sorted(missing)}"
            )
        if not planned_tools <= WRITE_TOOLS:
            raise DataHubCapabilityError("Writeback plan contains an unapproved tool")

        self.store.reserve_writeback(decision, approved_by, workspace_id=workspace_id)
        results: list[dict[str, Any]] = []
        try:
            for action in decision.writeback_plan:
                result = await session.call_tool(action.tool, action.payload)
                results.append({"tool": action.tool, "result": result})
        except Exception as exc:
            results.append({"tool": "writeback", "error": str(exc)})
            self.store.finish_writeback(
                decision.digest,
                state="FAILED",
                results=results,
                workspace_id=workspace_id,
            )
            raise
        self.store.finish_writeback(
            decision.digest,
            state="COMPLETED",
            results=results,
            workspace_id=workspace_id,
        )
        return results
