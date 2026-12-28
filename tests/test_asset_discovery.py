import httpx
import pytest

from app.asset_discovery import (
    NASAImageLibraryProvider,
    build_beat_queries,
    discover_documentary_media,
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



def test_nasa_provider_can_search_video_media_type_and_preserves_preview_thumbnail():
    def handler(request):
        assert request.url.params["media_type"] == "video"
        return httpx.Response(200, json={"collection": {"items": [{
            "data": [{
                "nasa_id": "NASA-VIDEO-1",
                "title": "Earth from orbit video",
                "description": "Moving footage from orbit.",
                "media_type": "video",
                "date_created": "2023-01-01T00:00:00Z",
                "center": "NASA",
            }],
            "links": [{
                "rel": "preview",
                "href": "https://images-assets.nasa.gov/video/NASA-VIDEO-1/NASA-VIDEO-1~thumb.jpg",
            }],
            "href": "https://images-assets.nasa.gov/video/NASA-VIDEO-1",
        }]}})
    client = httpx.Client(transport=httpx.MockTransport(handler))
    results = NASAImageLibraryProvider(client=client, media_type="video").search("Earth orbit", limit=2)
    client.close()
    assert len(results) == 1
    assert results[0].media_type == "video"
    assert results[0].preview_url.endswith("~thumb.jpg")
    assert results[0].license_status == "review_required"


def test_discover_documentary_media_keeps_image_and_video_results_separate():
    from app.asset_discovery import AssetCandidate

    class Provider:
        provider_version = "test"
        def __init__(self, provider_id, media_type):
            self.provider_id = provider_id
            self.media_type = media_type
        def search(self, query, limit=10):
            return [AssetCandidate(
                asset_id=self.media_type + "-1",
                title=self.media_type + " result",
                description="candidate",
                media_type=self.media_type,
                date_created="2024-01-01",
                center="NASA",
                source_url="https://images.nasa.gov/details-" + self.media_type + "-1.html",
                preview_url=None,
                credit="NASA",
            )]

    result = discover_documentary_media(
        {"beats": [{"visual": {"keywords": ["Earth"]}, "show": {"scene": "Earth from orbit"}}]},
        image_provider=Provider("test_images", "image"),
        video_provider=Provider("test_videos", "video"),
    )
    assert result["status"] == "succeeded"
    assert result["media_type_counts"] == {"image": 1, "video": 1}
    assert len(result["media_results"]["images"]["candidates"]) == 1
    assert len(result["media_results"]["videos"]["candidates"]) == 1
    assert {item["media_type"] for item in result["candidates"]} == {"image", "video"}
    assert any("not yet been downloaded" in warning for warning in result["warnings"])
