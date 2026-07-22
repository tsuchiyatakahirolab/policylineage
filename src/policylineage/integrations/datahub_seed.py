from __future__ import annotations

import argparse
import os
from collections.abc import Sequence
from typing import Any
from urllib.parse import quote

import httpx
from datahub.sdk import Dashboard, DataFlow, DataHubClient, DataJob, Dataset, MLModel
from datahub.sdk.entity import Entity
from datahub.sdk.tag import Tag

OWNER_RESEARCH = "urn:li:corpGroup:quantum-systems-lab"
OWNER_ML = "urn:li:corpGroup:quantum-ml"
OWNER_PARTNERSHIPS = "urn:li:corpGroup:research-partnerships"


def build_seed_entities() -> list[Entity]:
    """Build the deterministic Operation Kintsugi DataHub fixture."""

    controlled_tag = "urn:li:tag:ControlledTechnicalData"
    external_tag = "urn:li:tag:ExternalTransfer"
    candidate_tag = "urn:li:tag:ProductionCandidate"

    pulse_sequences = Dataset(
        platform="s3",
        name="policylineage.research.pulse_sequences",
        display_name="pulse_sequences",
        description=(
            "Synthetic quantum-control pulse sequences used by the PolicyLineage demo. "
            "No real controlled or proprietary data is included."
        ),
        owners=[OWNER_RESEARCH],
        tags=[controlled_tag],
        custom_properties={
            "technology_class": "quantum_control",
            "classification": "controlled",
            "fundamental_research_exception_approved": "false",
            "criticality": "tier_1",
            "policylineage_fixture": "operation_kintsugi",
        },
        schema=[
            ("sequence_id", "string", "Synthetic sequence identifier"),
            ("pulse_envelope", "bytes", "Synthetic pulse envelope"),
            ("calibration_target", "string", "Synthetic device class"),
            ("recorded_at", "timestamp", "Synthetic observation timestamp"),
        ],
    )
    quantum_features = Dataset(
        platform="snowflake",
        name="policylineage.analytics.quantum_features",
        display_name="quantum_features",
        description="Derived features for the synthetic calibration model.",
        owners=[OWNER_ML],
        tags=[controlled_tag],
        custom_properties={
            "technology_class": "quantum_control",
            "classification": "controlled",
            "fundamental_research_exception_approved": "false",
            "criticality": "tier_1",
            "classification_inherited_from": str(pulse_sequences.urn),
        },
        schema=[
            ("sequence_id", "string"),
            ("spectral_entropy", "number"),
            ("control_fidelity", "number"),
        ],
    )
    model_artifact = Dataset(
        platform="mlflow",
        name="policylineage.models.calibration_model_v4",
        display_name="calibration_model_v4 artifact",
        subtype="ML Model Artifact",
        description="Versioned artifact produced by the synthetic training job.",
        owners=[OWNER_ML],
        tags=[candidate_tag],
        custom_properties={"criticality": "tier_1", "model_version": "4"},
        schema=[("artifact_uri", "string"), ("model_digest", "string")],
    )
    partner_snapshot = Dataset(
        platform="s3",
        name="policylineage.collaboration.partner_snapshot",
        display_name="partner_snapshot",
        description="Synthetic outbound research-collaboration snapshot.",
        owners=[OWNER_PARTNERSHIPS],
        tags=[external_tag],
        custom_properties={"external_access": "true"},
        schema=[("sequence_id", "string"), ("feature_vector", "bytes")],
    )

    flow = DataFlow(
        name="policylineage_operation_kintsugi",
        platform="airflow",
        display_name="PolicyLineage — Operation Kintsugi",
        description="Synthetic research-data flow for the PolicyLineage hackathon demo.",
        owners=[OWNER_RESEARCH],
    )
    build_features = DataJob(
        name="build_quantum_features",
        flow=flow,
        display_name="Build quantum features",
        owners=[OWNER_ML],
        inlets=[pulse_sequences.urn],
        outlets=[quantum_features.urn],
    )
    train_model = DataJob(
        name="train_calibration_model_v4",
        flow=flow,
        display_name="Train calibration model v4",
        owners=[OWNER_ML],
        inlets=[quantum_features.urn],
        outlets=[model_artifact.urn],
    )
    partner_export = DataJob(
        name="partner_export",
        flow=flow,
        display_name="Partner export",
        description="Prepares a synthetic snapshot for an external research workspace.",
        owners=[OWNER_PARTNERSHIPS],
        tags=[external_tag],
        custom_properties={
            "external_access": "true",
            "destination_class": "restricted_destination",
        },
        inlets=[quantum_features.urn],
        outlets=[partner_snapshot.urn],
    )
    dashboard = Dashboard(
        name="policylineage.collaboration_health",
        platform="looker",
        display_name="Collaboration health",
        description="Monitors the synthetic external research collaboration flow.",
        owners=[OWNER_PARTNERSHIPS],
        input_datasets=[partner_snapshot.urn],
    )
    model = MLModel(
        id="policylineage.calibration_model_v4",
        platform="mlflow",
        version="4",
        name="calibration_model_v4",
        description="Synthetic ML model registered for policy impact discovery.",
        owners=[OWNER_ML],
        tags=[candidate_tag],
        custom_properties={
            "artifact_dataset_urn": str(model_artifact.urn),
            "training_job_urn": str(train_model.urn),
        },
    )

    return [
        Tag(
            name="ControlledTechnicalData",
            display_name="Controlled Technical Data",
            description="Synthetic policy classification used by the PolicyLineage demo.",
            color="#BD3B2E",
        ),
        Tag(
            name="ExternalTransfer",
            display_name="External Transfer",
            description="Asset participates in a transfer outside the covered organization.",
            color="#BD7A13",
        ),
        Tag(
            name="ProductionCandidate",
            display_name="Production Candidate",
            description="Model or artifact proposed for production release.",
            color="#0C7957",
        ),
        *[
            Tag(
                name=f"PolicyLineage.{status}",
                display_name=f"PolicyLineage {status}",
                description="Approved PolicyLineage gate result.",
            )
            for status in ("ALLOW", "REVIEW", "BLOCK")
        ],
        pulse_sequences,
        quantum_features,
        model_artifact,
        partner_snapshot,
        flow,
        build_features,
        train_model,
        partner_export,
        dashboard,
        model,
    ]


