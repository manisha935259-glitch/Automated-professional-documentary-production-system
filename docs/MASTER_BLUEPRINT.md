# Master Blueprint — Automated Professional Documentary Production System

**Status:** Planning draft v1.0  
**Repository:** `manisha935259-glitch/Automated-professional-documentary-production-system`  
**Purpose:** Design the complete production system before building its engines.

---

## 1. Project goal

Build a system that turns a user-supplied documentary script into a polished, faceless science documentary with a consistent channel identity.

The target quality is professional editorial storytelling inspired by the visual clarity and pacing of Vox / Johnny Harris / BBC-style documentaries. The system must not feel like a slideshow, a generic template, or a collection of unrelated stock clips.

**Important operating rule:** The user supplies the final narration/script. The system may analyse it, divide it into scenes, identify visual needs and flag factual or timing issues, but it must not silently rewrite or replace the narration.

The system should be powerful internally but understandable and manageable for a non-technical operator.

## 2. Main production flow

`Script → Analysis → Scene plan → Art direction → Asset search → Asset preparation → Visual production → Edit assembly → Sound → Render → Quality check → Final export`

Each stage receives a clearly defined input and produces a documented output. A stage must report errors and missing material instead of silently inventing assets or pretending a task succeeded.

### Stage 1 — Project intake
- Accept script text or a structured script file.
- Ask for only essential project settings: target duration, aspect ratio, language, output quality and preferred narration source.
- Preserve the original script as a read-only source.
- Create a unique project record and version.

**Output:** Project brief and untouched source script.

### Stage 2 — Script analysis and scene planning
- Detect paragraphs, beats, claims, named entities, locations, dates, numbers and visual cues.
- Estimate narration timing using the actual supplied audio when available; otherwise mark estimates as estimates.
- Propose scenes and shot durations without changing the narration.
- Identify where a map, diagram, chart, archive clip, real footage, 3D sequence or typography treatment would communicate best.
- Flag unclear or unsupported claims for human review. Do not fabricate facts.

**Output:** Scene plan with script references, timing estimates, visual intent and review flags.

### Stage 3 — Research and fact-check support
- When enabled, verify factual claims against authoritative sources appropriate to the subject.
- Prefer primary sources: space agencies, universities, scientific papers, official datasets and other credible institutions.
- Store the source URL, title, access date and the exact claim it supports.
- Distinguish verified facts, disputed values, estimates and claims still needing review.
- Never invent citations or imply that a source was checked when it was not.

**Output:** Claim-to-source evidence sheet and unresolved-claims list.

### Stage 4 — Art direction and channel identity
- Maintain a reusable channel style guide: typography, colour system, caption rules, graphic language, transitions, sound character and logo treatment.
- Generate a topic-specific visual treatment within those identity rules.
- Define visual hierarchy and screen composition for each scene.
- Keep scientific visuals clear and restrained; avoid decorative effects that reduce accuracy or readability.

**Output:** Video art-direction brief and scene-level visual specifications.

### Stage 5 — Asset discovery and rights review
Search for the best suitable material in this order, where appropriate:
1. User-provided assets.
2. Suitable existing 3D models and scientific visualisations.
3. Reputable public institutions and licensed archives.
4. Licensed stock footage, images, music and sound effects.
5. Custom-made graphics or 3D assets when suitable material does not exist.

For every external asset, record its source, creator, licence, attribution text, restrictions, download/reference URL and intended scene. Check commercial-use, modification, attribution and redistribution conditions. Do not assume that a publicly viewable or downloadable asset is free to use.

**Output:** Asset manifest with rights status. Assets with unclear rights are marked for review and excluded from automatic final export.

### Stage 6 — Asset preparation
- Download or import approved assets.
- Check file integrity, format, resolution, frame rate, duration and audio properties.
- Create optimised working copies and thumbnails/proxies where useful.
- Preserve original files and source metadata.
- Report missing, corrupt, unsupported or low-quality files.

**Output:** Prepared asset library and processing report.

### Stage 7 — Visual production engines
These are separate specialist engines coordinated by the central system:

- **Footage engine:** selects and places approved live-action footage.
- **Motion-graphics engine:** creates titles, callouts, labels, kinetic typography, masks, keyframes, easing and transitions.
- **Map engine:** creates geographically accurate maps, routes, labels and camera moves.
- **Data-visualisation engine:** creates charts and diagrams from structured, sourced data.
- **3D engine:** prepares and renders scientific 3D scenes. Prefer suitable existing models; use Blender to modify or create a model only when a suitable existing asset is unavailable or inadequate.
- **Image/compositing engine:** combines stills, textures, diagrams, footage and effects into coherent shots.

