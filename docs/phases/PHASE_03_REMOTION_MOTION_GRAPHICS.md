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


## Premium editorial visual system (first implementation)

The Remotion composition now imports a shared design-token module at `remotion/src/editorial.ts`. Its restrained palette uses ink/charcoal foundations, warm off-white type, muted teal as the primary accent, and limited amber for secondary emphasis. Typography, tracking, line-height and motion defaults are centralized rather than scattered across scene styles.

The current composition also includes:
- Separate text and visual columns, with wrapping constraints to prevent title/panel collisions.
- Photo treatment with restrained saturation/contrast/brightness and layered dark gradients for legibility.
- A left-to-right clip-path reveal mask on photographic scenes.
- A slow, eased image-scale keyframe (subtle push-in) across the scene duration.
- A consistent chapter marker, scene index and progress rail.
- Restrained chart/diagram panels and a left-rule caption treatment.

This is the visual foundation, not the complete visual engine. It does not yet provide semantic story-beat selection, multiple reusable mask families, animated map/3D shots, word-level subtitle timing, audio mixing, or shot-by-shot cinematic colour matching. Those remain subsequent implementation milestones. A CI pass is still required before this increment is considered verified.


## Story-aware editorial shot planning (first rules engine)

Added `app/editorial_shot_planner.py`. For each original beat it reads the existing `show` and `visual` metadata plus narration cues, then records a transparent shot plan:
- Shot archetype: cinematic observation, scientific detail, data explainer, process explainer, spatial/map candidate, historical context, scientific explainer, or editorial bridge.
- Narrative role estimate: hook, explanation, contrast, consequence, resolution, or development.
- Motion preset, mask preset, restrained grade preset and layout.
- Explicit review flags because rule-based classification is not semantic editorial judgement.

Scene assembly now attaches this plan to every beat without changing narration. The Remotion adapter passes both original beat captions and the shot-plan style into the composition. Remotion applies the selected subtle camera direction, mask direction and neutral/warm/cool restrained photo grade.

This remains a deterministic first pass: it does not yet understand the full documentary arc, detect visual continuity across neighbouring scenes, retrieve video footage, track callouts, or produce genuine animated maps/3D. Those require subsequent dedicated modules. New planner and adapter tests cover the classifications and prop hand-off.


## Moving-footage playback integration

Prepared NASA MP4 clips are now copied into the job-scoped Remotion public directory only after path and SHA-256 verification. The adapter passes a relative `video_src` to each scene and records the number of scenes containing moving footage in both the render result and manifest.

The Remotion composition now uses its `Video` component for these backgrounds, muted so the original beat narration remains the audio track. If a scene has both a prepared video and a still image, moving footage takes visual priority; the still image remains the fallback when no clip is available. The existing restrained photo grade, camera-scale animation, directional mask and editorial dark overlay are applied to the footage.

This is the first playback integration, not a complete editorial footage engine. Clips are currently played from their beginning; there is no semantic in/out-point selection, speed ramp, loop strategy, source-audio mix, scene-specific clip trim, optical flow, or automated visual relevance review. Shorter-than-scene source clips need duration-aware handling before production use. All downloaded material remains rights-review-required and preview-only.


## Source-video probing and short-clip safety

Before a prepared MP4 is passed to Remotion, the adapter now probes its actual duration, codec, dimensions and frame rate with FFprobe. Only valid H.264 footage at or above 320×180 with a positive duration/frame rate is eligible for playback.

A clip must cover the complete scene duration (with a one-frame tolerance). Shorter clips are not looped automatically because a repeated shot can be an editorially misleading choice; the renderer instead falls back to the scene's still image, if available, and records the decision in the render manifest. Source metadata and the count of short-clip fallbacks are included in the render result. Rights status remains unchanged: preview-only and review-required.

## Animated process-diagram increment

The Remotion composition now reveals linear process-diagram nodes in sequence using short spring-based entrances. A restrained connector line animates between nodes after the preceding node appears, making the order readable rather than presenting the diagram as a static list.

The CI smoke input now contains two consecutive scenes: a data-driven chart followed by a three-stage process diagram. This exercises multi-scene sequencing and both visual-panel types in the real Remotion MP4 render. The narration/caption remains supplied data; no text or scientific values are generated by the renderer.

This increment does not yet add branching diagrams, map geometry, tracked callouts, or true overlapping cross-dissolves. Those remain separate work items. A green type-check and real render CI run is required before this increment is considered verified.

## Restrained chart animation increment

Structured chart bars now reveal sequentially with a short, damped spring and restrained opacity change. The chart retains the low-saturation editorial palette, square-ended geometry and minimal decoration; it avoids playful bounce, cartoon styling, ornamental icons and unnecessary motion. Motion is used to direct attention to the data, not to decorate it.

The CI smoke composition already includes a chart scene, so the existing real-render job exercises this change. It remains unverified until the latest run completes its Remotion type-check, MP4 render and automated tests.
