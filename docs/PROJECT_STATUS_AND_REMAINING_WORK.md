# Project Status and Remaining Work

Last updated: 2026-12-29

This status distinguishes **foundation code** from **working end-to-end production**. A module or API existing does not mean its stage is automatically executed in a real documentary render.

## Completed foundations

| Area | Status | What exists | What is still missing |
|---|---|---|---|
| JSON intake | Foundation complete | Canonical JSON validation, exact original-payload preservation, narration extraction from `beats[].text`, payload fingerprint | End-to-end job execution |
| Script/scene planning | Partial | Strict scene-plan contract, validation, offline fallback, optional provider adapter | Reliable semantic planning at production quality |
| Research/fact-check | Foundation only | Claim candidate extraction, evidence models, manual evidence APIs | Automated web source search, source reading, claim verification and citation coverage |
| Production orchestration | Worker-integrated foundation | Nine-stage state machine, SQLite lease worker, heartbeat, recovery and stage execution through preview QC | Production-grade distributed queueing, operational controls and retry hardening |
| Asset discovery | Worker-integrated | NASA Image Library provider, JSON-derived queries, deduplication, partial-failure records, provenance and rights-review flags | Broader provider coverage and automated authoritative source selection |
| Asset preparation | Preview engine + worker | Bounded NASA image and MP4 preview downloads, URL/SSRF safeguards, MIME/signature checks, SHA-256 cache and JSON manifests | Broader providers, original-media retrieval, item-level rights clearance, proxy/transcode profiles and stronger metadata review |
| Narration audio | Local Piper adapter + worker | One validated PCM WAV per original beat, exact text preservation, SHA-256 audio manifest, explicit missing-provider block | Voice installation/configuration, word alignment, pronunciation controls, combined mix, loudness/audio QC |
| Scene assembly | Timeline manifest engine + worker | One scene per beat, exact narration/audio integrity checks, duration-based timeline, weighted title/keyword/required-term asset matching, explicit visual exclusions, visual gaps and rights gates | Semantic image understanding, word-aligned captions, motion graphics, rendered transitions and sound mix |
| Preview rendering | Remotion worker integration + FFmpeg fallback | Playable H.264/AAC MP4, Remotion animated titles, chart/diagram panels, restrained image/footage motion, verified media copying, SRT sidecar and render manifest | True overlapping transitions, map engine, tracked callouts, Blender 3D integration, sound mix and final master profiles |
| Preview QC | FFprobe QC + worker | MP4/container and SHA checks, H.264/AAC streams, audio/video start and duration sync, duration/resolution/scene count, SRT-to-narration/timeline checks, advisory near-black/silence analysis and QC report | Loudness/true-peak analysis, subtitle safe-area checks, scientific review and rights clearance |
| Editorial graphics | Pillow overlays + FFmpeg compositor | Per-scene chapter marker, required title/scene label, category, keyword chips, progress rail and lower-third composite | Animated diagrams/maps, tracked callouts, kinetic typography, 3D and advanced motion design |
| Data charts | JSON `show.data.chart` + Pillow/Remotion | Validated bar/line panels; Remotion now reveals bars sequentially with restrained spring timing and low-saturation editorial styling | Pie/scatter, multi-series, uncertainty bands, richer axis/annotation layouts and automatic fact sourcing |
| Process diagrams | JSON `show.data.diagram` + Pillow/Remotion | Linear 2–5 node diagrams; Remotion now animates node entrances and connectors sequentially | Branching diagrams, scientific illustrations, maps, orbital geometry, 3D and advanced transitions |
| CI/testing | Active | GitHub Actions syntax and pytest workflow | Keep green as worker/render integrations are added |

## Latest audio-master QC increment (2026-12-29)

- Added FFmpeg EBU R128 analysis to measure integrated programme loudness (LUFS) and true peak (dBFS).
- The worker's real quality-check stage now runs loudness analysis in addition to FFprobe stream checks and black/silence analysis.
- Editorial target is reported as a warning when integrated loudness falls outside -18 to -14 LUFS or true peak exceeds -1.0 dBFS; measurement failure blocks QC. This is a review target, not an automatic loudness normalizer.
- QC report stores measured values and includes the EBU R128 check in its technical-check list.
- Added parser, out-of-band warning and measurement-failure regression tests. GitHub Actions verification is pending.

## Latest Remotion map increment (2026-12-29)

