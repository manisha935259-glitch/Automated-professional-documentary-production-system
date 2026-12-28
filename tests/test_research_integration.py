import hashlib

import pytest
from fastapi.testclient import TestClient

from app import main


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "research.sqlite3")
    main.init_db()
    with TestClient(main.app) as test_client:
        yield test_client


def make_project(client):
    return client.post(
        "/api/projects",
        json={"title": "Research demo", "language": "hi-Latn"},
    ).json()["id"]


def save_script(client, project_id, text):
    response = client.post(
        f"/api/projects/{project_id}/scripts",
        json={"text": text},
    )
    assert response.status_code == 200
    return response.json()


def test_research_api_stores_exact_unverified_claims(client):
    project_id = make_project(client)
    source = "A quiet opening. Hubble launched in 1990. Scientists studied the telescope."
    script = save_script(client, project_id, source)

    response = client.post(
        f"/api/projects/{project_id}/research",
        json={"script_id": script["id"]},
    )
    assert response.status_code == 200
    result = response.json()
    report = result["report"]

    assert result["status"] == "needs_review"
    assert report["script_sha256"] == hashlib.sha256(source.encode()).hexdigest()
    assert len(report["claims"]) == 2
    for claim in report["claims"]:
        assert source[claim["source_start"]:claim["source_end"]] == claim["exact_text"]
        assert claim["status"] == "unverified"

    fetched = client.get(
        f"/api/projects/{project_id}/research/{result['id']}"
    )
    assert fetched.status_code == 200
    assert fetched.json()["report"] == report


def test_new_script_version_marks_old_research_stale(client):
    project_id = make_project(client)
    first = save_script(client, project_id, "Hubble launched in 1990.")
    report = client.post(
        f"/api/projects/{project_id}/research",
        json={"script_id": first["id"]},
    ).json()

    second = save_script(client, project_id, "Hubble launched in 1990. New version.")
    assert second["version_number"] == 2
    stale = client.get(
        f"/api/projects/{project_id}/research/{report['id']}"
    )
    assert stale.status_code == 200
    assert stale.json()["status"] == "stale"


def test_research_stops_if_saved_script_fingerprint_was_tampered(client):
    project_id = make_project(client)
    script = save_script(client, project_id, "Hubble launched in 1990.")
    with main.connect_db() as conn:
        conn.execute(
            "UPDATE scripts SET content_sha256 = ? WHERE id = ?",
            ("0" * 64, script["id"]),
        )

    response = client.post(
        f"/api/projects/{project_id}/research",
        json={"script_id": script["id"]},
    )
    assert response.status_code == 409


def test_project_page_shows_research_action_and_report_link(client):
    project_id = make_project(client)
    script = save_script(client, project_id, "Hubble launched in 1990.")
    report = client.post(
        f"/api/projects/{project_id}/research",
        json={"script_id": script["id"]},
    ).json()

    page = client.get(f"/projects/{project_id}")
    report_page = client.get(f"/projects/{project_id}/research/{report['id']}")

    assert page.status_code == 200
    assert "Fact-check candidates banayein" in page.text
    assert "Research — needs_review" in page.text
    assert report_page.status_code == 200
    assert "verified facts nahi" in report_page.text
