import hashlib

import pytest
from fastapi.testclient import TestClient

from app import main


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "test.sqlite3")
    main.init_db()
    with TestClient(main.app) as test_client:
        yield test_client


def make_project(client):
    response = client.post(
        "/api/projects",
        json={"title": "Demo documentary", "language": "hi-Latn"},
    )
    assert response.status_code == 200
    return response.json()["id"]


def test_project_script_analysis_and_approval(client):
    project_id = make_project(client)
    script = "Opening scene.\n\nSecond scene with Hubble."
    saved = client.post(
        f"/api/projects/{project_id}/scripts",
        json={"text": script},
    )
    assert saved.status_code == 200
    script_data = saved.json()
    assert script_data["original_text"] == script
    assert script_data["content_sha256"] == hashlib.sha256(script.encode("utf-8")).hexdigest()

    analysis = client.post(
        f"/api/projects/{project_id}/analysis",
        data={"script_id": script_data["id"]},
    )
    assert analysis.status_code == 200
    result = analysis.json()
    assert result["analysis"]["status"] == "needs_review"
    assert len(result["scenes"]) == 2
    assert "".join(s["narration_excerpt"] for s in result["scenes"]) == script

    approved = client.post(
        f"/api/projects/{project_id}/analysis/{result['analysis']['id']}/approve"
    )
    assert approved.status_code == 200
    assert approved.json()["analysis"]["status"] == "approved"


def test_uploaded_utf8_text_file_is_saved_exactly(client):
    project_id = make_project(client)
    text = "Roman Hinglish.\n\nदेवनागरी हिन्दी।"
    response = client.post(
        f"/api/projects/{project_id}/scripts/upload",
        files={"file": ("sample.txt", text.encode("utf-8"), "text/plain")},
    )
    assert response.status_code == 200
    assert response.json()["original_text"] == text
    assert response.json()["content_sha256"] == hashlib.sha256(text.encode("utf-8")).hexdigest()


def test_unsupported_upload_is_rejected(client):
    project_id = make_project(client)
    response = client.post(
        f"/api/projects/{project_id}/scripts/upload",
        files={"file": ("script.exe", b"not a script", "application/octet-stream")},
    )
    assert response.status_code == 415


def test_new_script_version_marks_old_analysis_stale(client):
    project_id = make_project(client)
    first = client.post(
        f"/api/projects/{project_id}/scripts",
        json={"text": "First version of the narration."},
    ).json()
    analysis = client.post(
        f"/api/projects/{project_id}/analysis",
        data={"script_id": first["id"]},
    ).json()
    new_version = client.post(
        f"/api/projects/{project_id}/scripts/{first['id']}/versions",
        json={"text": "Second version of the narration."},
    )
    assert new_version.status_code == 200
    old_plan = client.get(
        f"/api/projects/{project_id}/analysis/{analysis['analysis']['id']}"
    ).json()
    assert old_plan["analysis"]["status"] == "stale"
    approve = client.post(
        f"/api/projects/{project_id}/analysis/{analysis['analysis']['id']}/approve"
    )
    assert approve.status_code == 409


def test_scene_visual_intent_can_be_edited_without_changing_narration(client):
    project_id = make_project(client)
    script = "Exact narration stays untouched."
    saved = client.post(
        f"/api/projects/{project_id}/scripts",
        json={"text": script},
    ).json()
    analysis = client.post(
        f"/api/projects/{project_id}/analysis",
        data={"script_id": saved["id"]},
    ).json()
    scene = analysis["scenes"][0]
    updated = client.patch(
        f"/api/projects/{project_id}/scenes/{scene['id']}",
        json={"visual_intent": "Wide establishing shot of a telescope"},
    )
    assert updated.status_code == 200
    assert updated.json()["narration_excerpt"] == script
    assert updated.json()["visual_intent"] == "Wide establishing shot of a telescope"
