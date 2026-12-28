# Phase 3 — Asset Preparation Engine

## Purpose

Turn discovered NASA candidates into bounded, locally cached preview derivatives so later scene assembly can inspect and use them as visual references. This is not a rights-clearance system.

## Implemented

- Downloads only the NASA Image Library preview URL from the exact `images-assets.nasa.gov` host.
- Requires HTTPS and the standard port; rejects credentials, query strings, fragments, non-NASA hosts, private/reserved DNS results and redirects.
- Uses finite HTTP timeouts, a configurable per-file byte cap, an image content-type allowlist and file-signature checks.
- Computes SHA-256 and deduplicates identical content in a content-addressed cache.
- Writes a JSON manifest under `data/assets/manifests/`; binary assets stay under ignored `data/assets/cache/`, not in Git.
- Records source ID/URL, preview URL, content type, size, checksum, cache status and per-item errors.
- Worker executes `asset_preparation` after asset discovery and persists the manifest path in the production job stage output.

## Important limits

- NASA still-image previews and bounded MP4 video derivatives are downloaded to local content-addressed caches. Video derivatives are capped at 200 MiB by default.
- Every item remains `review_required`; preparation does not grant permission to publish or use commercially.
- The manifest explicitly marks each item `preview_only_not_cleared_for_publication` and the worker output sets `publication_allowed: false`.
- No external media is added to the Git repository.
- DNS checks reduce SSRF exposure, redirects are disabled, and only the exact NASA preview host is accepted. Production deployment should additionally use outbound network egress rules.

## Verification

Tests cover valid JPEG preparation, content-addressed caching, URL allowlisting, private IP rejection, redirect rejection, size caps, MIME/signature validation and manifest writing.


## Moving-footage discovery increment

The NASA Image and Video Library discovery adapter now searches both `media_type=image` and `media_type=video` for each distinct visual query. The persisted discovery result keeps image and video provider results separately and reports media-type counts to the worker. Video catalogue records preserve the NASA source URL and preview thumbnail URL, while rights remain review-required.

Important boundary: the video preview URL is a thumbnail, not the MP4 footage. The separate video preparation stage fetches the NASA asset manifest and downloads an approved NASA-hosted MP4 derivative; it does not mistake the thumbnail for video.


## Bounded MP4 preparation and timeline handoff

Added `NASAVideoPreparer` alongside the existing still-image preview preparer. For video candidates it:
1. Accepts only the NASA asset-manifest endpoint on the exact HTTPS `images-assets.nasa.gov` host and rejects private/reserved DNS answers.
2. Fetches the manifest without following redirects, accepts only approved NASA-hosted MP4 URLs, and prefers a moderate derivative when present.
3. Downloads with a 200 MiB default upper bound, streams to a temporary file, checks the MP4 `ftyp` signature, computes SHA-256 and stores the file in a content-addressed cache.
4. Records source URL, selected MP4 URL, title, description, file hash, rights-review status and explicit non-publication gate.

The worker routes still-image candidates to the image preparer and video candidates to the MP4 preparer, then writes one combined manifest. Scene assembly attaches the best-matching prepared video as `video_asset_candidate`. The Remotion composition plays a validated clip as a muted background, with the still image retained as fallback. The adapter verifies the copied file hash and probes source duration, H.264 codec, dimensions and frame rate. Clips shorter than the scene are not frozen or looped; they fall back to the still image.

CI now has a real Remotion integration test that generates a short synthetic H.264 test-pattern MP4 with FFmpeg, passes it through the adapter, renders the composition and verifies the resulting MP4 plus the source-video metadata. This validates the actual moving-video playback path without downloading external footage. Rights for NASA assets remain review-required; no downloaded file is automatically approved for publication.


## Preview render technical QC

The worker quality-check stage now runs FFprobe stream/container/duration checks plus FFmpeg signal analysis:
- blackdetect flags sustained near-black intervals (minimum 1 second).
- silencedetect flags sustained audio silence (below -45 dB for at least 2 seconds).
- Detected intervals and timestamps are stored in the QC JSON report.

These detections are advisory warnings, not automatic failures. The channel's restrained dark visual style can intentionally contain dark shots, and narration can include deliberate pauses. Human editorial review remains necessary. The QC stage does not certify factual accuracy, word-level synchronization, music quality, licensing, or publication rights.
