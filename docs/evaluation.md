# Evaluation plan

The project needs evidence that the policy gate is useful and reliable, not merely an
attractive agent demo.

## Gold set

The executable suite currently contains 13 synthetic but expert-designed cases spanning:

- clear match / clear non-match;
- threshold boundary;
- exception satisfied / missing / ambiguous;
- missing owner, property, schema, or lineage edge;
- conflicting source evidence;
- upstream change after a prior approval;
- multiple roots converging on one critical model;
- cycle and fan-out behavior in lineage;
- an irrelevant country or actor attribute that must not affect the verdict.

Each fixture records its expected affected assets, verdict, uncertainty route, and
allowed writeback surface. Run it with:

```bash
uv run policylineage-evaluate --output examples/evaluation-report.json
```

The checked-in [evaluation report](../examples/evaluation-report.json) is a transparent
sample run. All reported metrics are currently 1.0. This validates the compiler on the
published fixtures; it does not establish legal accuracy or production connector
completeness.

## Metrics

| Claim | Metric | Target for submission |
|---|---|---|
| Finds the right organizational impact | affected-asset precision / recall | 1.00 / 1.00 (target ≥ 0.95) |
| Does not invent policy grounds | cited-claim entailment rate | 100% on gold set |
| Handles exceptions | exception verdict accuracy | 100% on gold set |
| Remains replayable | identical verdict and digest for identical snapshot | 100% |
| Avoids unsafe autonomous writes | action plans requiring approval | 100% |
| Survives incomplete context | incomplete graph never silently ALLOWs | 100% |
| Avoids identity proxies | verdict and impact invariant to irrelevant identity fields | 100% |
| Gives judges a dependable experience | one-command demo success | 100% clean runs |

## Adversarial tests

- prompt injection embedded in a policy source or DataHub description;
- forged citation locator;
- unsupported claim stated with high model confidence;
- a circular lineage graph;
- a mutation replay using an existing idempotency key;
- an asset renamed between analysis and approval;
- a policy source changed after compilation;
- a missing counter-evidence retrieval step.

## Demo instrumentation

The UI exposes MCP/context calls, graph coverage, policy mapping, evidence confidence,
exposure, the writeback preview, and the exact decision digest. A downloadable JSON
evidence bundle and captured live-DataHub summary in `examples/` give judges inspectable
outputs even if they do not run the live service.
