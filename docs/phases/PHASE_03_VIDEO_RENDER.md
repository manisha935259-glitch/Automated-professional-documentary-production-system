# Phase 3 — FFmpeg Preview Renderer

## Implemented

- `app/video_render.py` converts the beat-level timeline manifest into a playable H.264/AAC MP4 preview.
- Creates one short segment per beat and joins segments with FFmpeg's concat demuxer.
- Uses prepared still-image previews with a subtle Ken Burns zoom. If a scene has no image, it renders a neutral slate and records the visual gap.
- Validates WAV structure, duration and SHA-256 before rendering.
- Validates image paths remain inside the approved asset cache and verifies their SHA-256.
- Writes an SRT caption sidecar using the exact whole-beat caption text.
- Validates the final MP4 container signature and records size, SHA-256, resolution, frame rate and duration.
- The worker executes the render stage after scene assembly. Missing FFmpeg blocks the job explicitly.

## Runtime

Install FFmpeg on the worker machine and optionally set `FFMPEG_BIN` to its executable path. The default command is `ffmpeg`.

## Limits

- This is a low-complexity preview renderer, not the final professional visual engine.
- It does not yet create 3D scenes, maps, charts, kinetic typography, animated callouts, advanced transitions, sound design or music.
- Captions are an SRT sidecar, not burned-in or word-aligned.
- Missing visuals render as a neutral slate.
- Preview output is always marked `publication_allowed: false`; NASA preview assets still require rights review.
- The quality-check stage is not yet implemented, so a playable MP4 is not yet a final approved documentary.
