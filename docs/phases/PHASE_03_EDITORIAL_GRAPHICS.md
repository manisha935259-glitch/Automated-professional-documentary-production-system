# Phase 3 — Editorial Graphics Layer

## Implemented

- `app/visual_graphics.py` creates one transparent PNG overlay for each timeline scene.
- Each overlay can show the chapter label, scene counter, required title text (or the scene description fallback), visual category, up to three keywords and a progress rail.
- Uses a restrained lower-third panel so the central visual remains visible.
- Font lookup supports an optional `DOC_GRAPHICS_FONT` path and common Linux/Windows font locations, with a built-in fallback.
- The FFmpeg renderer composites the overlay into each scene before encoding the MP4.
- The renderer records the graphics engine and overlay count in its output manifest.

## Safety and content boundaries

- Text comes only from the supplied JSON's chapter, `visual.title_must`, `visual.keywords` and `show.scene` fields.
- Narration remains untouched.
- The graphics layer does not fabricate statistics, labels for scientific measurements, maps or diagrams.
- Preview output remains `publication_allowed: false`.

## Current limits

- This is a reusable editorial lower-third system, not the complete motion-graphics engine.
- No animated chart, map, scientific diagram, callout tracking, 3D render or word-level kinetic typography yet.
- Hindi font rendering depends on an installed font with Devanagari glyph support. Set `DOC_GRAPHICS_FONT` to a suitable licensed font when needed.


## Optional data-driven charts

You can keep the same JSON structure and add chart values inside a beat's existing `show.data.chart` object. Supported types are `bar` and `line`; each chart needs a title and 2–6 labelled numeric points. Example and validation rules: see `docs/phases/PHASE_03_DATA_CHARTS.md`.

Only put values in the chart that are supported by your research and sources. The renderer draws the values exactly as supplied; it does not verify scientific claims.

## Downloading the renderer smoke-test sample

The CI workflow retains the real FFmpeg integration-test output as a GitHub Actions artifact named `renderer-smoke-test` for seven days. Open the successful workflow run, scroll to **Artifacts**, and download the ZIP. It contains `renderer-smoke-test.mp4` and its SRT caption sidecar. This is a short technical smoke test, not a finished documentary.
