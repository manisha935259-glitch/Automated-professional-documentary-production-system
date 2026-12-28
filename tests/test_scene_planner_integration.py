import hashlib
import json

import pytest
from fastapi.testclient import TestClient

from app import main


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "scene-planner.sqlite3")
    main.init_db()
    with TestClient(main.app) as test_client:
        yield test_client


def create_project_and_script(client, text):
    project = client.post(
        "/api/projects",
        json={"title": "Scene planner integration", "language": "hi-Latn"},
    )
    assert project.status_code == 200
    project_id = project.json()["id"]
    script = client.post(
        f"/api/projects/{project_id}/scripts",
        json={"text": text},
    )
    assert script.status_code == 200
    return project_id, script.json()


def test_analysis_uses_validated_fallback_and_persists_contract_metadata(client):
    source = "Pehla scene. 🌌\r\n\r\nदूसरा scene yahan hai."
    project_id, script = create_project_and_script(client, source)

    response = client.post(
        f"/api/projects/{project_id}/analysis",
        data={"script_id": script["id"]},
    )

    assert response.status_code == 200
    result = response.json()
    analysis = result["analysis"]
    scenes = result["scenes"]

    assert analysis["planner_id"] == "heuristic_semantic"
    assert analysis["planner_version"] == "1.0"
    assert analysis["planner_status"] == "warning"
    assert analysis["script_sha256"] == hashlib.sha256(source.encode("utf-8")).hexdigest()
    assert analysis["status"] == "needs_review"
    assert len(scenes) == 2
    assert "".join(scene["narration_excerpt"] for scene in scenes) == source
    assert all(scene["visual_type"] in {"footage", "3d", "diagram", "map", "chart", "archive"} for scene in scenes)
    assert all(
        "human_visual_review_required" in json.loads(scene["review_flags_json"]) or "low_confidence_visual_classification" in json.loads(scene["review_flags_json"])
        for scene in scenes
    )

    fetched_script = client.get(
        f"/api/projects/{project_id}/scripts/{script['id']}"
    )
    assert fetched_script.status_code == 200
    assert fetched_script.json()["original_text"] == source
    assert fetched_script.json()["content_sha256"] == analysis["script_sha256"]


def test_analysis_refuses_to_plan_if_saved_script_fingerprint_was_changed(client):
    project_id, script = create_project_and_script(client, "Original narration.")
    with main.connect_db() as conn:
        conn.execute(
            "UPDATE scripts SET original_text = ? WHERE id = ?",
            ("Tampered narration.", script["id"]),
        )

    response = client.post(
        f"/api/projects/{project_id}/analysis",
        data={"script_id": script["id"]},
    )

    assert response.status_code == 409
    assert "fingerprint mismatch" in response.json()["detail"].lower()
