# Architecture

## Three-graph compiler

```mermaid
flowchart LR
  subgraph P["Policy graph"]
    S["Primary source"] --> C["Atomic claim"]
    C --> X["Conditions and thresholds"]
    C --> E["Exceptions and counter-evidence"]
  end
  subgraph D["DataHub organization graph"]
    A["Schemas and properties"] --> L["Table/column lineage"]
    L --> M["ML models, jobs, dashboards"]
    O["Owners, domains, quality"] --> L
  end
  subgraph V["Decision graph"]
    R["Deterministic rule evaluation"] --> G["ALLOW / REVIEW / BLOCK"]
    G --> H["Human decision"]
    H --> W["Governed writeback"]
    W --> B["Versioned evidence bundle"]
  end
  X --> R
  E --> R
  L --> R
```

## Trust boundary

The policy extraction agent is intentionally outside the final gate. Its output must
validate against a typed `PolicyRule` schema and retain its evidence locators. The
`PolicyCompiler` then evaluates those predicates against a versioned catalog snapshot.
The same inputs always yield the same rule matches and lineage exposure.

Decision IDs are operational identifiers. The digest is computed from semantic policy,
evidence, catalog, lineage, decision, and mutation-plan content. Volatile retrieval and
observation timestamps are excluded so an unchanged re-read preserves the digest; a
policy, asset, lineage, completeness, or mutation change invalidates it.

The `policylineage.decision.v2` contract stores a context digest inside the decision and
then hashes every approval-visible field, including the complete ordered MCP writeback
plan and contract version. The executor recomputes this approval digest immediately
before mutation.

## Runtime components

| Component | Hackathon responsibility | Failure behavior |
|---|---|---|
| Policy text compiler | Extract typed claims, path conditions, exceptions, and locators | Unmappable text fails closed with no decision |
| Falsification pass | Search for exceptions and challenging evidence | Absence lowers confidence; it does not prove the claim |
| DataHub context adapter | Search assets, retrieve schema/governance, traverse lineage | Partial graph is explicitly marked and blocks high-impact automation |
| Policy compiler | Evaluate rules and calculate exposure | Pure deterministic core; test failure blocks release |
| Action planner | Propose tags, structured properties, and a decision document | Preview only until approval |
| Approval/writeback | Record human decision and apply scoped mutations | Idempotency key prevents duplicate writes |
| Invalidator | Recompile after remediation and immediately before writeback | Expire stale decisions; reject changed context with no write |

## DataHub integration contract

The live adapter uses the official MCP server for agent-visible context and governed
catalog mutations:

- `search` and `get_entities` for discovery, schema, governance, and ownership;
- `get_lineage` for multi-hop exposure;
- governance signals from tags, glossary terms, owners, domains, and structured properties;
- `add_tags` and `add_structured_properties` for scoped status writeback;
- `save_document` for the evidence-backed decision record;
- a typed preview and explicit approval boundary before every mutation.

## Deployment shape

The demo is a single FastAPI service with a build-free static UI. This minimizes judge
setup and hosting failure modes. A live DataHub Core instance is seeded separately and
accessed through a service-account-scoped MCP server. `POLICYLINEAGE_CATALOG_MODE=demo`
keeps a no-secret fallback; `datahub` mode exercises the real integration. CI builds the
production Docker image, starts it, and verifies its health endpoint on every push.
Live mode requires `POLICYLINEAGE_API_TOKEN`; writeback additionally uses a
server-configured `POLICYLINEAGE_APPROVER_ID` and approval secret.
