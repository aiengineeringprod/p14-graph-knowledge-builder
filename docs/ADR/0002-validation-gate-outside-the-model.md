# ADR 0002: The validator, not the model, decides what enters the graph

Status: accepted.

## Context
Extraction output comes from a model that reads untrusted documents. The PRD requires validation of all
model-generated proposals before use, and treats retrieved content as untrusted.

## Decision
- Extractors return proposals only. They have no field for tenant, caller, classification or role.
- Entity types and predicates come from closed vocabularies.
- Every entity mention and every relation's evidence must appear verbatim in the chunk the model received.
- Relations may only connect entities accepted for the same chunk.
- Each chunk is bounded in entities and relations, and duplicates collapse.
- Rejections are counted by reason and exposed as metrics. Rejected text is never echoed.

## Consequences
- Prompt injection can still add a grounded but false claim that appears in the document. Grounding limits invention,
  not persuasion. This residual risk is recorded in `security/threat-model.md`.
- The fixture extractor and the Azure extractor share one gate, so the offline tests exercise the same rules.
