import pytest
from fastapi.testclient import TestClient

from app import main


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "evidence.sqlite3")
    main.init_db()
    with TestClient(main.app) as test_client:
        yield test_client


def create_report(client):
    project = client.post("/api/projects", json={"title": "Evidence demo", "language": "hi-Latn"}).json()
    script = client.post(
        f"/api/projects/{project['id']}/scripts",
        json={"text": "Hubble launched in 1990. Scientists studied distant galaxies."},
    ).json()
    report = client.post(
        f"/api/projects/{project['id']}/research",
        json={"script_id": script["id"]},
    ).json()
    return project["id"], report


def test_source_requires_explicit_inspection(client):
    project_id, report = create_report(client)
    response = client.post(
        f"/api/projects/{project_id}/research/{report['id']}/sources",
        json={
            "title": "NASA Hubble overview", "publisher": "NASA",
            "url": "https://science.nasa.gov/mission/hubble/",
            "source_kind": "institutional", "inspected": False,
        },
    )
    assert response.status_code == 422
    assert "inspect" in response.json()["detail"]


def test_source_evidence_and_claim_review_workflow(client):
    project_id, report = create_report(client)
    base = f"/api/projects/{project_id}/research/{report['id']}"
    source_response = client.post(
        f"{base}/sources",
        json={
            "title": "NASA Hubble overview", "publisher": "NASA",
            "url": "https://science.nasa.gov/mission/hubble/",
            "source_kind": "institutional", "inspected": True,
            "notes": "Opened and checked by reviewer.",
        },
    )
    assert source_response.status_code == 200
    source_id = source_response.json()["source_id"]
    claim = report["report"]["claims"][0]

    evidence_response = client.post(
        f"{base}/claims/{claim['claim_id']}/evidence",
        json={
            "source_id": source_id, "relation": "supports",
            "evidence_excerpt": "Hubble launched in 1990.",
            "locator": "Mission overview", "inspected": True,
        },
    )
    assert evidence_response.status_code == 200
    assert evidence_response.json()["report"]["claims"][0]["status"] == "unverified"

    review_response = client.patch(
        f"{base}/claims/{claim['claim_id']}/review",
        json={"status": "supported"},
    )
    assert review_response.status_code == 200
    reviewed = next(c for c in review_response.json()["report"]["claims"] if c["claim_id"] == claim["claim_id"])
    assert reviewed["status"] == "supported"
    assert reviewed["evidence"][0]["source_id"] == source_id


def test_evidence_rejects_unknown_source_and_stale_report(client):
    project_id, report = create_report(client)
    base = f"/api/projects/{project_id}/research/{report['id']}"
    claim = report["report"]["claims"][0]
    response = client.post(
        f"{base}/claims/{claim['claim_id']}/evidence",
        json={
            "source_id": "missing", "relation": "supports",
            "evidence_excerpt": "A source excerpt.", "inspected": True,
        },
    )
    assert response.status_code == 422

    client.post(
        f"/api/projects/{project_id}/scripts",
        json={"text": "A revised script."},
    )
    stale = client.post(
        f"{base}/sources",
        json={
            "title": "NASA Hubble overview", "publisher": "NASA",
            "url": "https://science.nasa.gov/mission/hubble/",
            "source_kind": "institutional", "inspected": True,
        },
    )
    assert stale.status_code == 409


def test_review_rejects_supported_without_supporting_evidence(client):
    project_id, report = create_report(client)
    claim = report["report"]["claims"][0]
    response = client.patch(
        f"/api/projects/{project_id}/research/{report['id']}/claims/{claim['claim_id']}/review",
        json={"status": "supported"},
    )
    assert response.status_code == 422
