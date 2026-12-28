# Automated Professional Documentary Production System

A staged system for producing professional faceless documentaries from a user-supplied final narration. The user's narration remains the source of truth and is never silently rewritten.

## Current status

- Master architecture: `docs/MASTER_BLUEPRINT.md`
- Phase 1 behavior: `docs/phases/PHASE_01_PROJECT_INTAKE_AND_SCRIPT_ANALYSIS.md`
- Phase 1 technical contract: `docs/phases/PHASE_01_TECHNICAL_DESIGN.md`
- Phase 2 research/fact-check foundation: `docs/phases/PHASE_02_RESEARCH_AND_FACT_CHECK.md`
- Simple operator guide: `docs/phases/PHASE_01_USER_GUIDE.md`
- Active implementation branch: `feature/phase-1-mvp`
- Pull request: [#1 — Phase 1 intake MVP](https://github.com/manisha935259-glitch/Automated-professional-documentary-production-system/pull/1)

## Phase 1 prototype features

- Create and list documentary projects.
- Upload the fixed documentary `.json` script; narration is extracted from `beats[].text` without rewriting.
- Preserve the original JSON payload and exact extracted narration; create a SHA-256 fingerprint for the narration.
- Keep later script edits as new versions; old versions remain intact.
- Generate sentence-level scene plans using bilingual keyword-based visual cues.
- Generate candidate factual claims from scripts and display exact excerpts for human fact-checking (not automatic verification).
- Optionally use an OpenAI-compatible AI planner when credentials and model are configured.
- Fall back to offline visual planning if the remote planner is not configured or unavailable.
- Preserve exact source ranges and all original characters.
- Estimate scene reading time using a configurable words-per-minute assumption. Estimates are not measured narration timing.
- Edit each scene's visual idea and approve the current plan.
- Mark older analyses stale when a new script version is created.
- Run the app locally with SQLite.

## Run locally

Requires Python 3.12 or newer.

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

pip install -e ".[dev]"
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000 in your browser.

Optional AI planner configuration: copy `.env.example` to `.env`, then set `SCENE_PLANNER_API_KEY` and `SCENE_PLANNER_MODEL` in your private environment. Never commit `.env` or paste API keys into source files. If these values are absent, the offline planner is used. The provider supports an OpenAI-compatible API base URL. The script sent to the provider is the user's narration; review the provider's data-handling terms before enabling it.

The app stores its local SQLite database under `data/` by default. Do not expose this prototype to the public internet. Local project data and scripts are ignored by Git.

## Run tests

```bash
pytest -q
```

GitHub Actions is configured to run the test suite on branch pushes and pull requests.

## Automatic production pipeline foundation\n\n- `app/production_pipeline.py` defines a nine-stage production job state machine from JSON validation through quality check. Every successful JSON intake now automatically creates a persisted queued job; the API returns its ID and `GET /api/projects/{project_id}/production-jobs/{job_id}` retrieves progress. It enforces sequential execution, progress, failure blocking, and bounded retries. Background workers and production engines are not connected yet.\n- Contract and retry behavior are covered by `tests/test_production_pipeline.py`.\n- `app/asset_discovery.py` builds visual search queries from JSON beat metadata and retrieves NASA Image and Video Library candidates with provenance, multi-query aggregation and per-query error reporting; every candidate remains rights-review-required. Persisted run endpoints are `POST /api/projects/{project_id}/scripts/{script_id}/asset-discovery` and `GET /api/projects/{project_id}/asset-discovery/{run_id}`; the original JSON has its own SHA-256 integrity check.\n\n## Durable worker queue foundation

- `app/worker.py` adds atomic SQLite job leases, heartbeats, expiry/reclaim, owner-scoped release and a one-shot handler contract.
- Tests: `tests/test_worker.py`.
- This is **queue infrastructure only**, not an active production executor. The CLI intentionally fails closed until real stage adapters and crash recovery are connected; it does not claim or complete production work.
- Details: `docs/phases/PHASE_03_DURABLE_WORKER_QUEUE.md`.

## Current limits

- The offline planner uses transparent keyword heuristics; it is not semantic AI and every suggestion requires human review.
- An optional OpenAI-compatible provider adapter is implemented, but no API key or model is configured by default.
- Phase 2 contains strict evidence/claim models, an offline candidate-claim extractor, manual evidence APIs, and stale-version protection; automatic source search and evidence verification are not connected yet.
- Asset search/licensing, 3D, maps, motion graphics, audio production and video rendering belong to later phases.
- Scene split/combine and full approval audit UI remain future Phase 1 work.
