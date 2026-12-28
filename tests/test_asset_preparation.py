import httpx
import pytest

from app.asset_preparation import (
    AssetPreparationError,
    NASAAssetPreparer,
    validate_preview_url,
    write_preparation_manifest,
)


NASA_URL = "https://images-assets.nasa.gov/image/PIA12345/PIA12345~thumb.jpg"
JPEG = b"\xff\xd8\xff" + b"test-image-bytes"


def public_resolver(host):
    assert host == "images-assets.nasa.gov"
    return ["8.8.8.8"]


def candidate(url=NASA_URL):
    return {
        "asset_id": "PIA12345",
        "title": "Hubble preview",
        "preview_url": url,
        "source_url": "https://images.nasa.gov/details-PIA12345.html",
        "credit": "NASA",
        "license_status": "review_required",
    }


def test_prepare_downloads_valid_preview_and_records_rights_warning(tmp_path):
    client = httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(
            200, headers={"content-type": "image/jpeg", "content-length": str(len(JPEG))},
            content=JPEG,
        )
    ))
    result = NASAAssetPreparer(
        tmp_path / "cache", client=client, resolver=public_resolver
    ).prepare([candidate()])
    client.close()

    assert result["status"] == "succeeded"
    assert result["prepared_count"] == 1
    asset = result["assets"][0]
    assert asset["status"] == "prepared"
    assert asset["license_status"] == "review_required"
    assert asset["usage_status"] == "preview_only_not_cleared_for_publication"
    assert asset["size_bytes"] == len(JPEG)
    assert __import__("pathlib").Path(asset["local_path"]).read_bytes() == JPEG


def test_duplicate_content_is_cached_by_sha256(tmp_path):
    requests = []
    def handler(request):
        requests.append(request)
        return httpx.Response(200, headers={"content-type": "image/jpeg"}, content=JPEG)
    client = httpx.Client(transport=httpx.MockTransport(handler))
    preparer = NASAAssetPreparer(tmp_path / "cache", client=client, resolver=public_resolver)
    first = preparer.prepare([candidate()])["assets"][0]
    second = preparer.prepare([candidate()])["assets"][0]
    client.close()

    assert len(requests) == 2
    assert first["sha256"] == second["sha256"]
    assert first["local_path"] == second["local_path"]
    assert second["cached"] is True


@pytest.mark.parametrize("url", [
    "http://images-assets.nasa.gov/image/a.jpg",
    "https://evil.example/a.jpg",
    "https://images-assets.nasa.gov.evil.example/a.jpg",
    "https://user@images-assets.nasa.gov/a.jpg",
    "https://images-assets.nasa.gov:444/a.jpg",
])
def test_rejects_non_nasa_or_unsafe_urls(url):
    with pytest.raises(AssetPreparationError):
        validate_preview_url(url, public_resolver)


def test_rejects_private_dns_addresses():
    with pytest.raises(AssetPreparationError, match="Private"):
        validate_preview_url(NASA_URL, lambda host: ["127.0.0.1"])


def test_redirect_is_not_followed(tmp_path):
    requests = []
    def handler(request):
        requests.append(request)
        return httpx.Response(302, headers={"location": "https://evil.example/file.jpg"})
    client = httpx.Client(transport=httpx.MockTransport(handler))
    result = NASAAssetPreparer(
        tmp_path / "cache", client=client, resolver=public_resolver
    ).prepare([candidate()])
    client.close()
    assert len(requests) == 1
    assert result["assets"][0]["status"] == "failed"
    assert "Redirect blocked" in result["assets"][0]["error"]["message"]


def test_rejects_oversized_and_non_image_payloads(tmp_path):
    def oversized(request):
        return httpx.Response(
            200, headers={"content-type": "image/jpeg"},
            content=b"\xff\xd8\xff" + b"x" * 2000,
        )
    client = httpx.Client(transport=httpx.MockTransport(oversized))
    result = NASAAssetPreparer(
        tmp_path / "large", client=client, resolver=public_resolver, max_asset_bytes=1024
    ).prepare([candidate()])
    client.close()
    assert result["assets"][0]["status"] == "failed"
    assert "size limit" in result["assets"][0]["error"]["message"]

    client = httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, headers={"content-type": "text/html"}, content=b"<html>")
    ))
    result = NASAAssetPreparer(
        tmp_path / "html", client=client, resolver=public_resolver
    ).prepare([candidate()])
    client.close()
    assert result["assets"][0]["status"] == "failed"
    assert "content-type" in result["assets"][0]["error"]["message"]


def test_rejects_mismatched_image_signature(tmp_path):
    client = httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, headers={"content-type": "image/jpeg"}, content=b"not-a-jpeg")
    ))
    result = NASAAssetPreparer(
        tmp_path / "bad", client=client, resolver=public_resolver
    ).prepare([candidate()])
    client.close()
    assert result["assets"][0]["status"] == "failed"
    assert "signature" in result["assets"][0]["error"]["message"]


def test_manifest_is_written_as_json(tmp_path):
    path = write_preparation_manifest({"status": "succeeded", "assets": []}, tmp_path / "manifest.json")
    assert path.exists()
    assert '"status": "succeeded"' in path.read_text(encoding="utf-8")
