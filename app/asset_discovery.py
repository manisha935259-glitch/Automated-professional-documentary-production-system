"""NASA Image and Video Library discovery adapter.

Discovery only: it records provenance and preview links, never downloads media
or asserts that an item is automatically cleared for commercial reuse.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any, Protocol

import httpx

NASA_SEARCH_URL = "https://images-api.nasa.gov/search"
NASA_ASSET_HOST = "images-assets.nasa.gov"


@dataclass(frozen=True)
class AssetCandidate:
    asset_id: str
    title: str
    description: str
    media_type: str
    date_created: str
    center: str
    source_url: str
    preview_url: str | None
    credit: str
    license_status: str = "review_required"
    review_flags: tuple[str, ...] = (
        "verify_item_level_rights",
        "check_third_party_content_and_attribution",
        "human_license_review_required",
    )

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["review_flags"] = list(self.review_flags)
        return payload


class AssetDiscoveryProvider(Protocol):
    provider_id: str

    def search(self, query: str, limit: int = 10) -> list[AssetCandidate]: ...


def build_beat_queries(documentary_json: dict[str, Any], max_queries: int = 20) -> list[str]:
    """Build deterministic search phrases from the user's original visual metadata."""
    queries: list[str] = []
    seen: set[str] = set()
    beats = documentary_json.get("beats", [])
    if not isinstance(beats, list):
        return queries
    for beat in beats:
        if not isinstance(beat, dict):
            continue
        visual = beat.get("visual", {})
        show = beat.get("show", {})
        terms: list[str] = []
        if isinstance(visual, dict):
            for key in ("keywords", "must", "title_must"):
                values = visual.get(key, [])
                if isinstance(values, list):
                    terms.extend(str(value).strip() for value in values if str(value).strip())
        if isinstance(show, dict):
            scene = show.get("scene")
            if isinstance(scene, str) and scene.strip():
                terms.append(scene.strip())
        phrase = " ".join(dict.fromkeys(terms))
        normalized = re.sub(r"\s+", " ", phrase).strip()
        fingerprint = normalized.casefold()
        if normalized and fingerprint not in seen:
            seen.add(fingerprint)
            queries.append(normalized)
        if len(queries) >= max_queries:
            break
    return queries


class NASAImageLibraryProvider:
    provider_id = "nasa_image_and_video_library"
    provider_version = "1.1"

    def __init__(
        self, timeout_seconds: float = 20.0, client: httpx.Client | None = None,
        media_type: str = "image",
    ):
        if media_type not in {"image", "video"}:
            raise ValueError("NASA media_type sirf image ya video ho sakta hai.")
        self.timeout_seconds = timeout_seconds
        self._client = client
        self.media_type = media_type

    def _get_client(self) -> tuple[httpx.Client, bool]:
        if self._client is not None:
            return self._client, False
        return httpx.Client(timeout=self.timeout_seconds, follow_redirects=True), True

    def search(self, query: str, limit: int = 10) -> list[AssetCandidate]:
        query = query.strip()
        if not query:
            raise ValueError("NASA asset search query khaali nahi ho sakti.")
        if limit < 1 or limit > 100:
            raise ValueError("NASA asset search limit 1 se 100 ke beech honi chahiye.")
        client, should_close = self._get_client()
        try:
            response = client.get(
                NASA_SEARCH_URL,
                params={"q": query, "media_type": self.media_type, "page_size": limit},
            )
            response.raise_for_status()
            payload = response.json()
        finally:
            if should_close:
                client.close()
        collection = payload.get("collection", {}) if isinstance(payload, dict) else {}
        items = collection.get("items", []) if isinstance(collection, dict) else []
        candidates: list[AssetCandidate] = []
        seen_ids: set[str] = set()
        for item in items:
            if not isinstance(item, dict):
                continue
            data = item.get("data", [])
            if not data or not isinstance(data[0], dict):
                continue
            record = data[0]
            asset_id = str(record.get("nasa_id", "")).strip()
            media_type = str(record.get("media_type", "")).strip()
            if not asset_id or asset_id in seen_ids or media_type != self.media_type:
                continue
            seen_ids.add(asset_id)
            links = item.get("links", [])
            preview = next(
                (
                    link.get("href") for link in links
                    if isinstance(link, dict)
                    and link.get("rel") == "preview"
                    and isinstance(link.get("href"), str)
                    and link["href"].startswith("https://")
                ),
                None,
            )
            href = item.get("href")
            if not isinstance(href, str) or not href.startswith(f"https://{NASA_ASSET_HOST}/"):
                href = f"https://images.nasa.gov/details-{asset_id}.html"
            candidates.append(
                AssetCandidate(
                    asset_id=asset_id,
                    title=str(record.get("title", "")).strip() or asset_id,
                    description=str(record.get("description", "")).strip()[:4000],
                    media_type=media_type,
                    date_created=str(record.get("date_created", "")).strip(),
                    center=str(record.get("center", "")).strip(),
                    source_url=href,
                    preview_url=preview,
                    credit=str(record.get("photographer", "") or record.get("center", "")).strip(),
                )
            )
            if len(candidates) >= limit:
                break
        return candidates


