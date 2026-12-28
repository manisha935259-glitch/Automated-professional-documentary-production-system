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

## Current integration boundary

The production worker still calls the existing FFmpeg preview renderer. The Remotion composition is currently validated as a standalone engine and is not yet connected to production job timelines or narration tracks. This distinction is intentional: adding a package is not the same as integrating it into the end-to-end production pipeline.

## Next integration work

1. Build a Python adapter that converts a validated timeline manifest into strict Remotion input props.
2. Copy only checksum-verified scene assets into a job-scoped Remotion public directory; never expose arbitrary filesystem paths to the browser renderer.
3. Preserve each beat's exact narration and scene timing. Add narration/audio muxing without changing the supplied script.
4. Run Remotion render and FFprobe checks inside the worker; record output hashes, settings, logs and failures.
5. Add visual regression and real multi-scene integration tests.
6. Add Blender-rendered EXR/PNG/MP4 scene outputs as inputs to Remotion compositions, rather than faking 3D with flat graphics.

## Important limits

This is the first motion-graphics foundation, not a complete Vox/BBC-grade visual system. It does not yet provide tracked callouts, rich map animations, 3D rendering, per-word captions, licensed music/sound design, or automatic editorial judgement. External media rights remain a separate mandatory gate.
