from __future__ import annotations

import argparse
import json
from pathlib import Path

from policylineage.api import _response
from policylineage.demo import (
    DEMO_POLICY_TEXT,
    demo_catalog,
    remediated_demo_catalog,
)
from policylineage.engine import PolicyCompiler
from policylineage.policy_parser import PolicyTextCompiler


def build_static_payloads() -> tuple[dict, dict]:
    compiler = PolicyCompiler()
    block_catalog = demo_catalog()
    extraction = PolicyTextCompiler().compile(
        DEMO_POLICY_TEXT, observed_at=block_catalog.observed_at
    )
    blocked = compiler.compile(
        rules=extraction.rules,
        evidence=extraction.evidence,
        catalog=block_catalog,
    )
    block_payload = _response(
        block_catalog,
        blocked,
        policy_text=DEMO_POLICY_TEXT,
        extraction=extraction,
    )

    allow_catalog = remediated_demo_catalog()
    allowed = compiler.compile(
        rules=extraction.rules,
        evidence=extraction.evidence,
        catalog=allow_catalog,
    )
    allow_payload = _response(
        allow_catalog,
        allowed,
        policy_text=DEMO_POLICY_TEXT,
        extraction=extraction,
    )
    allow_payload["revalidation"] = {
        "prior_decision_id": blocked.id,
        "prior_digest": blocked.digest,
        "prior_status": blocked.status,
        "superseded": True,
        "reason": "Controlled source replaced with approved public benchmark fixture",
        "status_transition": f"{blocked.status.value} → {allowed.status.value}",
    }
    return block_payload, allow_payload


def export_static_payloads(output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    for name, payload in zip(("block", "allow"), build_static_payloads(), strict=True):
        (output_dir / f"{name}.json").write_text(
            json.dumps(payload, indent=2, sort_keys=True, default=str) + "\n",
            encoding="utf-8",
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Export deterministic static demo bundles")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(__file__).parent / "static" / "fixtures",
    )
    args = parser.parse_args()
    export_static_payloads(args.output_dir)
    print(f"Exported static demo bundles to {args.output_dir}")


if __name__ == "__main__":
    main()
