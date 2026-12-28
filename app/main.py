from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.scene_planner import validate_scene_plan
from app.planner_provider import build_scene_planner_provider
from app.claim_extractor import HeuristicClaimExtractor
from app.research import ResearchReport, validate_claims_against_script
from app.script_json import parse_documentary_json
from app.asset_discovery import (
    NASAImageLibraryProvider, discover_documentary_assets, discover_documentary_media,
)
from app.production_pipeline import (
    ProductionJob, StageState, create_production_job, start_stage, complete_stage, validate_job_state,
)
APP_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("DOCUMENTARY_DATA_DIR", APP_DIR.parent / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "documentary_phase1.sqlite3"
MAX_SCRIPT_BYTES = int(os.environ.get("MAX_SCRIPT_BYTES", str(2 * 1024 * 1024)))
ESTIMATED_WORDS_PER_MINUTE = int(os.environ.get("ESTIMATED_WORDS_PER_MINUTE", "150"))
ALLOWED_SCRIPT_SUFFIXES = {".txt", ".md"}

app = FastAPI(title="Documentary Production System — Phase 1", version="0.2.0")
app.mount("/static", StaticFiles(directory=APP_DIR / "static"), name="static")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def connect_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    with connect_db() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS projects (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                language TEXT NOT NULL,
                target_duration_seconds INTEGER,
                aspect_ratio TEXT NOT NULL DEFAULT '16:9',
                status TEXT NOT NULL DEFAULT 'draft',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS scripts (
                id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                version_number INTEGER NOT NULL,
                original_text TEXT NOT NULL,
                content_sha256 TEXT NOT NULL,
                source_kind TEXT NOT NULL,
                created_at TEXT NOT NULL,
                parent_version_id TEXT REFERENCES scripts(id),
                source_payload_json TEXT,
                UNIQUE(project_id, version_number)
            );
            CREATE TABLE IF NOT EXISTS analyses (
                id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                script_id TEXT NOT NULL REFERENCES scripts(id),
                status TEXT NOT NULL,
                warnings_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL,
                approved_at TEXT,
                timing_rate_wpm INTEGER NOT NULL DEFAULT 150,
                planner_id TEXT NOT NULL DEFAULT 'paragraph_fallback',
                planner_version TEXT NOT NULL DEFAULT '1.0',
                script_sha256 TEXT NOT NULL DEFAULT '',
                planner_status TEXT NOT NULL DEFAULT 'warning'
            );
            CREATE TABLE IF NOT EXISTS scenes (
                id TEXT PRIMARY KEY,
                analysis_id TEXT NOT NULL REFERENCES analyses(id) ON DELETE CASCADE,
                order_index INTEGER NOT NULL,
                source_start INTEGER NOT NULL,
                source_end INTEGER NOT NULL,
                narration_excerpt TEXT NOT NULL,
                duration_seconds REAL,
                duration_type TEXT NOT NULL DEFAULT 'unestimated',
                visual_intent TEXT NOT NULL DEFAULT 'Scene ka visual idea needs review',
                visual_type TEXT NOT NULL DEFAULT 'unknown',
                review_flags_json TEXT NOT NULL DEFAULT '[]',
                UNIQUE(analysis_id, order_index)
            );
            CREATE TABLE IF NOT EXISTS research_reports (
                id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                script_id TEXT NOT NULL REFERENCES scripts(id),
                status TEXT NOT NULL,
                report_json TEXT NOT NULL,
                script_sha256 TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS production_jobs (
                id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                script_id TEXT NOT NULL REFERENCES scripts(id),
                status TEXT NOT NULL,
                job_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS asset_discovery_runs (
                id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                script_id TEXT NOT NULL REFERENCES scripts(id),
                status TEXT NOT NULL,
                result_json TEXT NOT NULL,
                script_sha256 TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )
        # Lightweight forward migration for databases created by earlier prototype commits.
        script_columns = {row["name"] for row in conn.execute("PRAGMA table_info(scripts)")}
        if "source_payload_json" not in script_columns:
            conn.execute("ALTER TABLE scripts ADD COLUMN source_payload_json TEXT")
        if "source_payload_sha256" not in script_columns:
            conn.execute("ALTER TABLE scripts ADD COLUMN source_payload_sha256 TEXT")
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(analyses)")}
        if "approved_at" not in columns:
            conn.execute("ALTER TABLE analyses ADD COLUMN approved_at TEXT")
        if "timing_rate_wpm" not in columns:
            conn.execute("ALTER TABLE analyses ADD COLUMN timing_rate_wpm INTEGER NOT NULL DEFAULT 150")
        for column, declaration in (
            ("planner_id", "TEXT NOT NULL DEFAULT 'paragraph_fallback'"),
            ("planner_version", "TEXT NOT NULL DEFAULT '1.0'"),
            ("script_sha256", "TEXT NOT NULL DEFAULT ''"),
            ("planner_status", "TEXT NOT NULL DEFAULT 'warning'"),
        ):
            if column not in columns:
                conn.execute(f"ALTER TABLE analyses ADD COLUMN {column} {declaration}")
        scene_columns = {row["name"] for row in conn.execute("PRAGMA table_info(scenes)")}
        if "visual_type" not in scene_columns:
            conn.execute("ALTER TABLE scenes ADD COLUMN visual_type TEXT NOT NULL DEFAULT 'unknown'")
        if "review_flags_json" not in scene_columns:
            conn.execute("ALTER TABLE scenes ADD COLUMN review_flags_json TEXT NOT NULL DEFAULT '[]'")


@app.on_event("startup")
def startup() -> None:
    init_db()


class ProjectCreate(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    language: str = Field(min_length=2, max_length=32)
    target_duration_seconds: int | None = Field(default=None, gt=0)
    aspect_ratio: str = Field(default="16:9", max_length=16)


class ScriptCreate(BaseModel):
    text: str
    source_kind: str = "pasted_text"


class ScriptJSONCreate(BaseModel):
    raw_json: str = Field(min_length=2, max_length=2_000_000)


class ScriptVersionCreate(BaseModel):
    text: str = Field(min_length=1)


class SceneUpdate(BaseModel):
    visual_intent: str = Field(min_length=1, max_length=500)


class SceneSplit(BaseModel):
    split_at: int = Field(ge=0)


class ResearchRequest(BaseModel):
    script_id: str = Field(min_length=1, max_length=120)


class ResearchSourceCreate(BaseModel):
    title: str = Field(min_length=1, max_length=500)
    publisher: str = Field(min_length=1, max_length=250)
    url: str = Field(min_length=8, max_length=2048)
    source_kind: str = Field(default="institutional", pattern="^(primary|institutional|academic|dataset|secondary|other)$")
    publication_date: datetime | None = None
    notes: str = Field(default="", max_length=2000)
    inspected: bool


class ResearchEvidenceCreate(BaseModel):
    source_id: str = Field(min_length=1, max_length=120)
    relation: str = Field(pattern="^(supports|contradicts|contextualizes)$")
    evidence_excerpt: str = Field(min_length=1, max_length=2000)
    locator: str = Field(default="", max_length=500)
    reviewer_note: str = Field(default="", max_length=2000)
    inspected: bool


class ResearchClaimReview(BaseModel):
    status: str = Field(pattern="^(unverified|supported|conflicting|unsupported|needs_human_review)$")


def create_project(data: ProjectCreate) -> dict[str, Any]:
    title, language = data.title.strip(), data.language.strip()
    if not title or not language:
        raise HTTPException(status_code=422, detail="Project ka naam aur language zaroori hain.")
    project_id = str(uuid.uuid4())
    with connect_db() as conn:
        conn.execute(
            """INSERT INTO projects
            (id, title, language, target_duration_seconds, aspect_ratio, created_at)
            VALUES (?, ?, ?, ?, ?, ?)""",
            (project_id, title, language, data.target_duration_seconds, data.aspect_ratio, now_iso()),
        )
    return get_project(project_id)


def get_project(project_id: str) -> dict[str, Any]:
    with connect_db() as conn:
        row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Project nahi mila.")
    return dict(row)


def save_script(project_id: str, text: str, source_kind: str, parent_script_id: str | None = None, source_payload_json: str | None = None) -> dict[str, Any]:
    get_project(project_id)
    if not text.strip():
        raise HTTPException(status_code=422, detail="Script khaali hai.")
    encoded = text.encode("utf-8")
    if len(encoded) > MAX_SCRIPT_BYTES:
        raise HTTPException(status_code=413, detail="Script configured size limit se badi hai.")
    script_id, digest = str(uuid.uuid4()), hashlib.sha256(encoded).hexdigest()
    with connect_db() as conn:
        latest = conn.execute(
            "SELECT version_number, id FROM scripts WHERE project_id = ? ORDER BY version_number DESC LIMIT 1",
            (project_id,),
        ).fetchone()
        version = 1 if latest is None else int(latest["version_number"]) + 1
        parent_id = parent_script_id if parent_script_id is not None else (None if latest is None else latest["id"])
        conn.execute(
            """INSERT INTO scripts
            (id, project_id, version_number, original_text, content_sha256, source_kind, created_at, parent_version_id, source_payload_json, source_payload_sha256)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                script_id, project_id, version, text, digest, source_kind, now_iso(), parent_id,
                source_payload_json,
                hashlib.sha256(source_payload_json.encode("utf-8")).hexdigest() if source_payload_json else None,
            ),
        )
        # A new script version invalidates approvals and analyses tied to older versions.
        conn.execute(
            "UPDATE analyses SET status = 'stale' WHERE project_id = ? AND status != 'stale'",
            (project_id,),
        )
        conn.execute(
            "UPDATE research_reports SET status = 'stale' WHERE project_id = ? AND status != 'stale'",
            (project_id,),
        )
    return {
        "id": script_id, "project_id": project_id, "version_number": version,
        "original_text": text, "content_sha256": digest, "source_kind": source_kind,
    }


def paragraph_ranges(text: str) -> list[tuple[int, int]]:
    """Partition all source characters into ordered paragraph ranges.

    Offsets are Python Unicode code-point indexes; start is inclusive, end exclusive.
    Blank-line separators and leading/trailing whitespace are retained in a range.
    """
    if not text:
        return []
    separators = list(re.finditer(r"\r?\n[ \t]*\r?\n+", text))
    ranges: list[tuple[int, int]] = []
    start = 0
    for match in separators:
        end = match.end()
        segment = text[start:end]
        if segment.strip():
            ranges.append((start, end))
        elif ranges:
            previous_start, _ = ranges[-1]
            ranges[-1] = (previous_start, end)
        # If this is leading whitespace, leave start at zero so it joins
        # the first real paragraph rather than becoming an empty scene.
        start = end if ranges else 0
    if start < len(text):
        if text[start:].strip() or not ranges:
            ranges.append((start, len(text)))
        elif ranges:
            previous_start, _ = ranges[-1]
            ranges[-1] = (previous_start, len(text))
    if not ranges:
        return [(0, len(text))]
    cursor = 0
    for begin, end in ranges:
        if begin != cursor or end <= begin:
            return [(0, len(text))]
        cursor = end
    if cursor != len(text):
        return [(0, len(text))]
    return ranges


def run_analysis(project_id: str, script_id: str) -> dict[str, Any]:
    project = get_project(project_id)
    with connect_db() as conn:
        script = conn.execute(
            "SELECT * FROM scripts WHERE id = ? AND project_id = ?", (script_id, project_id)
        ).fetchone()
    if script is None:
        raise HTTPException(status_code=404, detail="Script version nahi mila.")

    source = script["original_text"]
    expected_sha256 = hashlib.sha256(source.encode("utf-8")).hexdigest()
    if expected_sha256 != script["content_sha256"]:
        raise HTTPException(status_code=409, detail="Saved script fingerprint mismatch; scene planning stopped.")

    request = {
        "contract_version": "1.0",
        "project_id": project_id,
        "script_id": script_id,
        "script_sha256": expected_sha256,
        "language": project["language"],
        "target_duration_seconds": project["target_duration_seconds"],
        "timing_source": "estimated_reading_rate",
        "timing_rate_wpm": ESTIMATED_WORDS_PER_MINUTE,
        "source_text": source,
    }
    provider = build_scene_planner_provider()
    try:
        proposal = provider.plan(request)
        validated = validate_scene_plan(
            proposal,
            source_text=source,
            expected_sha256=expected_sha256,
            expected_project_id=project_id,
            expected_script_id=script_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"Scene plan validation failed: {exc}") from exc

    analysis_id = str(uuid.uuid4())
    with connect_db() as conn:
        conn.execute(
            """INSERT INTO analyses
            (id, project_id, script_id, status, warnings_json, created_at, timing_rate_wpm,
             planner_id, planner_version, script_sha256, planner_status)
            VALUES (?, ?, ?, 'needs_review', ?, ?, ?, ?, ?, ?, ?)""",
            (
                analysis_id, project_id, script_id,
                json.dumps(validated.warnings + validated.unresolved_items, ensure_ascii=False),
                now_iso(), ESTIMATED_WORDS_PER_MINUTE, validated.planner_id,
                validated.planner_version, expected_sha256, validated.status,
            ),
        )
        for scene in validated.scenes:
            conn.execute(
                """INSERT INTO scenes
                (id, analysis_id, order_index, source_start, source_end, narration_excerpt,
                 duration_seconds, duration_type, visual_intent, visual_type, review_flags_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    str(uuid.uuid4()), analysis_id, scene.order_index, scene.source_start,
                    scene.source_end, scene.narration_excerpt, scene.duration_seconds,
                    scene.duration_type, scene.visual_intent, scene.visual_type,
                    json.dumps(scene.review_flags, ensure_ascii=False),
                ),
            )
    return get_analysis(project_id, analysis_id)

def get_analysis(project_id: str, analysis_id: str) -> dict[str, Any]:
    with connect_db() as conn:
        analysis = conn.execute(
            "SELECT * FROM analyses WHERE id = ? AND project_id = ?", (analysis_id, project_id)
        ).fetchone()
        if analysis is None:
            raise HTTPException(status_code=404, detail="Analysis nahi mila.")
        scenes = conn.execute(
            "SELECT * FROM scenes WHERE analysis_id = ? ORDER BY order_index", (analysis_id,)
        ).fetchall()
    return {"analysis": dict(analysis), "scenes": [dict(row) for row in scenes]}


def create_saved_production_job(project_id: str, script_id: str) -> dict[str, Any]:
    """Create a queued job from the exact saved documentary JSON payload."""
    with connect_db() as conn:
        script = conn.execute(
            "SELECT source_payload_json, source_payload_sha256 FROM scripts WHERE id = ? AND project_id = ?",
            (script_id, project_id),
        ).fetchone()
    if script is None:
        raise HTTPException(status_code=404, detail="Script version nahi mila.")
    if not script["source_payload_json"]:
        raise HTTPException(status_code=422, detail="Production job ke liye canonical JSON script zaroori hai.")
    try:
        job = create_production_job(script["source_payload_json"], project_id, script_id)
        # JSON parsing/fingerprint validation has already succeeded at intake.
        start_stage(job, "script_validation")
        complete_stage(job, "script_validation", {"validated": True, "source": "json_intake"})
        job.status = "queued"
        validate_job_state(job)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"Production job create nahi hua: {exc}") from exc
    payload = json.dumps(job.to_dict(), ensure_ascii=False)
    with connect_db() as conn:
        conn.execute(
            """INSERT INTO production_jobs (id, project_id, script_id, status, job_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (job.job_id, project_id, script_id, job.status, payload, job.created_at, job.updated_at),
        )
    return job.to_dict()



def run_asset_discovery(
    project_id: str,
    script_id: str,
    provider: Any | None = None,
) -> dict[str, Any]:
    """Discover candidates from the exact saved JSON and persist provenance."""
    get_project(project_id)
    with connect_db() as conn:
        script = conn.execute(
            "SELECT source_payload_json, source_payload_sha256 FROM scripts WHERE id = ? AND project_id = ?",
            (script_id, project_id),
        ).fetchone()
    if script is None:
        raise HTTPException(status_code=404, detail="Script version nahi mila.")
    raw_json = script["source_payload_json"]
    if not raw_json:
        raise HTTPException(status_code=422, detail="Asset discovery ke liye canonical JSON script zaroori hai.")
    digest = hashlib.sha256(raw_json.encode("utf-8")).hexdigest()
    if not script["source_payload_sha256"] or digest != script["source_payload_sha256"]:
        raise HTTPException(status_code=409, detail="Saved JSON fingerprint mismatch; asset discovery stopped.")
    try:
        documentary = json.loads(raw_json)
        parse_documentary_json(raw_json)
        result = (
            discover_documentary_assets(documentary, provider)
            if provider is not None
            else discover_documentary_media(
                documentary,
                image_provider=NASAImageLibraryProvider(media_type="image"),
                video_provider=NASAImageLibraryProvider(media_type="video"),
            )
        )
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail=f"Asset discovery input invalid hai: {exc}") from exc
    run_id = str(uuid.uuid4())
    created_at = datetime.now(timezone.utc).isoformat()
    payload = json.dumps(result, ensure_ascii=False)
    with connect_db() as conn:
        conn.execute(
            """INSERT INTO asset_discovery_runs
            (id, project_id, script_id, status, result_json, script_sha256, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (run_id, project_id, script_id, result["status"], payload, digest, created_at),
        )
    return {
        "id": run_id,
        "project_id": project_id,
        "script_id": script_id,
        "status": result["status"],
        "script_sha256": digest,
        "created_at": created_at,
        "result": result,
    }


def get_asset_discovery_run(project_id: str, run_id: str) -> dict[str, Any]:
    with connect_db() as conn:
        row = conn.execute(
            "SELECT * FROM asset_discovery_runs WHERE id = ? AND project_id = ?",
            (run_id, project_id),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Asset discovery run nahi mila.")
    return {
        "id": row["id"],
        "project_id": row["project_id"],
        "script_id": row["script_id"],
        "status": row["status"],
        "script_sha256": row["script_sha256"],
        "created_at": row["created_at"],
        "result": json.loads(row["result_json"]),
    }


def get_production_job(project_id: str, job_id: str) -> dict[str, Any]:
    with connect_db() as conn:
        row = conn.execute(
            "SELECT * FROM production_jobs WHERE id = ? AND project_id = ?",
            (job_id, project_id),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Production job nahi mila.")
    payload = json.loads(row["job_json"])
    try:
        job = ProductionJob(
            **{
                key: value for key, value in payload.items()
                if key not in {"stages", "completed_stages", "progress_percent", "current_stage"}
            },
            stages=[__import__("app.production_pipeline", fromlist=["StageState"]).StageState(**stage)
                    for stage in payload["stages"]],
        )
        validate_job_state(job)
    except (TypeError, ValueError, KeyError) as exc:
        raise HTTPException(status_code=500, detail="Saved production job state invalid hai.") from exc
    return job.to_dict()


def run_research(project_id: str, script_id: str) -> dict[str, Any]:
    get_project(project_id)
    with connect_db() as conn:
        script = conn.execute(
            "SELECT * FROM scripts WHERE id = ? AND project_id = ?", (script_id, project_id)
        ).fetchone()
    if script is None:
        raise HTTPException(status_code=404, detail="Script version nahi mila.")

    source = script["original_text"]
    digest = hashlib.sha256(source.encode("utf-8")).hexdigest()
    if digest != script["content_sha256"]:
        raise HTTPException(status_code=409, detail="Saved script fingerprint mismatch; research stopped.")

    proposal = HeuristicClaimExtractor().extract({
        "project_id": project_id,
        "script_id": script_id,
        "source_text": source,
    })
    try:
        report = ResearchReport.model_validate(proposal)
        validate_claims_against_script(report, source)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"Research report validation failed: {exc}") from exc

    report_id = str(uuid.uuid4())
    payload = report.model_dump(mode="json")
    with connect_db() as conn:
        conn.execute(
            """INSERT INTO research_reports
            (id, project_id, script_id, status, report_json, script_sha256, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                report_id, project_id, script_id, report.status,
                json.dumps(payload, ensure_ascii=False), digest, now_iso(),
            ),
        )
    return get_research_report(project_id, report_id)


def get_research_report(project_id: str, report_id: str) -> dict[str, Any]:
    with connect_db() as conn:
        row = conn.execute(
            "SELECT * FROM research_reports WHERE id = ? AND project_id = ?",
            (report_id, project_id),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Research report nahi mila.")
    result = dict(row)
    result["report"] = json.loads(result.pop("report_json"))
    return result




def save_research_report(project_id: str, report_id: str, report: ResearchReport) -> dict[str, Any]:
    with connect_db() as conn:
        row = conn.execute(
            "SELECT script_id, script_sha256, status FROM research_reports WHERE id = ? AND project_id = ?",
            (report_id, project_id),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Research report nahi mila.")
        if row["status"] == "stale":
            raise HTTPException(status_code=409, detail="Purani script ka research report edit nahi ho sakta.")
        script = conn.execute(
            "SELECT original_text, content_sha256 FROM scripts WHERE id = ? AND project_id = ?",
            (row["script_id"], project_id),
        ).fetchone()
        if script is None or script["content_sha256"] != row["script_sha256"]:
            raise HTTPException(status_code=409, detail="Script fingerprint badal gaya; research edit rok diya.")
        try:
            validate_claims_against_script(report, script["original_text"])
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        conn.execute(
            "UPDATE research_reports SET status = ?, report_json = ? WHERE id = ?",
            (report.status, json.dumps(report.model_dump(mode="json"), ensure_ascii=False), report_id),
        )
    return get_research_report(project_id, report_id)


def add_research_source(project_id: str, report_id: str, data: ResearchSourceCreate) -> dict[str, Any]:
    if not data.inspected:
        raise HTTPException(status_code=422, detail="Source ko khud open karke inspect karna zaroori hai.")
    current = get_research_report(project_id, report_id)
    report = ResearchReport.model_validate(current["report"])
    source_id = "src_" + uuid.uuid4().hex
    payload = report.model_dump(mode="python")
    payload["sources"].append({
        "source_id": source_id, "title": data.title, "publisher": data.publisher,
        "url": data.url, "accessed_at": now_iso(), "source_kind": data.source_kind,
        "publication_date": data.publication_date, "notes": data.notes,
    })
    try:
        updated = ResearchReport.model_validate(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"Source validation failed: {exc}") from exc
    save_research_report(project_id, report_id, updated)
    return {"source_id": source_id, **get_research_report(project_id, report_id)}


def add_claim_evidence(project_id: str, report_id: str, claim_id: str, data: ResearchEvidenceCreate) -> dict[str, Any]:
    if not data.inspected:
        raise HTTPException(status_code=422, detail="Evidence tabhi add karein jab source kholkar excerpt check kiya ho.")
    current = get_research_report(project_id, report_id)
    payload = current["report"]
    claim = next((item for item in payload["claims"] if item["claim_id"] == claim_id), None)
    if claim is None:
        raise HTTPException(status_code=404, detail="Claim nahi mila.")
    if not any(item["source_id"] == data.source_id for item in payload["sources"]):
        raise HTTPException(status_code=422, detail="Source ID is report mein nahi hai.")
    claim["evidence"].append({
        "source_id": data.source_id, "relation": data.relation,
        "evidence_excerpt": data.evidence_excerpt, "locator": data.locator,
        "reviewer_note": data.reviewer_note,
    })
    claim["status"] = "unverified"
    payload["status"] = "needs_review"
    try:
        report = ResearchReport.model_validate(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"Evidence validation failed: {exc}") from exc
    return save_research_report(project_id, report_id, report)


def review_research_claim(project_id: str, report_id: str, claim_id: str, data: ResearchClaimReview) -> dict[str, Any]:
    current = get_research_report(project_id, report_id)
    payload = current["report"]
    claim = next((item for item in payload["claims"] if item["claim_id"] == claim_id), None)
    if claim is None:
        raise HTTPException(status_code=404, detail="Claim nahi mila.")
    claim["status"] = data.status
    payload["status"] = "needs_review" if data.status != "unverified" else "in_progress"
    try:
        report = ResearchReport.model_validate(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"Review decision invalid: {exc}") from exc
    return save_research_report(project_id, report_id, report)


def update_scene(project_id: str, scene_id: str, visual_intent: str) -> dict[str, Any]:
    if not visual_intent.strip():
        raise HTTPException(status_code=422, detail="Scene ka visual idea khaali nahi ho sakta.")
    with connect_db() as conn:
        row = conn.execute(
            """SELECT s.id, a.id AS analysis_id, a.status
            FROM scenes s JOIN analyses a ON a.id = s.analysis_id
            WHERE s.id = ? AND a.project_id = ?""",
            (scene_id, project_id),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Scene nahi mila.")
        if row["status"] in {"approved", "stale"}:
            raise HTTPException(status_code=409, detail="Approved ya stale plan edit nahi ho sakta. Naya analysis banayein.")
        conn.execute("UPDATE scenes SET visual_intent = ? WHERE id = ?", (visual_intent.strip(), scene_id))
        updated = conn.execute("SELECT * FROM scenes WHERE id = ?", (scene_id,)).fetchone()
    return dict(updated)


def reorder_scenes(conn: sqlite3.Connection, analysis_id: str) -> None:
    rows = conn.execute(
        "SELECT id FROM scenes WHERE analysis_id = ? ORDER BY order_index", (analysis_id,)
    ).fetchall()
    for row in rows:
        conn.execute("UPDATE scenes SET order_index = order_index + 200000 WHERE id = ?", (row["id"],))
    for order, row in enumerate(rows, 1):
        conn.execute("UPDATE scenes SET order_index = ? WHERE id = ?", (order, row["id"]))


def suggest_split_at(text: str, start: int, end: int) -> int | None:
    excerpt = text[start:end]
    midpoint = len(excerpt) // 2
    sentence_ends = [match.end() for match in re.finditer(r"[.!?।][ \t]+", excerpt)]
    candidates = sentence_ends or [match.end() for match in re.finditer(r"\s+", excerpt)]
    valid = [point for point in candidates if 0 < point < len(excerpt)]
    return start + min(valid, key=lambda point: abs(point - midpoint)) if valid else None


def split_scene(project_id: str, scene_id: str, split_at: int) -> dict[str, Any]:
    with connect_db() as conn:
        row = conn.execute(
            """SELECT s.*, a.id AS parent_analysis_id, a.status AS analysis_status,
            a.script_id FROM scenes s JOIN analyses a ON a.id = s.analysis_id
            WHERE s.id = ? AND a.project_id = ?""",
            (scene_id, project_id),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Scene nahi mila.")
        if row["analysis_status"] in {"approved", "stale"}:
            raise HTTPException(status_code=409, detail="Approved ya stale plan split nahi ho sakta.")
        script = conn.execute("SELECT original_text FROM scripts WHERE id = ?", (row["script_id"],)).fetchone()
        source = script["original_text"]
        if split_at <= row["source_start"] or split_at >= row["source_end"]:
            raise HTTPException(status_code=422, detail="Split point scene ke beech mein hona chahiye.")
        if not (source[split_at - 1].isspace() or source[split_at].isspace()):
            raise HTTPException(status_code=422, detail="Split point do words ke beech mein hona chahiye.")
        left_text, right_text = source[row["source_start"]:split_at], source[split_at:row["source_end"]]
        if not left_text.strip() or not right_text.strip():
            raise HTTPException(status_code=422, detail="Dono naye scenes mein narration honi chahiye.")
        analysis_id = row["parent_analysis_id"]
        conn.execute("UPDATE scenes SET order_index = order_index + 100000 WHERE analysis_id = ?", (analysis_id,))
        conn.execute("DELETE FROM scenes WHERE id = ?", (scene_id,))
        for order, (start, end, excerpt) in enumerate(
            ((row["source_start"], split_at, left_text), (split_at, row["source_end"], right_text)),
            start=int(row["order_index"]),
        ):
            seconds = round((len(excerpt.split()) / max(ESTIMATED_WORDS_PER_MINUTE, 1)) * 60, 1)
            conn.execute(
                """INSERT INTO scenes
                (id, analysis_id, order_index, source_start, source_end, narration_excerpt,
                 duration_seconds, duration_type, visual_intent)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'estimated', ?)""",
                (str(uuid.uuid4()), analysis_id, order, start, end, excerpt, seconds, row["visual_intent"]),
            )
        reorder_scenes(conn, analysis_id)
    return get_analysis(project_id, analysis_id)


def combine_scene_with_next(project_id: str, scene_id: str) -> dict[str, Any]:
    with connect_db() as conn:
        row = conn.execute(
            """SELECT s.*, a.id AS parent_analysis_id, a.status AS analysis_status,
            a.script_id FROM scenes s JOIN analyses a ON a.id = s.analysis_id
            WHERE s.id = ? AND a.project_id = ?""",
            (scene_id, project_id),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Scene nahi mila.")
        if row["analysis_status"] in {"approved", "stale"}:
            raise HTTPException(status_code=409, detail="Approved ya stale plan combine nahi ho sakta.")
        next_row = conn.execute(
            "SELECT * FROM scenes WHERE analysis_id = ? AND order_index = ?",
            (row["parent_analysis_id"], row["order_index"] + 1),
        ).fetchone()
        if next_row is None:
            raise HTTPException(status_code=409, detail="Iske baad combine karne ke liye scene nahi hai.")
        script = conn.execute("SELECT original_text FROM scripts WHERE id = ?", (row["script_id"],)).fetchone()
        source = script["original_text"]
        merged_text = source[row["source_start"]:next_row["source_end"]]
        seconds = round((len(merged_text.split()) / max(ESTIMATED_WORDS_PER_MINUTE, 1)) * 60, 1)
        analysis_id = row["parent_analysis_id"]
        conn.execute("UPDATE scenes SET order_index = order_index + 100000 WHERE analysis_id = ?", (analysis_id,))
        conn.execute(
            """UPDATE scenes SET source_end = ?, narration_excerpt = ?, duration_seconds = ?,
            duration_type = 'estimated' WHERE id = ?""",
            (next_row["source_end"], merged_text, seconds, scene_id),
        )
        conn.execute("DELETE FROM scenes WHERE id = ?", (next_row["id"],))
        reorder_scenes(conn, analysis_id)
    return get_analysis(project_id, analysis_id)


def approve_analysis(project_id: str, analysis_id: str) -> dict[str, Any]:
    get_project(project_id)
    with connect_db() as conn:
        analysis = conn.execute(
            "SELECT * FROM analyses WHERE id = ? AND project_id = ?", (analysis_id, project_id)
        ).fetchone()
        if analysis is None:
            raise HTTPException(status_code=404, detail="Analysis nahi mila.")
        if analysis["status"] == "stale":
            raise HTTPException(status_code=409, detail="Ye plan purane script version par bana hai. Naya analysis banayein.")
        conn.execute(
            "UPDATE analyses SET status = 'approved', approved_at = ? WHERE id = ?",
            (now_iso(), analysis_id),
        )
    return get_analysis(project_id, analysis_id)


@app.get("/health")
def health() -> dict[str, str]:
    init_db()
    return {"status": "ok", "phase": "phase-1-intake"}


@app.post("/api/projects")
def api_create_project(data: ProjectCreate) -> dict[str, Any]:
    return create_project(data)


@app.get("/api/projects")
def api_list_projects() -> list[dict[str, Any]]:
    with connect_db() as conn:
        return [dict(row) for row in conn.execute("SELECT * FROM projects ORDER BY created_at DESC")]


@app.get("/api/projects/{project_id}")
def api_get_project(project_id: str) -> dict[str, Any]:
    project = get_project(project_id)
    with connect_db() as conn:
        rows = conn.execute(
            "SELECT id, version_number, content_sha256, source_kind, created_at FROM scripts WHERE project_id = ? ORDER BY version_number",
            (project_id,),
        ).fetchall()
    project["scripts"] = [dict(row) for row in rows]
    return project


@app.post("/api/projects/{project_id}/scripts")
def api_add_script(project_id: str, data: ScriptCreate) -> dict[str, Any]:
    return save_script(project_id, data.text, data.source_kind)


@app.post("/api/projects/{project_id}/scripts/json")
def api_add_json_script(project_id: str, data: ScriptJSONCreate) -> dict[str, Any]:
    try:
        parsed = parse_documentary_json(data.raw_json)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    project = get_project(project_id)
    if parsed.target_seconds and project["target_duration_seconds"] is None:
        with connect_db() as conn:
            conn.execute(
                "UPDATE projects SET target_duration_seconds = ? WHERE id = ?",
                (parsed.target_seconds, project_id),
            )
    saved = save_script(
        project_id, parsed.narration, "documentary_json",
        source_payload_json=data.raw_json,
    )
    saved["title_from_json"] = parsed.title
    saved["beat_count"] = len(parsed.beats)
    saved["target_seconds"] = parsed.target_seconds
    saved["production_job"] = create_saved_production_job(project_id, saved["id"])
    return saved


@app.post("/api/projects/{project_id}/scripts/upload")
async def api_upload_script(project_id: str, file: UploadFile = File(...)) -> dict[str, Any]:
    filename = Path(file.filename or "").name
    if Path(filename).suffix.lower() not in ALLOWED_SCRIPT_SUFFIXES:
        raise HTTPException(status_code=415, detail="Abhi sirf .txt aur .md script files supported hain.")
    raw = await file.read(MAX_SCRIPT_BYTES + 1)
    if len(raw) > MAX_SCRIPT_BYTES:
        raise HTTPException(status_code=413, detail="Script configured size limit se badi hai.")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=422, detail="File UTF-8 text format mein nahi hai.") from exc
    return save_script(project_id, text, f"upload:{Path(filename).suffix.lower()}")


@app.get("/api/projects/{project_id}/scripts/{script_id}")
def api_get_script(project_id: str, script_id: str) -> dict[str, Any]:
    get_project(project_id)
    with connect_db() as conn:
        row = conn.execute(
            "SELECT * FROM scripts WHERE id = ? AND project_id = ?", (script_id, project_id)
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Script version nahi mila.")
    return dict(row)


@app.post("/api/projects/{project_id}/scripts/{script_id}/versions")
def api_create_script_version(project_id: str, script_id: str, data: ScriptVersionCreate) -> dict[str, Any]:
    get_project(project_id)
    with connect_db() as conn:
        exists = conn.execute(
            "SELECT id FROM scripts WHERE id = ? AND project_id = ?", (script_id, project_id)
        ).fetchone()
    if exists is None:
        raise HTTPException(status_code=404, detail="Parent script version nahi mila.")
    return save_script(project_id, data.text, "explicit_edit", parent_script_id=script_id)



@app.post("/api/projects/{project_id}/scripts/{script_id}/asset-discovery")
def api_run_asset_discovery(project_id: str, script_id: str) -> dict[str, Any]:
    return run_asset_discovery(project_id, script_id)


@app.get("/api/projects/{project_id}/asset-discovery/{run_id}")
def api_get_asset_discovery(project_id: str, run_id: str) -> dict[str, Any]:
    return get_asset_discovery_run(project_id, run_id)

@app.get("/api/projects/{project_id}/production-jobs/{job_id}")
def api_get_production_job(project_id: str, job_id: str) -> dict[str, Any]:
    return get_production_job(project_id, job_id)


@app.post("/api/projects/{project_id}/analysis")
def api_analyse(project_id: str, script_id: str = Form(...)) -> dict[str, Any]:
    return run_analysis(project_id, script_id)

@app.post("/api/projects/{project_id}/research")
def api_research(project_id: str, data: ResearchRequest) -> dict[str, Any]:
    return run_research(project_id, data.script_id)


@app.get("/api/projects/{project_id}/research/{report_id}")
def api_get_research(project_id: str, report_id: str) -> dict[str, Any]:
    return get_research_report(project_id, report_id)


@app.post("/api/projects/{project_id}/research/{report_id}/sources")
def api_add_research_source(project_id: str, report_id: str, data: ResearchSourceCreate) -> dict[str, Any]:
    return add_research_source(project_id, report_id, data)


@app.post("/api/projects/{project_id}/research/{report_id}/claims/{claim_id}/evidence")
def api_add_claim_evidence(project_id: str, report_id: str, claim_id: str, data: ResearchEvidenceCreate) -> dict[str, Any]:
    return add_claim_evidence(project_id, report_id, claim_id, data)


@app.patch("/api/projects/{project_id}/research/{report_id}/claims/{claim_id}/review")
def api_review_research_claim(project_id: str, report_id: str, claim_id: str, data: ResearchClaimReview) -> dict[str, Any]:
    return review_research_claim(project_id, report_id, claim_id, data)


@app.get("/api/projects/{project_id}/analysis/{analysis_id}")
def api_get_analysis(project_id: str, analysis_id: str) -> dict[str, Any]:
    return get_analysis(project_id, analysis_id)


@app.patch("/api/projects/{project_id}/scenes/{scene_id}")
def api_update_scene(project_id: str, scene_id: str, data: SceneUpdate) -> dict[str, Any]:
    return update_scene(project_id, scene_id, data.visual_intent)


@app.post("/api/projects/{project_id}/scenes/{scene_id}/split")
def api_split_scene(project_id: str, scene_id: str, data: SceneSplit) -> dict[str, Any]:
    return split_scene(project_id, scene_id, data.split_at)


@app.post("/api/projects/{project_id}/scenes/{scene_id}/combine-next")
def api_combine_scene(project_id: str, scene_id: str) -> dict[str, Any]:
    return combine_scene_with_next(project_id, scene_id)


@app.post("/api/projects/{project_id}/analysis/{analysis_id}/approve")
def api_approve_analysis(project_id: str, analysis_id: str) -> dict[str, Any]:
    return approve_analysis(project_id, analysis_id)


def html_escape(value: str) -> str:
    return (value.replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;").replace("'", "&#x27;"))


@app.get("/", response_class=HTMLResponse)
def home() -> str:
    with connect_db() as conn:
        projects = conn.execute("SELECT * FROM projects ORDER BY created_at DESC").fetchall()
    cards = "".join(
        f'<li><a href="/projects/{p["id"]}">{html_escape(p["title"])}</a> — {html_escape(p["language"])}</li>'
        for p in projects
    )
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Documentary Production — Phase 1</title><link rel="stylesheet" href="/static/app.css"></head>
    <body><main><h1>Documentary Production System</h1><p>Phase 1: Project shuru karein</p>
    <form method="post" action="/projects">
      <label>Project ka naam<input name="title" required maxlength="160"></label>
      <label>Script ki bhasha<input name="language" value="hi-Latn" required></label>
      <label>Video ki target length (seconds, optional)<input name="target_duration_seconds" type="number" min="1"></label>
      <button type="submit">Project banayein</button>
    </form><h2>Aapke projects</h2><ul>{cards or "<li>No projects yet.</li>"}</ul></main></body></html>"""


@app.post("/projects")
def web_create_project(
    title: str = Form(...), language: str = Form("hi-Latn"),
    target_duration_seconds: str = Form(""),
) -> RedirectResponse:
    try:
        duration = int(target_duration_seconds) if target_duration_seconds.strip() else None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Target duration seconds mein number hona chahiye.") from exc
    if duration is not None and duration <= 0:
        raise HTTPException(status_code=422, detail="Target duration zero se bada hona chahiye.")
    project = create_project(ProjectCreate(
        title=title, language=language, target_duration_seconds=duration,
    ))
    return RedirectResponse(url=f"/projects/{project['id']}", status_code=303)


@app.get("/projects/{project_id}", response_class=HTMLResponse)
def project_page(project_id: str) -> str:
    project = get_project(project_id)
    with connect_db() as conn:
        scripts = conn.execute(
            "SELECT * FROM scripts WHERE project_id = ? ORDER BY version_number DESC", (project_id,)
        ).fetchall()
        analyses = conn.execute(
            "SELECT * FROM analyses WHERE project_id = ? ORDER BY created_at DESC", (project_id,)
        ).fetchall()
        research_reports = conn.execute(
            "SELECT * FROM research_reports WHERE project_id = ? ORDER BY created_at DESC", (project_id,)
        ).fetchall()
        production_jobs = conn.execute(
            "SELECT id, status, created_at, job_json FROM production_jobs WHERE project_id = ? ORDER BY created_at DESC",
            (project_id,),
        ).fetchall()
    script_options = "".join(
        f'<option value="{s["id"]}">Version {s["version_number"]}</option>' for s in scripts
    )
    analysis_links = "".join(
        f'<li><a href="/projects/{project_id}/analysis/{a["id"]}">Analysis — {html_escape(a["status"])}</a></li>'
        for a in analyses
    )
    research_links = "".join(
        f'<li><a href="/projects/{project_id}/research/{item["id"]}">Research — {html_escape(item["status"])}</a></li>'
        for item in research_reports
    )
    production_links = "".join(
        f'<li>Job {html_escape(item["id"][:8])} — {html_escape(item["status"])} · '
        f'{json.loads(item["job_json"]).get("stages", [{}])[0].get("status", "pending")} initial validation</li>'
        for item in production_jobs
    )
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1"><title>{html_escape(project["title"])}</title>
    <link rel="stylesheet" href="/static/app.css"></head><body><main>
    <p><a href="/">← Saare projects</a></p><h1>{html_escape(project["title"])}</h1>
    <p>Language: {html_escape(project["language"])}</p>
    <h2>Documentary JSON script upload karein</h2>
    <p class="muted">System ka input aapki fixed JSON script hai. Narration beats[].text se li jayegi; baaki visual, roadmap aur source metadata production stages ko diya jayega.</p>
    <form method="post" enctype="multipart/form-data" action="/projects/{project_id}/scripts/json-upload">
    <label>JSON file<input type="file" name="file" accept=".json,application/json" required></label>
    <button type="submit">JSON script import karein</button></form>
    {"<h2>Script ko scenes mein baantein</h2><form method='post' action='/projects/" + project_id + "/analyse'><label>Script version chunein<select name='script_id'>" + script_options + "</select></label><button type='submit'>Scene plan banayein</button></form>" if scripts else ""}
    {"<h2>Research candidates dhoondein</h2><form method='post' action='/projects/" + project_id + "/research'><label>Script version chunein<select name='script_id'>" + script_options + "</select></label><button type='submit'>Fact-check candidates banayein</button></form><p class='muted'>Ye sirf likely factual claims chunta hai; facts verify nahi karta.</p>" if scripts else ""}
    <h2>Script ke versions</h2><ul>{"".join(f'<li>Version {s["version_number"]} · SHA-256 {s["content_sha256"][:12]}…</li>' for s in scripts) or "<li>No script saved yet.</li>"}</ul>
    <h2>Scene plans</h2><ul>{analysis_links or "<li>No analysis yet.</li>"}</ul><h2>Research reports</h2><ul>{research_links or "<li>No research yet.</li>"}</ul></main></body></html>"""


@app.post("/projects/{project_id}/scripts")
def web_add_script(project_id: str, text: str = Form(...)) -> RedirectResponse:
    save_script(project_id, text, "pasted_text")
    return RedirectResponse(url=f"/projects/{project_id}", status_code=303)


@app.post("/projects/{project_id}/scripts/json-upload")
async def web_upload_json_script(project_id: str, file: UploadFile = File(...)) -> RedirectResponse:
    filename = Path(file.filename or "").name
    if Path(filename).suffix.lower() != ".json":
        raise HTTPException(status_code=415, detail="Sirf documentary JSON script file supported hai.")
    raw = await file.read(MAX_SCRIPT_BYTES + 1)
    if len(raw) > MAX_SCRIPT_BYTES:
        raise HTTPException(status_code=413, detail="JSON script configured size limit se badi hai.")
    try:
        raw_json = raw.decode("utf-8")
        parsed = parse_documentary_json(raw_json)
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=422, detail="JSON file UTF-8 format mein honi chahiye.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    project = get_project(project_id)
    if project["target_duration_seconds"] is None:
        with connect_db() as conn:
            conn.execute("UPDATE projects SET target_duration_seconds = ? WHERE id = ?", (parsed.target_seconds, project_id))
    saved = save_script(project_id, parsed.narration, "documentary_json", source_payload_json=raw_json)
    create_saved_production_job(project_id, saved["id"])
    return RedirectResponse(url=f"/projects/{project_id}", status_code=303)


@app.post("/projects/{project_id}/scripts/upload")
async def web_upload_script(project_id: str, file: UploadFile = File(...)) -> RedirectResponse:
    filename = Path(file.filename or "").name
    if Path(filename).suffix.lower() not in ALLOWED_SCRIPT_SUFFIXES:
        raise HTTPException(status_code=415, detail="Abhi sirf .txt aur .md script files supported hain.")
    raw = await file.read(MAX_SCRIPT_BYTES + 1)
    if len(raw) > MAX_SCRIPT_BYTES:
        raise HTTPException(status_code=413, detail="Script configured size limit se badi hai.")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=422, detail="File UTF-8 text format mein nahi hai.") from exc
    save_script(project_id, text, f"upload:{Path(filename).suffix.lower()}")
    return RedirectResponse(url=f"/projects/{project_id}", status_code=303)


@app.post("/projects/{project_id}/analyse")
def web_analyse(project_id: str, script_id: str = Form(...)) -> RedirectResponse:
    result = run_analysis(project_id, script_id)
    return RedirectResponse(url=f"/projects/{project_id}/analysis/{result['analysis']['id']}", status_code=303)


@app.post("/projects/{project_id}/research")
def web_research(project_id: str, script_id: str = Form(...)) -> RedirectResponse:
    result = run_research(project_id, script_id)
    return RedirectResponse(url=f"/projects/{project_id}/research/{result['id']}", status_code=303)


@app.get("/projects/{project_id}/research/{report_id}", response_class=HTMLResponse)
def research_page(project_id: str, report_id: str) -> str:
    result = get_research_report(project_id, report_id)
    report = result["report"]
    claim_cards = []
    for claim in report["claims"]:
        flags = ", ".join(html_escape(flag) for flag in claim["review_flags"])
        claim_cards.append(
            f'<article class="scene"><h3>{html_escape(claim["claim_type"].title())} candidate · {html_escape(claim["status"])}</h3>'
            f'<p class="muted">Characters {claim["source_start"]}–{claim["source_end"]}</p>'
            f'<pre>{html_escape(claim["exact_text"])}</pre><p class="muted">{flags}</p></article>'
        )
    cards = "".join(claim_cards) or "<p>Koi candidate claim detect nahi hua. Iska matlab ye nahi ki script mein facts nahi hain; manual review karein.</p>"
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1"><title>Research candidates</title>
    <link rel="stylesheet" href="/static/app.css"></head><body><main>
    <p><a href="/projects/{project_id}">← Project</a></p><h1>Fact-check candidates</h1>
    <p>Status: {html_escape(result["status"])} · Extractor: {html_escape(report["researcher_id"])}</p>
    <p>Important: Ye automated keyword-based candidates hain, verified facts nahi. Har claim ko authoritative sources se check karna hoga. Abhi koi web research nahi hui.</p>
    {cards}</main></body></html>"""


@app.get("/projects/{project_id}/analysis/{analysis_id}", response_class=HTMLResponse)
def analysis_page(project_id: str, analysis_id: str) -> str:
    result = get_analysis(project_id, analysis_id)
    script_row = None
    with connect_db() as conn:
        script_row = conn.execute(
            "SELECT s.original_text FROM scripts s JOIN analyses a ON a.script_id = s.id WHERE a.id = ?",
            (analysis_id,),
        ).fetchone()
    source_text = script_row["original_text"] if script_row else ""
    card_parts = []
    for index, scene in enumerate(result["scenes"]):
        review_flags = json.loads(scene.get("review_flags_json", "[]"))
        flags_html = ", ".join(html_escape(flag) for flag in review_flags) or "No review flags"
        card = (
            f'<article class="scene"><h3>Scene {scene["order_index"]}</h3>'
            f'<p class="muted">Visual type: <strong>{html_escape(scene["visual_type"])}</strong> · '
            f'Characters {scene["source_start"]}–{scene["source_end"]} · {scene["duration_seconds"] or 0}s estimated</p>'
            f'<p class="muted">Review flags: {flags_html}</p>'
            f'<pre>{html_escape(scene["narration_excerpt"])}</pre>'
        )
        if result["analysis"]["status"] == "needs_review":
            card += (
                f'<form method="post" action="/projects/{project_id}/scenes/{scene["id"]}/visual">'
                f'<label>Scene ka visual idea<textarea name="visual_intent" rows="2" required>{html_escape(scene["visual_intent"])}</textarea></label>'
                f'<button type="submit">Visual idea save karein</button></form>'
            )
            suggested = suggest_split_at(source_text, scene["source_start"], scene["source_end"])
            if suggested is not None:
                card += (
                    f'<form method="post" action="/projects/{project_id}/scenes/{scene["id"]}/split">'
                    f'<label>Split point (suggested)<input type="number" name="split_at" '
                    f'min="{scene["source_start"] + 1}" max="{scene["source_end"] - 1}" value="{suggested}" required></label>'
                    f'<button type="submit">Scene ko do hisson mein baantein</button></form>'
                )
            if index < len(result["scenes"]) - 1:
                card += (
                    f'<form method="post" action="/projects/{project_id}/scenes/{scene["id"]}/combine-next">'
                    f'<button type="submit">Agli scene se jodein</button></form>'
                )
        else:
            card += f'<p>{html_escape(scene["visual_intent"])}</p>'
        card_parts.append(card + '</article>')
    scene_cards = "".join(card_parts)
    action = ""
    if result["analysis"]["status"] == "needs_review":
        action = f'<form method="post" action="/projects/{project_id}/analysis/{analysis_id}/approve"><button type="submit">Scene plan approve karein</button></form>'
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1"><title>Scene plan</title>
    <link rel="stylesheet" href="/static/app.css"></head><body><main>
    <p><a href="/projects/{project_id}">← Project</a></p><h1>Scene plan — review ke liye</h1>
    <p>Status: {html_escape(result["analysis"]["status"])} · Planner: {html_escape(result["analysis"]["planner_id"])} v{html_escape(result["analysis"]["planner_version"])}</p>
    <p>Sentence-level visual suggestions use offline keyword cues, not AI semantic understanding. Review every visual. Narration is copied exactly; durations are estimates.</p>
    {scene_cards}{action}</main></body></html>"""


@app.post("/projects/{project_id}/scenes/{scene_id}/visual")
def web_update_scene_visual(
    project_id: str, scene_id: str, visual_intent: str = Form(...)
) -> RedirectResponse:
    update_scene(project_id, scene_id, visual_intent)
    with connect_db() as conn:
        row = conn.execute(
            "SELECT analysis_id FROM scenes WHERE id = ?", (scene_id,)
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Scene nahi mila.")
    return RedirectResponse(
        url=f"/projects/{project_id}/analysis/{row['analysis_id']}", status_code=303
    )


@app.post("/projects/{project_id}/scenes/{scene_id}/split")
def web_split_scene(project_id: str, scene_id: str, split_at: int = Form(...)) -> RedirectResponse:
    result = split_scene(project_id, scene_id, split_at)
    return RedirectResponse(
        url=f"/projects/{project_id}/analysis/{result['analysis']['id']}", status_code=303
    )


@app.post("/projects/{project_id}/scenes/{scene_id}/combine-next")
def web_combine_scene(project_id: str, scene_id: str) -> RedirectResponse:
    result = combine_scene_with_next(project_id, scene_id)
    return RedirectResponse(
        url=f"/projects/{project_id}/analysis/{result['analysis']['id']}", status_code=303
    )


@app.post("/projects/{project_id}/analysis/{analysis_id}/approve")
def web_approve(project_id: str, analysis_id: str) -> RedirectResponse:
    approve_analysis(project_id, analysis_id)
    return RedirectResponse(url=f"/projects/{project_id}/analysis/{analysis_id}", status_code=303)
