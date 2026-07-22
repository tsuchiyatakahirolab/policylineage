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
- [ ] Demonstration video uploaded to YouTube or Vimeo with public visibility.
- [x] Sample decisions, evaluation output, MCP call plan, and live-integration evidence:
  [`examples/`](../examples/)

## Technical proof

- [x] Unit, contract, security-boundary, and evaluation tests pass in public CI:
  <https://github.com/tsuchiyatakahirolab/policylineage/actions/workflows/ci.yml>
- [x] Production Docker image builds, starts, and passes `/health` in public CI.
- [x] Clean DataHub Core 1.6.0 plus official MCP closed-loop run is green:
  <https://github.com/tsuchiyatakahirolab/policylineage/actions/runs/29896355245>
- [x] Approved `add_tags`, `add_structured_properties`, and `save_document` mutations
  are verified by a post-write MCP read.
- [x] Thirteen-case expert-designed synthetic benchmark is reproducible and its scope
  is stated without claiming legal accuracy.
- [x] Reusable `auditable-data-change` Skill is ready for upstream review:
  <https://github.com/datahub-project/datahub-skills/pull/45>

## Devpost account actions

- [x] Sign in to Devpost and join the hackathon.
- [ ] Create the PolicyLineage project draft and paste the prepared English copy.
- [ ] Select **Agents That Do Real Work** as the primary challenge and
  **Open / Wildcard** as the secondary fit when the form permits multiple selections.
- [ ] Add the public YouTube/Vimeo URL.
- [x] Confirm all team and eligibility fields.
- [ ] Submit, then open the public project page in a signed-out session and verify every
  link, image, and video.

The project is not considered submitted until every item in the final section is checked.
