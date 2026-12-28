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
