from datetime import UTC, datetime

from policylineage.domain import (
    Asset,
    CatalogSnapshot,
    EvidenceItem,
    LineageEdge,
    PolicyRule,
)
from policylineage.policy_parser import PolicyTextCompiler

DEMO_POLICY_TEXT = """Advanced Research Collaboration Control Notice (synthetic)

Section 4. A covered organization must not make controlled quantum-control technical
data available to a counterparty in a restricted destination without prior approval.

Section 7. Publicly available fundamental research may be exempt when the responsible
officer has recorded and approved the exemption before transfer.
"""

DEMO_OBSERVED_AT = datetime(2026, 7, 22, 12, 0, tzinfo=UTC)


def demo_rules() -> list[PolicyRule]:
    return PolicyTextCompiler().compile(DEMO_POLICY_TEXT, observed_at=DEMO_OBSERVED_AT).rules


def demo_evidence() -> list[EvidenceItem]:
    return PolicyTextCompiler().compile(DEMO_POLICY_TEXT, observed_at=DEMO_OBSERVED_AT).evidence


def demo_catalog() -> CatalogSnapshot:
    assets = [
        Asset(
            urn="urn:li:dataset:(urn:li:dataPlatform:s3,pulse_sequences,PROD)",
            name="pulse_sequences",
            kind="Dataset",
            platform="S3",
            owners=["Quantum Systems Lab"],
            tags=["TechnicalData", "Research"],
            properties={
                "technology_class": "quantum_control",
                "classification": "controlled",
                "fundamental_research_exception_approved": False,
                "criticality": "tier_1",
            },
        ),
        Asset(
            urn="urn:li:dataset:(urn:li:dataPlatform:snowflake,quantum_features,PROD)",
            name="quantum_features",
            kind="Dataset",
            platform="Snowflake",
            owners=["ML Platform"],
            tags=["DerivedTechnicalData"],
            properties={"criticality": "tier_1"},
        ),
        Asset(
            urn="urn:li:mlModel:(urn:li:dataPlatform:mlflow,calibration_model_v4,PROD)",
            name="calibration_model_v4",
            kind="ML Model",
            platform="MLflow",
            owners=["Quantum ML"],
            tags=["ProductionCandidate"],
            properties={"criticality": "tier_1"},
        ),
        Asset(
            urn="urn:li:dataJob:(airflow,partner_export,PROD)",
            name="partner_export",
            kind="Data Job",
            platform="Airflow",
            owners=["Research Partnerships"],
            tags=["ExternalTransfer"],
            properties={"external_access": True},
        ),
        Asset(
            urn="urn:li:dashboard:(looker,collaboration_health)",
            name="collaboration_health",
            kind="Dashboard",
            platform="Looker",
            owners=["Research Operations"],
            tags=[],
            properties={},
        ),
    ]
    edges = [
        LineageEdge(upstream=assets[0].urn, downstream=assets[1].urn, transformation="dbt"),
        LineageEdge(upstream=assets[1].urn, downstream=assets[2].urn, transformation="training"),
        LineageEdge(upstream=assets[1].urn, downstream=assets[3].urn, transformation="export"),
        LineageEdge(upstream=assets[3].urn, downstream=assets[4].urn, transformation="monitoring"),
    ]
    return CatalogSnapshot(
        assets=assets,
        edges=edges,
        source="demo",
        collection_scope={
            "query": "/q tag:ControlledTechnicalData",
            "max_hops": "fixture-exhaustive",
        },
        observed_at=DEMO_OBSERVED_AT,
        context_calls=["load_fixture(operation_kintsugi)"],
    )


def remediated_demo_catalog() -> CatalogSnapshot:
    catalog = demo_catalog().model_copy(deep=True)
    root = catalog.assets[0]
    root.properties.update(
        {
            "technology_class": "open_quantum_benchmark",
            "classification": "public",
            "fundamental_research_exception_approved": False,
        }
    )
    root.tags = ["PublicBenchmark", "Research"]
    catalog.context_calls.append("simulate_replacement(controlled pulse data → public benchmark)")
    return catalog
