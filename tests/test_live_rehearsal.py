import asyncio
from pathlib import Path

import pytest

from policylineage.live_rehearsal import rehearse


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
