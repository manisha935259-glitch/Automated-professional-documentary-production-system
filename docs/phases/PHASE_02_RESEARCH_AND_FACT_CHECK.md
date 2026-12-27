# Phase 2 — Research and Fact-check Engine

**Status:** Strict evidence registry, deterministic candidate-claim extractor, and Phase 1 project/API integration are implemented. No web-search provider or automatic claim-verification model is connected yet.

## Goal

Turn the immutable narration and approved scene plan into a traceable list of factual claims that need checking. For each checked claim, retain the exact script excerpt, evidence source, access date, source location, evidence excerpt, and reviewer decision.

This phase must never silently rewrite narration or claim that an unchecked statement is true.

## Workflow

1. Read the exact saved script version and its SHA-256 fingerprint.
2. Extract candidate claims while retaining exact source offsets.
3. Prioritize dates, quantities, scientific statements, causal explanations, historical statements, and geographic claims.
4. Search authoritative sources appropriate to the subject; prefer primary records, official institutions, scientific papers, and official datasets.
5. Record only sources that were actually opened and inspected.
6. Link each claim to source excerpts and a locator such as a page, heading, table, or section.
7. Classify evidence as supporting, contradicting, or contextualizing.
8. Mark claims as unverified, supported, conflicting, unsupported, or needing human review.
9. Require human review for conflicts, weak evidence, ambiguous wording, or important claims before the report can be completed.

## Implemented foundation

The app/claim_extractor.py module identifies likely factual sentences using transparent date, number, causal, definition, and science-related cues. It preserves exact offsets and always marks candidates unverified. This is candidate discovery, not fact-checking. The project page now provides a candidate-research action, stores a versioned JSON report, and displays exact claim excerpts and review flags. A new script version marks older research reports stale. The API rechecks the saved script SHA-256 before extraction.

The app/research.py module defines strict version 1.0 models for evidence sources, claims, evidence links, and research reports. It validates:
- HTTP(S) source URLs and source metadata.
- Unique source IDs and valid claim-to-source references.
- Exact claim excerpt length and source offsets.
- Supporting evidence for supported claims.
- Both sides of evidence for conflicting claims.
- A record of checked sources for unsupported claims.
- No unresolved claims in a report marked completed.
- Exact claim text against the immutable script when validate_claims_against_script is called.

## Evidence rules

- A search result snippet is not proof that a source was opened.
- A source URL alone is not evidence; retain the relevant excerpt and locator.
- Do not invent publication dates, authors, source titles, or access events.
- Prefer primary and institutional sources; label secondary sources honestly.
- If credible sources disagree, preserve the disagreement and explain it; do not silently choose a convenient value.
- Absence of a found source is not proof that a claim is false.
- Automated extraction and evidence matching are proposals. A human must review high-impact scientific claims and conflicts.
- Never send narration to an external provider unless the operator has explicitly configured it and reviewed its data-handling terms.

## Next implementation steps

1. Add a source-search adapter with a strict opened-source/provenance boundary.
2. Add evidence capture and citation export.
3. Add human review actions for claim status and evidence links.
4. Add tests for duplicate claims, provider failures, source provenance, and report approval.
