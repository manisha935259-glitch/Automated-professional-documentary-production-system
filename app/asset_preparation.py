"""Safe preparation of NASA preview images for downstream editorial review.

This downloads only small preview images from NASA's asset host. It does not
clear usage rights and these previews must not be treated as final footage.
"""
from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import socket
import tempfile
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit

import httpx

NASA_PREVIEW_HOST = "images-assets.nasa.gov"
ALLOWED_CONTENT_TYPES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
}
MAGIC_PREFIXES = {
    ".jpg": (b"\xff\xd8\xff",),
    ".png": (b"\x89PNG\r\n\x1a\n",),
    ".webp": (b"RIFF",),
    ".gif": (b"GIF87a", b"GIF89a"),
}


class AssetPreparationError(ValueError):
    """Raised when a preview is unsafe or invalid."""


def _resolve_public_host(host: str) -> list[str]:
    try:
        records = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise AssetPreparationError("Preview host DNS lookup failed.") from exc
    return list(dict.fromkeys(record[4][0] for record in records))


def validate_preview_url(
    url: str,
    resolver: Callable[[str], list[str]] = _resolve_public_host,
) -> str:
    """Allow only HTTPS on the exact NASA asset host and public DNS addresses."""
    try:
        parsed = urlsplit(url)
        port = parsed.port
    except ValueError as exc:
        raise AssetPreparationError("Preview URL malformed hai.") from exc
    if (
        parsed.scheme != "https"
        or parsed.hostname != NASA_PREVIEW_HOST
        or parsed.username is not None
        or parsed.password is not None
        or port not in (None, 443)
        or parsed.query
        or parsed.fragment
    ):
        raise AssetPreparationError("Preview URL approved NASA HTTPS host par nahi hai.")
    addresses = resolver(parsed.hostname)
    if not addresses:
        raise AssetPreparationError("Preview host ka DNS address nahi mila.")
    for address in addresses:
        try:
            ip = ipaddress.ip_address(address)
        except ValueError as exc:
            raise AssetPreparationError("Preview host ne invalid IP diya.") from exc
        if not ip.is_global:
            raise AssetPreparationError("Private ya reserved network address block kar diya.")
    return url


def _valid_image_signature(data: bytes, extension: str) -> bool:
    if extension == ".webp":
        return len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    return any(data.startswith(prefix) for prefix in MAGIC_PREFIXES[extension])


