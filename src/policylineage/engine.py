from __future__ import annotations

from collections import defaultdict, deque
from datetime import UTC, date, datetime
from typing import Any

from policylineage.domain import (
    Asset,
    CatalogSnapshot,
    DecisionBundle,
    DecisionStatus,
    EvidenceItem,
    EvidencePolarity,
    ExposurePath,
    Finding,
    PolicyPredicate,
    PolicyRule,
    WritebackAction,
)

STATUS_WEIGHT = {
    DecisionStatus.ALLOW: 0,
    DecisionStatus.REVIEW: 1,
    DecisionStatus.BLOCK: 2,
}
DECISION_CONTRACT_VERSION = "policylineage.decision.v2"


class PolicyCompiler:
    """Deterministic policy-to-lineage compiler.

    Language models may propose PolicyRule objects, but this class owns the final,
    repeatable decision. This boundary makes every verdict testable and auditable.
    """

    def compile(
        self,
        *,
        rules: list[PolicyRule],
        evidence: list[EvidenceItem],
        catalog: CatalogSnapshot,
        as_of: date | None = None,
    ) -> DecisionBundle:
        decision_date = as_of or catalog.observed_at.date()
        findings = self._evaluate_rules(rules, catalog, as_of=decision_date)
        exposures = self._trace_exposure(findings, catalog)
        affected_urns = {item.affected_urn for item in exposures}
        affected_assets = [asset for asset in catalog.assets if asset.urn in affected_urns]
        status = max(
            (finding.status for finding in findings),
            key=lambda item: STATUS_WEIGHT[item],
            default=DecisionStatus.ALLOW,
        )
        if not catalog.complete and status == DecisionStatus.ALLOW:
            status = DecisionStatus.REVIEW
        relevant_ids = {evidence_id for rule in rules for evidence_id in rule.evidence_ids}
        relevant_evidence = [item for item in evidence if item.id in relevant_ids]
        supporting = [
            item for item in relevant_evidence if item.polarity == EvidencePolarity.SUPPORTS
        ]
        challenging = [
            item for item in relevant_evidence if item.polarity == EvidencePolarity.CHALLENGES
        ]
        confidence = self._evidence_confidence(supporting, challenging)
        exposure_score = self._exposure_score(affected_assets, exposures, status)
        context_payload = {
            "as_of": decision_date,
            "rules": rules,
            "evidence": [
                item.model_dump(mode="json", exclude={"retrieved_at"}) for item in relevant_evidence
            ],
            "catalog": catalog.model_dump(mode="json", exclude={"observed_at", "context_calls"}),
        }
        context_digest = DecisionBundle.digest_payload(context_payload)
        decision_id = f"pl-{context_digest.removeprefix('sha256:')[:12]}"
        generated_at = datetime.now(UTC)
        writeback = self._writeback_plan(
            decision_id=decision_id,
            status=status,
            confidence=confidence,
            affected_assets=affected_assets,
        )
        policy_title = rules[0].title if rules else "No applicable policy"
        bundle_fields = {
            "contract_version": DECISION_CONTRACT_VERSION,
            "context_digest": context_digest,
            "id": decision_id,
            "status": status,
            "generated_at": generated_at,
            "policy_title": policy_title,
            "findings": findings,
            "exposures": exposures,
            "affected_assets": affected_assets,
            "supporting_evidence": supporting,
            "challenging_evidence": challenging,
            "evidence_confidence": confidence,
            "exposure_score": exposure_score,
            "graph_complete": catalog.complete,
            "graph_warnings": catalog.warnings,
            "writeback_plan": writeback,
        }
        unsigned = DecisionBundle(**bundle_fields, digest="sha256:pending")
        return unsigned.model_copy(
            update={"digest": DecisionBundle.digest_payload(unsigned.approval_payload())}
        )

    def _evaluate_rules(
        self,
        rules: list[PolicyRule],
        catalog: CatalogSnapshot,
        *,
        as_of: date,
    ) -> list[Finding]:
        findings: list[Finding] = []
        for rule in rules:
            for asset in catalog.assets:
                matched = [
                    self._predicate_label(predicate)
                    for predicate in rule.predicates
                    if self._matches(asset, predicate)
                ]
                if len(matched) != len(rule.predicates):
                    continue
                reachable = self._reachable_assets(asset.urn, catalog)
                path_matches = [
                    candidate
                    for candidate in reachable
                    if all(
                        self._matches(candidate, predicate) for predicate in rule.path_predicates
                    )
                ]
                if rule.path_predicates and not path_matches:
                    continue
                matched.extend(
                    f"reachable.{self._predicate_label(predicate)}"
                    for predicate in rule.path_predicates
                )
                exception_matches = [
                    predicate for predicate in rule.exceptions if self._matches(asset, predicate)
                ]
                exception_state = "none"
                status = rule.action
                rationale = rule.rationale
                if rule.effective_on > as_of:
                    exception_state = "not_yet_effective"
                    status = DecisionStatus.REVIEW
                    rationale = (
                        f"Rule becomes effective on {rule.effective_on.isoformat()}; "
                        f"decision date is {as_of.isoformat()}. Re-evaluate before activation."
                    )
                elif rule.exceptions:
                    if len(exception_matches) == len(rule.exceptions):
                        exception_state = "satisfied"
                        status = DecisionStatus.REVIEW
                    else:
                        exception_state = "not_satisfied"
                findings.append(
                    Finding(
                        rule_id=rule.id,
                        root_urn=asset.urn,
                        status=status,
                        matched_predicates=matched,
                        exception_state=exception_state,
                        rationale=rationale,
                    )
                )
        return findings

    @staticmethod
    def _reachable_assets(root_urn: str, catalog: CatalogSnapshot) -> list[Asset]:
        assets = {asset.urn: asset for asset in catalog.assets}
        downstream: dict[str, list[str]] = defaultdict(list)
        for edge in catalog.edges:
            downstream[edge.upstream].append(edge.downstream)
        queue = deque([root_urn])
        seen: set[str] = set()
        result: list[Asset] = []
        while queue:
            current = queue.popleft()
            if current in seen:
                continue
            seen.add(current)
            if current in assets:
                result.append(assets[current])
            queue.extend(downstream[current])
        return result

    def _matches(self, asset: Asset, predicate: PolicyPredicate) -> bool:
        value = self._asset_value(asset, predicate.property)
        expected = predicate.value
        if predicate.operator == "exists":
            return (value is not None) is bool(expected)
        if predicate.operator == "eq":
            return value == expected
        if predicate.operator == "in":
            return value in expected if isinstance(expected, list) else False
        if predicate.operator == "contains":
            return expected in value if isinstance(value, (str, list)) else False
        return False

    @staticmethod
    def _asset_value(asset: Asset, property_name: str) -> Any:
        if property_name == "tags":
            return asset.tags
        if property_name == "owners":
            return asset.owners
        if property_name in {"urn", "name", "kind", "platform"}:
            return getattr(asset, property_name)
        return asset.properties.get(property_name)

    @staticmethod
    def _predicate_label(predicate: PolicyPredicate) -> str:
        return f"{predicate.property} {predicate.operator} {predicate.value}"

    def _trace_exposure(
        self, findings: list[Finding], catalog: CatalogSnapshot
    ) -> list[ExposurePath]:
        downstream: dict[str, list[str]] = defaultdict(list)
        for edge in catalog.edges:
            downstream[edge.upstream].append(edge.downstream)

        result: list[ExposurePath] = []
        seen_pairs: set[tuple[str, str]] = set()
        for finding in findings:
            queue = deque([(finding.root_urn, [finding.root_urn])])
            while queue:
                current, path = queue.popleft()
                pair = (finding.root_urn, current)
                if pair in seen_pairs:
                    continue
                seen_pairs.add(pair)
                result.append(
                    ExposurePath(
                        root_urn=finding.root_urn,
                        affected_urn=current,
                        path=path,
                        hops=len(path) - 1,
                    )
                )
                for child in downstream[current]:
                    if child not in path:
                        queue.append((child, [*path, child]))
        return result

    @staticmethod
    def _evidence_confidence(
        supporting: list[EvidenceItem], challenging: list[EvidenceItem]
    ) -> float:
        if not supporting and not challenging:
            return 0.0
        support = sum(item.confidence for item in supporting)
        challenge = sum(item.confidence for item in challenging)
        coverage = min(1.0, (len(supporting) + len(challenging)) / 3)
        balance_bonus = 0.08 if supporting and challenging else 0
        score = (support + 0.45 * challenge) / max(1, len(supporting) + len(challenging))
        return round(min(1.0, score * (0.72 + 0.28 * coverage) + balance_bonus), 2)

    @staticmethod
    def _exposure_score(
        assets: list[Asset], exposures: list[ExposurePath], status: DecisionStatus
    ) -> float:
        if not assets:
            return 0.0
        critical = sum(1 for asset in assets if asset.properties.get("criticality") == "tier_1")
        external = sum(1 for asset in assets if asset.properties.get("external_access") is True)
        max_hops = max((exposure.hops for exposure in exposures), default=0)
        status_base = {
            DecisionStatus.ALLOW: 5,
            DecisionStatus.REVIEW: 30,
            DecisionStatus.BLOCK: 55,
        }[status]
        score = status_base + len(assets) * 4 + critical * 5 + external * 8 + max_hops * 2
        return float(min(100, score))

    @staticmethod
    def _writeback_plan(
        *,
        decision_id: str,
        status: DecisionStatus,
        confidence: float,
        affected_assets: list[Asset],
    ) -> list[WritebackAction]:
        entity_urns = [asset.urn for asset in affected_assets]
        actions: list[WritebackAction] = []
        if entity_urns:
            actions.extend(
                [
                    WritebackAction(
                        tool="add_tags",
                        payload={
                            "tag_urns": [f"urn:li:tag:PolicyLineage.{status.value}"],
                            "entity_urns": entity_urns,
                        },
                    ),
                    WritebackAction(
                        tool="add_structured_properties",
                        payload={
                            "property_values": {
                                "urn:li:structuredProperty:policylineage.decisionId": [decision_id],
                                "urn:li:structuredProperty:policylineage.status": [status.value],
                                "urn:li:structuredProperty:policylineage.evidenceConfidence": [
                                    confidence
                                ],
                            },
                            "entity_urns": entity_urns,
                        },
                    ),
                ]
            )
        actions.append(
            WritebackAction(
                tool="save_document",
                payload={
                    "document_type": "Decision",
                    "title": f"PolicyLineage decision {decision_id}",
                    "content": (
                        f"# PolicyLineage decision {decision_id}\n\n"
                        f"**Status:** {status.value}\n\n"
                        f"**Evidence confidence:** {confidence:.0%}\n\n"
                        "This record was prepared by PolicyLineage and approved before writeback."
                    ),
                    "topics": ["PolicyLineage", status.value, "Policy impact"],
                    "related_assets": entity_urns,
                },
            )
        )
        return actions
