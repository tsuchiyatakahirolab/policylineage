# DataHub live integration

The public demo always has a deterministic no-secret fallback. The competition proof
path uses a real DataHub 1.6.x instance and the official DataHub MCP server.

## 1. Start DataHub Core

Install Docker Desktop, then:

```bash
uv sync --all-extras
uv run datahub docker quickstart
```

Confirm the DataHub UI is available at <http://localhost:9002> and GMS responds at
<http://localhost:8080>.

## 2. Seed Operation Kintsugi

Review the deterministic plan first:

```bash
uv run policylineage-seed
```

Then apply it:

```bash
export DATAHUB_GMS_URL=http://localhost:8080
export DATAHUB_GMS_TOKEN=""
uv run policylineage-seed --apply
```

PowerShell equivalent:

```powershell
$env:DATAHUB_GMS_URL = "http://localhost:8080"
$env:DATAHUB_GMS_TOKEN = ""
uv run policylineage-seed --apply
```

The seeder upserts—not blindly appends—six governance tags, four datasets, one Airflow
flow, three jobs, one dashboard, one ML model, their owners and schemas, plus the three
typed PolicyLineage property definitions.

## 3. Run the official MCP server

In a separate terminal:

```powershell
$env:DATAHUB_GMS_URL = "http://localhost:8080"
$env:DATAHUB_GMS_TOKEN = ""
$env:TOOLS_IS_MUTATION_ENABLED = "true"
uvx mcp-server-datahub@latest --transport http
```

Mutation tools are enabled in the MCP server, but PolicyLineage still refuses to call
them unless its own approval gate is enabled and the reviewed bundle digest matches.

## 4. Run PolicyLineage in live mode

```powershell
$env:POLICYLINEAGE_CATALOG_MODE = "datahub"
$env:DATAHUB_MCP_URL = "http://localhost:8000/mcp"
$env:POLICYLINEAGE_API_TOKEN = "replace-with-a-local-api-token"
$env:POLICYLINEAGE_WRITEBACK_ENABLED = "false"
uv run policylineage
```

The UI header must say **DataHub MCP verified**. If MCP reports truncated lineage or an
unresolved multi-hop path, it says **DataHub MCP partial** and an otherwise-ALLOW result
is forced to REVIEW.

## 5. Enable a controlled writeback rehearsal

Do this only on the synthetic demo instance:

```powershell
$env:POLICYLINEAGE_WRITEBACK_ENABLED = "true"
$env:POLICYLINEAGE_APPROVAL_SECRET = "replace-with-a-local-demo-secret"
$env:POLICYLINEAGE_APPROVER_ID = "responsible.officer@example.org"
uv run policylineage
```

Enter the local API token and approval secret in the UI. The approval request must include
the exact SHA-256 digest shown; the trusted server supplies the approver identity.
Successful writes are recorded in `.policylineage/audit.db`. A repeated, concurrent, or
failed writeback is never silently retried.

## DataHub tools exercised

| Phase | Official MCP tools |
|---|---|
| Discovery | `search` |
| Context and impact | `get_lineage`, `get_entities` |
| Approved catalog state | `add_tags`, `add_structured_properties` |
| Shared decision memory | `save_document` |

## Reproducible hosted rehearsal

The manual `Live DataHub integration` GitHub Actions workflow runs the same sequence on a
clean Ubuntu Docker runner and uploads `.policylineage/live-integration.json` as the
`live-datahub-evidence` artifact. It is intentionally manual because DataHub Core pulls
multiple containers; normal pushes keep the fast unit and contract-test CI path.
