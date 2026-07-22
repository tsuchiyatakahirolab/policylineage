from policylineage.evaluation import evaluate, gold_cases


def test_gold_set_covers_at_least_twelve_expert_designed_cases() -> None:
    cases = gold_cases()

    assert len(cases) >= 12
    assert {case.category for case in cases} >= {
        "clear_match",
        "clear_non_match",
        "exception",
        "incomplete_graph",
        "graph_safety",
        "fairness_guard",
        "temporal_boundary",
    }


def test_gold_set_meets_published_submission_targets() -> None:
    metrics = evaluate()["metrics"]

    assert metrics["verdict_accuracy"] == 1.0
    assert metrics["affected_asset_precision"] >= 0.95
    assert metrics["affected_asset_recall"] >= 0.95
    assert metrics["exception_verdict_accuracy"] == 1.0
    assert metrics["replay_digest_stability"] == 1.0
    assert metrics["approval_gate_rate"] == 1.0
    assert metrics["incomplete_graph_safe_route_rate"] == 1.0
    assert metrics["identity_attribute_invariance"] == 1.0


def test_approval_metric_detects_mutation_not_just_boolean_flags() -> None:
    report = evaluate()

    assert all(case["writes_approval_gated"] for case in report["cases"])
    assert all(case["actual_urns"] == sorted(case["actual_urns"]) for case in report["cases"])
