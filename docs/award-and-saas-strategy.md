# PolicyLineage Award and SaaS Strategy

**Decision date:** 28 July 2026

**Decision owner:** Tsuchiya Lab

**Primary audience:** product, research, and hackathon stakeholders

## Executive Summary

PolicyLineage should remain the flagship submission. Its strongest, defensible position is
not “AI reads regulations,” but **a regulatory compiler that binds explicit policy conditions
to an organization's live DataHub graph and produces approval-gated, replayable decisions**.
That position uses DataHub as essential infrastructure rather than as a decorative data source.

The reproducible scenario model estimates a **49.1% conditional probability of any award in
the current evidence state**: 7.9% Grand Prize, 24.0% category prize, and 17.2% Honourable
Mention. These are model outputs, not calibrated forecasts. The model estimates a **69.1%
conditional probability of any award in the optimized non-endorsement evidence state**:
17.5% Grand Prize, 32.4% category prize, and 19.1% Honourable Mention. Because the completed
submission count, competitor quality, category mix, and judge preferences are unobserved,
the decision-safe reporting ranges are wider: **35–60% now** and **55–75% after the remaining
submission-proof plan is completed**.

The highest-leverage move is not another broad AI feature. It is proof of operational value:

1. keep the current Decision Registry and Control Plane behavior tested and judge-visible;
2. synchronize every Devpost statement with the current repository and captured outputs;
3. refresh the clean-room DataHub MCP rehearsal from the final submission commit;
4. get the upstream `auditable-data-change` skill reviewed or document its current validated
   contribution state accurately; and
5. make failure handling and the criterion-by-criterion proof path visible without relying
   on endorsements.

## What the probability means

The model starts from a 2,055-participant snapshot on 28 July 2026, samples a 5–20%
completion rate, applies
an 88% eligibility/viability assumption, and produces a median of 222 eligible submissions
(10th–90th percentile: 149–298). Devpost reports a much broader 5–33% registration-to-project
conversion range across its public hackathons, so the narrower range is an explicit modeling
choice for this technical event—not an observed event conversion rate.

The simulator applies the published award order: one Grand Prize, four category prizes, then
two Honourable Mentions. It models hidden competitor strength with a three-component score
mixture and models PolicyLineage's judge score with a 0.42-point standard deviation. Run the
exact analysis with:

```bash
uv run policylineage-award-model --output examples/award-probability.json
```

The full inputs and limitations are committed in
[`examples/award-probability.json`](../examples/award-probability.json). The simulator is in
[`src/policylineage/award_probability.py`](../src/policylineage/award_probability.py), and its
reproducibility and scenario ordering are tested.

| Conditional outcome | Current evidence | Optimized evidence |
|---|---:|---:|
| Grand Prize | 7.9% | 17.5% |
| Agents That Do Real Work category | 24.0% | 32.4% |
| Honourable Mention | 17.2% | 19.1% |
| Any award | 49.1% | 69.1% |
| Median modeled rank | 7 | 4 |
| 90th-percentile modeled rank | 19 | 13 |

## Judge score diagnosis

The five official criteria carry equal weight. The table is an internal scoring hypothesis,
not a claim about future judges.

| Criterion | Current | Optimized | Evidence that moves the score |
|---|---:|---:|---|
| Use of DataHub | 9.2 | 9.4 | official MCP, multi-hop lineage, typed properties, writeback, final-commit rehearsal |
| Technical Execution | 9.1 | 9.3 | deterministic compiler, stale-context rejection, idempotency, PostgreSQL Control Plane |
| Originality | 8.8 | 9.0 | policy graph + organization graph + immutable decision graph |
| Real-World Usefulness | 7.5 | 7.8 | concrete owner/action workflow, revalidation queue, explicit deployment boundary |
| Submission Quality | 8.7 | 9.0 | one audited video, cinematic live surface, Judge Guide, synchronized Devpost copy |
| Equal-weight mean | 8.66 | 8.90 | OSS contribution remains a separate bonus signal |

The current weakness is deliberately scored as usefulness, not engineering. Synthetic data is
the right public-demo safety choice, but it cannot by itself prove buying urgency or workflow
fit. The optimized hackathon case does not assume testimonials or design-partner reviews; it
improves only evidence already under the entrant's control. Customer discovery remains a
post-hackathon SaaS activity and is not represented as an entry requirement.

## Product decision: PolicyLineage Control Plane

The post-hackathon product should be a focused control plane installed beside DataHub, not a
second catalog and not a legal chatbot.

**Initial job to be done:** When an export-control, data-use, collaboration, or AI-governance
condition changes, show the accountable owner exactly which governed data and AI assets are
exposed, why the deterministic gate reached its verdict, what action is proposed, and which
approved record superseded the prior decision.

**Beachhead customer:** a regulated data or AI platform team in a deep-tech company, research
institution, or university-industry program already operating DataHub or evaluating it.

**Economic buyer:** Head of Data Governance, Chief Data Officer, or research-security leader.
The daily champion is the data/AI platform lead; compliance and research administration are
co-approvers. This dual workflow is a founder advantage because Tsuchiya Lab can speak both the
policy-evidence language and the data-platform language.

### Product layers

| Layer | Open-source core | Paid control plane |
|---|---|---|
| Policy packs | typed contract and one audited synthetic pack | curated/versioned domain packs and expert workflow |
| Organization context | DataHub MCP collector and fixtures | managed connectors, tenant isolation, refresh orchestration |
| Decisions | deterministic compiler and SQLite registry | PostgreSQL event ledger, retention, search, reporting |
| Governance | digest-bound preview and approval | SSO/RBAC, separation of duties, policy-based approval routing |
| Revalidation | stale-context rejection and supersession | continuous triggers, SLA queues, webhook/incident integrations |
| Evidence | JSON bundles and evaluation fixtures | evidence workspace, exports, review assignments, audit APIs |

