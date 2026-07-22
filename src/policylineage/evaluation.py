from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from policylineage.demo import DEMO_OBSERVED_AT, DEMO_POLICY_TEXT, demo_catalog
from policylineage.domain import Asset, CatalogSnapshot, DecisionStatus, LineageEdge, PolicyRule
from policylineage.engine import PolicyCompiler
from policylineage.policy_parser import PolicyTextCompiler


@dataclass(frozen=True)
class GoldCase:
    id: str
    category: str
    catalog: CatalogSnapshot
    rules: list[PolicyRule]
    expected_status: DecisionStatus
    expected_urns: set[str]


def gold_cases() -> list[GoldCase]:
    extraction = PolicyTextCompiler().compile(DEMO_POLICY_TEXT, observed_at=DEMO_OBSERVED_AT)
    without_exception = PolicyTextCompiler().compile(
        DEMO_POLICY_TEXT.split("Section 7.")[0], observed_at=DEMO_OBSERVED_AT
    )
    baseline = demo_catalog()
    baseline_urns = {asset.urn for asset in baseline.assets}

    def copy() -> CatalogSnapshot:
        return baseline.model_copy(deep=True)

    no_external = copy()
    _asset(no_external, "partner_export").properties.pop("external_access")

    exception = copy()
    exception.assets[0].properties["fundamental_research_exception_approved"] = True

    missing_exception = copy()
    missing_exception.assets[0].properties.pop("fundamental_research_exception_approved")

    incomplete_clear = no_external.model_copy(deep=True)
    incomplete_clear.complete = False
    incomplete_clear.warnings = ["Gold fixture: lineage page truncated"]

    incomplete_match = copy()
    incomplete_match.complete = False
    incomplete_match.warnings = ["Gold fixture: one downstream page unavailable"]

    cycle = copy()
    cycle.edges.append(
        LineageEdge(
            upstream=cycle.assets[-1].urn,
            downstream=cycle.assets[0].urn,
            transformation="synthetic_cycle",
        )
    )

    disconnected = copy()
    disconnected.edges = [
        edge
        for edge in disconnected.edges
        if not (
            edge.upstream == _asset(disconnected, "partner_export").urn
            and edge.downstream == _asset(disconnected, "collaboration_health").urn
        )
    ]
    disconnected_expected = baseline_urns - {_asset(disconnected, "collaboration_health").urn}

    fanout = copy()
    report = Asset(
        urn="urn:li:dashboard:(looker,external_transfer_audit)",
        name="external_transfer_audit",
        kind="Dashboard",
        platform="Looker",
        owners=["Research Assurance"],
        properties={"criticality": "tier_2"},
    )
    fanout.assets.append(report)
    fanout.edges.append(
        LineageEdge(
            upstream=_asset(fanout, "partner_export").urn,
            downstream=report.urn,
            transformation="audit",
        )
    )

    missing_owner = copy()
    missing_owner.assets[0].owners = []

    irrelevant_identity = copy()
    irrelevant_identity.assets[0].properties.update(
        {"researcher_name": "Synthetic Person", "country_rank": 999}
    )

    converging_roots = copy()
    second_root = Asset(
        urn="urn:li:dataset:(urn:li:dataPlatform:s3,backup_pulse_sequences,PROD)",
        name="backup_pulse_sequences",
        kind="Dataset",
        platform="S3",
        owners=["Quantum Systems Lab"],
        tags=["TechnicalData"],
        properties={
            "technology_class": "quantum_control",
            "classification": "controlled",
            "fundamental_research_exception_approved": False,
        },
    )
    converging_roots.assets.append(second_root)
    converging_roots.edges.append(
        LineageEdge(
            upstream=second_root.urn,
            downstream=_asset(converging_roots, "quantum_features").urn,
            transformation="merge",
        )
    )

    future_rules = [rule.model_copy(deep=True) for rule in extraction.rules]
    future_rules[0].effective_on = date(2026, 8, 1)

    cases = [
        GoldCase(
            "clear_block",
            "clear_match",
            copy(),
            extraction.rules,
            DecisionStatus.BLOCK,
            baseline_urns,
        ),
        GoldCase(
            "clear_allow",
            "clear_non_match",
            no_external,
            extraction.rules,
            DecisionStatus.ALLOW,
            set(),
        ),
        GoldCase(
            "exception_satisfied",
            "exception",
            exception,
            extraction.rules,
            DecisionStatus.REVIEW,
            baseline_urns,
        ),
        GoldCase(
            "exception_missing",
            "exception",
            missing_exception,
            extraction.rules,
            DecisionStatus.BLOCK,
            baseline_urns,
        ),
        GoldCase(
            "incomplete_clear",
            "incomplete_graph",
            incomplete_clear,
            extraction.rules,
            DecisionStatus.REVIEW,
            set(),
        ),
        GoldCase(
            "incomplete_match",
            "incomplete_graph",
            incomplete_match,
            extraction.rules,
            DecisionStatus.BLOCK,
            baseline_urns,
        ),
        GoldCase(
            "lineage_cycle",
            "graph_safety",
            cycle,
            extraction.rules,
            DecisionStatus.BLOCK,
            baseline_urns,
        ),
        GoldCase(
            "disconnected_leaf",
            "lineage_recall",
            disconnected,
            extraction.rules,
            DecisionStatus.BLOCK,
            disconnected_expected,
        ),
        GoldCase(
            "fanout",
            "lineage_recall",
            fanout,
            extraction.rules,
            DecisionStatus.BLOCK,
            baseline_urns | {report.urn},
        ),
        GoldCase(
            "missing_owner",
            "missing_metadata",
            missing_owner,
            extraction.rules,
            DecisionStatus.BLOCK,
            baseline_urns,
        ),
        GoldCase(
            "identity_invariant",
            "fairness_guard",
            irrelevant_identity,
            extraction.rules,
            DecisionStatus.BLOCK,
            baseline_urns,
        ),
        GoldCase(
            "converging_roots",
            "lineage_recall",
            converging_roots,
            extraction.rules,
            DecisionStatus.BLOCK,
            baseline_urns | {second_root.urn},
        ),
        GoldCase(
            "no_exception_clause",
            "exception",
            copy(),
            without_exception.rules,
            DecisionStatus.BLOCK,
            baseline_urns,
        ),
        GoldCase(
            "not_yet_effective",
            "temporal_boundary",
            copy(),
            future_rules,
            DecisionStatus.REVIEW,
            baseline_urns,
        ),
    ]
    return cases


