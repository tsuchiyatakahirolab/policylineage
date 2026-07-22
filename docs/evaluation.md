# Evaluation plan

The project needs evidence that the policy gate is useful and reliable, not merely an
attractive agent demo.

## Gold set

The executable suite currently contains 14 synthetic, expert-designed regression cases
spanning exactly:

- clear match / clear non-match;
- exception satisfied, missing, and absent from the policy source;
- a missing owner and a missing lineage edge;
- an effective-date boundary;
- multiple roots converging on one critical model;
- cycle and fan-out behavior in lineage;
- an irrelevant country or actor attribute that must not affect the verdict.

Each fixture records its expected affected assets and verdict. The suite also checks
replay stability, incomplete-context routing, exact-set identity invariance, and whether
mutating a planned write invalidates the approval bundle. Run it with:

```bash
uv run policylineage-evaluate --output examples/evaluation-report.json
```

The checked-in [evaluation report](../examples/evaluation-report.json) is a transparent
sample run. All reported metrics are currently 1.0. This validates the compiler on the
published fixtures; it does not establish legal accuracy or production connector
completeness.

The displayed evidence and impact numbers are deterministic heuristic indexes. Their
formulae are code-visible and regression-tested, but they are not calibrated
probabilities, loss estimates, or legal-risk measurements.

## Metrics

| Claim | Metric | Target for submission |
|---|---|---|
| Finds the right organizational impact | affected-asset precision / recall | 1.00 / 1.00 (target ≥ 0.95) |
| Handles exceptions | exception verdict accuracy | 100% on gold set |
| Remains replayable | identical verdict and digest for identical snapshot | 100% |
| Avoids unsafe autonomous writes | approval flags plus mutation-invalidates-digest check | 100% |
| Survives incomplete context | incomplete graph never silently ALLOWs | 100% |
| Avoids identity proxies | verdict and impact invariant to irrelevant identity fields | 100% |
| Gives judges a dependable experience | one-command demo success | 100% clean runs |

## Separately executable adversarial tests

- prompt injection embedded in a policy source or DataHub description;
- a circular lineage graph;
- a mutation replay using an existing idempotency key;
- a policy or catalog change between analysis and approval;
- a writeback-plan mutation after approval;
- root-search truncation, lineage-page truncation, a descendant beyond the configured
  horizon, and unresolved entity details.

These checks live in `tests/` and are not mislabeled as members of the 14-case gold set.

## Demo instrumentation

The UI exposes MCP/context calls, graph coverage, policy mapping, evidence confidence,
exposure, the writeback preview, and the exact decision digest. A downloadable JSON
evidence bundle and captured live-DataHub summary in `examples/` give judges inspectable
outputs even if they do not run the live service.