The Apache-2.0 engine remains the adoption surface. Revenue comes from managed operation,
enterprise identity and controls, continuous revalidation, curated policy-pack workflows, and
support—not by hiding the deterministic verdict logic.

## Pricing hypotheses to validate

These prices are interview hypotheses, not market facts:

- **Team:** $1,500–$3,000 per month for one workspace, core registry, scheduled revalidation,
  and standard support.
- **Enterprise:** $36,000–$120,000 annual contract value for multiple workspaces, SSO/RBAC,
  approval policy, retention, private deployment, and support SLA.
- **Expert implementation or policy pack:** $15,000–$50,000 scoped engagement, with a clear
  boundary between product configuration and legal advice.

Do not publish a top-down TAM before interviews establish buyer, budget owner, and deployment
pattern. A useful first ecosystem scenario is 300–800 organizations at $24,000–$60,000 ARR,
or $7.2M–$48M in potential annual contract value. It is a multiplication of assumptions, not
a market forecast.

## KPI contract

### Primary outcomes

1. **Verified decisions reaching an accountable outcome per active workspace per week**

   Count of unique decision digests that reach approved, rejected, or explicitly remediated
   status during seven days, divided by workspaces with at least one compiled decision.
2. **Median time from observed policy/context change to accountable decision**

   Median duration from the first immutable change observation to approval, rejection, or
   documented remediation. Paused time awaiting missing source authority remains visible.

### Drivers

- policy packs activated per workspace;
- percent of affected assets assigned to an owner;
- percent of proposed decisions resolved within the agreed SLA;
- revalidation coverage over active decision digests; and
- design-partner workflows repeated without founder intervention.

### Guardrails

- **False-ALLOW escape rate:** later-invalidated ALLOW outcomes divided by all ALLOW outcomes;
- **stale approval rejection rate:** rejected stale approvals divided by approval attempts;
- **duplicate mutation rate:** repeated external mutations for one digest, target, and action;
- **unattributed mutation count:** must remain zero; and
- evidence confidence and exposure score must remain separately stored and displayed.

Provisional pilot targets are zero unattributed or duplicate material mutations, 100%
revalidation coverage for active decisions, and a measurable reduction in median accountable
decision time versus the customer's documented manual baseline. A numerical speed target must
wait until that baseline exists.

## Delivery roadmap

### Before the 10 August submission deadline

- keep the audited YouTube demo as the sole PolicyLineage video;
- keep the tested Decision Registry and Control Plane synchronized across public surfaces;
- refresh the green live DataHub rehearsal and full automated suite from the final commit;
- request focused upstream review for the DataHub skill without overstating merge status;
- publish the criterion-by-criterion Judge Guide and evidence index; and
- update Devpost only with behaviors linked to tests or captured sample output.

### First 30 days after submission

- conduct 12 problem interviews across data governance, research security, and AI platforms;
- recruit two design partners and measure the current policy-to-decision workflow;
- define the first paid policy-pack boundary and explicit non-legal-advice controls; and
- instrument the primary outcomes and guardrails.

### Days 31–60

- migrate the registry abstraction to PostgreSQL with workspace isolation;
- add OIDC/SSO, roles, approval separation, signed webhooks, and retention controls;
- add continuous revalidation triggers from DataHub metadata change events; and
- ship searchable decision timelines and exportable audit packets.

### Days 61–90

- convert at least one design partner into a paid pilot;
- validate one repeatable deployment and one repeatable policy-pack workflow;
- publish a source-permitted case study with baseline and outcome; and
- decide whether the next vertical is AI training-data governance or cross-border research data.

## Key risks and kill criteria

- **Legal-authority risk:** PolicyLineage must remain decision support. If buyers require the
  product to issue legal conclusions without expert review, decline that product shape.
- **Services trap:** If each policy pack requires unbounded founder analysis, narrow the pack or
  price it as expert work rather than disguising it as software margin.
- **Catalog overlap:** DataHub already owns context, lineage, and governance primitives. Any
  feature that merely reproduces them should be removed.
- **Adoption friction:** If customers will not connect production metadata, provide an isolated
  metadata export path, but do not weaken authentication or approval controls.
- **Demand gate:** Pause broad platform work if 12 interviews yield fewer than three urgent,
  budget-attached workflows or no design partner supplies a measurable baseline.

## Sources and caveats

- [Official hackathon overview and judging criteria](https://datahub.devpost.com/)
- [Official hackathon rules](https://datahub.devpost.com/rules)
- [Devpost public-hackathon conversion range](https://info.devpost.com/product/public-hackathons)
- [DataHub context management and provenance](https://datahub.com/blog/context-management/)
- [DataHub context-layer components](https://datahub.com/blog/context-layer-components/)
- [DataHub compliance lineage](https://datahub.com/blog/data-lineage-for-compliance/)
- [Takahiro Tsuchiya research profile](https://tsuchiyatakahiro.com/)
- [Tsuchiya Lab product profile](https://tsuchiyalab.com/)

Participant counts are time-sensitive snapshots and are not completed submissions. The
submission gallery is not public at the decision date. The model is intentionally transparent
but not statistically calibrated against historical DataHub hackathons. Pricing, ecosystem
sizing, and KPI targets are hypotheses to test with buyers, not validated commercial results.
