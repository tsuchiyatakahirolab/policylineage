from policylineage.award_probability import SCENARIOS, build_report, simulate_scenario


def test_award_probability_model_is_reproducible_and_exclusive() -> None:
    first = simulate_scenario(SCENARIOS[0], iterations=300, seed=42)
    second = simulate_scenario(SCENARIOS[0], iterations=300, seed=42)

    assert first == second
    probabilities = first["probabilities"]
    assert (
        abs(
            probabilities["any_prize"]
            - (
                probabilities["grand_prize"]
                + probabilities["category_prize"]
                + probabilities["honourable_mention"]
            )
        )
        < 0.0002
    )
    assert first["eligible_submissions"]["p10"] < first["eligible_submissions"]["p90"]


def test_optimized_evidence_increases_conditional_award_odds() -> None:
    report = build_report(iterations=500, seed=7)
    current, optimized = report["results"]

    assert optimized["probabilities"]["any_prize"] > current["probabilities"]["any_prize"]
    assert optimized["rank"]["median"] < current["rank"]["median"]