- Added validated route-map scene data with 2–8 ordered geographic points, unique IDs, labels and bounded latitude/longitude.
- Remotion renders an offline vector route panel with a projected route line, restrained geographic grid, sequential numbered markers and labels.
- This is a schematic route map, not a street-level basemap; it makes no external tile or network requests.
- Adapter tests cover prop transfer and invalid geographic coordinates/duplicate IDs. Chart, process diagram and route-map panels are mutually exclusive per scene.
- CI verification is pending for this increment.

## Latest Remotion increment (2026-12-29)\n\n- Added sequential spring-based node entrances and animated connectors to Remotion process diagrams.\n- Expanded the CI smoke input to render a chart scene followed by a three-node process-diagram scene, exercising multi-scene sequencing and both panel types.\n- The change is implemented but awaits its own GitHub Actions verification; do not count it as verified until the new run passes.\n\n## Latest Remotion callout increment (2026-12-29)

- Timeline scene data may now carry up to three editorial callouts with explicit normalized x/y anchor coordinates, a short label, and optional detail.
- The Python render adapter validates labels, text lengths, finite coordinate values, and safe in-frame bounds before passing data to Remotion.
- Remotion renders restrained amber anchor markers and dark editorial label plates with sequential entrances; narration and source media remain unchanged.
- Added adapter regression coverage for valid callout prop transfer and rejection of out-of-frame coordinates.
- Coordinates are authored anchors, not computer-vision tracking. Automatic object tracking and map layers remain future work.
- CI verification is pending for this increment.

## Latest camera-treatment increment (2026-12-29)

- Moving-footage scenes now receive a measured camera drift rather than the stronger still-photo dolly, avoiding compounded motion when the source clip already contains camera movement.
- Still-photo scenes retain the subtle dolly treatment; charts, diagrams, maps and scientific-detail archetypes keep their dedicated motion presets.
- Added a regression test for moving-footage treatment. CI verification is required before calling this increment validated.

## Latest footage-selection increment (2026-12-29)

- Replaced flat keyword-overlap ranking with a deterministic weighted editorial score: explicit required terms, title-required terms, keywords and scene description are scored separately.
- Asset title matches carry more weight than broad description matches; explicit `visual.avoid` terms reject a candidate rather than merely lowering its score.
- Repeated asset use receives a penalty, and ties are resolved deterministically by asset ID.
- Added tests for choosing the specific matching shot over a generic one and rejecting cartoon/illustration candidates when excluded by the script.
- This is a transparent lexical heuristic, not semantic AI; verify its CI run before treating the increment as validated.

## Remaining production systems

1. **Durable worker/queue** — SQLite leases, heartbeat, crash recovery and early-stage execution are implemented; production-grade distributed queueing and retry operations still need hardening.
2. **Automatic research** — web search provider, source retrieval, source metadata, evidence-to-claim matching, conflict detection and citations.
3. **Asset preparation** — preview download/cache is implemented; still inspect original-media metadata, verify item-level rights, retrieve approved originals and generate production proxies.
4. **Narration audio** — per-beat local Piper WAV generation is implemented; still add pronunciation dictionary, timing/alignment, voice controls, combined mix and audio QC.
5. **Visual production** — scene templates, maps/charts/motion graphics, Blender asset selection and scientifically accurate 3D scenes.
6. **Scene assembly** — a beat-level JSON timeline is implemented; semantic visual direction, word-aligned captions, transitions, sound design, music licensing and compositing remain.
7. **Rendering** — basic FFmpeg MP4 preview is implemented; Blender 3D, motion graphics, advanced transitions, configurable master profiles, storage and resumable outputs remain.
8. **Quality control** — technical preview QC is implemented for container, codecs, duration, resolution and SRT cues; black-frame/silence, A/V sync, loudness, safe-area, scientific and rights checks remain.
9. **Operator experience** — one JSON upload, live progress, actionable failure messages, preview review and final export.

## First-video acceptance gate

A first preview is considered real only when a valid JSON script can pass through automated scene planning, research/evidence capture, asset discovery and preparation, narration audio, scene assembly, render, and QC, producing a playable video file plus a source/rights report and passing automated preview QC; publication clearance remains a separate gate. A scene plan, asset list, timeline manifest, or mocked render does not meet this gate.

## Operating rule

Keep the user's input limited to the canonical JSON script wherever possible. Ask for credentials only when a specific external provider has been implemented and genuinely requires them. Keep uncertain factual claims and unclear asset rights visible as explicit review gates; never silently invent evidence or licensing clearance.
