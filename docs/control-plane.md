# PolicyLineage Control Plane

The Control Plane turns the single-organization hackathon application into a workspace-scoped
service without weakening PolicyLineage's decision boundary. Probabilistic extraction can propose
typed rules; deterministic code still owns every verdict. Exposure priority and evidence confidence
remain separate fields throughout storage and API responses.

## What the MVP provides

- Workspace isolation for decisions, analysis context, approvals, writeback receipts, supersessions,
  audit events, and revalidation jobs.
- Hashed API keys with `viewer`, `analyst`, `approver`, and `admin` roles. A plaintext key is returned
  only at creation time.
- A searchable Decision Registry and complete, attributable audit records.
- Approval-gated catalog mutations with the existing digest-bound idempotency ledger.
- A durable revalidation queue that recompiles a decision from fresh catalog context and records
  whether the evidence bundle changed.
- SQLite for the credential-free local rehearsal and PostgreSQL for production deployments.

The Control Plane does not rank countries or people. It evaluates explicit policy conditions against
observable asset dependencies. It is decision support, not legal advice.

## Architecture

```text
Browser / API client
        |
        | Bearer plk_... (hashed at rest)
        v
FastAPI access boundary
        |
        +-- workspace + role enforcement
        +-- deterministic policy compiler
        +-- approval + digest gate
        |
        +-------------------+
        |                   |
        v                   v
PostgreSQL control state    DataHub MCP / GraphQL
decisions, events, queue    read context; approved writeback only
```

All material DataHub mutations still follow the same sequence:

1. Generate a preview and immutable evidence-bundle digest.
2. Require an `approver` or `admin` API key and the exact digest.
3. Attribute the action to the authenticated server-side principal.
4. Reserve the digest in the idempotency ledger before mutation.
5. Store mutation receipts and an audit event.

Request bodies cannot choose their own workspace or approval actor.

## Run locally

The public demo remains anonymous and synthetic by default:

```bash
uv sync --all-extras
uv run policylineage
```

To enable the Control Plane with local SQLite:

```bash
export POLICYLINEAGE_CONTROL_PLANE_ENABLED=true
export POLICYLINEAGE_CONTROL_PLANE_ADMIN_SECRET='replace-with-a-long-random-secret'
export POLICYLINEAGE_AUDIT_DB=.policylineage/control-plane.db
uv run policylineage
```

PowerShell uses `$env:NAME='value'` instead of `export NAME=value`.

For production, set `POLICYLINEAGE_DATABASE_URL` to a PostgreSQL URL. It takes precedence over
`POLICYLINEAGE_AUDIT_DB`. Both `postgres://` and `postgresql://` URLs are normalized to the psycopg
driver.

## Bootstrap and use a workspace

The platform bootstrap secret is used only to create an initial workspace administrator. Store the
returned API key immediately; PolicyLineage stores only its SHA-256 digest.

```bash
curl -sS -X POST http://127.0.0.1:8000/api/control-plane/workspaces/bootstrap \
  -H 'Content-Type: application/json' \
  -H 'X-PolicyLineage-Admin-Secret: replace-with-a-long-random-secret' \
  -d '{"workspace_id":"acme-research","name":"Acme Research"}'
```

Then pass the one-time `api_key.token` value as a bearer credential:

```bash
curl -sS http://127.0.0.1:8000/api/control-plane/workspace \
  -H 'Authorization: Bearer plk_REPLACE_ME'
```

Create a least-privilege key:

```bash
curl -sS -X POST http://127.0.0.1:8000/api/control-plane/api-keys \
  -H 'Authorization: Bearer plk_REPLACE_ME' \
  -H 'Content-Type: application/json' \
  -d '{"label":"Policy analyst","role":"analyst"}'
```

## Role contract

| Role | Read decisions/events | Compile/remediate/revalidate | Approve | Manage keys |
|---|---:|---:|---:|---:|
| `viewer` | Yes | No | No | No |
| `analyst` | Yes | Yes | No | No |
| `approver` | Yes | Yes | Yes | No |
| `admin` | Yes | Yes | Yes | Yes |

An administrator cannot revoke the API key used for the current request. Create and verify a
replacement key before revoking an older one.

## Control Plane API

| Method and path | Minimum role | Purpose |
|---|---|---|
| `GET /api/control-plane/workspace` | viewer | Current workspace and principal |
| `GET /api/control-plane/events` | viewer | Attributable audit event stream |
| `GET /api/control-plane/api-keys` | admin | Key metadata; never secrets or hashes |
| `POST /api/control-plane/api-keys` | admin | Create a key; token returned once |
| `DELETE /api/control-plane/api-keys/{key_id}` | admin | Revoke a key |
| `GET /api/decisions?query=...` | viewer | Search workspace Decision Registry |
| `POST /api/analyze` | analyst | Compile and store an evidence bundle |
| `POST /api/decisions/{id}/remediate` | analyst | Produce a changed immutable bundle |
| `POST /api/decisions/{id}/revalidation-jobs` | analyst | Queue a freshness check |
| `POST /api/revalidation-jobs/{job_id}/run` | analyst | Execute a queued check once |
| `POST /api/decisions/{id}/approve` | approver | Preview or execute digest-bound writeback |

The current worker endpoint is intentionally explicit so a deployment can invoke it from a trusted
scheduler. A horizontally scaled deployment should replace that invocation mechanism with a managed
queue while retaining the same durable job-state transitions.

## Persistence and upgrades

Control Plane tables use the `cp_` prefix and a recorded schema version. Existing pre-Control-Plane
SQLite decision records are imported once into the `demo` workspace without rewriting the immutable
bundle. New production deployments should use PostgreSQL backups, encryption, TLS, and database-level
retention policies supplied by the hosting environment.

The repository CI launches PostgreSQL 16 and verifies a complete isolated-workspace, API-key, audit,
and revalidation round trip. Workspace separation, role enforcement, secret handling, revocation,
attribution, one-shot queue execution, and legacy migration also have executable tests.

## Deployment profiles

- [`render.yaml`](../render.yaml) preserves the public, credential-free synthetic rehearsal.
- [`render.control-plane.yaml`](../render.control-plane.yaml) provisions the authenticated service and
  a PostgreSQL database. Read the generated bootstrap secret from the deployment environment before
  creating the first workspace.

Keep `POLICYLINEAGE_WRITEBACK_ENABLED=false` until live DataHub credentials and an approval secret
are configured. In Control Plane mode the authenticated key id is the server-derived approver
identity; legacy live mode uses `POLICYLINEAGE_APPROVER_ID`. Control Plane authentication does not
bypass the existing live-writeback safety controls.