STRUCTURED_PROPERTY_DEFINITIONS: tuple[dict[str, Any], ...] = (
    {
        "qualifiedName": "policylineage.decisionId",
        "displayName": "PolicyLineage Decision ID",
        "description": "Content-addressed PolicyLineage decision associated with this asset.",
        "valueType": "urn:li:dataType:datahub.string",
        "cardinality": "SINGLE",
    },
    {
        "qualifiedName": "policylineage.status",
        "displayName": "PolicyLineage Status",
        "description": "Latest approved PolicyLineage gate status.",
        "valueType": "urn:li:dataType:datahub.string",
        "cardinality": "SINGLE",
    },
    {
        "qualifiedName": "policylineage.evidenceConfidence",
        "displayName": "PolicyLineage Evidence Confidence",
        "description": "Evidence confidence from 0 to 1; not an exposure score.",
        "valueType": "urn:li:dataType:datahub.number",
        "cardinality": "SINGLE",
    },
)

SUPPORTED_PROPERTY_ENTITY_TYPES = [
    "urn:li:entityType:datahub.dataset",
    "urn:li:entityType:datahub.dataJob",
    "urn:li:entityType:datahub.dataFlow",
    "urn:li:entityType:datahub.dashboard",
    "urn:li:entityType:datahub.mlModel",
]


def ensure_structured_properties(
    *, gms_url: str, token: str | None, definitions: Sequence[dict[str, Any]]
) -> None:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    with httpx.Client(headers=headers, timeout=30) as client:
        for definition in definitions:
            qualified_name = definition["qualifiedName"]
            urn = f"urn:li:structuredProperty:{qualified_name}"
            encoded_urn = quote(urn, safe="")
            payload = {"value": {**definition, "entityTypes": SUPPORTED_PROPERTY_ENTITY_TYPES}}
            response = client.post(
                f"{gms_url.rstrip('/')}/openapi/v3/entity/structuredProperty/"
                f"{encoded_urn}/propertyDefinition",
                json=payload,
            )
            response.raise_for_status()


def seed(client: DataHubClient, entities: Sequence[Entity]) -> list[str]:
    urns: list[str] = []
    for entity in entities:
        client.entities.upsert(entity)
        urns.append(str(entity.urn))
    return urns


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed Operation Kintsugi into DataHub.")
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Write the fixture. Without this flag, only print the deterministic plan.",
    )
    args = parser.parse_args()
    entities = build_seed_entities()
    if not args.apply:
        print("Dry run: the following entities would be upserted:")
        for entity in entities:
            print(f"- {entity.urn}")
        print("\nRe-run with --apply after setting DATAHUB_GMS_URL and DATAHUB_GMS_TOKEN.")
        return

    gms_url = os.environ.get("DATAHUB_GMS_URL")
    if not gms_url:
        raise SystemExit("DATAHUB_GMS_URL is required with --apply")
    token = os.environ.get("DATAHUB_GMS_TOKEN") or None
    ensure_structured_properties(
        gms_url=gms_url,
        token=token,
        definitions=STRUCTURED_PROPERTY_DEFINITIONS,
    )
    urns = seed(DataHubClient.from_env(), entities)
    print(f"Seeded {len(urns)} DataHub entities for Operation Kintsugi.")


if __name__ == "__main__":
    main()
