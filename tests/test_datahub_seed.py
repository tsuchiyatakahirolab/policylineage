from datahub.sdk.datajob import DataJob
from datahub.sdk.dataset import Dataset

from policylineage.integrations.datahub_seed import build_seed_entities


def test_operation_kintsugi_seed_is_deterministic_and_cross_platform() -> None:
    first = build_seed_entities()
    second = build_seed_entities()

    assert [str(entity.urn) for entity in first] == [str(entity.urn) for entity in second]
    assert len(first) == 16
    urns = {str(entity.urn) for entity in first}
    assert any("dataPlatform:s3" in urn for urn in urns)
    assert any("dataPlatform:snowflake" in urn for urn in urns)
    assert any("dataPlatform:mlflow" in urn for urn in urns)
    assert any("dataJob" in urn for urn in urns)
    assert any("dashboard" in urn for urn in urns)
    assert any("mlModel" in urn for urn in urns)


def test_seed_contains_controlled_root_and_lineage_jobs() -> None:
    entities = build_seed_entities()
    datasets = [entity for entity in entities if isinstance(entity, Dataset)]
    jobs = [entity for entity in entities if isinstance(entity, DataJob)]

    controlled = next(dataset for dataset in datasets if "pulse_sequences" in str(dataset.urn))
    derived = next(dataset for dataset in datasets if "quantum_features" in str(dataset.urn))
    assert controlled.custom_properties["technology_class"] == "quantum_control"
    assert controlled.custom_properties["fundamental_research_exception_approved"] == "false"
    assert derived.custom_properties["classification"] == "controlled"
    assert derived.custom_properties["classification_inherited_from"] == str(controlled.urn)
    assert len(jobs) == 3
    assert all(job.inlets for job in jobs)
    assert all(job.outlets for job in jobs)
