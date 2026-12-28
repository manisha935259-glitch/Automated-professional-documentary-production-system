# Remotion visual engine

This is the React-based motion-graphics and composition engine for documentary scenes. It is a separate rendering application inside the monorepo, not a replacement for Blender or the media-processing layer.

## Requirements

- Node.js 22 (CI baseline)
- npm
- FFmpeg is installed by the CI render job.

## Install and preview

From this folder, run npm install and then npm run studio.

## Render a preview

Run npm run render -- out/documentary-preview.mp4 --props=src/smoke-props.json.

The included composition supports beat sequencing, animated title entrances, progress rails, optional scene background images, data-driven bar charts and linear process diagrams. Scene props are supplied as JSON. Narration and source data must be provided by the upstream pipeline; this composition never invents scientific values.

## Current boundary

This increment establishes the Remotion project, reusable composition and a real CI render smoke test. The production worker still uses the existing FFmpeg preview adapter. The next integration step is a Python-to-Remotion adapter that copies approved scene assets into a controlled public directory and maps the validated timeline manifest into Remotion props. Blender 3D renders will enter as scene media, not be recreated as 2D shapes here.
