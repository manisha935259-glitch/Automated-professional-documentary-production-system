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
