import hashlib
from pathlib import Path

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
    assert result["analysis"]["timing_rate_wpm"] == 150
    assert len(result["scenes"]) == 2
    assert "".join(s["narration_excerpt"] for s in result["scenes"]) == script
    assert all(s["duration_type"] == "estimated" for s in result["scenes"])
    assert all(s["duration_seconds"] is not None for s in result["scenes"])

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



def test_invalid_utf8_upload_is_rejected(client):
    project_id = make_project(client)
    response = client.post(
        f"/api/projects/{project_id}/scripts/upload",
        files={"file": ("broken.txt", b"\xff\xfe", "text/plain")},
    )
    assert response.status_code == 422


def test_scene_visual_edit_is_blocked_after_approval(client):
    project_id = make_project(client)
    saved = client.post(
        f"/api/projects/{project_id}/scripts",
        json={"text": "A single paragraph."},
    ).json()
    analysis = client.post(
        f"/api/projects/{project_id}/analysis",
        data={"script_id": saved["id"]},
    ).json()
    analysis_id = analysis["analysis"]["id"]
    scene_id = analysis["scenes"][0]["id"]
    assert client.post(
        f"/api/projects/{project_id}/analysis/{analysis_id}/approve"
    ).status_code == 200
    blocked = client.patch(
        f"/api/projects/{project_id}/scenes/{scene_id}",
        json={"visual_intent": "This change should be blocked"},
    )
    assert blocked.status_code == 409



def test_scene_can_be_split_and_combined_without_losing_script_text(client):
    project_id = make_project(client)
    script = "First scene has an opening thought and second thought continues the story."
    saved = client.post(
        f"/api/projects/{project_id}/scripts",
        json={"text": script},
    ).json()
    analysis = client.post(
        f"/api/projects/{project_id}/analysis",
        data={"script_id": saved["id"]},
    ).json()
    original_scene = analysis["scenes"][0]
    split_at = len("First scene has an opening thought ")
    split = client.post(
        f"/api/projects/{project_id}/scenes/{original_scene['id']}/split",
        json={"split_at": split_at},
    )
    assert split.status_code == 200
    split_scenes = split.json()["scenes"]
    assert len(split_scenes) == 2
    assert "".join(scene["narration_excerpt"] for scene in split_scenes) == script
    combined = client.post(
        f"/api/projects/{project_id}/scenes/{split_scenes[0]['id']}/combine-next"
    )
    assert combined.status_code == 200
    combined_scenes = combined.json()["scenes"]
    assert len(combined_scenes) == 1
    assert combined_scenes[0]["narration_excerpt"] == script


def test_scene_split_rejects_word_interior_boundary(client):
    project_id = make_project(client)
    saved = client.post(
        f"/api/projects/{project_id}/scripts",
        json={"text": "A complete sentence for splitting."},
    ).json()
    analysis = client.post(
        f"/api/projects/{project_id}/analysis",
        data={"script_id": saved["id"]},
    ).json()
    scene_id = analysis["scenes"][0]["id"]
    response = client.post(
        f"/api/projects/{project_id}/scenes/{scene_id}/split",
        json={"split_at": 3},
    )
    assert response.status_code == 422



def test_original_hubble_demo_script_runs_through_intake_pipeline(client):
    project_id = make_project(client)
    demo_path = Path(__file__).parents[1] / "examples" / "demo_script_hubble_hi_latn.txt"
    demo_text = demo_path.read_text(encoding="utf-8")
    saved = client.post(
        f"/api/projects/{project_id}/scripts",
        json={"text": demo_text, "source_kind": "demo_fixture"},
    )
    assert saved.status_code == 200
    analysis = client.post(
        f"/api/projects/{project_id}/analysis",
        data={"script_id": saved.json()["id"]},
    )
    assert analysis.status_code == 200
    scenes = analysis.json()["scenes"]
    assert len(scenes) > 5  # sentence-level planning, not only paragraph splitting
    assert "".join(scene["narration_excerpt"] for scene in scenes) == demo_text
    assert all(scene["duration_seconds"] > 0 for scene in scenes)
    assert any(scene["visual_type"] == "3d" for scene in scenes)
    assert any(scene["visual_type"] == "diagram" for scene in scenes)


def test_scene_plan_page_shows_visual_review_metadata_and_escapes_script_html(client):
    project_id = make_project(client)
    script = "Hubble telescope mirror. <script>alert('x')</script>"
    saved = client.post(
        f"/api/projects/{project_id}/scripts",
        json={"text": script},
    ).json()
    analysis = client.post(
        f"/api/projects/{project_id}/analysis",
        data={"script_id": saved["id"]},
    ).json()

    page = client.get(
        f"/projects/{project_id}/analysis/{analysis['analysis']['id']}"
    )

    assert page.status_code == 200
    assert "Visual type:" in page.text
    assert "Review flags:" in page.text
    assert "heuristic_semantic" in page.text
    assert "<script>alert('x')</script>" not in page.text
    assert "&lt;script&gt;" in page.text
