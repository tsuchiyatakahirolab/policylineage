from datetime import date, timedelta

from policylineage.demo import demo_catalog, demo_evidence, demo_rules
from policylineage.domain import DecisionStatus
from policylineage.engine import PolicyCompiler


def test_demo_blocks_and_traces_all_downstream_assets() -> None:
    decision = PolicyCompiler().compile(
        rules=demo_rules(), evidence=demo_evidence(), catalog=demo_catalog()
    )

    assert decision.status == DecisionStatus.BLOCK
    assert len(decision.affected_assets) == 5
    assert max(path.hops for path in decision.exposures) == 3
    assert decision.exposure_score >= 80


def test_decision_keeps_challenging_evidence_visible() -> None:
    decision = PolicyCompiler().compile(
        rules=demo_rules(), evidence=demo_evidence(), catalog=demo_catalog()
    )

    assert len(decision.supporting_evidence) == 2
    assert len(decision.challenging_evidence) == 1
    assert 0 < decision.evidence_confidence < 1


def test_every_writeback_requires_human_approval() -> None:
    decision = PolicyCompiler().compile(
        rules=demo_rules(), evidence=demo_evidence(), catalog=demo_catalog()
    )

    assert decision.writeback_plan
    assert all(action.requires_approval for action in decision.writeback_plan)
    assert decision.digest.startswith("sha256:")


def test_same_evidence_and_catalog_produce_same_digest() -> None:
    compiler = PolicyCompiler()

    first = compiler.compile(rules=demo_rules(), evidence=demo_evidence(), catalog=demo_catalog())
    second = compiler.compile(rules=demo_rules(), evidence=demo_evidence(), catalog=demo_catalog())

    assert first.digest == second.digest
    assert first.id == second.id


def test_digest_ignores_observation_clock_but_detects_semantic_asset_change() -> None:
    compiler = PolicyCompiler()
    first_catalog = demo_catalog()
    later_catalog = demo_catalog()
    later_catalog.observed_at += timedelta(hours=1)
    later_evidence = demo_evidence()
    for item in later_evidence:
        item.retrieved_at += timedelta(hours=1)

    first = compiler.compile(rules=demo_rules(), evidence=demo_evidence(), catalog=first_catalog)
    same_facts_later = compiler.compile(
        rules=demo_rules(), evidence=later_evidence, catalog=later_catalog
    )
    later_catalog.assets[0].properties["classification"] = "public"
    changed_facts = compiler.compile(
        rules=demo_rules(), evidence=later_evidence, catalog=later_catalog
    )

    assert same_facts_later.digest == first.digest
    assert changed_facts.digest != first.digest


def test_incomplete_graph_can_never_silently_allow() -> None:
    catalog = demo_catalog()
    catalog.complete = False
    catalog.warnings = ["Lineage response was truncated"]

    decision = PolicyCompiler().compile(rules=[], evidence=[], catalog=catalog)

    assert decision.status == DecisionStatus.REVIEW
    assert decision.graph_complete is False
    assert decision.graph_warnings == ["Lineage response was truncated"]


def test_controlled_data_without_reachable_external_surface_is_allowed() -> None:
    catalog = demo_catalog()
    for asset in catalog.assets:
        asset.properties.pop("external_access", None)

    decision = PolicyCompiler().compile(
        rules=demo_rules(), evidence=demo_evidence(), catalog=catalog
    )

    assert decision.status == DecisionStatus.ALLOW
    assert decision.findings == []
    assert decision.affected_assets == []


def test_writeback_payloads_match_official_mcp_tool_contracts() -> None:
    decision = PolicyCompiler().compile(
        rules=demo_rules(), evidence=demo_evidence(), catalog=demo_catalog()
    )

    assert [action.tool for action in decision.writeback_plan] == [
        "add_tags",
        "add_structured_properties",
        "save_document",
    ]
    assert set(decision.writeback_plan[0].payload) == {"tag_urns", "entity_urns"}
    assert set(decision.writeback_plan[1].payload) == {"property_values", "entity_urns"}
    assert decision.writeback_plan[2].payload["document_type"] == "Decision"


def test_rule_before_effective_date_routes_to_review() -> None:
    rules = demo_rules()
    rules[0].effective_on = date(2026, 8, 1)

    decision = PolicyCompiler().compile(
        rules=rules,
        evidence=demo_evidence(),
        catalog=demo_catalog(),
        as_of=date(2026, 7, 22),
    )

    assert decision.status == DecisionStatus.REVIEW
    assert decision.findings[0].exception_state == "not_yet_effective"
    assert "2026-08-01" in decision.findings[0].rationale
