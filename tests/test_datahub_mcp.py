from typing import Any

import pytest

from policylineage.integrations.datahub_mcp import (
    READ_TOOLS,
    DataHubCapabilityError,
    DataHubContextCollector,
)

ROOT = "urn:li:dataset:(urn:li:dataPlatform:s3,policylineage.pulse_sequences,PROD)"
FEATURES = "urn:li:dataset:(urn:li:dataPlatform:snowflake,policylineage.quantum_features,PROD)"
EXPORT_JOB = "urn:li:dataJob:(urn:li:dataFlow:(airflow,policylineage,PROD),partner_export)"
DASHBOARD = "urn:li:dashboard:(looker,policylineage.collaboration_health)"


def entity(urn: str, name: str, kind: str, platform: str, **custom: str) -> dict[str, Any]:
    return {
        "urn": urn,
        "name": name,
        "type": kind,
        "platform": {"properties": {"displayName": platform}},
        "properties": {
            "customProperties": [{"key": key, "value": value} for key, value in custom.items()]
        },
        "ownership": {
            "owners": [{"owner": {"properties": {"displayName": "Quantum Systems Lab"}}}]
        },
        "tags": {
            "tags": [
                {
                    "tag": {
                        "urn": "urn:li:tag:ControlledTechnicalData",
                        "properties": {"name": "ControlledTechnicalData"},
                    }
                }
            ]
        },
    }


ENTITIES = {
    ROOT: entity(
        ROOT,
        "pulse_sequences",
        "DATASET",
        "S3",
        technology_class="quantum_control",
        classification="controlled",
        fundamental_research_exception_approved="false",
    ),
    FEATURES: entity(FEATURES, "quantum_features", "DATASET", "Snowflake"),
    EXPORT_JOB: entity(EXPORT_JOB, "partner_export", "DATA_JOB", "Airflow"),
    DASHBOARD: entity(DASHBOARD, "collaboration_health", "DASHBOARD", "Looker"),
}


class FakeSession:
    def __init__(self, *, truncated: bool = False, tools: set[str] | None = None) -> None:
        self.truncated = truncated
        self.tools = tools or READ_TOOLS
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def list_tools(self) -> set[str]:
        return self.tools

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        self.calls.append((name, arguments))
        if name == "search":
            return {"searchResults": [{"entity": ENTITIES[ROOT]}]}
        if name == "get_lineage":
            return {
                "downstreams": {
                    "hasMore": self.truncated,
                    "searchResults": [
                        {
                            "entity": ENTITIES[FEATURES],
                            "degree": 1,
                            "paths": [{"path": [ENTITIES[ROOT], ENTITIES[FEATURES]]}],
                        },
                        {
                            "entity": ENTITIES[EXPORT_JOB],
                            "degree": 2,
                            "paths": [
                                {
                                    "path": [
                                        ENTITIES[ROOT],
                                        ENTITIES[FEATURES],
                                        ENTITIES[EXPORT_JOB],
                                    ]
                                }
                            ],
                        },
                        {
                            "entity": ENTITIES[DASHBOARD],
                            "degree": 3,
                            "paths": [
                                {
                                    "path": [
                                        ENTITIES[ROOT],
                                        ENTITIES[FEATURES],
                                        ENTITIES[EXPORT_JOB],
                                        ENTITIES[DASHBOARD],
                                    ]
                                }
                            ],
                        },
                    ],
                }
            }
        if name == "get_entities":
            return [ENTITIES[urn] for urn in arguments["urns"]]
        raise AssertionError(f"Unexpected tool call: {name}")


@pytest.mark.anyio
async def test_collector_reads_real_mcp_shapes_into_catalog_snapshot() -> None:
    session = FakeSession()

    snapshot = await DataHubContextCollector().collect(session)

    assert snapshot.source == "datahub-mcp"
    assert snapshot.complete is True
    assert len(snapshot.assets) == 4
    assert {(edge.upstream, edge.downstream) for edge in snapshot.edges} == {
        (ROOT, FEATURES),
        (FEATURES, EXPORT_JOB),
        (EXPORT_JOB, DASHBOARD),
    }
    root = next(asset for asset in snapshot.assets if asset.urn == ROOT)
    assert root.properties["technology_class"] == "quantum_control"
    assert root.properties["fundamental_research_exception_approved"] is False
    assert root.tags == ["ControlledTechnicalData"]
    assert [name for name, _ in session.calls] == ["search", "get_lineage", "get_entities"]
    assert session.calls[0][1] == {
        "query": "/q tag:ControlledTechnicalData",
        "num_results": 50,
    }


@pytest.mark.anyio
async def test_collector_passes_official_exact_filter_syntax() -> None:
    session = FakeSession()

    await DataHubContextCollector().collect(
        session,
        query="*",
        filter_expression="tag = urn:li:tag:ControlledTechnicalData",
    )

    assert session.calls[0][1]["filter"] == "tag = urn:li:tag:ControlledTechnicalData"


@pytest.mark.anyio
async def test_truncated_lineage_is_explicitly_incomplete() -> None:
    snapshot = await DataHubContextCollector().collect(FakeSession(truncated=True))

    assert snapshot.complete is False
    assert "truncated" in snapshot.warnings[0]


@pytest.mark.anyio
async def test_missing_required_mcp_tool_fails_fast() -> None:
    with pytest.raises(DataHubCapabilityError, match="get_lineage"):
        await DataHubContextCollector().collect(FakeSession(tools={"search", "get_entities"}))
