import asyncio
from pathlib import Path

import pytest

from policylineage.domain import CatalogSnapshot
from policylineage.live_rehearsal import _collect_when_indexed, rehearse


def test_live_rehearsal_failure_still_writes_diagnostic_report(tmp_path) -> None:
    report = tmp_path / "report.json"

    with pytest.raises(ExceptionGroup):
        asyncio.run(
            rehearse(
                mcp_url="http://127.0.0.1:1/mcp",
                report_path=report,
                audit_path=Path(tmp_path / "audit.db"),
            )
        )

    assert '"state": "FAILED"' in report.read_text(encoding="utf-8")


def test_live_rehearsal_retries_until_search_index_is_ready(monkeypatch) -> None:
    calls = 0

    async def collect(*_args, **_kwargs):
        nonlocal calls
        calls += 1
        if calls < 3:
            return CatalogSnapshot(assets=[], edges=[], source="datahub-mcp")
        return CatalogSnapshot(
            assets=[
                {
                    "urn": "urn:li:dataset:(urn:li:dataPlatform:s3,ready,PROD)",
                    "name": "ready",
                    "kind": "Dataset",
                    "platform": "s3",
                    "properties": {
                        "technology_class": "quantum_control",
                        "classification": "controlled",
                    },
                },
                {
                    "urn": "urn:li:dataJob:(urn:li:dataFlow:(airflow,demo,PROD),export)",
                    "name": "export",
                    "kind": "Data Job",
                    "platform": "airflow",
                    "properties": {"external_access": True},
                },
            ],
            edges=[
                {
                    "upstream": "urn:li:dataset:(urn:li:dataPlatform:s3,ready,PROD)",
                    "downstream": "urn:li:dataJob:(urn:li:dataFlow:(airflow,demo,PROD),export)",
                }
            ],
            source="datahub-mcp",
        )

    monkeypatch.setattr(
        "policylineage.live_rehearsal.DataHubContextCollector.collect",
        collect,
    )
    catalog, attempts = asyncio.run(_collect_when_indexed(object(), attempts=3, delay_seconds=0))

    assert attempts == 3
    assert catalog.assets[0].name == "ready"
