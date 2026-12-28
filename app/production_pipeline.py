"""Production-job state machine for the automatic documentary pipeline.

This module defines orchestration contracts only. It does not pretend that
research, asset retrieval, audio, rendering, or QC engines are connected yet.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Mapping

from app.script_json import parse_documentary_json

PIPELINE_STAGES = (
    "script_validation",
    "scene_planning",
    "research",
    "asset_discovery",
    "asset_preparation",
    "narration_audio",
    "scene_assembly",
    "render",
    "quality_check",
)

MAX_STAGE_ATTEMPTS = 3
STAGE_STATUSES = {"pending", "running", "succeeded", "failed"}
JOB_STATUSES = {"queued", "running", "failed", "blocked", "completed"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class StageState:
    name: str
    status: str = "pending"
    attempts: int = 0
    started_at: str | None = None
    finished_at: str | None = None
    output: dict[str, Any] = field(default_factory=dict)
    error_code: str | None = None
    error_message: str | None = None


@dataclass
class ProductionJob:
    job_id: str
    project_id: str
    script_id: str
    script_title: str
    script_sha256: str
    target_seconds: int
    beat_count: int
    status: str
    created_at: str
    updated_at: str
    stages: list[StageState]
    schema_version: str = "1.0"

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["completed_stages"] = self.completed_stages
        payload["progress_percent"] = self.progress_percent
        payload["current_stage"] = self.current_stage
        return payload

    @property
    def completed_stages(self) -> int:
        return sum(stage.status == "succeeded" for stage in self.stages)

    @property
    def progress_percent(self) -> int:
        return round(100 * self.completed_stages / len(self.stages))

    @property
    def current_stage(self) -> str | None:
        return next(
            (stage.name for stage in self.stages if stage.status in {"running", "failed"}),
            next((stage.name for stage in self.stages if stage.status == "pending"), None),
        )


def create_production_job(raw_json: str, project_id: str, script_id: str) -> ProductionJob:
    """Validate the canonical JSON and create a queued job without altering it."""
    if not project_id.strip() or not script_id.strip():
        raise ValueError("project_id aur script_id khaali nahi ho sakte.")
    parsed = parse_documentary_json(raw_json)
    timestamp = _now()
    return ProductionJob(
        job_id=str(uuid.uuid4()),
        project_id=project_id,
        script_id=script_id,
        script_title=parsed.title,
        script_sha256=hashlib.sha256(raw_json.encode("utf-8")).hexdigest(),
        target_seconds=parsed.target_seconds,
        beat_count=len(parsed.beats),
        status="queued",
        created_at=timestamp,
        updated_at=timestamp,
        stages=[StageState(name=name) for name in PIPELINE_STAGES],
    )


def _find_stage(job: ProductionJob, stage_name: str) -> tuple[int, StageState]:
    for index, stage in enumerate(job.stages):
        if stage.name == stage_name:
            return index, stage
    raise ValueError(f"Unknown pipeline stage: {stage_name}")


def start_stage(job: ProductionJob, stage_name: str) -> ProductionJob:
    index, stage = _find_stage(job, stage_name)
    if job.status == "completed":
        raise ValueError("Completed job ko dobara start nahi kar sakte.")
    if stage.status != "pending":
        raise ValueError(f"Stage pending nahi hai: {stage.status}")
    if stage.attempts >= MAX_STAGE_ATTEMPTS:
        raise ValueError("Stage ki maximum retry limit khatam ho chuki hai.")
    if index > 0 and job.stages[index - 1].status != "succeeded":
        raise ValueError("Pichhla stage successful hue bina agla stage start nahi ho sakta.")
    stage.status = "running"
    stage.attempts += 1
    stage.started_at = _now()
    stage.finished_at = None
    stage.error_code = None
    stage.error_message = None
    job.status = "running"
    job.updated_at = _now()
    return job


def complete_stage(
    job: ProductionJob, stage_name: str, output: Mapping[str, Any] | None = None
) -> ProductionJob:
    index, stage = _find_stage(job, stage_name)
    if stage.status != "running":
        raise ValueError("Sirf running stage complete kiya ja sakta hai.")
    stage.output = dict(output or {})
    stage.status = "succeeded"
    stage.finished_at = _now()
    stage.error_code = None
    stage.error_message = None
    if index == len(job.stages) - 1:
        job.status = "completed"
    job.updated_at = _now()
    return job


def fail_stage(
    job: ProductionJob, stage_name: str, error_code: str, error_message: str
) -> ProductionJob:
    _, stage = _find_stage(job, stage_name)
    if stage.status != "running":
        raise ValueError("Sirf running stage fail mark kiya ja sakta hai.")
    if not error_code.strip() or not error_message.strip():
        raise ValueError("Failure ke liye error code aur message zaroori hain.")
    stage.status = "failed"
    stage.finished_at = _now()
    stage.error_code = error_code.strip()[:100]
    stage.error_message = error_message.strip()[:2000]
    job.status = "failed"
    job.updated_at = _now()
    return job


def retry_stage(job: ProductionJob, stage_name: str) -> ProductionJob:
    _, stage = _find_stage(job, stage_name)
    if job.status != "failed" or stage.status != "failed":
        raise ValueError("Retry sirf failed stage par ho sakta hai.")
    if stage.attempts >= MAX_STAGE_ATTEMPTS:
        raise ValueError("Stage ki maximum retry limit khatam ho chuki hai.")
    stage.status = "pending"
    stage.started_at = None
    stage.finished_at = None
    stage.error_code = None
    stage.error_message = None
    job.status = "running"
    job.updated_at = _now()
    return start_stage(job, stage_name)


def validate_job_state(job: ProductionJob) -> None:
    """Fail closed if persisted or externally modified state is inconsistent."""
    if job.status not in JOB_STATUSES:
        raise ValueError("Invalid job status.")
    if not job.stages or [stage.name for stage in job.stages] != list(PIPELINE_STAGES):
        raise ValueError("Pipeline stage sequence mismatch.")
    seen_incomplete = False
    for stage in job.stages:
        if stage.status not in STAGE_STATUSES:
            raise ValueError(f"Invalid status for {stage.name}.")
        if stage.status != "succeeded":
            seen_incomplete = True
        elif seen_incomplete:
            raise ValueError("A stage cannot succeed after an incomplete earlier stage.")
        if stage.attempts < 0 or stage.attempts > MAX_STAGE_ATTEMPTS:
            raise ValueError(f"Invalid attempt count for {stage.name}.")
        if stage.status == "running" and not stage.started_at:
            raise ValueError(f"Running stage {stage.name} has no start timestamp.")
        if stage.status == "failed" and not stage.error_code:
            raise ValueError(f"Failed stage {stage.name} has no error code.")
    if job.status == "completed" and any(s.status != "succeeded" for s in job.stages):
        raise ValueError("Completed job must have every stage succeeded.")
