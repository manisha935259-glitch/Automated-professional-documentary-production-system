# Phase 1 — Technical Design and Implementation Contract

**Status:** Implementation-ready specification v1.0  
**Parent:** `docs/MASTER_BLUEPRINT.md`  
**Phase detail:** `docs/phases/PHASE_01_PROJECT_INTAKE_AND_SCRIPT_ANALYSIS.md`

This document turns the Phase 1 design into a concrete first implementation contract. It deliberately selects a small, testable foundation rather than introducing the full production stack at once.

---

## 1. First implementation decision

For the first working version, use:

- **Python 3.12+** for application logic.
- **FastAPI** for the local application and HTTP API.
- **SQLite** for the first prototype database; keep the data-access layer replaceable so PostgreSQL can be introduced later.
- **Jinja2 + simple HTML/CSS** for the first user interface. Do not add a large frontend framework before it is needed.
- **Pydantic** for request/response validation.
- **pytest** for automated tests.

Why this choice: it is straightforward to run, has a small number of moving parts, supports a simple browser interface, and can later connect to the central orchestrator and specialist engines. This is the Phase 1 prototype stack, not a commitment that every future engine must use Python.

No paid AI API is required for the first baseline. Start with reliable deterministic import, preservation, paragraph segmentation and traceability. Add an optional analysis-provider adapter only after the basic workflow passes tests.

## 2. Application shape

First version runs as one local application:

```text
Browser
  |
  v
FastAPI application
  |-- Project and script services
  |-- Analysis and scene-planning service
  |-- Review and approval service
  |-- SQLite repository
  |
  v
Local project data directory
  |-- original scripts
  |-- version records
  |-- analysis outputs
  |-- logs
```

Keep boundaries in code so the database and analysis provider can be replaced without rewriting the user workflow.

## 3. Suggested source layout

```text
app/
  main.py
  config.py
  api/
    projects.py
    scripts.py
    analysis.py
    scenes.py
  models/
    project.py
    script.py
    analysis.py
    scene.py
  schemas/
    project.py
    script.py
    analysis.py
    scene.py
  services/
    project_service.py
    script_import_service.py
    script_version_service.py
    analysis_service.py
    segmentation_service.py
    timing_service.py
    approval_service.py
  repositories/
    project_repository.py
    script_repository.py
    analysis_repository.py
  templates/
    base.html
    project_new.html
    project_detail.html
    analysis_review.html
  static/
    app.css
tests/
  test_script_import.py
  test_script_preservation.py
  test_segmentation.py
  test_scene_traceability.py
  test_approval.py
  test_api_projects.py
data/
  .gitkeep
docs/
  MASTER_BLUEPRINT.md
  phases/
    PHASE_01_PROJECT_INTAKE_AND_SCRIPT_ANALYSIS.md
    PHASE_01_TECHNICAL_DESIGN.md
pyproject.toml
README.md
.env.example
.gitignore
```

Do not commit real user scripts, private project data, API keys, local databases or generated media to Git.

## 4. API contract