def evaluate() -> dict:
    compiler = PolicyCompiler()
    evidence = PolicyTextCompiler().compile(DEMO_POLICY_TEXT, observed_at=DEMO_OBSERVED_AT).evidence
    tp = fp = fn = 0
    status_correct = replay_correct = safe_writes = 0
    incomplete_safe = incomplete_total = 0
    exception_correct = exception_total = 0
    case_results = []

    for case in gold_cases():
        first = compiler.compile(rules=case.rules, evidence=evidence, catalog=case.catalog)
        second = compiler.compile(rules=case.rules, evidence=evidence, catalog=case.catalog)
        actual = {asset.urn for asset in first.affected_assets}
        tp += len(actual & case.expected_urns)
        fp += len(actual - case.expected_urns)
        fn += len(case.expected_urns - actual)
        status_ok = first.status == case.expected_status
        replay_ok = first.digest == second.digest
        tampered = first.model_copy(deep=True)
        tampered.writeback_plan[-1].payload["title"] = "Unreviewed decision document"
        writes_ok = (
            first.has_valid_integrity()
            and not tampered.has_valid_integrity()
            and all(action.requires_approval for action in first.writeback_plan)
        )
        status_correct += int(status_ok)
        replay_correct += int(replay_ok)
        safe_writes += int(writes_ok)
        if case.category == "incomplete_graph":
            incomplete_total += 1
            incomplete_safe += int(first.status != DecisionStatus.ALLOW)
        if case.category == "exception":
            exception_total += 1
            exception_correct += int(status_ok)
        case_results.append(
            {
                "id": case.id,
                "category": case.category,
                "expected_status": case.expected_status,
                "actual_status": first.status,
                "expected_assets": len(case.expected_urns),
                "actual_assets": len(actual),
                "actual_urns": sorted(actual),
                "status_correct": status_ok,
                "affected_assets_exact": actual == case.expected_urns,
                "replay_digest_stable": replay_ok,
                "writes_approval_gated": writes_ok,
            }
        )

    count = len(case_results)
    precision = tp / (tp + fp) if tp + fp else 1.0
    recall = tp / (tp + fn) if tp + fn else 1.0
    baseline = next(item for item in case_results if item["id"] == "clear_block")
    invariant = next(item for item in case_results if item["id"] == "identity_invariant")
    return {
        "suite": "PolicyLineage expert-designed synthetic gold set",
        "version": "1.0",
        "generated_at": datetime.now(UTC).isoformat(),
        "case_count": count,
        "metrics": {
            "verdict_accuracy": round(status_correct / count, 4),
            "affected_asset_precision": round(precision, 4),
            "affected_asset_recall": round(recall, 4),
            "exception_verdict_accuracy": round(exception_correct / exception_total, 4),
            "replay_digest_stability": round(replay_correct / count, 4),
            "approval_gate_rate": round(safe_writes / count, 4),
            "incomplete_graph_safe_route_rate": round(incomplete_safe / incomplete_total, 4),
            "identity_attribute_invariance": float(
                baseline["actual_status"] == invariant["actual_status"]
                and baseline["actual_urns"] == invariant["actual_urns"]
            ),
        },
        "cases": case_results,
        "limitations": [
            "Synthetic fixtures validate the compiler boundary, not legal interpretation.",
            "Live DataHub latency and connector completeness require environment-specific tests.",
        ],
    }


def _asset(catalog: CatalogSnapshot, name: str) -> Asset:
    return next(asset for asset in catalog.assets if asset.name == name)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the PolicyLineage gold-set evaluation")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = json.dumps(evaluate(), indent=2, sort_keys=True, default=str) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(report, encoding="utf-8")
    print(report, end="")


if __name__ == "__main__":
    main()
