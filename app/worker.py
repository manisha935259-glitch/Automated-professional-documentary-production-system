"""Durable SQLite worker queue and supported-stage executor.

Only implemented stages are executed. A job is blocked at the first missing
adapter rather than being reported as complete.
"""
from __future__ import annotations

import json
import os
import socket
import sqlite3
import time
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from app.asset_preparation import (NASAAssetPreparer, NASAVideoPreparer, write_preparation_manifest)
from app.narration_audio import (
    PiperCLIProvider, TTSProviderNotConfigured, synthesize_documentary_beats, write_audio_manifest,
)
from app.scene_assembly import assemble_scene_timeline, write_timeline_manifest
from app.video_render import FFmpegPreviewRenderer, RenderProviderNotConfigured
from app.quality_check import FFmpegLoudnessAnalyzer, FFmpegSignalAnalyzer, FFprobeInspector, QCProviderNotConfigured, run_preview_quality_check, write_qc_report


@dataclass(frozen=True)
class JobLease:
    job_id: str
    owner: str
    expires_at: int
    attempts: int


class SQLiteJobQueue:
    """Atomic SQLite lease queue; safe across multiple worker processes."""

    def __init__(self, database_path: str | Path, lease_seconds: int = 120):
        if lease_seconds < 10:
            raise ValueError("lease_seconds kam se kam 10 hone chahiye.")
        self.database_path = str(database_path)
        self.lease_seconds = lease_seconds
        Path(self.database_path).parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path, timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout = 30000")
        return connection

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS worker_leases (
                    job_id TEXT PRIMARY KEY REFERENCES production_jobs(id) ON DELETE CASCADE,
                    owner TEXT NOT NULL,
                    expires_at INTEGER NOT NULL,
                    heartbeat_at INTEGER NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 1
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_worker_leases_expiry ON worker_leases(expires_at)"
            )

    def claim(self, owner: str | None = None, now: int | None = None) -> JobLease | None:
        worker_id = owner or f"{socket.gethostname()}-{uuid.uuid4().hex[:12]}"
        timestamp = int(time.time()) if now is None else int(now)
        expiry = timestamp + self.lease_seconds
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                """
                SELECT jobs.id
                FROM production_jobs AS jobs
                LEFT JOIN worker_leases AS leases ON leases.job_id = jobs.id
                WHERE jobs.status IN ('queued', 'running')
                  AND (leases.job_id IS NULL OR leases.expires_at <= ?)
                ORDER BY jobs.created_at, jobs.id
                LIMIT 1
                """,
                (timestamp,),
            ).fetchone()
            if row is None:
                connection.commit()
                return None
            job_id = row["id"]
            connection.execute(
                """
                INSERT INTO worker_leases (job_id, owner, expires_at, heartbeat_at, attempts)
                VALUES (?, ?, ?, ?, 1)
                ON CONFLICT(job_id) DO UPDATE SET
                    owner = excluded.owner,
                    expires_at = excluded.expires_at,
                    heartbeat_at = excluded.heartbeat_at,
                    attempts = worker_leases.attempts + 1
                """,
                (job_id, worker_id, expiry, timestamp),
            )
            connection.execute(
                "UPDATE production_jobs SET status = 'running' WHERE id = ?",
                (job_id,),
            )
            connection.commit()
            lease = connection.execute(
                "SELECT attempts FROM worker_leases WHERE job_id = ?", (job_id,)
            ).fetchone()
            return JobLease(job_id, worker_id, expiry, int(lease["attempts"]))
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def heartbeat(self, lease: JobLease, now: int | None = None) -> JobLease:
        timestamp = int(time.time()) if now is None else int(now)
        expiry = timestamp + self.lease_seconds
        with self._connect() as connection:
            cursor = connection.execute(
                """
                UPDATE worker_leases
                SET heartbeat_at = ?, expires_at = ?
                WHERE job_id = ? AND owner = ? AND expires_at > ?
                """,
                (timestamp, expiry, lease.job_id, lease.owner, timestamp),
            )
            if cursor.rowcount != 1:
                raise RuntimeError("Worker lease expire ya kisi aur worker ko transfer ho chuki hai.")
            row = connection.execute(
                "SELECT attempts FROM worker_leases WHERE job_id = ?", (lease.job_id,)
            ).fetchone()
        return JobLease(lease.job_id, lease.owner, expiry, int(row["attempts"]))

    def release(self, lease: JobLease) -> bool:
        with self._connect() as connection:
            cursor = connection.execute(
                "DELETE FROM worker_leases WHERE job_id = ? AND owner = ?",
                (lease.job_id, lease.owner),
            )
            return cursor.rowcount == 1


