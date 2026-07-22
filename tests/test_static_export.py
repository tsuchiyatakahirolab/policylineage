import json

from policylineage.static_export import build_static_payloads, export_static_payloads


def test_static_payloads_preserve_closed_loop_evidence() -> None:
    blocked, allowed = build_static_payloads()

    assert blocked["decision"]["status"] == "BLOCK"
    assert allowed["decision"]["status"] == "ALLOW"
    assert allowed["revalidation"]["prior_digest"] == blocked["decision"]["digest"]
    assert allowed["revalidation"]["superseded"] is True


def test_static_export_writes_browser_fixtures(tmp_path) -> None:
    export_static_payloads(tmp_path)

    blocked = json.loads((tmp_path / "block.json").read_text(encoding="utf-8"))
    allowed = json.loads((tmp_path / "allow.json").read_text(encoding="utf-8"))
    assert blocked["decision"]["status"] == "BLOCK"
    assert allowed["decision"]["status"] == "ALLOW"
