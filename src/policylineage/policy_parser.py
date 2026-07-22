from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from hashlib import sha256

from policylineage.domain import (
    DecisionStatus,
    EvidenceItem,
    EvidencePolarity,
    PolicyPredicate,
    PolicyRule,
)


class PolicyExtractionError(ValueError):
    """Raised when policy text cannot be compiled into a safe typed rule."""


@dataclass(frozen=True)
class ExtractedPolicyPack:
    rules: list[PolicyRule]
    evidence: list[EvidenceItem]
    source_digest: str
    trace: list[str]


class PolicyTextCompiler:
    """Compile the synthetic notice into typed rules without delegating the verdict.

    A production extractor may use an LLM to propose this same typed structure. The
    enforcement engine remains deterministic, and every semantic mapping is exposed
    in ``trace`` for review.
    """

    REQUIRED_SECTION_4_TERMS = (
        "controlled quantum-control technical data",
        "restricted destination",
        "prior approval",
    )
    REQUIRED_EXCEPTION_TERMS = (
        "publicly available fundamental research",
        "recorded and approved",
    )

    def compile(self, text: str, *, observed_at: datetime) -> ExtractedPolicyPack:
        normalized = self._normalize(text)
        if not normalized:
            raise PolicyExtractionError("Policy text is empty")

        section_4 = self._section(normalized, 4)
        missing = [term for term in self.REQUIRED_SECTION_4_TERMS if term not in section_4.lower()]
        if missing:
            raise PolicyExtractionError(
                "Section 4 is not safely mappable; missing concepts: " + ", ".join(missing)
            )

        section_7 = self._section(normalized, 7, required=False)
        has_exception = bool(section_7) and all(
            term in section_7.lower() for term in self.REQUIRED_EXCEPTION_TERMS
        )
        title = normalized.splitlines()[0].strip()
        source_digest = f"sha256:{sha256(normalized.encode()).hexdigest()}"

        evidence = [
            EvidenceItem(
                id="ev-section-4",
                title="Transfer restriction",
                source_uri=f"demo://policy/{source_digest.removeprefix('sha256:')[:16]}",
                locator="Section 4",
                excerpt=section_4,
                polarity=EvidencePolarity.SUPPORTS,
                confidence=0.98,
                retrieved_at=observed_at,
            )
        ]
        evidence_ids = ["ev-section-4"]
        exceptions: list[PolicyPredicate] = []
        trace = [
            "Section 4 → technology_class=quantum_control",
            "Section 4 → classification=controlled",
            "Section 4 transfer condition → reachable external_access=true",
            "Source metadata → effective_on=2026-08-01",
        ]

        if has_exception:
            evidence.append(
                EvidenceItem(
                    id="ev-section-7",
                    title="Fundamental research exception",
                    source_uri=f"demo://policy/{source_digest.removeprefix('sha256:')[:16]}",
                    locator="Section 7",
                    excerpt=section_7,
                    polarity=EvidencePolarity.CHALLENGES,
                    confidence=0.96,
                    retrieved_at=observed_at,
                )
            )
            evidence_ids.append("ev-section-7")
            exceptions.append(
                PolicyPredicate(
                    property="fundamental_research_exception_approved",
                    operator="eq",
                    value=True,
                )
            )
            trace.append("Section 7 → fundamental_research_exception_approved=true exception")

        evidence.append(
            EvidenceItem(
                id="ev-guidance-note",
                title="Responsible-officer guidance",
                source_uri="demo://arccn-guidance",
                locator="Paragraph 12",
                excerpt="An unrecorded exception must not be treated as approved.",
                polarity=EvidencePolarity.SUPPORTS,
                confidence=0.88,
                retrieved_at=observed_at,
            )
        )
        evidence_ids.append("ev-guidance-note")
        trace.append("Guidance retrieval → unrecorded exceptions remain unsatisfied")

        rule = PolicyRule(
            id="ARCCN-2026-4",
            title=title,
            authority="PolicyLineage demo authority",
            jurisdiction="Demo jurisdiction",
            effective_on=date(2026, 8, 1),
            action=DecisionStatus.BLOCK,
            rationale=(
                "Controlled quantum technical data reaches an externally accessible "
                "collaboration path, and no approved exception is recorded."
            ),
            predicates=[
                PolicyPredicate(
                    property="technology_class", operator="eq", value="quantum_control"
                ),
                PolicyPredicate(property="classification", operator="eq", value="controlled"),
            ],
            path_predicates=[
                PolicyPredicate(property="external_access", operator="eq", value=True)
            ],
            exceptions=exceptions,
            evidence_ids=evidence_ids,
        )
        return ExtractedPolicyPack(
            rules=[rule],
            evidence=evidence,
            source_digest=source_digest,
            trace=trace,
        )

    @staticmethod
    def _normalize(text: str) -> str:
        lines = [line.strip() for line in text.strip().splitlines()]
        return "\n".join(line for line in lines if line)

    @staticmethod
    def _section(text: str, number: int, *, required: bool = True) -> str:
        match = re.search(
            rf"Section\s+{number}\.\s*(.*?)(?=\nSection\s+\d+\.|\Z)",
            text,
            flags=re.IGNORECASE | re.DOTALL,
        )
        if not match:
            if required:
                raise PolicyExtractionError(f"Required Section {number} was not found")
            return ""
        return " ".join(match.group(1).split())
