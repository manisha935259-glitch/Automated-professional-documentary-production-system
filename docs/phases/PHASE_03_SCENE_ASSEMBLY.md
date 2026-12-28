# Phase 3 — Scene Assembly Engine

## Implemented

- `app/scene_assembly.py` assembles one timeline scene for every original JSON beat.
- Requires the exact beat IDs and narration text from the saved JSON to match the narration audio manifest.
- Verifies the narration SHA-256, each WAV file checksum and WAV structure before timeline creation.
- Selects from prepared NASA preview images using deterministic keyword overlap against the beat's visual keywords and scene description.
- Verifies selected image paths remain inside the approved local asset cache and checks the asset SHA-256.
- Preserves exact narration and uses it as whole-beat caption text.
- Uses actual WAV durations to calculate sequential timeline start/end positions.
- Explicitly records missing visuals, rights-review flags, preview-only usage and matching score.
- Writes a JSON timeline manifest under `data/timelines/<job-id>.json`.
- The production worker executes this stage after narration audio and asset preparation.

## What this is not

- It does not render MP4/video or generate motion graphics.
- Keyword matching is a first deterministic selector, not semantic AI art direction.
- Captions are not word-aligned.
- Transitions are timeline placeholders, not rendered effects.
- NASA previews are still not rights-cleared. The timeline always sets `publication_allowed: false` and `render_ready: false`.

## Next

The next engine must turn this timeline into actual video frames: visual treatments, caption rendering, transitions, audio mixing, FFmpeg/Blender rendering, and output validation. It must preserve the timeline's source/rights gates.
