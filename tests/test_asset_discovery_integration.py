import json

from fastapi.testclient import TestClient

from app import main
from app.asset_discovery import AssetCandidate


class FakeProvider:
    provider_id = "fake_nasa"
    provider_version = "test"

    def __init__(self, media_type="image"):
        self.media_type = media_type

    def search(self, query, limit=10):
        return [AssetCandidate(
            asset_id=f"NASA-{query[:8]}",
            title=f"Result for {query}",
            description="Mocked discovery candidate",
            media_type=self.media_type,
            date_created="2025-01-01",
            center="NASA",
            source_url="https://images.nasa.gov/details-mock.html",
            preview_url=None,
            credit="NASA",
        )]


def test_asset_discovery_uses_saved_json_and_persists_provenance(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "asset-runs.sqlite3")
    main.init_db()
    with TestClient(main.app) as client:
        project = client.post(
            "/api/projects", json={"title": "Asset test", "language": "hi-Latn"}
        ).json()
        script = {
            "title": "Space",
            "roadmap": [],
            "terms": [],
            "verify": [],
            "sources": [],
            "target_sec": 30,
            "beats": [{
                "id": "one",
                "chapter": "Hook",
                "text": "A telescope looks at space.",
                "show": {"type": "footage", "scene": "Hubble in orbit", "data": {}},
                "visual": {"keywords": ["Hubble telescope"], "must": [], "avoid": []},
            }],
        }
        raw = json.dumps(script)
        saved = client.post(
            f"/api/projects/{project['id']}/scripts/json",
            json={"raw_json": raw},
        ).json()
        monkeypatch.setattr(main, "NASAImageLibraryProvider", FakeProvider)

        response = client.post(
            f"/api/projects/{project['id']}/scripts/{saved['id']}/asset-discovery"
        )
        assert response.status_code == 200
        run = response.json()
        assert run["status"] == "succeeded"
        assert run["result"]["provider_id"] == "nasa_image_and_video_library"
        assert run["result"]["candidate_count"] == 2
        assert run["result"]["media_type_counts"] == {"image": 1, "video": 1}
        assert {item["media_type"] for item in run["result"]["candidates"]} == {"image", "video"}
        assert run["result"]["candidates"][0]["license_status"] == "review_required"

        fetched = client.get(
            f"/api/projects/{project['id']}/asset-discovery/{run['id']}"
        )
        assert fetched.status_code == 200
        assert fetched.json()["script_sha256"] == run["script_sha256"]
        assert fetched.json()["result"]["media_type_counts"]["video"] == 1
        assert fetched.json()["result"]["candidates"][0]["asset_id"].startswith("NASA-")


def test_asset_discovery_rejects_non_json_script(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "asset-invalid.sqlite3")
    main.init_db()
    with TestClient(main.app) as client:
        project = client.post(
            "/api/projects", json={"title": "Asset test", "language": "hi-Latn"}
        ).json()
        saved = main.save_script(project["id"], "plain narration", "legacy_text")
        response = client.post(
            f"/api/projects/{project['id']}/scripts/{saved['id']}/asset-discovery"
        )
        assert response.status_code == 422
