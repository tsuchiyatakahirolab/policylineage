from __future__ import annotations

import json
from datetime import UTC, date, datetime
from enum import StrEnum
from hashlib import sha256
from typing import Any

from pydantic import BaseModel, Field, model_validator


class DecisionStatus(StrEnum):
    ALLOW = "ALLOW"
    REVIEW = "REVIEW"
    BLOCK = "BLOCK"


class EvidencePolarity(StrEnum):
    SUPPORTS = "SUPPORTS"
    CHALLENGES = "CHALLENGES"


class EvidenceItem(BaseModel):
    id: str
    title: str
    source_uri: str
    locator: str
    excerpt: str
    polarity: EvidencePolarity
    confidence: float = Field(ge=0, le=1)
    retrieved_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class PolicyPredicate(BaseModel):
    property: str
    operator: str = Field(pattern="^(eq|in|contains|exists)$")
    value: str | list[str] | bool


class PolicyRule(BaseModel):
    id: str
    title: str
    authority: str
    jurisdiction: str
    effective_on: date
    action: DecisionStatus
    rationale: str
    predicates: list[PolicyPredicate]
    path_predicates: list[PolicyPredicate] = Field(default_factory=list)
    exceptions: list[PolicyPredicate] = Field(default_factory=list)
    evidence_ids: list[str]


class Asset(BaseModel):
    urn: str
    name: str
    kind: str
    platform: str
    owners: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    properties: dict[str, Any] = Field(default_factory=dict)


class LineageEdge(BaseModel):
    upstream: str
    downstream: str
    transformation: str | None = None


class CatalogSnapshot(BaseModel):
    assets: list[Asset]
    edges: list[LineageEdge]
    source: str = "demo"
    collection_scope: dict[str, Any] = Field(default_factory=dict)
    complete: bool = True
    warnings: list[str] = Field(default_factory=list)
    observed_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    context_calls: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def edges_reference_known_assets(self) -> CatalogSnapshot:
        urns = {asset.urn for asset in self.assets}
        missing = {
            urn
            for edge in self.edges
            for urn in (edge.upstream, edge.downstream)
            if urn not in urns
        }
        if missing:
            raise ValueError(f"Lineage references unknown assets: {sorted(missing)}")
        return self


class ExposurePath(BaseModel):
    root_urn: str
    affected_urn: str
    path: list[str]
    hops: int = Field(ge=0)


class Finding(BaseModel):
    rule_id: str
    root_urn: str
    status: DecisionStatus
    matched_predicates: list[str]
    exception_state: str
    rationale: str


class WritebackAction(BaseModel):
    tool: str
    entity_urn: str | None = None
    payload: dict[str, Any]
    requires_approval: bool = True


class DecisionBundle(BaseModel):
    contract_version: str
    context_digest: str
    id: str
    status: DecisionStatus
    generated_at: datetime
    policy_title: str
    findings: list[Finding]
    exposures: list[ExposurePath]
    affected_assets: list[Asset]
    supporting_evidence: list[EvidenceItem]
    challenging_evidence: list[EvidenceItem]
    evidence_confidence: float = Field(ge=0, le=1)
    exposure_score: float = Field(ge=0, le=100)
    graph_complete: bool
    graph_warnings: list[str]
    writeback_plan: list[WritebackAction]
    digest: str

    @classmethod
    def digest_payload(cls, payload: dict[str, Any]) -> str:
        canonical = json.dumps(
            _canonical_value(payload),
            sort_keys=True,
            separators=(",", ":"),
            default=str,
        )
        return f"sha256:{sha256(canonical.encode()).hexdigest()}"

    def approval_payload(self) -> dict[str, Any]:
        """Return every immutable field covered by responsible-officer approval."""

        return self.model_dump(
            mode="json",
            exclude={
                "digest": True,
                "generated_at": True,
                "supporting_evidence": {"__all__": {"retrieved_at"}},
                "challenging_evidence": {"__all__": {"retrieved_at"}},
            },
        )

    def has_valid_integrity(self) -> bool:
        return self.digest == self.digest_payload(self.approval_payload())


def _canonical_value(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, dict):
        return {str(key): _canonical_value(child) for key, child in value.items()}
    if isinstance(value, (list, tuple)):
        return [_canonical_value(child) for child in value]
    return value