Every engine must follow the scene specification and return the rendered shot plus metadata, warnings and source references.

**Output:** Individual scene visuals and a render manifest.

### Stage 8 — Narration and sound
- Support user-recorded narration as the primary option.
- Support an optional text-to-speech provider only when configured and approved.
- Keep narration wording unchanged.
- Align visuals to narration timing.
- Add licensed music, ambience and sound effects with controlled levels.
- Keep dialogue intelligible and avoid clipping.

**Output:** Narration track, sound layers and audio mix.

### Stage 9 — Edit assembly
- Assemble scene visuals in the planned order.
- Apply consistent pacing, transitions, captions and visual continuity.
- Keep the original narration and scene references traceable.
- Support revision of an individual scene without rebuilding the entire video when possible.

**Output:** Complete edit timeline and assembly report.

### Stage 10 — Rendering and export
- Render the complete timeline through the selected rendering tools and compute environment.
- Support a high-quality 4K master target, with configurable lower-resolution review/proxy exports.
- Make frame rate, aspect ratio, codec, bitrate and audio settings explicit project settings rather than hidden assumptions.
- Save render logs and allow failed jobs to resume safely where technically possible.

**Output:** Final video file, export settings and render report.

### Stage 11 — Quality control
Automated checks should cover:
- Missing media, black frames and unintended frozen frames.
- Audio silence, clipping, loudness and narration sync.
- Caption spelling, timing, safe margins and readability.
- Aspect ratio, resolution, frame rate and export integrity.
- Scene order, duration and transition errors.
- Asset licence/attribution status.
- Scientific or editorial review flags that require a human decision.

Automation can detect likely issues, but it must not claim that scientific accuracy or editorial quality is guaranteed. Provide a review report and require human approval for unresolved high-impact issues.

**Output:** QC report with pass, warning and fail states.

### Stage 12 — Delivery and project archive
- Present the final master, review copy, captions, credits and source/asset report.
- Keep project files, settings, versions and logs organised.
- Make it possible to reopen a project and revise a scene.
- Do not publish or upload anywhere without an explicit user action.

**Output:** Delivery package and reproducible project archive.

## 3. System architecture

### A. Central orchestrator
The coordinator. It creates jobs, sends each task to the correct engine, tracks progress, handles retries and records failures. It does not render complex visuals itself.

### B. Specialist engines
Independent services for analysis, research, asset search, asset processing, art direction, footage, motion graphics, maps, data visuals, 3D, sound, assembly, rendering and quality control.

### C. Project database
Stores project settings, script versions, scene plans, task status, asset metadata, licences, render settings and QC results.

### D. File storage
Stores original media, approved assets, working files, proxies, scene renders, audio, final exports and logs. Large media should not be stored inside Git.

### E. User interface
A simple dashboard showing:
- Current project and script.
- Scene list and visual previews.
- Progress by stage.
- Missing assets and approval requests.
- Errors with plain-language explanations.
- Render preview, QC report and final export.

### F. Compute and job queue
Heavy tasks such as 3D rendering, video encoding and visual generation run on a suitable local or cloud computer. The orchestrator queues work and monitors it. An AI API may plan or describe work, but it is not itself the video-rendering machine.

## 4. Implementation sequence and phase gates

The blueprint is the long-term architecture; implementation is incremental. Keep the central application and shared contracts in this repository. Heavy rendering, external AI, and large media storage may run as separately deployed services, but their code and versioned interfaces can remain in this monorepo.

1. **Phase 1 — Project intake and scene planning:** preserve immutable narration, create and review scene plans, validate exact source offsets, and expose planner status.
2. **Phase 2 — Research and fact-check:** extract candidate claims, search authoritative sources, capture evidence provenance, and require review for conflicts and unresolved claims.
3. **Phase 3 — Art direction and asset discovery:** establish channel identity, find candidate footage/models/images, and track rights and attribution before use.
4. **Phase 4 — Asset preparation and visual engines:** prepare approved media and build maps, charts, motion graphics, compositing, and Blender-based 3D as separate engines.
5. **Phase 5 — Narration, sound, edit assembly and rendering:** align visuals and sound, assemble timelines, render review copies and masters.
6. **Phase 6 — Quality control and delivery:** run technical checks, present review reports, and export only after required approvals.

