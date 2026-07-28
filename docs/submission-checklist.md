# Submission completion checklist

Authoritative challenge page: <https://datahub.devpost.com/>

## Required artifacts

- [x] Working project URL:
  <https://tsuchiyatakahirolab.github.io/policylineage/>
- [x] Public source repository:
  <https://github.com/tsuchiyatakahirolab/policylineage>
- [x] Apache License 2.0 detected by GitHub:
  <https://github.com/tsuchiyatakahirolab/policylineage/blob/main/LICENSE>
- [x] Full setup and live DataHub instructions:
  [`README.md`](../README.md) and [`datahub-setup.md`](datahub-setup.md)
- [x] English project description ready to paste:
  [`devpost-submission.md`](devpost-submission.md)
- [x] Demonstration video built and verified below three minutes: 2:44, H.264,
  1920×1080, 30 fps, AAC audio.
- [x] Demonstration video uploaded to YouTube with public visibility:
  <https://youtu.be/TLotmi5aCIM>.
- [x] Sample decisions, evaluation output, MCP call plan, and live-integration evidence:
  [`examples/`](../examples/)
- [x] Criterion-by-criterion Judge Guide and machine-readable evidence index:
  [`judge-guide.md`](judge-guide.md) and
  [`judge-evidence-index.json`](../examples/judge-evidence-index.json)

## Technical proof

- [x] Unit, contract, security-boundary, and evaluation tests pass in public CI:
  <https://github.com/tsuchiyatakahirolab/policylineage/actions/workflows/ci.yml>
- [x] Production Docker image builds, starts, and passes `/health` in public CI.
- [x] Clean DataHub Core 1.6.0 plus official MCP closed-loop run is green:
  <https://github.com/tsuchiyatakahirolab/policylineage/actions/workflows/live-datahub.yml>
- [x] Approved `add_tags`, `add_structured_properties`, and `save_document` mutations
  are verified by a post-write MCP read.
- [x] Fourteen-case expert-designed synthetic regression benchmark is reproducible and its scope
  is stated without claiming legal accuracy.
- [x] Reusable `auditable-data-change` Skill is ready for upstream review:
  <https://github.com/datahub-project/datahub-skills/pull/45>
- [x] Decision Registry endpoints and UI are covered by executable lifecycle,
  status-filter, missing-record, and live-authentication tests.
- [x] Control Plane workspace isolation, four roles, hashed/revocable keys, audit events,
  durable revalidation, and PostgreSQL round trip are executable in CI.
- [x] Conditional award scenario model is reproducible and explicitly labeled as
  non-calibrated: [`award-probability.json`](../examples/award-probability.json).

## Devpost account actions

- [x] Sign in to Devpost and join the hackathon.
- [x] Create the PolicyLineage project and publish the prepared English copy.
- [x] Select **Agents That Do Real Work**. The form permits exactly one challenge
  category, so no secondary category was selected.
- [x] Add the public YouTube URL: <https://youtu.be/TLotmi5aCIM>.
- [x] Confirm all team and eligibility fields.
- [x] Submit and verify the unauthenticated public page returns HTTP 200 with the story,
  embedded video, live demo, repository, OSS PR, and five-image gallery:
  <https://devpost.com/software/policylineagepolicylineage>.

The project is not considered submitted until every item in the final section is checked.
