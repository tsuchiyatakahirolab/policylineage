# Product thesis

## Category

**Agents That Do Real Work** is the primary category, with **Open / Wildcard** as the
secondary category because its official examples include regulatory automation.
PolicyLineage does not stop at answering a question about the catalog. It reads DataHub context, makes a bounded and
auditable decision, routes responsibility, and contributes the verified result back so
the next human or agent inherits it.

## One-line pitch

**PolicyLineage is the regulatory compiler for data and AI: it turns policy change into
evidence-backed action across every dependent asset.**

## The signature insight

Regulatory intelligence products understand documents but not the real organization.
Data catalogs understand the organization but not the operative meaning of a new rule.
PolicyLineage wins at the intersection.

Its defensible unit is not a summary or a risk score. It is a versioned decision bundle:

1. a source-located policy claim;
2. the exception and evidence that could falsify it;
3. the exact DataHub asset snapshot and lineage paths evaluated;
4. a deterministic decision and independent confidence/exposure measures;
5. responsible owners, proposed actions, approval, and catalog writeback;
6. a content digest that lets another agent verify what was decided.

## Beachhead

The hackathon demo uses advanced research and export-control conditions because this is
where domain expertise creates credibility and the lineage story is visually obvious.
The product architecture remains policy-pack based, so the commercial path can expand to:

- AI training-data permissions and model release gates;
- cross-border data-transfer controls;
- research collaboration and funding restrictions;
- third-party data licensing and use-purpose restrictions;
- supply-chain and critical-technology dependency monitoring.

## Product principles

1. **Condition, not country.** Evaluate explicit policy predicates and asset facts, not
   nationality rankings or broad geopolitical labels.
2. **Evidence, not authority theater.** Every claim has a source, locator, version, and
   confidence; contradictory evidence is first-class.
3. **Impact is not certainty.** A high-blast-radius but uncertain case must look different
   from a narrow, well-established prohibition.
4. **LLMs propose; controls decide.** Extraction can be probabilistic. The gate is typed,
   deterministic, replayable, and covered by tests.
5. **Read broadly, write narrowly.** Material DataHub mutations are scoped, previewed,
   approval-gated, idempotent, and attributable.
6. **No dead reports.** A decision must change accountable work in the catalog and become
   context for the next decision.

## What we deliberately will not build

- a generic chatbot over policy PDFs;
- a replacement lineage viewer;
- an opaque all-purpose geopolitical risk score;
- autonomous legal conclusions without source locators and human review;
- a broad production compliance platform during the hackathon.
