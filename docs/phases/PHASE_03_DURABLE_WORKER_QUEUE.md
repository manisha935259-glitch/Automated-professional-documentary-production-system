# Durable worker queue and early-stage executor

## What is implemented

- `app/worker.py` provides a SQLite-backed lease queue for persisted production jobs.
- Claiming uses `BEGIN IMMEDIATE`, preventing two workers from claiming the same available job.
- Leases have an owner, expiry, heartbeat timestamp and attempt count. The one-job runner renews the lease during long-running handlers.
- Expired leases can be reclaimed after a worker crash. An interrupted `running` stage is reset to `pending` on recovery while preserving its attempt count.
- Release is owner-scoped, so an old worker cannot delete a lease transferred to another worker.
- The worker now executes the implemented early stages:
  1. Script validation is already completed during JSON intake.
  2. Scene planning calls the existing validated planner service.
  3. Research runs the existing heuristic candidate extractor. Its output is explicitly marked unverified; this is not web research or fact verification.
  4. Asset discovery calls the NASA Image and Video Library adapter, saves provenance, and retains rights-review flags. Partial discovery is recorded as partial.
  5. Asset preparation downloads bounded NASA preview derivatives into a SHA-256 cache and writes rights-pending manifests.
  6. Narration audio generates one WAV per original JSON beat through local Piper when a voice model is configured; absent configuration blocks the job explicitly.
  7. Scene assembly verifies the exact JSON narration/audio, maps prepared preview assets to beats, and writes a duration-based timeline manifest. It never claims the timeline is a rendered video.
  8. Render uses FFmpeg to create a playable H.264/AAC preview MP4 with still-image motion and an SRT caption sidecar. Missing images become explicit neutral slates; missing FFmpeg blocks the job.
  9. Quality check uses FFprobe to validate MP4 integrity, H.264/AAC streams, duration, resolution, scene count and SRT cue timing, then writes a QC report. It never clears publication rights.
- Existing matching outputs are reused when their script fingerprints match, reducing duplicate work after restarts.
- At the first stage without a real adapter (currently none of the nine technical preview stages), the job is marked `blocked` with `STAGE_EXECUTOR_NOT_IMPLEMENTED`. It is not marked completed.
- Run the worker with `python -m app.worker`. Keep it running as a separate process alongside the web app.

## Deliberate limits

The worker does not yet create a combined narration mix, build motion graphics or 3D scenes, advanced transitions, black-frame/silence analysis, A/V sync or broadcast-level QC. The current FFmpeg output is a basic preview MP4, not the final professional master. A technically completed job remains publication-blocked until item-level rights review. It will stop at the first missing engine. The research stage only extracts candidate claims; authoritative source search and verification remain future work. NASA candidates are not automatically rights-cleared.

## Tests

- `tests/test_worker.py`: exclusive claims, lease expiry/reclaim, heartbeat ownership, expired heartbeat rejection, handler-failure release, empty queue and invalid lease duration.
- `tests/test_worker_execution.py`: execution of supported stages, honest blocking at the first unsupported stage, and recovery of an interrupted stage.
