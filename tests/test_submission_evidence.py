import json
from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_judge_evidence_index_points_to_public_or_existing_proof() -> None:
    index = json.loads(
        (ROOT / "examples" / "judge-evidence-index.json").read_text(encoding="utf-8")
    )

    assert index["external_endorsements_required"] is False
    assert set(index["criteria"]) == {
        "use_of_datahub",
        "technical_execution",
        "originality",
        "real_world_usefulness",
        "submission_quality",
    }

    for criterion in index["criteria"].values():
        assert criterion["claim"]
        assert criterion["proof"]
        for proof in criterion["proof"]:
            if proof.startswith("https://"):
                continue
            path = ROOT / proof.rstrip("/")
            assert path.exists(), f"Missing criterion proof: {proof}"


def test_judge_guide_preserves_product_boundaries() -> None:
    guide = (ROOT / "docs" / "judge-guide.md").read_text(encoding="utf-8")

    assert "probabilistic extraction proposes typed rules" in guide
    assert "The verdict is deterministic" in guide
    assert "Impact priority" in guide
    assert "Evidence coverage" in guide
    assert "No testimonial or legal-accuracy" in guide
    assert "Its status is reported as open" in guide
    assert "not merged" in guide