All endpoints are local application endpoints in the prototype. Use JSON for API requests and responses, except browser form submissions and file uploads.

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/health` | Basic application health |
| POST | `/api/projects` | Create a project |
| GET | `/api/projects` | List projects |
| GET | `/api/projects/{project_id}` | Get project summary |
| POST | `/api/projects/{project_id}/scripts` | Import script text or supported text file |
| GET | `/api/projects/{project_id}/scripts/{script_id}` | Read a script version |
| POST | `/api/projects/{project_id}/scripts/{script_id}/versions` | Create a new explicit edited version |
| POST | `/api/projects/{project_id}/analysis` | Run analysis on a selected script version |
| GET | `/api/projects/{project_id}/analysis/{analysis_id}` | Read analysis and warnings |
| PATCH | `/api/projects/{project_id}/scenes/{scene_id}` | Edit scene boundaries or planning metadata |
| POST | `/api/projects/{project_id}/analysis/{analysis_id}/approve` | Approve this exact analysis version |

Use consistent error responses:

```json
{
  "error": {
    "code": "SCRIPT_EMPTY",
    "message": "Script khaali hai. Text paste ya file upload karein.",
    "details": {}
  }
}
```

Never include stack traces, secrets or local filesystem paths in operator-facing error messages.

## 5. Core data entities

### Project
- `id`: generated UUID.
- `title`: required string.
- `language`: required language tag, e.g. `hi-Latn`.
- `target_duration_seconds`: optional positive integer.
- `aspect_ratio`: optional string; initial default `16:9`.
- `frame_rate`: optional numeric value.
- `status`: project workflow state.
- `created_at`, `updated_at`.

### ScriptVersion
- `id`, `project_id`.
- `version_number`.
- `original_text`: exact imported or explicitly edited text for this version.
- `content_sha256`: SHA-256 of the UTF-8 bytes.
- `source_kind`: pasted text or uploaded file.
- `created_at`.
- `parent_version_id`: null for initial import.

The original imported version is immutable. An explicit edit creates a new version; it does not overwrite the prior one.

### Analysis
- `id`, `project_id`, `script_version_id`.
- `contract_version`.
- `status`: draft, running, needs_review, approved, failed, stale.
- `language_detected`, `warnings_json`.
- `created_at`, `completed_at`.

### Scene
- `id`, `analysis_id`, `order_index`.
- `source_start`, `source_end`: character offsets into the exact ScriptVersion text; start inclusive, end exclusive.
- `narration_excerpt`: exact substring derived from those offsets.
- `duration_seconds`: nullable.
- `duration_type`: measured, estimated, unestimated.
- `visual_intent`, `visual_options_json`, `entities_json`, `claims_json`, `review_flags_json`.

## 6. Text preservation and offsets

- Decode text as UTF-8; reject invalid encodings with a clear error rather than silently replacing characters.
- Store the exact Unicode text supplied by the importer.
- Compute SHA-256 over the exact UTF-8 byte sequence.
- Do not trim, normalise Unicode, change line endings, autocorrect punctuation or collapse whitespace in the stored original.
- Define scene offsets as Python Unicode code-point string offsets, start-inclusive and end-exclusive. Use the same convention everywhere in this prototype.
- Build each scene excerpt as `script_text[start:end]`; never ask an AI model to recreate the excerpt.
- Verify that scene ranges cover the complete source in order without gaps or overlaps. If the analyser cannot create a valid partition, fail the analysis or mark it partial; never quietly omit text.

## 7. Baseline segmentation behavior

First release uses paragraph-aware deterministic segmentation:
1. Identify non-empty paragraph ranges while preserving the original source.
2. Create one proposed scene per paragraph by default.
3. If a paragraph is extremely long, split at sentence boundaries using a configurable maximum size; do not split inside a word.
4. Keep headings as their own structural units or attach them to the following paragraph, but record which rule was used.
5. Preserve all source characters through exact ranges, including whitespace between paragraphs.
6. Add optional AI-assisted scene suggestions later behind a provider interface. AI output must be reconciled against source offsets and validated before it can be saved.

The first release should prefer a modest but correct scene plan over elaborate inaccurate interpretation.

## 8. Timing contract

- If no narration audio exists, calculate an estimate from language-aware word/character counting and a configurable speaking-rate assumption.
- Store the assumption and mark the value `estimated`.
- Do not present estimated scene durations as measured facts.
- If audio is later supplied, a future audio-alignment service can produce measured timing. Do not pretend text-only analysis can detect pauses or exact delivery speed.

## 9. Validation and safety

- Validate project title, language tag, file type and configured upload-size limit.
- Reject empty scripts and unsupported file types.
- Keep uploaded source filenames as metadata only; generate safe internal filenames/IDs.
- Never execute uploaded files or interpret them as code.
- Store user data outside the source-code directory where practical.
- Do not expose project files publicly.
- Do not add API keys to Git; use environment variables and `.env.example` placeholders.
- Do not trigger asset downloads, paid APIs, rendering, publishing or external uploads in Phase 1.

## 10. Acceptance tests mapped to code

| Test file | Required coverage |
|---|---|
| `test_script_import.py` | Plain text import, empty input, invalid encoding, unsupported file |
| `test_script_preservation.py` | Exact text equality, SHA-256 stability, immutable old version |
| `test_segmentation.py` | Paragraphs, long paragraphs, headings, punctuation, multilingual text |
| `test_scene_traceability.py` | Correct start/end offsets, exact excerpts, no gaps/overlaps |
| `test_approval.py` | Approve exact analysis; script edit makes old analysis stale |
| `test_api_projects.py` | Project create/read/list and expected error responses |

Minimum test fixtures must include Roman Hinglish, Devanagari Hindi, English, mixed-language text, emoji, punctuation, blank lines, and a long paragraph.

## 11. Build sequence

Implement in this order; do not skip preservation tests:

1. Repository scaffold and application health endpoint.
2. Project create/list/read.
3. Script import and immutable version storage.
4. Hash and exact-text preservation tests.
5. Paragraph segmentation and source-range validation.
6. Scene plan read/edit endpoints.
7. Basic browser screens.
8. Review and approval/stale-state behavior.
9. Documentation and local run instructions.

At the end of each step, run tests and fix failures before moving on.

## 12. Definition of done for the first runnable increment

A developer can clone the repository, install the documented dependencies, start the app with one simple command, open a browser page, create a project, paste a script, save it unchanged and see a basic paragraph-based scene plan with exact source traceability.

The increment is not done if it only contains placeholder screens, untested pseudocode, or claims that AI analysis works when no provider is connected.


## 13. Current MVP implementation mapping

The first implementation branch now includes these additional concrete routes:

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/projects/{project_id}/scripts/upload` | Import UTF-8 TXT or Markdown |
| POST | `/api/projects/{project_id}/scripts/{script_id}/versions` | Create an explicit child script version |
| PATCH | `/api/projects/{project_id}/scenes/{scene_id}` | Update a scene's visual idea |
| POST | `/api/projects/{project_id}/scenes/{scene_id}/split` | Split a draft scene at a validated word boundary |
| POST | `/api/projects/{project_id}/scenes/{scene_id}/combine-next` | Combine a draft scene with its immediate next scene |
| POST | `/api/projects/{project_id}/analysis/{analysis_id}/approve` | Approve the exact draft analysis |

Timing estimates use the configurable `ESTIMATED_WORDS_PER_MINUTE` environment variable (default 150). The actual assumption is stored on the analysis record as `timing_rate_wpm`. Every scene duration is labelled `estimated`; no audio measurement is implied.

Scene split/combine operations always rebuild narration excerpts from the immutable script version and validate that the ranges still form a complete, ordered partition. They are blocked for approved or stale analyses.

The browser review page provides visual-idea editing, a suggested split point, combine-with-next controls, and plan approval. The split point is only a convenience suggestion; the operator can adjust it.

## 14. Verification status

Automated tests cover project creation, exact text/hash preservation, multilingual segmentation, TXT upload, unsupported and invalid UTF-8 files, timing assumptions, visual edits, approval, stale analyses, and split/combine traceability.

The GitHub Actions workflow is committed. A successful Actions run must be observed before the implementation is described as test-verified. A committed test suite alone is not proof that tests pass.
