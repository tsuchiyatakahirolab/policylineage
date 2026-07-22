# Evidence bundle contract

Use this contract for both preview and pre-write revalidation. Omit volatile transport
timings from the hashed payload; include semantic source and catalog versions.

## Required shape

```json
{
  "change": {
    "request": "replace controlled pulse data with public benchmark data",
    "purpose": "external research collaboration",
    "requested_by": "urn:li:corpuser:requester"
  },
  "policy": {
    "source_digest": "sha256:<64 lowercase hex characters>",
    "rules": [
      {
        "id": "ARCCN-2026-4",
        "conditions": ["classification=controlled"],
        "path_conditions": ["reachable external_access=true"],
        "exceptions": ["fundamental_research_exception_approved=true"],
        "evidence_ids": ["ev-section-4", "ev-section-7"]
      }
    ]
  },
  "catalog": {
    "source": "datahub-mcp",
    "complete": true,
    "warnings": [],
    "assets": [],
    "lineage_edges": []
  },
  "decision": {
    "status": "BLOCK",
    "exposure_score": 100,
    "evidence_confidence": 0.84,
    "affected_urns": [],
    "findings": []
  },
  "evidence": [],
  "mutation_plan": [
    {
      "tool": "add_tags",
      "arguments": {
        "tag_urns": ["urn:li:tag:PolicyLineage.BLOCK"],
        "entity_urns": ["urn:li:dataset:(...)" ]
      }
    },
    {
      "tool": "add_structured_properties",
      "arguments": {
        "property_values": {
          "urn:li:structuredProperty:policylineage.decisionId": ["pl-..."]
        },
        "entity_urns": ["urn:li:dataset:(...)" ]
      }
    },
    {
      "tool": "save_document",
      "arguments": {
        "document_type": "Decision",
        "title": "Auditable data change pl-...",
        "content": "# Decision\n...",
        "topics": ["Policy impact"],
        "related_assets": ["urn:li:dataset:(...)" ]
      }
    }
  ]
}
```

## Canonicalization

Serialize as UTF-8 JSON with keys sorted and separators `,` and `:`. Do not include the
digest inside the object being hashed. Prefix the lowercase hex result with `sha256:`.

Observation timestamps may appear in the human-facing report, but exclude them from the
semantic bundle when a re-read of identical facts must preserve the digest. Changes to
policy content, assets, metadata, graph completeness, findings, or mutation payloads
must change the digest.

## Approval record

Store the following outside the hashed bundle after explicit approval:

- digest;
- approver identity;
- approval timestamp;
- execution state: `APPROVED`, `RUNNING`, `COMPLETED`, `FAILED`, or `STALE`;
- per-mutation result without secrets.

Reserve the digest before the first mutation. Reject duplicate reservations. If a
mutation response is ambiguous, keep the state `FAILED` or an explicit unknown state and
require investigation; do not retry automatically.