Each phase must have a working, testable output before the next phase is expanded. Do not build every engine simultaneously.

## 5. How independent phases connect

Every engine must publish a small, stable contract:

- **Input:** exact files/data and required settings.
- **Output:** exact files/data it returns.
- **Status:** queued, running, completed, warning or failed.
- **Errors:** machine-readable code plus a plain-language explanation.
- **Version:** engine and contract version.
- **Provenance:** source assets and settings used.

A shared project ID and scene ID connect all outputs. One engine must not secretly change another engine's files or rewrite the source narration. Changes to a contract must be versioned and documented.

## 6. Candidate technology (not final decisions)

Choose tools after small tests rather than committing blindly.

| Need | Candidate options |
|---|---|
| 3D modelling and rendering | Blender |
| Programmatic video composition | Remotion |
| Video processing and encoding | FFmpeg |
| Motion and web graphics | GSAP, SVG, Canvas |
| Maps | MapLibre GL |
| Charts and data visuals | D3.js |
| Backend/API | Python or Node.js |
| Job queue | Redis with BullMQ, or an equivalent |
| Project database | PostgreSQL |
| Media storage | Local storage or compatible object storage |
| Packaging and deployment | Docker |
| Source control and planning | GitHub |

The final stack must be selected based on capability, reliability, licence, cost, hardware needs and ease of maintenance. Avoid adding a technology unless it solves a defined need.

## 7. Detailed engine rollout within the phase gates

Build and test one phase at a time. Do not attempt the entire system in one large coding step.

1. **Planning foundation:** finalise requirements, architecture, terminology, file layout and interface contracts.
2. **Project intake:** create a project, import a script and preserve its original text.
3. **Scene planner:** convert the script into an editable scene plan without rewriting narration.
4. **Asset register:** add assets, source records, licence checks and approval status.
5. **First end-to-end prototype:** create a small video from a few scenes using approved media and basic assembly.
6. **Motion and visual engines:** add motion graphics, maps, charts and compositing.
7. **3D engine:** integrate existing models and Blender rendering where needed.
8. **Narration and sound:** add audio import, synchronisation, mix and optional approved TTS.
9. **Rendering service:** add scalable rendering, progress tracking and recovery.
10. **Quality control:** add automated checks and human review workflow.
11. **Production dashboard:** make the whole workflow easy to operate.
12. **Hardening:** performance, security, backups, documentation, cost controls and repeatability.

Each phase must have its own acceptance tests and documented hand-off before the next phase depends on it.

## 8. First prototype acceptance criteria

The first working prototype should be deliberately small:
- Import a short user-written script.
- Preserve the script exactly.
- Produce an editable scene plan.
- Attach a few user-provided or clearly licensed assets to scenes.
- Assemble a short preview video.
- Show progress and understandable errors.
- Export a review video and a basic asset/source report.

Do not start with advanced 3D, complex AI agents or a large cloud setup. Prove the complete path with a small project first, then improve quality engine by engine.

## 9. Non-negotiable project rules

1. Never silently rewrite the user's narration.
2. Never invent facts, sources, footage or completed work.
3. Never treat an asset as free merely because it is online.
4. Prefer scientifically accurate visuals over spectacle.
5. Prefer suitable existing 3D models; create custom Blender models only when needed.
6. Keep engines independent with clear inputs, outputs and tests.
7. Keep the operator workflow simple and explain errors in everyday language.
8. Keep original assets and project versions safe.
9. Make expensive compute/API tasks visible and controllable.
10. Do not publish, purchase, or upload content without explicit approval.

## 10. Decisions still to be confirmed

These are intentionally open; the blueprint must not pretend they have already been decided:
- Final narration source: recorded voice, optional TTS, or both.
- First prototype duration and sample script.
- Initial target aspect ratio and frame rate.
- Local computer versus cloud rendering, based on available hardware and budget.
- Which APIs/providers are acceptable and their spending limits.
- Which languages and caption formats are required initially.
- Final technology choices after prototype tests.

---

**Current implementation direction:** Deliver each phase as a tested, documented increment in the central repository. Resolve open production decisions only when the relevant phase requires them; do not block foundational work on decisions that can safely remain configurable.
