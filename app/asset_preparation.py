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
