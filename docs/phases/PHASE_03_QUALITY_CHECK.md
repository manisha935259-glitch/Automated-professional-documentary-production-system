# Phase 3 — Preview Quality Check

## Implemented

- `app/quality_check.py` inspects the generated preview MP4 with FFprobe.
- Verifies MP4 location, container signature and SHA-256.
- Requires H.264 video and AAC audio streams, minimum preview resolution and a valid positive duration.
- Compares actual duration, scene count and resolution against the timeline/render manifest.
- Parses the SRT sidecar, checks cue count, timestamps, ordering, overlap and caption end time.
- Records technical checks, missing visual count and warnings in `data/qc/<job-id>/qc_report.json`.
- The worker runs this as the final pipeline stage. A missing FFprobe executable blocks the job; failed technical checks fail the stage.

## Completion vs publication

A job can complete its technical preview pipeline with status `passed_preview_only`, but the report always sets `publication_allowed: false`. NASA preview rights are not cleared by this QC. Missing visuals are reported as warnings and remain visible in the report.

## Current limits

- No black-frame detection, silence detection, audio loudness analysis, A/V sync waveform analysis, subtitle safe-area checks or scientific fact verification yet.
- This is preview QC, not a final broadcast/mastering QC system.