def run_once(
    queue: SQLiteJobQueue,
    handler: Callable[[JobLease], None],
    owner: str | None = None,
) -> bool:
    """Run one claimed job; always release only the lease owned by this worker."""
    lease = queue.claim(owner=owner)
    if lease is None:
        return False
    stop_heartbeat = threading.Event()

    def keep_lease_alive() -> None:
        while not stop_heartbeat.wait(max(1, queue.lease_seconds // 3)):
            try:
                queue.heartbeat(lease)
            except RuntimeError:
                return

    heartbeat_thread = threading.Thread(target=keep_lease_alive, daemon=True)
    heartbeat_thread.start()
    try:
        handler(lease)
    finally:
        stop_heartbeat.set()
        heartbeat_thread.join(timeout=2)
        queue.release(lease)
    return True


def _job_from_payload(payload: dict):
    from app.production_pipeline import ProductionJob, StageState

    fields = {
        key: value for key, value in payload.items()
        if key not in {"stages", "completed_stages", "progress_percent", "current_stage"}
    }
    return ProductionJob(
        **fields,
        stages=[StageState(**stage) for stage in payload["stages"]],
    )


def _save_job(application, job) -> None:
    from app.production_pipeline import validate_job_state

    validate_job_state(job)
    job.updated_at = datetime.now(timezone.utc).isoformat()
    payload = json.dumps(job.to_dict(), ensure_ascii=False)
    with application.connect_db() as connection:
        connection.execute(
            "UPDATE production_jobs SET status = ?, job_json = ?, updated_at = ? WHERE id = ?",
            (job.status, payload, job.updated_at, job.job_id),
        )


def _existing_output(application, table: str, project_id: str, script_id: str):
    allowed = {
        "analyses": ("id, script_sha256", "created_at"),
        "research_reports": ("id, script_sha256", "created_at"),
        "asset_discovery_runs": ("id, script_sha256", "created_at"),
    }
    if table not in allowed:
        raise ValueError("Unsupported output table.")
    columns, order = allowed[table]
    with application.connect_db() as connection:
        row = connection.execute(
            f"SELECT {columns} FROM {table} WHERE project_id = ? AND script_id = ? ORDER BY {order} DESC LIMIT 1",
            (project_id, script_id),
        ).fetchone()
    return dict(row) if row else None


def process_production_job(lease: JobLease) -> None:
    """Execute the connected early stages, then block honestly at missing engines."""
    from app import main as application
    from app.production_pipeline import (
        PIPELINE_STAGES, complete_stage, fail_stage, retry_stage, start_stage,
    )

    with application.connect_db() as connection:
        row = connection.execute(
            "SELECT job_json FROM production_jobs WHERE id = ?", (lease.job_id,)
        ).fetchone()
    if row is None:
        raise RuntimeError("Leased production job database mein nahi mila.")
    job = _job_from_payload(json.loads(row["job_json"]))

    # A prior worker may have died after persisting a running stage.
    for stage in job.stages:
        if stage.status == "running":
            stage.status = "pending"
            stage.started_at = None
            stage.finished_at = None
            job.status = "queued"
            _save_job(application, job)
            break

    adapters = {
        "scene_planning": lambda: _scene_planning_output(application, job),
        "research": lambda: _research_output(application, job),
        "asset_discovery": lambda: _asset_discovery_output(application, job),
        "asset_preparation": lambda: _asset_preparation_output(application, job),
        "narration_audio": lambda: _narration_audio_output(application, job),
        "scene_assembly": lambda: _scene_assembly_output(application, job),
        "render": lambda: _render_output(application, job),
        "quality_check": lambda: _quality_check_output(application, job),
    }

    for stage_name in PIPELINE_STAGES:
        stage = next(item for item in job.stages if item.name == stage_name)
        if stage.status == "succeeded":
            continue
        adapter = adapters.get(stage_name)
        if adapter is None:
            job.status = "blocked"
            stage.output = {
                **stage.output,
                "blocked_reason": "STAGE_EXECUTOR_NOT_IMPLEMENTED",
                "message": f"{stage_name} engine abhi connected nahi hai.",
            }
            _save_job(application, job)
            return
        try:
            start_stage(job, stage_name)
            _save_job(application, job)
            output = adapter()
            complete_stage(job, stage_name, output)
            _save_job(application, job)
        except (TTSProviderNotConfigured, RenderProviderNotConfigured, QCProviderNotConfigured) as exc:
            stage.status = "pending"
            stage.started_at = None
            stage.finished_at = None
            reason = (
                "TTS_PROVIDER_NOT_CONFIGURED" if isinstance(exc, TTSProviderNotConfigured)
                else "RENDER_PROVIDER_NOT_CONFIGURED" if isinstance(exc, RenderProviderNotConfigured)
                else "QC_PROVIDER_NOT_CONFIGURED"
            )
            stage.output = {"blocked_reason": reason, "message": str(exc)}
            job.status = "blocked"
            _save_job(application, job)
            return
        except Exception as exc:
            if stage.status == "running":
                fail_stage(job, stage_name, "STAGE_EXECUTION_FAILED", str(exc)[:1000])
            _save_job(application, job)
            return


def _scene_planning_output(application, job) -> dict:
    existing = _existing_output(application, "analyses", job.project_id, job.script_id)
    if existing and existing["script_sha256"] == _script_hash(application, job):
        return {"analysis_id": existing["id"], "reused_existing": True}
    result = application.run_analysis(job.project_id, job.script_id)
    return {"analysis_id": result["analysis"]["id"], "reused_existing": False}


def _research_output(application, job) -> dict:
    existing = _existing_output(application, "research_reports", job.project_id, job.script_id)
    if existing and existing["script_sha256"] == _narration_hash(application, job):
        report = application.get_research_report(job.project_id, existing["id"])
        return {
            "research_report_id": existing["id"],
            "claim_count": len(report["report"].get("claims", [])),
            "verification": "candidate_extraction_only_unverified",
            "reused_existing": True,
        }
    report = application.run_research(job.project_id, job.script_id)
    return {
        "research_report_id": report["id"],
        "claim_count": len(report["report"].get("claims", [])),
        "verification": "candidate_extraction_only_unverified",
        "reused_existing": False,
    }


def _asset_discovery_output(application, job) -> dict:
    existing = _existing_output(application, "asset_discovery_runs", job.project_id, job.script_id)
    if existing and existing["script_sha256"] == _script_hash(application, job):
        result = application.get_asset_discovery_run(job.project_id, existing["id"])
        return {
            "asset_discovery_run_id": existing["id"],
            "candidate_count": result["result"].get("candidate_count", 0),
            "media_type_counts": result["result"].get("media_type_counts", {"image": result["result"].get("candidate_count", 0), "video": 0}),
            "discovery_status": result["status"],
            "rights_status": "review_required",
            "reused_existing": True,
        }
    result = application.run_asset_discovery(job.project_id, job.script_id)
    if result["status"] in {"failed", "not_started"}:
        raise RuntimeError("NASA asset discovery koi query successfully complete nahi kar saka.")
    return {
        "asset_discovery_run_id": result["id"],
        "candidate_count": result["result"].get("candidate_count", 0),
        "media_type_counts": result["result"].get("media_type_counts", {"image": result["result"].get("candidate_count", 0), "video": 0}),
        "discovery_status": result["status"],
        "rights_status": "review_required",
        "reused_existing": False,
    }


def _asset_preparation_output(application, job) -> dict:
    """Prepare still previews and real NASA MP4 derivatives separately."""
    import json as json_module
    from pathlib import Path

    with application.connect_db() as connection:
        row = connection.execute(
            "SELECT id, result_json FROM asset_discovery_runs "
            "WHERE project_id = ? AND script_id = ? AND status IN ('succeeded', 'partial') "
            "ORDER BY created_at DESC LIMIT 1",
            (job.project_id, job.script_id),
        ).fetchone()
    if row is None:
        raise RuntimeError("Asset discovery ka successful/partial result nahi mila.")
    discovery = json_module.loads(row["result_json"])
    candidates = discovery.get("candidates", [])
    image_candidates = [item for item in candidates if item.get("media_type", "image") == "image"]
    video_candidates = [item for item in candidates if item.get("media_type") == "video"]
    storage_root = Path(application.DATA_DIR) / "assets"
    image_result = NASAAssetPreparer(storage_root / "cache").prepare(image_candidates)
    video_result = NASAVideoPreparer(storage_root / "video-cache").prepare(video_candidates)
    all_assets = image_result["assets"] + video_result["assets"]
    prepared = image_result["prepared_count"] + video_result["prepared_count"]
    failed = image_result["failed_count"] + video_result["failed_count"]
    total = len(all_assets)
    combined = {
        "provider_id": "nasa_image_and_video_preparation",
        "provider_version": "1.0",
        "status": (
            "not_started" if total == 0 else "succeeded" if prepared == total
            else "partial" if prepared else "failed"
        ),
        "candidate_count": total,
        "prepared_count": prepared,
        "failed_count": failed,
        "media_type_counts": {"image": len(image_candidates), "video": len(video_candidates)},
        "prepared_media_type_counts": {
            "image": image_result["prepared_count"], "video": video_result["prepared_count"],
        },
        "rights_status": "review_required",
        "publication_allowed": False,
        "media_results": {"images": image_result, "videos": video_result},
        "assets": all_assets,
        "warnings": image_result["warnings"] + video_result["warnings"],
    }
    manifest_path = storage_root / "manifests" / f"{job.job_id}.json"
    write_preparation_manifest(combined, manifest_path)
    return {
        "asset_discovery_run_id": row["id"],
        "manifest_path": str(manifest_path),
        "candidate_count": total,
        "prepared_count": prepared,
        "failed_count": failed,
        "media_type_counts": combined["media_type_counts"],
        "prepared_media_type_counts": combined["prepared_media_type_counts"],
        "preparation_status": combined["status"],
        "rights_status": "review_required",
        "publication_allowed": False,
    }


def _narration_audio_output(application, job) -> dict:
    """Generate one WAV per original JSON beat using configured local Piper."""
    with application.connect_db() as connection:
        row = connection.execute(
            "SELECT source_payload_json, source_payload_sha256 FROM scripts "
            "WHERE id = ? AND project_id = ?",
            (job.script_id, job.project_id),
        ).fetchone()
    if row is None or not row["source_payload_json"]:
        raise RuntimeError("Original documentary JSON payload nahi mila.")
    import hashlib
    expected = hashlib.sha256(row["source_payload_json"].encode("utf-8")).hexdigest()
    if expected != row["source_payload_sha256"]:
        raise RuntimeError("Original JSON fingerprint mismatch; narration audio stopped.")
    provider = PiperCLIProvider.from_environment()
    audio_root = Path(application.DATA_DIR) / "audio" / job.job_id
    result = synthesize_documentary_beats(row["source_payload_json"], provider, audio_root / "beats")
    manifest = write_audio_manifest(result, audio_root / "audio_manifest.json")
    return {
        "manifest_path": str(manifest),
        "provider_id": result["provider_id"],
        "voice_model": result["voice_model"],
        "beat_count": result["beat_count"],
        "narration_preserved": result["narration_preserved"],
        "combined_audio_created": False,
    }


def _scene_assembly_output(application, job) -> dict:
    """Join exact beat narration, validated WAVs and prepared NASA previews."""
    import hashlib
    import json as json_module
    from pathlib import Path

    stages = {stage.name: stage for stage in job.stages}
    audio_stage = stages["narration_audio"]
    asset_stage = stages["asset_preparation"]
    audio_manifest_value = audio_stage.output.get("manifest_path")
    asset_manifest_value = asset_stage.output.get("manifest_path")
    if not audio_manifest_value or not asset_manifest_value:
        raise RuntimeError("Narration ya asset preparation manifest missing hai.")

    with application.connect_db() as connection:
        row = connection.execute(
            "SELECT source_payload_json, source_payload_sha256 FROM scripts "
            "WHERE id = ? AND project_id = ?",
            (job.script_id, job.project_id),
        ).fetchone()
    if row is None or not row["source_payload_json"]:
        raise RuntimeError("Original documentary JSON payload nahi mila.")
    actual_hash = hashlib.sha256(row["source_payload_json"].encode("utf-8")).hexdigest()
    if actual_hash != row["source_payload_sha256"] or actual_hash != job.script_sha256:
        raise RuntimeError("Original JSON fingerprint mismatch; scene assembly stopped.")

    audio_manifest_path = Path(audio_manifest_value).resolve()
    asset_manifest_path = Path(asset_manifest_value).resolve()
    audio_root = (Path(application.DATA_DIR) / "audio" / job.job_id).resolve()
    asset_root = (Path(application.DATA_DIR) / "assets").resolve()
    if not audio_manifest_path.is_relative_to(audio_root):
        raise RuntimeError("Audio manifest approved job folder ke bahar hai.")
    if not asset_manifest_path.is_relative_to((Path(application.DATA_DIR) / "assets" / "manifests").resolve()):
        raise RuntimeError("Asset manifest approved folder ke bahar hai.")

    audio_manifest = json_module.loads(audio_manifest_path.read_text(encoding="utf-8"))
    asset_manifest = json_module.loads(asset_manifest_path.read_text(encoding="utf-8"))
    timeline = assemble_scene_timeline(
        row["source_payload_json"],
        audio_manifest,
        asset_manifest,
        audio_root=audio_root,
        asset_root=asset_root,
    )
    destination = Path(application.DATA_DIR) / "timelines" / f"{job.job_id}.json"
    manifest_path = write_timeline_manifest(timeline, destination)
    return {
        "manifest_path": str(manifest_path),
        "scene_count": timeline["scene_count"],
        "timeline_duration_seconds": timeline["timeline_duration_seconds"],
        "scenes_with_visuals": timeline["scenes_with_visuals"],
        "scenes_missing_visuals": timeline["scenes_missing_visuals"],
        "publication_allowed": False,
        "render_ready": False,
    }


def _render_output(application, job) -> dict:
    """Render a playable MP4 preview from the validated beat timeline."""
    import json as json_module
    from pathlib import Path

    assembly_stage = next(stage for stage in job.stages if stage.name == "scene_assembly")
    manifest_value = assembly_stage.output.get("manifest_path")
    if not manifest_value:
        raise RuntimeError("Scene assembly timeline manifest missing hai.")
    manifest_path = Path(manifest_value).resolve()
    timeline_root = (Path(application.DATA_DIR) / "timelines").resolve()
    if not manifest_path.is_relative_to(timeline_root) or not manifest_path.is_file():
        raise RuntimeError("Timeline manifest approved folder mein nahi mila.")
    timeline = json_module.loads(manifest_path.read_text(encoding="utf-8"))
    output_dir = Path(application.DATA_DIR) / "renders" / job.job_id
    engine = os.environ.get("DOC_RENDER_ENGINE", "remotion").strip().casefold()
    render_args = {
        "audio_root": Path(application.DATA_DIR) / "audio" / job.job_id,
        "asset_root": Path(application.DATA_DIR) / "assets",
    }
    if engine == "remotion":
        renderer = RemotionPreviewRenderer.from_environment()
    elif engine == "ffmpeg":
        renderer = FFmpegPreviewRenderer.from_environment()
    else:
        raise RuntimeError("DOC_RENDER_ENGINE sirf remotion ya ffmpeg ho sakta hai.")
    result = renderer.render(timeline, output_dir, **render_args)
    return {
        "video_path": result["video_path"],
        "video_sha256": result["video_sha256"],
        "video_size_bytes": result["video_size_bytes"],
        "caption_path": result["caption_path"],
        "scene_count": result["scene_count"],
        "missing_visual_count": result["missing_visual_count"],
        "duration_seconds": result["duration_seconds"],
        "resolution": result["resolution"],
        "render_kind": result["render_kind"],
        "renderer": result.get("renderer", renderer.provider_id),
        "renderer_manifest_path": result.get("manifest_path"),
        "publication_allowed": result["publication_allowed"],
    }


def _quality_check_output(application, job) -> dict:
    """Validate the generated MP4 and SRT; rights remain preview-only."""
    import json as json_module
    from pathlib import Path

    stages = {stage.name: stage for stage in job.stages}
    assembly_manifest = stages["scene_assembly"].output.get("manifest_path")
    if not assembly_manifest:
        raise RuntimeError("Scene assembly timeline manifest missing hai.")
    timeline_path = Path(assembly_manifest).resolve()
    timeline_root = (Path(application.DATA_DIR) / "timelines").resolve()
    if not timeline_path.is_relative_to(timeline_root) or not timeline_path.is_file():
        raise RuntimeError("Timeline manifest approved folder mein nahi mila.")
    timeline = json_module.loads(timeline_path.read_text(encoding="utf-8"))
    render_output = stages["render"].output
    inspector = FFprobeInspector.from_environment()
    signal_analyzer = FFmpegSignalAnalyzer.from_environment()
    loudness_analyzer = FFmpegLoudnessAnalyzer.from_environment()
    render_root = Path(application.DATA_DIR) / "renders" / job.job_id
    report = run_preview_quality_check(
        timeline, render_output, render_root=render_root, inspector=inspector,
        signal_analyzer=signal_analyzer, loudness_analyzer=loudness_analyzer,
    )
    report_path = write_qc_report(
        report, Path(application.DATA_DIR) / "qc" / job.job_id / "qc_report.json"
    )
    return {
        "report_path": str(report_path),
        "qc_status": report["status"],
        "technical_checks_passed": report["technical_checks_passed"],
        "scene_count": report["scene_count"],
        "missing_visual_count": report["missing_visual_count"],
        "publication_allowed": False,
    }


def _script_hash(application, job) -> str:
    with application.connect_db() as connection:
        row = connection.execute(
            "SELECT source_payload_sha256 FROM scripts WHERE id = ? AND project_id = ?",
            (job.script_id, job.project_id),
        ).fetchone()
    if row is None or not row["source_payload_sha256"]:
        raise RuntimeError("Saved original JSON fingerprint missing.")
    return row["source_payload_sha256"]


def _narration_hash(application, job) -> str:
    with application.connect_db() as connection:
        row = connection.execute(
            "SELECT content_sha256 FROM scripts WHERE id = ? AND project_id = ?",
            (job.script_id, job.project_id),
        ).fetchone()
    if row is None:
        raise RuntimeError("Saved narration fingerprint missing.")
    return row["content_sha256"]


def main() -> int:
    """Run the real supported-stage worker continuously."""
    from app import main as application

    application.init_db()
    queue = SQLiteJobQueue(application.DB_PATH)
    print("Documentary worker started. Ctrl+C se stop karein.")
    try:
        while True:
            if not run_once(queue, process_production_job):
                time.sleep(2)
    except KeyboardInterrupt:
        print("Worker stopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
