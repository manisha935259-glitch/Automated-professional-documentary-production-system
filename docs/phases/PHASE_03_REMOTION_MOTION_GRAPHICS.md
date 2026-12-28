# Phase 3 — Remotion Motion Graphics Engine

## Purpose

Remotion is the React-based scene composition and motion-graphics engine. It is intentionally separate from the Python orchestration app.

## Implemented in this increment

- Pinned Remotion packages to exact version 4.0.551, with React 18.
- Added a typed, reusable 1920×1080 documentary composition.
- Supports sequential beat scenes, animated title entrances, chapter/scene labels, progress rails, optional background imagery, structured bar charts and linear process-diagram panels.
- Scene content is data-driven; chart values are rendered exactly as supplied and are not generated or fact-checked by the renderer.
- Added a sample input and a real MP4 render smoke-test command.
- CI installs Node.js 22, installs the Remotion project, runs TypeScript checks, renders a sample MP4, and uploads it as a seven-day GitHub Actions artifact.

## Production worker integration

- Added `app/remotion_render.py`, a Python adapter that converts the validated timeline manifest into typed Remotion props.
- Copies only checksum-verified WAV narration and approved-root image assets into a job-scoped public directory. The browser composition receives relative public paths, never arbitrary host filesystem paths.
- Each beat's original WAV is placed on its corresponding Remotion scene; SRT sidecar text comes from the unchanged timeline caption text.
- Worker render stage now selects Remotion by default. Set `DOC_RENDER_ENGINE=ffmpeg` only to explicitly use the legacy FFmpeg preview adapter.
- The adapter records a Remotion manifest, hashes, media-copy records, dimensions, frame rate and publication gate.
- Added adapter tests for asset/audio copying, checksum/path restrictions, missing visuals and rights gate.

## Next integration work

1. Run the new end-to-end worker path against real Piper audio and prepared NASA previews.
2. Expand visual components with animated maps, tracked callouts, richer diagrams, transitions and caption timing.
3. Add Blender-rendered EXR/PNG/MP4 scene outputs as inputs to Remotion compositions, rather than faking 3D with flat graphics.
4. Add visual regression and multi-scene A/V synchronization tests.

## Important limits

This is the first motion-graphics foundation, not a complete Vox/BBC-grade visual system. It does not yet provide tracked callouts, rich map animations, 3D rendering, per-word captions, licensed music/sound design, or automatic editorial judgement. External media rights remain a separate mandatory gate.


## Layout regression and render quality gate

The Remotion composition reserves separate flex columns for narration title/caption and chart/diagram panels. Text wraps within its own column and cannot pass underneath the side panel. The smoke-render caption is intentionally longer to exercise wrapping.

The Python Remotion adapter now runs ffprobe after rendering and rejects output unless it contains H.264 video and AAC audio, requested dimensions and frame rate, and a duration within one frame (or 250 ms) of the scene timeline. A valid MP4 container signature by itself is no longer treated as a successful render. CI installs FFmpeg, which also supplies ffprobe.
