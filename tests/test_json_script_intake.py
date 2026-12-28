import json

from fastapi.testclient import TestClient

from app import main


def json_script():
    return {
        "title": "Hubble documentary",
        "roadmap": [],
        "terms": [],
        "verify": [],
        "sources": [],
        "target_sec": 180,
        "beats": [
            {
                "id": "one", "chapter": "Hook",
                "text": "Raat ke aasman mein ek sawaal hai.",
                "show": {"type": "footage", "scene": "Night sky", "data": {}},
                "visual": {"keywords": ["night sky"], "must": [], "avoid": []},
            },
            {
                "id": "two", "chapter": "Context",
                "text": "Hubble ne us sawaal ko samajhne mein madad ki.",
                "show": {"type": "diagram", "scene": "Telescope", "data": {}},
                "visual": {"keywords": ["Hubble"], "must": [], "avoid": []},
            },
        ],
    }


def test_json_script_endpoint_extracts_narration_and_keeps_original_payload(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "json-intake.sqlite3")
    main.init_db()
    with TestClient(main.app) as client:
        project = client.post("/api/projects", json={"title": "JSON intake", "language": "hi-Latn"}).json()
        raw = json.dumps(json_script(), ensure_ascii=False)
        response = client.post(
            f"/api/projects/{project['id']}/scripts/json",
            json={"raw_json": raw},
        )
        assert response.status_code == 200
        saved = response.json()
        assert saved["source_kind"] == "documentary_json"
        assert saved["beat_count"] == 2
        assert saved["target_seconds"] == 180
        job = saved["production_job"]
        assert job["status"] == "queued"
        assert job["beat_count"] == 2
        assert job["progress_percent"] == 11
        assert job["stages"][0]["name"] == "script_validation"
        assert job["stages"][0]["status"] == "succeeded"
        assert job["stages"][1]["status"] == "pending"
        fetched_job = client.get(
            f"/api/projects/{project['id']}/production-jobs/{job['job_id']}"
        )
        assert fetched_job.status_code == 200
        assert fetched_job.json()["script_sha256"] == job["script_sha256"]
        assert fetched_job.json()["progress_percent"] == 11
        assert fetched_job.json()["current_stage"] == "scene_planning"
        assert saved["original_text"] == (
            "Raat ke aasman mein ek sawaal hai.\n\n"
            "Hubble ne us sawaal ko samajhne mein madad ki."
        )
        with main.connect_db() as conn:
            row = conn.execute("SELECT source_payload_json FROM scripts WHERE id = ?", (saved["id"],)).fetchone()
        assert row["source_payload_json"] == raw


def test_json_script_endpoint_rejects_plain_text(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "json-reject.sqlite3")
    main.init_db()
    with TestClient(main.app) as client:
        project = client.post("/api/projects", json={"title": "JSON intake", "language": "hi-Latn"}).json()
        response = client.post(
            f"/api/projects/{project['id']}/scripts/json",
            json={"raw_json": "This is not JSON"},
        )
        assert response.status_code == 422


def test_browser_json_upload_also_creates_automatic_production_job(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "browser-json.sqlite3")
    main.init_db()
    with TestClient(main.app) as client:
        project = client.post(
            "/api/projects",
            json={"title": "Browser JSON", "language": "hi-Latn"},
        ).json()
        raw = json.dumps(json_script(), ensure_ascii=False).encode("utf-8")
        response = client.post(
            f"/projects/{project['id']}/scripts/json-upload",
            files={"file": ("hubble.json", raw, "application/json")},
            follow_redirects=False,
        )
        assert response.status_code == 303
        with main.connect_db() as conn:
            job = conn.execute(
                "SELECT * FROM production_jobs WHERE project_id = ?",
                (project["id"],),
            ).fetchone()
        assert job is not None
        assert job["status"] == "queued"
        payload = json.loads(job["job_json"])
        assert payload["beat_count"] == 2
        assert payload["stages"][0]["status"] == "succeeded"
