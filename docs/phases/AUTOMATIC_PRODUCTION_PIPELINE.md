# Automatic Production Pipeline — Orchestration Contract

## Purpose

A user submits one canonical documentary JSON file. The orchestration layer creates
one production job and advances through a fixed, observable sequence. Normal work
must not require the user to manually collect sources or select every visual.
Uncertain facts, licensing ambiguity, and failed quality checks are review gates,
not routine manual production steps.

## Stage order

1. `script_validation` — validate the original JSON and preserve its fingerprint.
2. `scene_planning` — convert beat intent into timed production scenes without rewriting narration.
3. `research` — discover and inspect authoritative sources; retain source provenance and claim evidence.
4. `asset_discovery` — search footage, stills, 3D models, maps, and data visual candidates.
5. `asset_preparation` — verify licensing/technical suitability and prepare selected media.
6. `narration_audio` — generate or ingest narration and prepare sound design.
7. `scene_assembly` — assemble scene timelines, motion graphics, compositing, and transitions.
8. `render` — render the requested master and preview outputs.
9. `quality_check` — validate media, audio, timing, captions, black frames, and render integrity.

## State contract

Each stage has `pending`, `running`, `succeeded`, or `failed` status, an attempt
counter, timestamps, structured output metadata, and an error code/message. A later
stage cannot start until the previous stage succeeds. Failed stages block downstream
work and may be retried up to three attempts. The job is complete only when all nine
stages succeed.

Progress is the count of successful stages divided by nine. It is deliberately
stage-based in this first contract; it is not a claim about fine-grained render
percentage.

## Safety and provenance gates

- The exact input JSON and narration remain immutable source material.
- Research outputs must distinguish candidates from verified claims and retain opened-source evidence.
- Assets must carry source URL, creator/publisher, license identifier/terms, and attribution requirements before use.
- Unknown or incompatible licensing must block asset approval rather than be treated as free.
- A provider outage is a recoverable stage failure, not a fabricated success.
- A completed render is not called final until quality checks pass.

## Current implementation boundary

`app/production_pipeline.py` implements job creation, ordered state transitions,
progress calculation, failure handling, retry limits, and state validation.
Unit tests cover these contracts.

On successful JSON intake, the app now creates and persists a queued production job automatically. The script-validation stage is recorded as complete because the importer has already validated the exact JSON; all downstream stages remain pending until their actual engines run. The job can be retrieved through `GET /api/projects/{project_id}/production-jobs/{job_id}`.

This is an orchestration state-machine foundation, not yet a background worker or
connected production engine. Automatic web research, licensed asset providers,
audio generation, Blender/Remotion/FFmpeg assembly, rendering, persistence of jobs,
and an operator progress screen remain to be connected. No video is rendered by
this module, and no stage is marked successful merely because a job was created.
