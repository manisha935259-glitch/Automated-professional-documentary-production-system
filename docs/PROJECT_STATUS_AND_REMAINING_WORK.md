# Project Status and Remaining Work

Last updated: 2026-12-28

This status distinguishes **foundation code** from **working end-to-end production**. A module or API existing does not mean its stage is automatically executed in a real documentary render.

## Completed foundations

| Area | Status | What exists | What is still missing |
|---|---|---|---|
| JSON intake | Foundation complete | Canonical JSON validation, exact original-payload preservation, narration extraction from `beats[].text`, payload fingerprint | End-to-end job execution |
| Script/scene planning | Partial | Strict scene-plan contract, validation, offline fallback, optional provider adapter | Reliable semantic planning at production quality |
| Research/fact-check | Foundation only | Claim candidate extraction, evidence models, manual evidence APIs | Automated web source search, source reading, claim verification and citation coverage |
| Production orchestration | Foundation only | Nine-stage state machine, progress, sequential gates, retry/error state, persisted job records | Durable background queue, workers, automatic stage execution |
| Asset discovery | Worker-integrated | NASA Image Library provider, JSON-derived queries, deduplication, partial-failure records, provenance and rights-review flags | Broader provider coverage and automated authoritative source selection |
| Asset preparation | Preview engine + worker | Bounded NASA preview downloads, URL/SSRF safeguards, MIME/signature checks, SHA-256 cache, JSON manifests | Original media retrieval, item-level rights clearance, proxy/transcode generation |
| Narration audio | Local Piper adapter + worker | One validated PCM WAV per original beat, exact text preservation, SHA-256 audio manifest, explicit missing-provider block | Voice installation/configuration, word alignment, pronunciation controls, combined mix, loudness/audio QC |
| Scene assembly | Timeline manifest engine + worker | One scene per beat, exact narration/audio integrity checks, duration-based timeline, deterministic NASA preview matching, visual gaps and rights gates | Semantic art direction, word-aligned captions, motion graphics, rendered transitions and sound mix |
| Preview rendering | FFmpeg preview renderer + worker | Playable H.264/AAC MP4, still-image Ken Burns motion, SRT sidecar, media checksum checks and explicit missing-visual slates | Full motion graphics, Blender 3D, maps/charts, advanced transitions, music/sound design and final master profiles |
| Preview QC | FFprobe QC + worker | MP4/container and SHA checks, H.264/AAC streams, duration/resolution/scene count, SRT cue validation, QC report | Black-frame/silence analysis, A/V sync, loudness, safe-area checks, scientific and rights clearance |
| Editorial graphics | Pillow overlays + FFmpeg compositor | Per-scene chapter marker, required title/scene label, category, keyword chips, progress rail and lower-third composite | Animated diagrams/maps, tracked callouts, kinetic typography, 3D and advanced motion design |
| Data charts | JSON `show.data.chart` + Pillow | Validated static bar/line chart panels (2–6 points) composited into scene MP4 | Pie/scatter, multi-series, uncertainty bands, animated data transitions and automatic fact sourcing |
| Process diagrams | JSON `show.data.diagram` + Pillow | Linear 2–5 node flow diagrams with explicit connectors and optional edge labels composited into scene MP4 | Branching diagrams, scientific illustrations, maps, orbital geometry, 3D and animated transitions |
| CI/testing | Active | GitHub Actions syntax and pytest workflow | Keep green as worker/render integrations are added |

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
