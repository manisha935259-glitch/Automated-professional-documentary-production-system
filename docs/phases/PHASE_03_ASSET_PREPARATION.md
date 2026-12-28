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

- Only preview derivatives are downloaded. Original-resolution media and video downloads are not implemented.
- Every item remains `review_required`; preparation does not grant permission to publish or use commercially.
- The manifest explicitly marks each item `preview_only_not_cleared_for_publication` and the worker output sets `publication_allowed: false`.
- No external media is added to the Git repository.
- DNS checks reduce SSRF exposure, redirects are disabled, and only the exact NASA preview host is accepted. Production deployment should additionally use outbound network egress rules.

## Verification

Tests cover valid JPEG preparation, content-addressed caching, URL allowlisting, private IP rejection, redirect rejection, size caps, MIME/signature validation and manifest writing.


## Moving-footage discovery increment

The NASA Image and Video Library discovery adapter now searches both `media_type=image` and `media_type=video` for each distinct visual query. The persisted discovery result keeps image and video provider results separately and reports media-type counts to the worker. Video catalogue records preserve the NASA source URL and preview thumbnail URL, while rights remain review-required.

Important boundary: the video preview URL is a thumbnail, not the MP4 footage. This increment discovers candidate videos only; it does not yet fetch the NASA asset manifest, download video files, transcode proxies, inspect clip duration/resolution, or attach selected video clips to the Remotion timeline. The preparation stage still downloads bounded image previews only. These steps must be implemented and tested before a moving-footage candidate can be used in a rendered documentary.


## Bounded MP4 preparation and timeline handoff

Added `NASAVideoPreparer` alongside the existing still-image preview preparer. For video candidates it:
1. Accepts only the NASA asset-manifest endpoint on the exact HTTPS `images-assets.nasa.gov` host and rejects private/reserved DNS answers.
2. Fetches the manifest without following redirects, accepts only approved NASA-hosted MP4 URLs, and prefers a moderate derivative when present.
3. Downloads with a 200 MiB default upper bound, streams to a temporary file, checks the MP4 `ftyp` signature, computes SHA-256 and stores the file in a content-addressed cache.
4. Records source URL, selected MP4 URL, title, description, file hash, rights-review status and explicit non-publication gate.

The worker now routes still-image candidates only to the image preparer and video candidates only to the MP4 preparer, then writes one combined manifest. Scene assembly keeps the still image as the current Remotion visual and separately attaches the best-matching prepared video as `video_asset_candidate`. That candidate is deliberately marked `prepared_pending_remotion_video_support`: the current Remotion composition does not yet play moving video clips, so this increment does not pretend the downloaded clip is already visible in the rendered MP4.

The video is now downloaded and stored, but duration, frame size, frame rate, codec suitability, trimming, audio-track handling and actual Remotion video playback remain the next integration gate. Rights remain review-required; no downloaded file is automatically approved for publication.
