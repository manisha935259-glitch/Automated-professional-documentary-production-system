import json

import app.worker as worker_module

from app import main as application
from app.production_pipeline import create_production_job, complete_stage, start_stage
from app.worker import JobLease, process_production_job, _job_from_payload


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
    job_payload = application.create_saved_production_job(project["id"], saved["id"])
    return project, saved, job_payload


def test_worker_executes_supported_stages_then_blocks_at_missing_engine(tmp_path, monkeypatch):
    project, saved, payload = create_test_job(tmp_path, monkeypatch)
    monkeypatch.setattr(
        application, "run_analysis",
        lambda project_id, script_id: {"analysis": {"id": "analysis-1"}},
    )
    monkeypatch.setattr(
        application, "run_research",
        lambda project_id, script_id: {"id": "research-1", "report": {"claims": [{"id": "c1"}]}},
    )
    monkeypatch.setattr(
        application, "run_asset_discovery",
        lambda project_id, script_id: {
            "id": "assets-1", "status": "partial",
            "result": {"candidate_count": 2},
        },
    )
    monkeypatch.setattr(
        worker_module, "_narration_audio_output",
        lambda application, job: {
            "manifest_path": "data/audio/test/audio_manifest.json",
            "provider_id": "piper_cli", "voice_model": "test.onnx",
            "beat_count": 1, "narration_preserved": True,
            "combined_audio_created": False,
        },
    )
    monkeypatch.setattr(
        worker_module, "_quality_check_output",
        lambda application, job: {
            "report_path": "data/qc/test/qc_report.json",
            "qc_status": "passed_preview_only",
            "technical_checks_passed": ["mp4_container_signature", "srt_cues"],
            "scene_count": 1, "missing_visual_count": 0,
            "publication_allowed": False,
        },
    )
    monkeypatch.setattr(
        worker_module, "_render_output",
        lambda application, job: {
            "video_path": "data/renders/test/preview.mp4",
            "video_sha256": "test-hash", "video_size_bytes": 100,
            "caption_path": "data/renders/test/captions.srt",
            "scene_count": 1, "missing_visual_count": 0,
            "duration_seconds": 2.0, "resolution": "1280x720",
            "render_kind": "preview_only", "publication_allowed": False,
        },
    )
    monkeypatch.setattr(
        worker_module, "_quality_check_output",
        lambda application, job: {
            "report_path": "data/qc/test/qc_report.json",
            "qc_status": "passed_preview_only",
            "technical_checks_passed": ["mp4_container_signature", "srt_cues"],
            "scene_count": 1, "missing_visual_count": 0,
            "publication_allowed": False,
        },
    )
    monkeypatch.setattr(
        worker_module, "_render_output",
        lambda application, job: {
            "video_path": "data/renders/recovered/preview.mp4",
            "video_sha256": "test-hash", "video_size_bytes": 100,
            "caption_path": "data/renders/recovered/captions.srt",
            "scene_count": 1, "missing_visual_count": 0,
            "duration_seconds": 2.0, "resolution": "1280x720",
            "render_kind": "preview_only", "publication_allowed": False,
        },
    )
    monkeypatch.setattr(
        worker_module, "_scene_assembly_output",
        lambda application, job: {
            "manifest_path": "data/timelines/test.json",
            "scene_count": 1, "timeline_duration_seconds": 2.0,
            "scenes_with_visuals": 1, "scenes_missing_visuals": 0,
            "publication_allowed": False, "render_ready": False,
        },
    )
    monkeypatch.setattr(
        worker_module, "_asset_preparation_output",
        lambda application, job: {
            "manifest_path": "data/assets/manifests/test.json",
            "candidate_count": 2, "prepared_count": 1, "failed_count": 1,
            "preparation_status": "partial", "rights_status": "review_required",
            "publication_allowed": False,
        },
    )

    lease = JobLease(payload["job_id"], "test-worker", 9999999999, 1)
    process_production_job(lease)

    result = application.get_production_job(project["id"], payload["job_id"])
    assert result["status"] == "completed"
    assert result["completed_stages"] == 9
    assert result["stages"][1]["output"]["analysis_id"] == "analysis-1"
    assert result["stages"][2]["output"]["verification"] == "candidate_extraction_only_unverified"
    assert result["stages"][3]["output"]["candidate_count"] == 2
    assert result["stages"][4]["status"] == "succeeded"
    assert result["stages"][4]["output"]["publication_allowed"] is False
    assert result["stages"][5]["status"] == "succeeded"
    assert result["stages"][5]["output"]["narration_preserved"] is True
    assert result["stages"][6]["status"] == "succeeded"
    assert result["stages"][6]["output"]["render_ready"] is False
    assert result["stages"][7]["status"] == "succeeded"
    assert result["stages"][7]["output"]["render_kind"] == "preview_only"
    assert result["stages"][8]["status"] == "succeeded"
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
    monkeypatch.setattr(
        application, "run_analysis",
        lambda project_id, script_id: {"analysis": {"id": "recovered-analysis"}},
    )
    monkeypatch.setattr(
        application, "run_research",
        lambda project_id, script_id: {"id": "research-2", "report": {"claims": []}},
    )
    monkeypatch.setattr(
        application, "run_asset_discovery",
        lambda project_id, script_id: {
            "id": "assets-2", "status": "succeeded",
            "result": {"candidate_count": 1},
        },
    )
    monkeypatch.setattr(
        worker_module, "_narration_audio_output",
        lambda application, job: {
            "manifest_path": "data/audio/recovered/audio_manifest.json",
            "provider_id": "piper_cli", "voice_model": "test.onnx",
            "beat_count": 1, "narration_preserved": True,
            "combined_audio_created": False,
        },
    )
    monkeypatch.setattr(
        worker_module, "_quality_check_output",
        lambda application, job: {
            "report_path": "data/qc/test/qc_report.json",
            "qc_status": "passed_preview_only",
            "technical_checks_passed": ["mp4_container_signature", "srt_cues"],
            "scene_count": 1, "missing_visual_count": 0,
            "publication_allowed": False,
        },
    )
    monkeypatch.setattr(
        worker_module, "_render_output",
        lambda application, job: {
            "video_path": "data/renders/recovered/preview.mp4",
            "video_sha256": "test-hash", "video_size_bytes": 100,
            "caption_path": "data/renders/recovered/captions.srt",
            "scene_count": 1, "missing_visual_count": 0,
            "duration_seconds": 2.0, "resolution": "1280x720",
            "render_kind": "preview_only", "publication_allowed": False,
        },
    )
    monkeypatch.setattr(
        worker_module, "_scene_assembly_output",
        lambda application, job: {
            "manifest_path": "data/timelines/recovered.json",
            "scene_count": 1, "timeline_duration_seconds": 2.0,
            "scenes_with_visuals": 1, "scenes_missing_visuals": 0,
            "publication_allowed": False, "render_ready": False,
        },
    )
    monkeypatch.setattr(
        worker_module, "_asset_preparation_output",
        lambda application, job: {
            "manifest_path": "data/assets/manifests/recovered.json",
            "candidate_count": 1, "prepared_count": 1, "failed_count": 0,
            "preparation_status": "succeeded", "rights_status": "review_required",
            "publication_allowed": False,
        },
    )

    process_production_job(JobLease(payload["job_id"], "worker-b", 9999999999, 2))

    result = application.get_production_job(project["id"], payload["job_id"])
    assert result["status"] == "completed"
    assert result["stages"][1]["status"] == "succeeded"
    assert result["stages"][1]["attempts"] == 2
    assert result["stages"][4]["status"] == "succeeded"
    assert result["stages"][5]["status"] == "succeeded"
    assert result["stages"][6]["status"] == "succeeded"
    assert result["stages"][7]["status"] == "succeeded"
    assert result["stages"][8]["status"] == "succeeded"
