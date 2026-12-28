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
    provider_version = "1.0"

    def __init__(self, timeout_seconds: float = 20.0, client: httpx.Client | None = None):
        self.timeout_seconds = timeout_seconds
        self._client = client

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
                params={"q": query, "media_type": "image", "page_size": limit},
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
            if not asset_id or asset_id in seen_ids or media_type != "image":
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
