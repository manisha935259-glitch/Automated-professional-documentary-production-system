# Phase 3 — Narration Audio Engine

## Implemented

- `app/narration_audio.py` defines a local Piper CLI TTS adapter.
- The canonical JSON is re-parsed from the exact stored source payload. Each original `beats[].text` is passed unchanged to TTS.
- Produces one PCM WAV per beat and records beat ID, chapter, exact narration, narration SHA-256, audio SHA-256, sample rate, channels, frame count, duration and byte size.
- Validates WAV structure and basic audio parameters before accepting output.
- Writes an audio manifest under `data/audio/<job-id>/audio_manifest.json`; audio files stay outside Git.
- The production worker executes `narration_audio` after asset preparation.
- A missing Piper executable or voice model blocks the job with `TTS_PROVIDER_NOT_CONFIGURED`; no placeholder/silent audio is generated.

## Runtime configuration

Install the Piper runtime and a compatible local voice model on the worker machine, then set:

- `PIPER_BIN`: Piper executable path or command name (defaults to `piper`).
- `PIPER_MODEL`: path to the selected Piper `.onnx` voice model.

The worker does not download voice models automatically. This avoids silently choosing a voice, adding unreviewed model files, or relying on a network download during production. Model licensing and language suitability must be checked before production use.

## Current limits

- One WAV is produced per beat; no final continuous narration mix yet.
- No word-level timestamps, forced alignment, pronunciation dictionary, prosody controls, silence trimming, loudness normalization or audio QC yet.
- Voice consistency depends on using the same configured model/runtime.
- This stage does not add music or sound effects.