def discover_documentary_assets(
    documentary_json: dict[str, Any],
    provider: AssetDiscoveryProvider,
    per_query_limit: int = 5,
) -> dict[str, Any]:
    """Search every distinct beat query and retain failures instead of hiding gaps."""
    if per_query_limit < 1 or per_query_limit > 100:
        raise ValueError("per_query_limit 1 se 100 ke beech honi chahiye.")
    query_results: list[dict[str, Any]] = []
    all_candidates: list[dict[str, Any]] = []
    seen_assets: set[str] = set()
    for query in build_beat_queries(documentary_json):
        try:
            candidates = provider.search(query, limit=per_query_limit)
            normalized = []
            for candidate in candidates:
                item = candidate.to_dict()
                normalized.append(item)
                asset_id = item.get("asset_id")
                if asset_id and asset_id not in seen_assets:
                    seen_assets.add(asset_id)
                    all_candidates.append(item)
            query_results.append({
                "query": query,
                "status": "succeeded",
                "candidate_count": len(normalized),
                "candidates": normalized,
                "error": None,
            })
        except Exception as exc:
            query_results.append({
                "query": query,
                "status": "failed",
                "candidate_count": 0,
                "candidates": [],
                "error": {
                    "code": "ASSET_PROVIDER_SEARCH_FAILED",
                    "message": str(exc)[:1000],
                },
            })
    return {
        "provider_id": provider.provider_id,
        "provider_version": getattr(provider, "provider_version", "unknown"),
        "status": (
            "not_started" if not query_results
            else "succeeded" if all(item["status"] == "succeeded" for item in query_results)
            else "partial" if any(item["status"] == "succeeded" for item in query_results)
            else "failed"
        ),
        "query_count": len(query_results),
        "candidate_count": len(all_candidates),
        "queries": query_results,
        "candidates": all_candidates,
        "warnings": [
            "NASA-library results are discovery leads, not automatically rights-cleared assets.",
            "Verify item-level rights, third-party content and attribution before production use.",
        ],
    }



def discover_documentary_media(
    documentary_json: dict[str, Any],
    *,
    image_provider: AssetDiscoveryProvider | None = None,
    video_provider: AssetDiscoveryProvider | None = None,
    per_query_limit: int = 5,
) -> dict[str, Any]:
    """Discover both still images and moving footage; keep each provider's result visible."""
    image_result = discover_documentary_assets(
        documentary_json, image_provider or NASAImageLibraryProvider(media_type="image"),
        per_query_limit=per_query_limit,
    )
    video_result = discover_documentary_assets(
        documentary_json, video_provider or NASAImageLibraryProvider(media_type="video"),
        per_query_limit=per_query_limit,
    )
    combined: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for media_result in (image_result, video_result):
        for candidate in media_result["candidates"]:
            identity = (str(candidate.get("media_type")), str(candidate.get("asset_id")))
            if identity not in seen:
                seen.add(identity)
                combined.append(candidate)
    statuses = (image_result["status"], video_result["status"])
    successful = sum(status in {"succeeded", "partial"} for status in statuses)
    return {
        "provider_id": "nasa_image_and_video_library",
        "provider_version": "1.1",
        "status": (
            "not_started" if all(status == "not_started" for status in statuses)
            else "succeeded" if all(status == "succeeded" for status in statuses)
            else "partial" if successful else "failed"
        ),
        "query_count": image_result["query_count"] + video_result["query_count"],
        "candidate_count": len(combined),
        "media_type_counts": {
            "image": sum(item.get("media_type") == "image" for item in combined),
            "video": sum(item.get("media_type") == "video" for item in combined),
        },
        "media_results": {"images": image_result, "videos": video_result},
        "candidates": combined,
        "warnings": [
            "Video candidates are discovery records only; moving footage has not yet been downloaded or transcoded.",
            "NASA catalogue records can contain third-party material; verify item-level rights, attribution and usage terms.",
            "NASA preview thumbnails are not the video footage itself.",
        ],
    }
