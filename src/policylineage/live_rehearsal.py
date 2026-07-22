from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
from typing import Any

from policylineage.demo import DEMO_POLICY_TEXT
from policylineage.domain import DecisionStatus
from policylineage.engine import PolicyCompiler
from policylineage.integrations.datahub_mcp import WRITE_TOOLS, DataHubContextCollector
from policylineage.integrations.mcp_client import connect_datahub_mcp
from policylineage.integrations.writeback import WritebackExecutor
from policylineage.policy_parser import PolicyTextCompiler
from policylineage.store import DecisionStore


async def _collect_when_indexed(
    session: Any,
    *,
    attempts: int = 12,
    delay_seconds: float = 3,
) -> tuple[Any, int]:
    """Wait for DataHub's asynchronous search index, with a strict upper bound."""

    collector = DataHubContextCollector()
    for attempt in range(1, attempts + 1):
        catalog = await collector.collect(
            session,
            query="*",
            filter_expression="tag = urn:li:tag:ControlledTechnicalData",
        )
        has_policy_root = any(
            asset.properties.get("technology_class") == "quantum_control"
            and asset.properties.get("classification") == "controlled"
            for asset in catalog.assets
        )
        has_external_surface = any(
            asset.properties.get("external_access") is True for asset in catalog.assets
        )
        if has_policy_root and has_external_surface and catalog.edges and catalog.complete:
            return catalog, attempt
        if attempt < attempts:
            await asyncio.sleep(delay_seconds)
    return catalog, attempts


async def rehearse(*, mcp_url: str, report_path: Path, audit_path: Path) -> dict:
    report: dict = {"mcp_url": mcp_url, "state": "STARTED"}
    report_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        async with connect_datahub_mcp(url=mcp_url) as session:
            tools = await session.list_tools()
            report["available_tools"] = sorted(tools)
            missing_writes = WRITE_TOOLS - tools
            if missing_writes:
                raise AssertionError(f"Missing mutation tools: {sorted(missing_writes)}")

            catalog, search_attempts = await _collect_when_indexed(session)
            report["search_index_attempts"] = search_attempts
            report["catalog"] = catalog.model_dump(mode="json")
            if not catalog.assets:
                raise AssertionError("DataHub MCP returned no seeded assets")

            extraction = PolicyTextCompiler().compile(
                DEMO_POLICY_TEXT, observed_at=catalog.observed_at
            )
            decision = PolicyCompiler().compile(
                rules=extraction.rules,
                evidence=extraction.evidence,
                catalog=catalog,
            )
            report["decision"] = decision.model_dump(mode="json")
            if decision.status != DecisionStatus.BLOCK:
                raise AssertionError(
                    f"Expected live seeded decision BLOCK, got {decision.status.value}"
                )
            if not decision.affected_assets:
                raise AssertionError("Live decision found no affected assets")

            store = DecisionStore(audit_path)
            store.put(decision)
            results = await WritebackExecutor(store).execute(
                session,
                decision=decision,
                approved_by="github-actions.responsible-officer",
                approved_digest=decision.digest,
            )
            report["writeback_results"] = results
            report["writeback_receipt"] = store.writeback(decision.digest)

            root_urn = decision.findings[0].root_urn
            report["verified_entity"] = await session.call_tool(
                "get_entities", {"urns": [root_urn]}
            )
            report["state"] = "COMPLETED"
            return report
    except Exception as exc:
        report["state"] = "FAILED"
        report["error"] = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        report_path.write_text(
            json.dumps(report, indent=2, sort_keys=True, default=str) + "\n",
            encoding="utf-8",
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run live DataHub MCP closed-loop rehearsal")
    parser.add_argument("--mcp-url", default="http://127.0.0.1:8000/mcp")
    parser.add_argument("--report", type=Path, default=Path(".policylineage/live-integration.json"))
    parser.add_argument("--audit-db", type=Path, default=Path(".policylineage/live-audit.db"))
    args = parser.parse_args()
    report = asyncio.run(
        rehearse(mcp_url=args.mcp_url, report_path=args.report, audit_path=args.audit_db)
    )
    print(json.dumps(report, indent=2, sort_keys=True, default=str))


if __name__ == "__main__":
    main()