class NASAAssetPreparer:
    """Download, validate, hash and cache bounded NASA preview images."""

    provider_id = "nasa_preview_preparer"
    provider_version = "1.0"

    def __init__(
        self,
        storage_dir: str | Path,
        *,
        timeout_seconds: float = 15.0,
        max_asset_bytes: int = 8 * 1024 * 1024,
        client: httpx.Client | None = None,
        resolver: Callable[[str], list[str]] = _resolve_public_host,
    ):
        if timeout_seconds <= 0 or max_asset_bytes < 1024:
            raise ValueError("Timeout positive aur max_asset_bytes kam se kam 1024 hona chahiye.")
        self.storage_dir = Path(storage_dir)
        self.timeout_seconds = timeout_seconds
        self.max_asset_bytes = max_asset_bytes
        self.client = client
        self.resolver = resolver

    def _client(self) -> tuple[httpx.Client, bool]:
        if self.client is not None:
            return self.client, False
        return httpx.Client(timeout=self.timeout_seconds, follow_redirects=False), True

    def prepare(self, candidates: list[dict[str, Any]]) -> dict[str, Any]:
        results: list[dict[str, Any]] = []
        for candidate in candidates:
            asset_id = str(candidate.get("asset_id", "unknown"))
            preview_url = candidate.get("preview_url")
            base = {
                "asset_id": asset_id,
                "preview_url": preview_url,
                "source_url": candidate.get("source_url"),
                "license_status": "review_required",
                "usage_status": "preview_only_not_cleared_for_publication",
            }
            try:
                if not isinstance(preview_url, str) or not preview_url:
                    raise AssetPreparationError("Candidate mein preview URL nahi hai.")
                validate_preview_url(preview_url, self.resolver)
                path, digest, content_type, size, cached = self._download(preview_url)
                results.append({
                    **base,
                    "status": "prepared",
                    "local_path": str(path),
                    "sha256": digest,
                    "content_type": content_type,
                    "size_bytes": size,
                    "cached": cached,
                    "error": None,
                })
            except Exception as exc:
                results.append({
                    **base,
                    "status": "failed",
                    "local_path": None,
                    "sha256": None,
                    "content_type": None,
                    "size_bytes": 0,
                    "cached": False,
                    "error": {"code": "ASSET_PREPARATION_FAILED", "message": str(exc)[:500]},
                })
        prepared = sum(item["status"] == "prepared" for item in results)
        return {
            "provider_id": self.provider_id,
            "provider_version": self.provider_version,
            "status": (
                "not_started" if not results else
                "succeeded" if prepared == len(results) else
                "partial" if prepared else "failed"
            ),
            "candidate_count": len(results),
            "prepared_count": prepared,
            "failed_count": len(results) - prepared,
            "rights_status": "review_required",
            "warnings": [
                "Only NASA preview derivatives were downloaded; original-resolution media is not included.",
                "A prepared preview is not rights clearance and must not be published as an approved asset.",
                "Redirects, non-NASA hosts, private/reserved IPs, oversized files and non-image responses are rejected.",
            ],
            "assets": results,
        }

    def _download(self, url: str) -> tuple[Path, str, str, int, bool]:
        client, should_close = self._client()
        temp_path: Path | None = None
        try:
            with client.stream("GET", url, headers={"Accept": "image/jpeg,image/png,image/webp,image/gif"}) as response:
                if response.is_redirect:
                    raise AssetPreparationError("Redirect blocked.")
                response.raise_for_status()
                content_type = response.headers.get("content-type", "").split(";", 1)[0].lower()
                extension = ALLOWED_CONTENT_TYPES.get(content_type)
                if extension is None:
                    raise AssetPreparationError("Server ne supported image content-type nahi diya.")
                declared = response.headers.get("content-length")
                if declared and int(declared) > self.max_asset_bytes:
                    raise AssetPreparationError("Image configured size limit se badi hai.")
                digest = hashlib.sha256()
                size = 0
                first = bytearray()
                self.storage_dir.mkdir(parents=True, exist_ok=True)
                with tempfile.NamedTemporaryFile(
                    mode="wb", dir=self.storage_dir, prefix=".incoming-", delete=False
                ) as handle:
                    temp_path = Path(handle.name)
                    for chunk in response.iter_bytes():
                        size += len(chunk)
                        if size > self.max_asset_bytes:
                            raise AssetPreparationError("Image configured size limit se badi hai.")
                        if len(first) < 16:
                            first.extend(chunk[:16 - len(first)])
                        digest.update(chunk)
                        handle.write(chunk)
                if not _valid_image_signature(bytes(first), extension):
                    raise AssetPreparationError("Image file signature content-type se match nahi karti.")
            hexdigest = digest.hexdigest()
            destination = self.storage_dir / hexdigest[:2] / f"{hexdigest}{extension}"
            destination.parent.mkdir(parents=True, exist_ok=True)
            if destination.exists():
                temp_path.unlink(missing_ok=True)
                return destination, hexdigest, content_type, size, True
            os.replace(temp_path, destination)
            temp_path = None
            return destination, hexdigest, content_type, size, False
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
            if should_close:
                client.close()


def write_preparation_manifest(result: dict[str, Any], destination: str | Path) -> Path:
    """Persist a JSON manifest without copying binary assets into the repository."""
    path = Path(destination)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(result, ensure_ascii=False, indent=2)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(payload, encoding="utf-8")
    os.replace(temporary, path)
    return path


VIDEO_CONTENT_TYPE = "video/mp4"
MAX_VIDEO_ASSET_BYTES = 200 * 1024 * 1024


