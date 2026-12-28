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
