import json

from app import main as application
from app.production_pipeline import start_stage
from app.worker import JobLease, _job_from_payload, process_production_job


RAW_JSON = json.dumps({
    "title": "Worker test",
    "roadmap": [],
    "terms": [],
    "verify": [],
    "sources": [],
    "target_sec": 30,
    "beats": [{
        "id": "one",
        "chapter": "Opening",
        "text": "A short test narration.",
        "show": {"type": "footage", "scene": "A simple scene", "data": {}},
        "visual": {
            "keywords": ["test scene"],
            "must": [],
            "avoid": [],
            "title_must": [],
            "kind": "footage",
            "mood": "neutral",
        },
    }],
}, ensure_ascii=False)


def create_test_job(tmp_path, monkeypatch):
    monkeypatch.setattr(application, "DB_PATH", tmp_path / "worker-app.sqlite3")
    application.init_db()
    project = application.create_project(
        application.ProjectCreate(title="Worker test", language="English")
    )
    saved = application.save_script(
        project["id"], "A short test narration.", "documentary_json",
        source_payload_json=RAW_JSON,
    )
    payload = application.create_saved_production_job(project["id"], saved["id"])
    return project, saved, payload


def mock_all_stages(monkeypatch, *, recovered=False):
    import app.worker as worker_module

    suffix = "recovered" if recovered else "test"
    monkeypatch.setattr(
        application, "run_analysis",
        lambda project_id, script_id: {"analysis": {"id": f"{suffix}-analysis"}},
    )
    monkeypatch.setattr(
        application, "run_research",
        lambda project_id, script_id: {
            "id": f"{suffix}-research", "report": {"claims": [{"id": "c1"}]}
        },
    )
    monkeypatch.setattr(
        application, "run_asset_discovery",
        lambda project_id, script_id: {
            "id": f"{suffix}-assets", "status": "partial",
            "result": {"candidate_count": 2},
        },
    )
    monkeypatch.setattr(
        worker_module, "_asset_preparation_output",
        lambda application, job: {
            "manifest_path": f"data/assets/manifests/{suffix}.json",
            "candidate_count": 2, "prepared_count": 1, "failed_count": 1,
            "preparation_status": "partial", "rights_status": "review_required",
            "publication_allowed": False,
        },
    )
    monkeypatch.setattr(
        worker_module, "_narration_audio_output",
        lambda application, job: {
            "manifest_path": f"data/audio/{suffix}/audio_manifest.json",
            "provider_id": "piper_cli", "voice_model": "test.onnx",
            "beat_count": 1, "narration_preserved": True,
            "combined_audio_created": False,
        },
    )
    monkeypatch.setattr(
        worker_module, "_scene_assembly_output",
        lambda application, job: {
            "manifest_path": f"data/timelines/{suffix}.json",
            "scene_count": 1, "timeline_duration_seconds": 2.0,
            "scenes_with_visuals": 1, "scenes_missing_visuals": 0,
            "publication_allowed": False, "render_ready": False,
        },
    )
    monkeypatch.setattr(
        worker_module, "_render_output",
        lambda application, job: {
            "video_path": f"data/renders/{suffix}/preview.mp4",
            "video_sha256": "test-hash", "video_size_bytes": 100,
            "caption_path": f"data/renders/{suffix}/captions.srt",
            "scene_count": 1, "missing_visual_count": 0,
            "duration_seconds": 2.0, "resolution": "1280x720",
            "render_kind": "preview_only", "publication_allowed": False,
        },
    )
    monkeypatch.setattr(
        worker_module, "_quality_check_output",
        lambda application, job: {
            "report_path": f"data/qc/{suffix}/qc_report.json",
            "qc_status": "passed_preview_only",
            "technical_checks_passed": ["mp4_container_signature", "srt_cues"],
            "scene_count": 1, "missing_visual_count": 0,
            "publication_allowed": False,
        },
    )


def test_worker_executes_pipeline_through_preview_qc(tmp_path, monkeypatch):
    project, saved, payload = create_test_job(tmp_path, monkeypatch)
    mock_all_stages(monkeypatch)

    process_production_job(JobLease(payload["job_id"], "test-worker", 9999999999, 1))

    result = application.get_production_job(project["id"], payload["job_id"])
    assert result["status"] == "completed"
    assert result["completed_stages"] == 9
    assert result["stages"][1]["output"]["analysis_id"] == "test-analysis"
    assert result["stages"][2]["output"]["verification"] == "candidate_extraction_only_unverified"
    assert result["stages"][3]["output"]["candidate_count"] == 2
    assert result["stages"][4]["output"]["publication_allowed"] is False
    assert result["stages"][5]["output"]["narration_preserved"] is True
    assert result["stages"][6]["output"]["render_ready"] is False
    assert result["stages"][7]["output"]["render_kind"] == "preview_only"
    assert result["stages"][8]["output"]["qc_status"] == "passed_preview_only"


