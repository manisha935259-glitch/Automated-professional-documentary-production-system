# Scene Planner — Technical Contract (Draft)

**Branch:** `feature/scene-planner-contract`  
**Status:** Contract validator, bilingual offline heuristic planner, and optional OpenAI-compatible provider adapter are integrated. No API key/model is configured by default; no production renderer is connected.

## 1. Purpose

Convert an approved, immutable script version into an editable scene plan. The planner may classify visual needs and propose shot boundaries, but it must never rewrite, paraphrase, translate, reorder, or delete narration.

The current offline `heuristic_semantic` provider splits at sentence boundaries and uses transparent bilingual keyword cues to propose visual categories. It is not an AI model; uncertain classifications are flagged for human review.

## 2. Inputs

A planner request contains:

- `contract_version`: currently `1.0`.
- `project_id` and `script_id`.
- `script_sha256`: fingerprint of the exact UTF-8 source text.
- `language`: project language tag.
- `target_duration_seconds`: optional project target.
- `timing_source`: `measured_audio` or `estimated_reading_rate`.
- `timing_rate_wpm`: required only for reading-rate estimates.
- `source_text`: exact original narration.

The script is passed as read-only input. Providers must not return a replacement script.

## 3. Output

The planner returns a scene-plan object containing:

- `contract_version`, `project_id`, `script_id`, and the unchanged `script_sha256`.
- `planner_id` and `planner_version`.
- `status`: `completed`, `warning`, or `failed`.
- `scenes[]`, ordered by `order_index`.
- `warnings[]` and `unresolved_items[]`.

Each scene contains:

- `scene_id`: provider-generated temporary identifier.
- `order_index`: one-based sequence.
- `source_start` and `source_end`: Unicode code-point offsets; start inclusive, end exclusive.
- `narration_excerpt`: exact substring copied from the source.
- `visual_intent`: concise description of what the viewer should see.
- `visual_type`: one of `footage`, `3d`, `diagram`, `map`, `chart`, `archive`, `typography`, `mixed`, or `unknown`.
- `duration_seconds`: optional numeric proposal.
- `duration_type`: `measured`, `estimated`, or `unestimated`.
- `review_flags[]`: issues requiring operator review.

## 4. Non-negotiable validation

The application, not the AI provider, validates every response:

1. The returned script fingerprint must equal the input fingerprint.
2. Scenes must be ordered and non-overlapping.
3. Every range must be within the source text.
4. Every excerpt must exactly equal `source_text[source_start:source_end]`.
5. The concatenation of all scene excerpts must equal the entire source text exactly, including whitespace and line endings.
6. No scene may be empty or contain only whitespace.
7. Visual type must be from the allowed enumeration.
8. Durations must be finite and non-negative; measured durations require an audio timing source.
9. Invalid output is rejected and never silently repaired by changing narration.

If semantic boundaries cannot cover every character without loss, the provider must return a warning or fail; the application may offer the existing paragraph-based fallback for operator approval.

## 5. Provider boundary

Define a small provider interface:

- `plan(request) -> response`
- `provider_id`
- `provider_version`

The implementation includes:
- `heuristic_semantic`: deterministic, offline, bilingual keyword cues, no API key required.
- `openai_compatible`: optional chat-completions adapter using structured JSON output.
- A resilient wrapper that uses the offline planner if the remote request times out, is unavailable, or returns invalid JSON.

Configure the remote adapter only through environment variables: `SCENE_PLANNER_API_KEY`, `SCENE_PLANNER_MODEL`, optional `SCENE_PLANNER_API_BASE_URL`, `SCENE_PLANNER_TIMEOUT_SECONDS`, and `SCENE_PLANNER_MAX_INPUT_CHARS`. `.env.example` documents the names; `.env` is ignored by Git. Never store a key in source code or commit it. The original narration is sent to the configured provider, so review that provider's data-handling terms first. Provider output remains untrusted and must pass all source-range and fingerprint validations.

## 6. Application integration

The Phase 1 analysis endpoint, `POST /api/projects/{project_id}/analysis`, now uses this contract.

- The application loads the exact saved script and independently recomputes its UTF-8 SHA-256 before planning.
- By default, `heuristic_semantic` splits narration into sentence-level scenes and proposes a visual category using explicit English/Hindi cue lists, without network access or an API key. When both remote API key and model are configured, `openai_compatible` is selected. Transport/response failures fall back to the offline planner; invalid structured scene content is rejected by the validator.
- The application validates the complete proposal against the immutable source before storing any scenes.
- Planner identity/version, planner status, source fingerprint, visual type, and per-scene review flags are persisted.
- Heuristic plans carry warning status, remain in `needs_review`, and mark every visual suggestion for human review. Low-confidence scenes receive an additional flag.
- A saved-script fingerprint mismatch stops planning with HTTP 409.

The default is content-aware rule-based planning, not semantic AI scene understanding. The optional AI adapter is ready for configuration but remains inactive until the operator supplies a provider key and model.

## 7. Persistence and review

- Store the exact request fingerprint, provider identity/version, response status, warnings, and validation result.
- Keep the original script immutable.
- Scene edits belong to the analysis/plan, never to the source script.
- Any new script version makes plans for earlier versions stale.
- AI-generated visual ideas remain proposals until a human approves the plan.
- Never automatically start paid asset downloads, 3D rendering, or video rendering from an unapproved plan.

## 8. Failure behavior

Use explicit error codes:

- `PLANNER_TIMEOUT`
- `PLANNER_UNAVAILABLE`
- `INVALID_STRUCTURED_OUTPUT`
- `SCRIPT_FINGERPRINT_MISMATCH`
- `SCENE_RANGE_GAP_OR_OVERLAP`
- `NARRATION_EXCERPT_MISMATCH`
- `UNSUPPORTED_VISUAL_TYPE`

Each error must include a plain-language explanation and whether the paragraph fallback is available. Do not mark a failed plan as approved.

## 9. Acceptance tests

- Valid scene ranges preserve every source character exactly.
- Devanagari, Roman Hinglish, emoji, CRLF, and punctuation survive unchanged.
- Missing, overlapping, reversed, and out-of-range spans are rejected.
- Altered narration excerpts are rejected.
- A mismatched script fingerprint is rejected.
- Unknown visual types and invalid durations are rejected.
- Provider timeout/unavailability produces a clear warning and does not lose the source script.
- Fallback output remains deterministic for identical input.
- No provider can modify the stored script version.

## 10. Explicit non-goals

This contract does not perform factual research, verify scientific claims, discover/download assets, generate 3D, create maps, or render video. Those remain separate engines with their own contracts.
