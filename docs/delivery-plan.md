# Delivery plan to submission

## Critical path

| Date (JST) | Shippable outcome | Acceptance evidence |
|---|---|---|
| Jul 22 | Product thesis, architecture, deterministic vertical slice | UI loads; tests prove block, lineage, counter-evidence, approval gate |
| Jul 23–24 | Reproducible DataHub Core seed | one command creates all demo assets, owners, tags, properties, and lineage |
| Jul 24–26 | Live MCP read adapter | recorded calls show search, entities, schema, and multi-hop lineage |
| Jul 27–28 | Typed policy/evidence extraction | gold fixtures validate claims, locators, conditions, exceptions |
| Jul 29–30 | Approval-gated writeback | DataHub visibly receives tags, properties, and decision document |
| Jul 31–Aug 1 | Recompile and invalidation | changed source/metadata expires prior decision |
| Aug 2–3 | Remediation branch + failure handling | safe replacement changes verdict; partial graph routes to REVIEW |
| Aug 4–5 | `auditable-data-change` DataHub skill contribution | completed early: validator passes; upstream PR #45 ready for review |
| Aug 6 | Expert gold set and benchmark | metrics table generated from fixtures |
| Aug 7 | Hosted clean-room rehearsal | new browser/session completes demo without local state |
| Aug 8 | English README, diagrams, screenshots, video v1 | external reviewer understands value in under 60 seconds |
| Aug 9 | Devpost submission and final video | all links public; repo license detected; video < 3 minutes |
| Aug 10 | Contingency only | no new feature work |

## Scope lock

The must-win demo contains exactly one end-to-end policy pack with two branches:

1. missing approval produces a BLOCK and complete affected lineage;
2. a verified exception or safe replacement changes the decision and writes proof back.

Everything else is secondary. Do not add multiple regulations, live news crawling,
enterprise IAM, or generalized workflow builders until the end-to-end DataHub loop and
evaluation are incontrovertible.

## Submission scorecard

| Criterion | Proof we will show |
|---|---|
| Use of DataHub | real MCP trace; schemas, owners, governance, multi-hop lineage; approved writeback |
| Technical execution | typed contracts, deterministic compiler, seeded instance, tests, failure modes |
| Originality | three-graph regulatory compiler, falsification, separate exposure/confidence, invalidation |
| Real-world usefulness | named accountable owners and deploy/transfer gate, not a passive report |
| Submission quality | 3-minute narrative, public live fallback, sample bundles, clean one-command setup |
| OSS bonus | reusable upstream skill and any concrete MCP/docs defect found during integration |
