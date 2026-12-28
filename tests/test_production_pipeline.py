import json

import pytest

from app.production_pipeline import (
    PIPELINE_STAGES,
    ProductionJob,
    complete_stage,
    create_production_job,
    fail_stage,
    retry_stage,
    start_stage,
    validate_job_state,
)


def sample_json():
    return json.dumps({
        "title": "Hubble",
        "roadmap": [],
        "terms": [],
        "verify": [],
        "sources": [],
        "target_sec": 180,
        "beats": [
            {
                "id": "one",
                "chapter": "Hook",
                "text": "Ek sawaal.",
                "show": {"type": "footage", "scene": "Night sky", "data": {}},
                "visual": {"keywords": ["night sky"], "must": [], "avoid": []},
            }
        ],
    }, ensure_ascii=False)


def run_stage(job, name):
    start_stage(job, name)
    complete_stage(job, name, {"artifact": f"{name}.json"})


def test_job_is_created_from_fixed_json_and_starts_queued():
    raw = sample_json()
    job = create_production_job(raw, "project-1", "script-1")
    assert job.status == "queued"
    assert job.script_title == "Hubble"
    assert job.target_seconds == 180
    assert job.beat_count == 1
    assert job.progress_percent == 0
    assert job.script_sha256
    assert [stage.name for stage in job.stages] == list(PIPELINE_STAGES)
    validate_job_state(job)


def test_pipeline_requires_sequential_stage_completion():
    job = create_production_job(sample_json(), "p1", "s1")
    with pytest.raises(ValueError, match="Pichhla stage"):
        start_stage(job, "scene_planning")
    run_stage(job, "script_validation")
    assert job.progress_percent == 11
    run_stage(job, "scene_planning")
    assert job.completed_stages == 2
    validate_job_state(job)


def test_failed_stage_blocks_pipeline_and_can_be_retried():
    job = create_production_job(sample_json(), "p1", "s1")
    start_stage(job, "script_validation")
    fail_stage(job, "script_validation", "VALIDATION_PROVIDER_DOWN", "Temporary failure")
    assert job.status == "failed"
    with pytest.raises(ValueError, match="Pichhla stage"):
        start_stage(job, "scene_planning")
    retry_stage(job, "script_validation")
    complete_stage(job, "script_validation")
    assert job.stages[0].attempts == 2
    assert job.progress_percent == 11
    validate_job_state(job)


def test_retry_limit_is_enforced():
    job = create_production_job(sample_json(), "p1", "s1")
    start_stage(job, "script_validation")
    fail_stage(job, "script_validation", "TEMP", "failure 1")
    retry_stage(job, "script_validation")
    fail_stage(job, "script_validation", "TEMP", "failure 2")
    retry_stage(job, "script_validation")
    fail_stage(job, "script_validation", "TEMP", "failure 3")
    with pytest.raises(ValueError, match="maximum retry"):
        retry_stage(job, "script_validation")


def test_job_completes_only_after_all_pipeline_stages_succeed():
    job = create_production_job(sample_json(), "p1", "s1")
    for stage_name in PIPELINE_STAGES:
        run_stage(job, stage_name)
    assert job.status == "completed"
    assert job.progress_percent == 100
    assert job.current_stage is None
    validate_job_state(job)


def test_completed_job_cannot_be_restarted():
    job = create_production_job(sample_json(), "p1", "s1")
    for stage_name in PIPELINE_STAGES:
        run_stage(job, stage_name)
    with pytest.raises(ValueError, match="Completed job"):
        start_stage(job, "quality_check")


def test_job_rejects_invalid_json_and_blank_ids():
    with pytest.raises(ValueError, match="Valid JSON"):
        create_production_job("not json", "p1", "s1")
    with pytest.raises(ValueError, match="project_id"):
        create_production_job(sample_json(), "", "s1")


def test_state_validator_rejects_out_of_order_success():
    job = create_production_job(sample_json(), "p1", "s1")
    job.stages[1].status = "succeeded"
    with pytest.raises(ValueError, match="incomplete earlier"):
        validate_job_state(job)
