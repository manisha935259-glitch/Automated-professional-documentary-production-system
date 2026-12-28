import httpx
import pytest

from app.asset_discovery import (
    NASAImageLibraryProvider,
    build_beat_queries,
)


def test_build_beat_queries_uses_original_json_visual_metadata_and_deduplicates():
    payload = {
        "beats": [
            {
                "visual": {
                    "keywords": ["Hubble telescope", "mirror"],
                    "must": ["space observatory"],
                    "title_must": ["NASA"],
                },
                "show": {"scene": "Telescope in orbit"},
            },
            {
                "visual": {
                    "keywords": ["Hubble telescope", "mirror"],
                    "must": ["space observatory"],
                    "title_must": ["NASA"],
                },
                "show": {"scene": "Telescope in orbit"},
            },
        ]
    }
    assert build_beat_queries(payload) == [
        "Hubble telescope mirror space observatory NASA Telescope in orbit"
    ]


def test_nasa_provider_normalizes_provenance_and_requires_license_review():
    def handler(request):
        assert request.url.params["q"] == "Hubble telescope"
        return httpx.Response(
            200,
            json={
                "collection": {
                    "items": [
                        {
                            "data": [{
                                "nasa_id": "PIA12345",
                                "title": "Hubble in orbit",
                                "description": "A telescope image.",
                                "media_type": "image",
                                "date_created": "2020-01-01T00:00:00Z",
                                "center": "NASA",
                            }],
                            "links": [{
                                "rel": "preview",
                                "href": "https://images-assets.nasa.gov/image/PIA12345/PIA12345~thumb.jpg",
                            }],
                            "href": "https://images-assets.nasa.gov/image/PIA12345",
                        }
                    ]
                }
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    results = NASAImageLibraryProvider(client=client).search("Hubble telescope", limit=3)
    client.close()
    assert len(results) == 1
    result = results[0]
    assert result.asset_id == "PIA12345"
    assert result.source_url == "https://images-assets.nasa.gov/image/PIA12345"
    assert result.preview_url.endswith("~thumb.jpg")
    assert result.license_status == "review_required"
    assert "human_license_review_required" in result.review_flags


def test_nasa_provider_rejects_invalid_query_and_limit():
    provider = NASAImageLibraryProvider(client=httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={}))
    ))
    with pytest.raises(ValueError, match="query"):
        provider.search(" ")
    with pytest.raises(ValueError, match="limit"):
        provider.search("Moon", limit=101)


def test_discover_documentary_assets_collects_all_queries_deduplicates_and_reports_partial_failure():
    from dataclasses import dataclass
    from app.asset_discovery import AssetCandidate, discover_documentary_assets

    class Provider:
        provider_id = "fake_provider"
        provider_version = "test"

        def search(self, query, limit=10):
            if "Orbit" in query:
                raise RuntimeError("temporary provider outage")
            return [AssetCandidate(
                asset_id="NASA-1",
                title="Earth from space",
                description="Test result",
                media_type="image",
                date_created="2024-01-01",
                center="NASA",
                source_url="https://images.nasa.gov/details-NASA-1.html",
                preview_url=None,
                credit="NASA",
            )]

    payload = {
        "beats": [
            {"visual": {"keywords": ["Earth"]}, "show": {"scene": "Earth view"}},
            {"visual": {"keywords": ["Orbit"]}, "show": {"scene": "Orbit view"}},
        ]
    }
    result = discover_documentary_assets(payload, Provider())
    assert result["status"] == "partial"
    assert result["query_count"] == 2
    assert result["candidate_count"] == 1
    assert result["queries"][1]["status"] == "failed"
    assert result["queries"][1]["error"]["code"] == "ASSET_PROVIDER_SEARCH_FAILED"
    assert result["candidates"][0]["license_status"] == "review_required"