def validate_video_asset_url(
    url: str,
    resolver: Callable[[str], list[str]] = _resolve_public_host,
) -> str:
    """Restrict NASA video files and manifests to the public NASA asset host."""
    try:
        parsed = urlsplit(url)
        port = parsed.port
    except ValueError as exc:
        raise AssetPreparationError("Video asset URL malformed hai.") from exc
    if (
        parsed.scheme != "https"
        or parsed.hostname != NASA_PREVIEW_HOST
        or parsed.username is not None
        or parsed.password is not None
        or port not in (None, 443)
        or parsed.fragment
    ):
        raise AssetPreparationError("Video asset approved NASA HTTPS host par nahi hai.")
    addresses = resolver(parsed.hostname)
    if not addresses:
        raise AssetPreparationError("NASA video host ka DNS address nahi mila.")
    for address in addresses:
        try:
            ip = ipaddress.ip_address(address)
        except ValueError as exc:
            raise AssetPreparationError("NASA video host ne invalid IP diya.") from exc
        if not ip.is_global:
            raise AssetPreparationError("Private ya reserved network address block kar diya.")
    return url


class NASAVideoPreparer:
    """Fetch NASA's asset manifest and cache bounded MP4 derivatives, not thumbnails."""

    provider_id = "nasa_video_preparer"
    provider_version = "1.0"

    def __init__(
        self,
        storage_dir: str | Path,
        *,
        timeout_seconds: float = 30.0,
        max_asset_bytes: int = MAX_VIDEO_ASSET_BYTES,
        client: httpx.Client | None = None,
        resolver: Callable[[str], list[str]] = _resolve_public_host,
    ):
        if timeout_seconds <= 0 or max_asset_bytes < 1024:
            raise ValueError("Timeout positive aur video size limit kam se kam 1024 bytes honi chahiye.")
        self.storage_dir = Path(storage_dir)
        self.timeout_seconds = timeout_seconds
        self.max_asset_bytes = max_asset_bytes
        self.client = client
        self.resolver = resolver

    def _client(self) -> tuple[httpx.Client, bool]:
        if self.client is not None:
            return self.client, False
        return httpx.Client(timeout=self.timeout_seconds, follow_redirects=False), True

    def _get_manifest(self, url: str) -> list[str]:
        validate_video_asset_url(url, self.resolver)
        client, should_close = self._client()
        try:
            response = client.get(url, headers={"Accept": "application/json"})
            if response.is_redirect:
                raise AssetPreparationError("NASA video manifest redirect blocked.")
            response.raise_for_status()
            if "json" not in response.headers.get("content-type", "").lower():
                raise AssetPreparationError("NASA video manifest JSON response nahi hai.")
            payload = response.json()
        finally:
            if should_close:
                client.close()
        if not isinstance(payload, list):
            raise AssetPreparationError("NASA video manifest ka format valid nahi hai.")
        urls = [
            item for item in payload
            if isinstance(item, str) and item.lower().split("?", 1)[0].endswith(".mp4")
        ]
        safe_urls = []
        for item in urls:
            try:
                safe_urls.append(validate_video_asset_url(item, self.resolver))
            except AssetPreparationError:
                continue
        if not safe_urls:
            raise AssetPreparationError("NASA manifest mein approved MP4 file nahi mili.")
        # Prefer a moderate derivative; fall back to another MP4 if unavailable.
        return sorted(
            safe_urls,
            key=lambda item: (
                0 if "~medium." in item.lower() else
                1 if "~small." in item.lower() else
                2 if "~orig." in item.lower() else 3
            ),
        )

    def _download_mp4(self, url: str) -> tuple[Path, str, int, bool]:
        validate_video_asset_url(url, self.resolver)
        client, should_close = self._client()
        temporary: Path | None = None
        try:
            with client.stream("GET", url, headers={"Accept": "video/mp4"}) as response:
                if response.is_redirect:
                    raise AssetPreparationError("NASA video download redirect blocked.")
                response.raise_for_status()
                content_type = response.headers.get("content-type", "").split(";", 1)[0].lower()
                if content_type not in {"video/mp4", "application/mp4", "application/octet-stream"}:
                    raise AssetPreparationError("NASA video response MP4 content type nahi hai.")
                declared = response.headers.get("content-length")
                if declared and int(declared) > self.max_asset_bytes:
                    raise AssetPreparationError("Video configured size limit se badi hai.")
                digest = hashlib.sha256()
                size = 0
                first = bytearray()
                self.storage_dir.mkdir(parents=True, exist_ok=True)
                with tempfile.NamedTemporaryFile(mode="wb", dir=self.storage_dir, prefix=".incoming-video-", delete=False) as handle:
                    temporary = Path(handle.name)
                    for chunk in response.iter_bytes():
                        size += len(chunk)
                        if size > self.max_asset_bytes:
                            raise AssetPreparationError("Video configured size limit se badi hai.")
                        if len(first) < 64:
                            first.extend(chunk[:64 - len(first)])
                        digest.update(chunk)
                        handle.write(chunk)
                # ISO Base Media File Format / MP4 signature check.
                if len(first) < 12 or first[4:8] != b"ftyp":
                    raise AssetPreparationError("Downloaded video MP4 signature valid nahi hai.")
            hexdigest = digest.hexdigest()
            destination = self.storage_dir / hexdigest[:2] / (hexdigest + ".mp4")
            destination.parent.mkdir(parents=True, exist_ok=True)
            if destination.exists():
                temporary.unlink(missing_ok=True)
                return destination, hexdigest, size, True
            os.replace(temporary, destination)
            temporary = None
            return destination, hexdigest, size, False
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
            if should_close:
                client.close()

    def prepare(self, candidates: list[dict[str, Any]]) -> dict[str, Any]:
        results: list[dict[str, Any]] = []
        for candidate in candidates:
            base = {
                "asset_id": str(candidate.get("asset_id", "unknown")),
                "source_url": candidate.get("source_url"),
                "preview_url": candidate.get("preview_url"),
                "title": str(candidate.get("title", "")),
                "description": str(candidate.get("description", "")),
                "credit": str(candidate.get("credit", "")),
                "media_type": "video",
                "license_status": "review_required",
                "usage_status": "preview_only_not_cleared_for_publication",
            }
            try:
                manifest_url = candidate.get("source_url")
                if not isinstance(manifest_url, str) or "/video/" not in urlsplit(manifest_url).path:
                    raise AssetPreparationError("Video candidate mein NASA asset manifest URL nahi hai.")
                video_urls = self._get_manifest(manifest_url)
                selected_url = video_urls[0]
                path, digest, size, cached = self._download_mp4(selected_url)
                results.append({
                    **base, "status": "prepared", "local_path": str(path),
                    "video_url": selected_url, "sha256": digest, "size_bytes": size,
                    "cached": cached, "content_type": VIDEO_CONTENT_TYPE, "error": None,
                })
            except Exception as exc:
                results.append({
                    **base, "status": "failed", "local_path": None, "video_url": None,
                    "sha256": None, "size_bytes": 0, "cached": False,
                    "content_type": None,
                    "error": {"code": "NASA_VIDEO_PREPARATION_FAILED", "message": str(exc)[:500]},
                })
        prepared = sum(item["status"] == "prepared" for item in results)
        return {
            "provider_id": self.provider_id, "provider_version": self.provider_version,
            "status": (
                "not_started" if not results else "succeeded" if prepared == len(results)
                else "partial" if prepared else "failed"
            ),
            "candidate_count": len(results), "prepared_count": prepared,
            "failed_count": len(results) - prepared, "rights_status": "review_required",
            "max_video_bytes": self.max_asset_bytes,
            "warnings": [
                "Only bounded NASA MP4 derivatives were downloaded; no automatic rights clearance.",
                "Video preview thumbnails are never treated as the moving footage.",
                "Duration, dimensions, codec and editorial suitability still require media probing before timeline use.",
            ],
            "assets": results,
        }
