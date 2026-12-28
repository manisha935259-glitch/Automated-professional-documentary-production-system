# Production Pipeline Orchestration Foundation

## Purpose

The operator supplies one canonical documentary JSON file. Intake preserves the original JSON and extracts narration from `beats[].text`. The orchestration layer creates one durable production-job record for that exact JSON version.

## Stage contract

The job contains these ordered stages:

1. `script_validation`
2. `scene_planning`
3. `research`
4. `asset_discovery`
5. `asset_preparation`
6. `narration_audio`
7. `scene_assembly`
8. `render`
9. `quality_check`

Each stage records status, attempt count, timestamps, output metadata and a bounded error. A later stage cannot start until its predecessor succeeds. A failed stage blocks the job; retry is limited to three attempts.

## Current behavior

- Both the JSON API and browser JSON upload create a persisted job automatically.
- The first validation stage is marked successful after the canonical JSON parser accepts the payload.
- The remaining stages are queued. The progress API reports completed-stage count, percentage and current stage.
- Job state is stored in SQLite and can be retrieved through `GET /api/projects/{project_id}/production-jobs/{job_id}`.
- The project dashboard lists created jobs.

## Important boundary

This is an orchestration contract and durable job record, not a running worker system. There is no background queue consumer yet, and no automatic research provider, asset downloader, audio generator, scene renderer or QC engine is connected. A queued stage must not be represented as completed work. The next implementation increment is a worker/queue boundary and stage adapters with real outputs and integration tests.

## Integrity and safety

- The source JSON is retained unchanged.
- The job records a SHA-256 fingerprint of the source JSON.
- No narration rewriting is performed.
- No asset is considered licensed merely because a search result exists.
- External API credentials must be supplied privately only when a selected provider actually requires them.


## First asset-discovery adapter

`app/asset_discovery.py` adds a NASA Image and Video Library search adapter:

- Builds deterministic search phrases from the JSON beats' `visual.keywords`, `visual.must`, `visual.title_must`, and `show.scene` fields.
- Searches NASA's public image-library API and normalizes item title, description, date, center, source page and preview URL.
- Deduplicates queries and NASA asset IDs.
- Marks every result `review_required`; it does not assume every NASA-library item is public-domain or cleared for commercial use.
- `discover_documentary_assets()` runs every distinct beat query, deduplicates asset IDs, and records per-query success/failure instead of hiding provider outages.
- Does not download media or connect itself to the queued pipeline yet. A later worker will call this adapter, save candidates and record item-level rights/attribution checks before any asset can be used.
