# PolicyLineage Judge Guide

PolicyLineage is an evidence-first regulatory compiler for DataHub. This page is the
shortest path from the submission claims to independently inspectable proof.

## Judge it in 60 seconds

1. Open the [public rehearsal](https://tsuchiyatakahirolab.github.io/policylineage/)
   and press **Compile against DataHub**.
2. Confirm that the result keeps **Impact priority** separate from **Evidence coverage**,
   shows the affected multi-hop lineage path, and exposes both supporting evidence and
   the possible exception.
3. Press **Simulate approved public-data replacement and re-evaluate**. The new `ALLOW`
   bundle must supersede rather than overwrite the prior `BLOCK` bundle.
4. Inspect the checked-in
   [live DataHub evidence](../examples/live-datahub-evidence.json): the clean-room run
   resolved eight assets and seven edges through the official MCP server, executed three
   approved mutation tools, and verified the resulting tag and typed properties.

The public rehearsal is deterministic and credential-free. It cannot mutate a catalog.
The separate live workflow boots DataHub Core 1.6.0 and exercises the same decision and
writeback boundary through the official MCP server.

## Watch the complete proof

The [2:44 public demo](https://youtu.be/TLotmi5aCIM) shows the complete sequence:

```text
policy source
  -> typed restriction and exception
  -> DataHub MCP context and multi-hop lineage
  -> deterministic BLOCK
  -> exact writeback preview and approval digest
  -> remediation
  -> superseding ALLOW bundle
  -> clean-room live DataHub verification
```

## Evidence by judging criterion

### Use of DataHub

- Official MCP tools: `search`, `get_lineage`, and `get_entities` for context;
  `add_tags`, `add_structured_properties`, and `save_document` after approval.
- DataHub is the organization graph used by the verdict, not a presentation layer.
- Approved decisions return to DataHub so the next human or agent inherits the context.
- Proof: [live workflow](https://github.com/tsuchiyatakahirolab/policylineage/actions/workflows/live-datahub.yml),
  [captured output](../examples/live-datahub-evidence.json), and
  [integration code](../src/policylineage/integrations/datahub_mcp.py).

### Technical execution

- Deterministic rule and reachable-path evaluation with cycle-safe traversal.
- Incomplete lineage cannot silently produce `ALLOW`.
- Approval binds the complete ordered mutation plan and contract version.
- Pre-write revalidation rejects stale context with zero mutations.
- Workspace isolation, four least-privilege roles, hashed and revocable API keys,
  PostgreSQL persistence, attributable audit events, and a durable revalidation queue.
- Proof: [public CI](https://github.com/tsuchiyatakahirolab/policylineage/actions/workflows/ci.yml),
  [evaluation report](../examples/evaluation-report.json), and
  [Control Plane contract](control-plane.md).

### Originality

PolicyLineage does not rebuild DataHub search or lineage. It composes three graphs into a
new product unit: policy conditions and exceptions, DataHub organization dependencies,
and immutable decision/approval/supersession evidence. The verdict is deterministic even
when probabilistic extraction proposes typed rules.

### Real-world usefulness

The demonstrated job is concrete: when a policy condition changes, identify the exact
data and AI assets and owners that are exposed, explain why, prepare governed actions,
and retain the decision for revalidation. Public policy and organization data are
synthetic by design; the live DataHub execution is real. No testimonial or legal-accuracy
claim is used as a substitute for product evidence.

### Submission quality

- [Live zero-secret rehearsal](https://tsuchiyatakahirolab.github.io/policylineage/)
- [Public Apache-2.0 repository](https://github.com/tsuchiyatakahirolab/policylineage)
- [Under-three-minute demonstration](https://youtu.be/TLotmi5aCIM)
- [Stable sample outputs](../examples/)
- One-command local run: `uv sync --all-extras && uv run policylineage`

## Open-source bonus

The reusable
[`auditable-data-change` skill](../oss/datahub-skills/skills/auditable-data-change/)
is under upstream review as
[datahub-project/datahub-skills#45](https://github.com/datahub-project/datahub-skills/pull/45).
Its status is reported as open and not merged.

## Scope

The 14-case expert-designed synthetic benchmark validates the published deterministic
compiler fixtures and safety boundaries. It does not establish legal accuracy, general
legal-language understanding, or production connector completeness. PolicyLineage is
decision support and never ranks countries or people as proxies for risk.