def test_worker_recovers_interrupted_stage_before_continuing(tmp_path, monkeypatch):
    project, saved, payload = create_test_job(tmp_path, monkeypatch)
    job = _job_from_payload(payload)
    start_stage(job, "scene_planning")
    with application.connect_db() as connection:
        connection.execute(
            "UPDATE production_jobs SET job_json = ?, status = 'running' WHERE id = ?",
            (json.dumps(job.to_dict(), ensure_ascii=False), payload["job_id"]),
        )
    mock_all_stages(monkeypatch, recovered=True)

    process_production_job(JobLease(payload["job_id"], "worker-b", 9999999999, 2))

    result = application.get_production_job(project["id"], payload["job_id"])
    assert result["status"] == "completed"
    assert result["stages"][1]["status"] == "succeeded"
    assert result["stages"][1]["attempts"] == 2
    assert all(stage["status"] == "succeeded" for stage in result["stages"])


def test_worker_blocks_without_piper_voice_model(tmp_path, monkeypatch):
    import app.worker as worker_module

    project, saved, payload = create_test_job(tmp_path, monkeypatch)
    real_narration_adapter = worker_module._narration_audio_output
    mock_all_stages(monkeypatch)
    monkeypatch.setattr(worker_module, "_narration_audio_output", real_narration_adapter)
    monkeypatch.delenv("PIPER_MODEL", raising=False)

    process_production_job(JobLease(payload["job_id"], "test-worker", 9999999999, 1))

    result = application.get_production_job(project["id"], payload["job_id"])
    assert result["status"] == "blocked"
    assert result["stages"][5]["status"] == "pending"
    assert result["stages"][5]["output"]["blocked_reason"] == "TTS_PROVIDER_NOT_CONFIGURED"


def test_asset_preparation_routes_images_and_videos_to_separate_preparers(tmp_path, monkeypatch):
    import app.worker as worker_module

    project, saved, payload = create_test_job(tmp_path, monkeypatch)
    job = _job_from_payload(payload)
    discovery = {
        "candidates": [
            {"asset_id": "still-1", "media_type": "image", "preview_url": "https://images-assets.nasa.gov/image/still.jpg"},
            {"asset_id": "clip-1", "media_type": "video", "source_url": "https://images-assets.nasa.gov/video/clip-1"},
        ]
    }
    with application.connect_db() as connection:
        script_row = connection.execute(
            "SELECT source_payload_sha256 FROM scripts WHERE id = ?", (saved["id"],)
        ).fetchone()
        connection.execute(
            "INSERT INTO asset_discovery_runs "
            "(id, project_id, script_id, status, result_json, script_sha256, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("discovery-1", project["id"], saved["id"], "succeeded", json.dumps(discovery),
             script_row["source_payload_sha256"], "2026-01-01T00:00:00Z"),
        )

    routed = {}
    class FakePreparer:
        def __init__(self, storage_dir):
            self.media_type = "image" if "video-cache" not in str(storage_dir) else "video"
        def prepare(self, candidates):
            routed[self.media_type] = [item["media_type"] for item in candidates]
            return {
                "assets": [], "candidate_count": len(candidates),
                "prepared_count": 0, "failed_count": 0, "status": "not_started",
                "warnings": [],
            }

    monkeypatch.setattr(worker_module, "NASAAssetPreparer", FakePreparer)
    monkeypatch.setattr(worker_module, "NASAVideoPreparer", FakePreparer)
    result = worker_module._asset_preparation_output(application, job)

    assert routed == {"image": ["image"], "video": ["video"]}
    assert result["media_type_counts"] == {"image": 1, "video": 1}
    assert result["prepared_media_type_counts"] == {"image": 0, "video": 0}
    manifest = json.loads(__import__("pathlib").Path(result["manifest_path"]).read_text())
    assert manifest["provider_id"] == "nasa_image_and_video_preparation"
    assert manifest["assets"] == []
