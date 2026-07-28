"""Reproducible scenario model for PolicyLineage's hackathon award odds.

This is a decision model, not an empirically calibrated forecast. Hidden submission
quality and judge preferences dominate the uncertainty, so outputs should be reported
as conditional scenarios rather than promises.
"""

from __future__ import annotations

import argparse
import json
import random
from dataclasses import asdict, dataclass
from pathlib import Path

PARTICIPANTS = 2_055
PARTICIPANT_SNAPSHOT_DATE = "2026-07-28"
ELIGIBILITY_RATE = 0.88
SUBMISSION_RATE = (0.05, 0.12, 0.20)  # low, mode, high
OUR_CATEGORY = "agents_that_do_real_work"
CATEGORIES = (
    ("agents_that_do_real_work", 0.32),
    ("metadata_aware_code_generation", 0.23),
    ("production_ml_agents", 0.20),
    ("wildcard", 0.25),
)


@dataclass(frozen=True)
class Scenario:
    name: str
    mean_score: float
    rationale: str


SCENARIOS = (
    Scenario(
        name="current_evidence",
        mean_score=8.65,
        rationale=(
            "Deep DataHub MCP read/write use, a green clean-room rehearsal, deterministic safety "
            "gates, the workspace Control Plane, and an audited submission; discounted for an "
            "unreviewed OSS contribution and synthetic-only public scenario."
        ),
    ),
    Scenario(
        name="optimized_evidence",
        mean_score=8.90,
        rationale=(
            "Synchronizes every submission claim with current proof, refreshes the clean-room live "
            "run, makes failure handling judge-visible, and earns maintainer feedback on the "
            "upstream OSS contribution without relying on endorsements."
        ),
    ),
)


def _competitor_score(rng: random.Random) -> float:
    draw = rng.random()
    if draw < 0.80:
        score = rng.gauss(5.80, 1.05)
    elif draw < 0.95:
        score = rng.gauss(7.45, 0.65)
    else:
        score = rng.gauss(8.55, 0.50)
    return min(10.0, max(0.0, score))


def _category(rng: random.Random) -> str:
    draw = rng.random()
    cumulative = 0.0
    for name, probability in CATEGORIES:
        cumulative += probability
        if draw <= cumulative:
            return name
    return CATEGORIES[-1][0]


def simulate_scenario(
    scenario: Scenario,
    *,
    iterations: int,
    seed: int,
) -> dict:
    rng = random.Random(seed)
    outcomes = {"grand_prize": 0, "category_prize": 0, "honourable_mention": 0}
    ranks: list[int] = []
    eligible_counts: list[int] = []

    for _ in range(iterations):
        submission_rate = rng.triangular(SUBMISSION_RATE[0], SUBMISSION_RATE[2], SUBMISSION_RATE[1])
        eligible_count = max(7, round(PARTICIPANTS * submission_rate * ELIGIBILITY_RATE))
        eligible_counts.append(eligible_count)
        entries = [
            (_competitor_score(rng), _category(rng), False) for _ in range(eligible_count - 1)
        ]
        our_score = min(10.0, max(0.0, rng.gauss(scenario.mean_score, 0.42)))
        entries.append((our_score, OUR_CATEGORY, True))
        entries.sort(key=lambda entry: entry[0], reverse=True)
        ranks.append(next(index for index, entry in enumerate(entries, 1) if entry[2]))

        selected: set[int] = {0}
        if entries[0][2]:
            outcomes["grand_prize"] += 1
            continue

        category_winners: dict[str, int] = {}
        for index, entry in enumerate(entries):
            if index in selected or entry[1] in category_winners:
                continue
            category_winners[entry[1]] = index
            selected.add(index)
        our_index = next(index for index, entry in enumerate(entries) if entry[2])
        if category_winners.get(OUR_CATEGORY) == our_index:
            outcomes["category_prize"] += 1
            continue

        honourable = [index for index in range(len(entries)) if index not in selected][:2]
        if our_index in honourable:
            outcomes["honourable_mention"] += 1

    def percentile(values: list[int], fraction: float) -> int:
        ordered = sorted(values)
        return ordered[round((len(ordered) - 1) * fraction)]

    probabilities = {key: round(value / iterations, 4) for key, value in outcomes.items()}
    probabilities["any_prize"] = round(sum(outcomes.values()) / iterations, 4)
    return {
        "scenario": asdict(scenario),
        "probabilities": probabilities,
        "rank": {
            "median": percentile(ranks, 0.50),
            "p90": percentile(ranks, 0.90),
        },
        "eligible_submissions": {
            "median": percentile(eligible_counts, 0.50),
            "p10": percentile(eligible_counts, 0.10),
            "p90": percentile(eligible_counts, 0.90),
        },
    }


def build_report(*, iterations: int = 20_000, seed: int = 20_260_728) -> dict:
    return {
        "model": "conditional Monte Carlo decision model; not a calibrated forecast",
        "generated_with": {"iterations_per_scenario": iterations, "seed": seed},
        "public_inputs": {
            "registered_participants_snapshot": PARTICIPANTS,
            "participant_snapshot_date": PARTICIPANT_SNAPSHOT_DATE,
            "registration_to_submission_rate": {
                "distribution": "triangular",
                "low": SUBMISSION_RATE[0],
                "mode": SUBMISSION_RATE[1],
                "high": SUBMISSION_RATE[2],
                "source": "https://info.devpost.com/product/public-hackathons",
                "note": (
                    "Devpost reports a 5%-33% cross-hackathon range; this model uses a "
                    "narrower 5%-20% range for this technical event."
                ),
            },
            "judging_source": "https://datahub.devpost.com/rules",
        },
        "assumptions": {
            "eligibility_rate": ELIGIBILITY_RATE,
            "our_score_standard_deviation": 0.42,
            "category_distribution": dict(CATEGORIES),
            "competitor_score_mixture": [
                {"weight": 0.80, "mean": 5.80, "standard_deviation": 1.05},
                {"weight": 0.15, "mean": 7.45, "standard_deviation": 0.65},
                {"weight": 0.05, "mean": 8.55, "standard_deviation": 0.50},
            ],
            "award_order": "grand prize, four category prizes, then two honourable mentions",
        },
        "results": [
            simulate_scenario(scenario, iterations=iterations, seed=seed + index)
            for index, scenario in enumerate(SCENARIOS)
        ],
        "limitations": [
            (
                "The completed eligible submission count, competitor quality, and category mix "
                "are unobserved."
            ),
            (
                "Judge scores are subjective and correlated; the normal score model is a "
                "simplifying assumption."
            ),
            "Registrant counts are snapshots and are not completed eligible submissions.",
            "Use the result to compare evidence-building choices, not as a promised probability.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iterations", type=int, default=20_000)
    parser.add_argument("--seed", type=int, default=20_260_728)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = build_report(iterations=args.iterations, seed=args.seed)
    rendered = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")


if __name__ == "__main__":
    main()
