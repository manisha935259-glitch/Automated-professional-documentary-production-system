# Automated Professional Documentary Production System

A staged system for producing professional faceless documentaries from a user-supplied final narration. The user's narration remains the source of truth and is never silently rewritten.

## Current status

- Master architecture: `docs/MASTER_BLUEPRINT.md`
- Phase 1 behavior: `docs/phases/PHASE_01_PROJECT_INTAKE_AND_SCRIPT_ANALYSIS.md`
- Phase 1 technical contract: `docs/phases/PHASE_01_TECHNICAL_DESIGN.md`
- Phase 2 research/fact-check foundation: `docs/phases/PHASE_02_RESEARCH_AND_FACT_CHECK.md`
- Phase 3 status: `docs/PROJECT_STATUS_AND_REMAINING_WORK.md`
- Durable worker: `docs/phases/PHASE_03_DURABLE_WORKER_QUEUE.md`\n- Asset preparation: `docs/phases/PHASE_03_ASSET_PREPARATION.md`
- Active implementation branch: `feature/scene-planner-contract`
- Pull request: [#2 — Scene planner and production foundations](https://github.com/manisha935259-glitch/Automated-professional-documentary-production-system/pull/2)

## Phase 1 and JSON intake

- Create and list documentary projects.
- Upload the fixed documentary `.json` script; narration is extracted only from `beats[].text`, without rewriting.
- Preserve the original JSON payload and exact extracted narration with separate SHA-256 fingerprints.
- Keep later script edits as new versions; old versions remain intact.
- Generate sentence-level scene plans using bilingual visual cues.
- Generate candidate factual claims for later research; these are not automatically verified.
- Optionally use an OpenAI-compatible AI planner when credentials and model are configured; otherwise use the offline planner.
- Preserve exact source ranges and all original characters.
- Run the app locally with SQLite.

## Run locally

Requires Python 3.12 or newer.

```bash
python -m venv .venv
# Windows:
.venv\\Scripts\\activate
# macOS/Linux:
source .venv/bin/activate

pip install -e ".[dev]"
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000 in your browser.

Optional AI planner configuration: copy `.env.example` to `.env`, then set `SCENE_PLANNER_API_KEY` and `SCENE_PLANNER_MODEL` in your private environment. Never commit `.env` or paste API keys into source files. If these values are absent, the offline planner is used. Review the provider's data-handling terms before enabling it.

The app stores its local SQLite database under `data/` by default. Do not expose this prototype to the public internet. Local project data and scripts are ignored by Git.

## Automatic production workflow

Every successful JSON intake creates a persisted production job. The nine-stage state machine tracks script validation, scene planning, research, asset discovery, asset preparation, narration audio, scene assembly, render and quality check.

The separate worker process is started with:

```bash
python -m app.worker
```

The worker currently executes scene planning, heuristic research-candidate extraction, NASA asset discovery/preparation and the local Piper narration stage when configured, and scene timeline assembly. It records outputs and provenance, recovers interrupted stages, and stops with a visible `blocked` status at the first engine that has not yet been implemented. It does not pretend that a blocked job is complete.

NASA discovery results require item-level rights and attribution review. Research candidates remain unverified. NASA preview preparation is connected with bounded downloads, SHA-256 cache and rights-pending manifests. Local Piper narration audio now generates one validated WAV per JSON beat when a voice model is configured. Word alignment, pronunciation controls, final audio mix, rights clearance, 3D/motion graphics, rendered transitions/captions, advanced video rendering and broadcast-level QC remain incomplete. The current pipeline can create and technically inspect a basic preview MP4 when Piper, FFmpeg and FFprobe are installed. Scene assembly produces a JSON timeline manifest. A basic FFmpeg preview renderer can now turn that timeline into a playable MP4 with still-image motion and an SRT sidecar; it is not the final visual engine.

## Run tests

```bash
pytest -q
```

GitHub Actions runs syntax checks and the automated test suite on branch pushes and pull requests.

## Remotion motion-graphics engine

A dedicated Remotion/React project now lives in `remotion/`. It provides a reusable scene composition with animated title entrances, beat sequencing, progress rails, optional background imagery, data-driven bar charts and process-diagram panels. Remotion packages are pinned to the same exact version (4.0.551), as required by the upstream project.

Run the Studio with Node.js 22 or newer: change into `remotion/`, run `npm install`, then `npm run studio`. The CI workflow type-checks the composition and renders a real MP4 smoke test. Its output is retained as the `remotion-renderer-smoke-test` artifact for seven days.

**Integration status:** The production worker now selects Remotion by default. Its Python adapter maps validated scene timelines into Remotion props, copies only checksum-verified audio and image assets into a job-scoped public directory, places each beat's WAV narration on its scene, and writes an SRT sidecar and render manifest. Set `DOC_RENDER_ENGINE=ffmpeg` only to explicitly use the legacy preview adapter. This is still an early preview composition, not the finished documentary renderer. Blender remains the separate scientific 3D engine; FFmpeg remains useful for media preparation, muxing and final encoding.
