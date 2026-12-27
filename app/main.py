from __future__ import annotations

import hashlib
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

APP_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("DOCUMENTARY_DATA_DIR", APP_DIR.parent / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "documentary_phase1.sqlite3"
MAX_SCRIPT_BYTES = int(os.environ.get("MAX_SCRIPT_BYTES", str(2 * 1024 * 1024)))

app = FastAPI(title="Documentary Production System — Phase 1", version="0.1.0")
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
                UNIQUE(project_id, version_number)
            );
            CREATE TABLE IF NOT EXISTS analyses (
                id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                script_id TEXT NOT NULL REFERENCES scripts(id),
                status TEXT NOT NULL,
                warnings_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL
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
                visual_intent TEXT NOT NULL DEFAULT 'Visual idea needs review',
                UNIQUE(analysis_id, order_index)
            );
            """
        )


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


def create_project(data: ProjectCreate) -> dict[str, Any]:
    title = data.title.strip()
    language = data.language.strip()
    if not title or not language:
        raise HTTPException(status_code=422, detail="Project title aur language zaroori hain.")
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


def save_script(project_id: str, text: str, source_kind: str) -> dict[str, Any]:
    get_project(project_id)
    if not text.strip():
        raise HTTPException(status_code=422, detail="Script khaali hai.")
    encoded = text.encode("utf-8")
    if len(encoded) > MAX_SCRIPT_BYTES:
        raise HTTPException(status_code=413, detail="Script configured size limit se badi hai.")
    script_id = str(uuid.uuid4())
    digest = hashlib.sha256(encoded).hexdigest()
    with connect_db() as conn:
        latest = conn.execute(
            "SELECT version_number, id FROM scripts WHERE project_id = ? ORDER BY version_number DESC LIMIT 1",
            (project_id,),
        ).fetchone()
        version = 1 if latest is None else int(latest["version_number"]) + 1
        parent_id = None if latest is None else latest["id"]
        conn.execute(
            """INSERT INTO scripts
            (id, project_id, version_number, original_text, content_sha256, source_kind, created_at, parent_version_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (script_id, project_id, version, text, digest, source_kind, now_iso(), parent_id),
        )
    return {
        "id": script_id,
        "project_id": project_id,
        "version_number": version,
        "original_text": text,
        "content_sha256": digest,
        "source_kind": source_kind,
    }


def paragraph_ranges(text: str) -> list[tuple[int, int]]:
    """Return paragraph content ranges; separators are attached to the preceding range.

    Ranges use Python Unicode code-point offsets, start inclusive/end exclusive.
    Leading whitespace is included in the first range. All source characters are
    assigned to exactly one scene range.
    """
    if not text:
        return []
    boundaries = [m.start() for m in re.finditer(r"\n[ \t]*\n+", text)]
    ranges: list[tuple[int, int]] = []
    start = 0
    for boundary in boundaries:
        end = boundary
        # Keep paragraph separators with the paragraph before them.
        sep = re.match(r"\n[ \t]*\n+", text[boundary:])
        if sep:
            end = boundary + sep.end()
        if text[start:end].strip():
            ranges.append((start, end))
        else:
            # Preserve otherwise-empty leading separators by attaching them forward.
            if ranges:
                old_start, _ = ranges[-1]
                ranges[-1] = (old_start, end)
            else:
                start = end
                continue
        start = end
    if start < len(text):
        if ranges:
            # Trailing text is a new paragraph unless it is only whitespace.
            if text[start:].strip():
                ranges.append((start, len(text)))
            else:
                old_start, _ = ranges[-1]
                ranges[-1] = (old_start, len(text))
        elif text[start:].strip():
            ranges.append((start, len(text)))
    if not ranges and text:
        ranges = [(0, len(text))]
    # Ensure complete coverage; a conservative single-scene fallback is safer
    # than losing whitespace or source text due to an unusual paragraph pattern.
    cursor = 0
    for a, b in ranges:
        if a != cursor or b < a:
            return [(0, len(text))]
        cursor = b
    if cursor != len(text):
        return [(0, len(text))]
    return ranges


def run_analysis(project_id: str, script_id: str) -> dict[str, Any]:
    get_project(project_id)
    with connect_db() as conn:
        script = conn.execute(
            "SELECT * FROM scripts WHERE id = ? AND project_id = ?", (script_id, project_id)
        ).fetchone()
    if script is None:
        raise HTTPException(status_code=404, detail="Script version nahi mila.")
    text = script["original_text"]
    analysis_id = str(uuid.uuid4())
    ranges = paragraph_ranges(text)
    with connect_db() as conn:
        conn.execute(
            "INSERT INTO analyses (id, project_id, script_id, status, created_at) VALUES (?, ?, ?, ?, ?)",
            (analysis_id, project_id, script_id, "needs_review", now_iso()),
        )
        for index, (start, end) in enumerate(ranges, start=1):
            excerpt = text[start:end]
            conn.execute(
                """INSERT INTO scenes
                (id, analysis_id, order_index, source_start, source_end, narration_excerpt, duration_type, visual_intent)
                VALUES (?, ?, ?, ?, ?, ?, 'unestimated', ?)""",
                (
                    str(uuid.uuid4()), analysis_id, index, start, end, excerpt,
                    "Paragraph-based scene suggestion; visual treatment needs review",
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


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "phase": "phase-1-intake"}


@app.post("/api/projects")
def api_create_project(data: ProjectCreate) -> dict[str, Any]:
    return create_project(data)


@app.get("/api/projects")
def api_list_projects() -> list[dict[str, Any]]:
    with connect_db() as conn:
        rows = conn.execute("SELECT * FROM projects ORDER BY created_at DESC").fetchall()
    return [dict(row) for row in rows]


@app.get("/api/projects/{project_id}")
def api_get_project(project_id: str) -> dict[str, Any]:
    project = get_project(project_id)
    with connect_db() as conn:
        scripts = conn.execute(
            "SELECT id, version_number, content_sha256, source_kind, created_at FROM scripts WHERE project_id = ? ORDER BY version_number",
            (project_id,),
        ).fetchall()
    project["scripts"] = [dict(row) for row in scripts]
    return project


@app.post("/api/projects/{project_id}/scripts")
def api_add_script(project_id: str, data: ScriptCreate) -> dict[str, Any]:
    return save_script(project_id, data.text, data.source_kind)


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


@app.post("/api/projects/{project_id}/analysis")
def api_analyse(project_id: str, script_id: str = Form(...)) -> dict[str, Any]:
    return run_analysis(project_id, script_id)


@app.get("/api/projects/{project_id}/analysis/{analysis_id}")
def api_get_analysis(project_id: str, analysis_id: str) -> dict[str, Any]:
    return get_analysis(project_id, analysis_id)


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
    <body><main><h1>Documentary Production System</h1><p>Phase 1: Project Intake</p>
    <form method="post" action="/projects">
      <label>Project title<input name="title" required maxlength="160"></label>
      <label>Script language<input name="language" value="hi-Latn" required></label>
      <label>Target duration in seconds (optional)<input name="target_duration_seconds" type="number" min="1"></label>
      <button type="submit">Create project</button>
    </form><h2>Your projects</h2><ul>{cards or "<li>No projects yet.</li>"}</ul></main></body></html>"""


def html_escape(value: str) -> str:
    return (value.replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;").replace("'", "&#x27;"))


@app.post("/projects")
def web_create_project(
    title: str = Form(...),
    language: str = Form("hi-Latn"),
    target_duration_seconds: int | None = Form(None),
) -> RedirectResponse:
    project = create_project(ProjectCreate(
        title=title,
        language=language,
        target_duration_seconds=target_duration_seconds,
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
    script_options = "".join(
        f'<option value="{s["id"]}">Version {s["version_number"]}</option>' for s in scripts
    )
    analysis_links = "".join(
        f'<li><a href="/projects/{project_id}/analysis/{a["id"]}">Analysis — {a["status"]}</a></li>'
        for a in analyses
    )
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1"><title>{html_escape(project["title"])}</title>
    <link rel="stylesheet" href="/static/app.css"></head><body><main>
    <p><a href="/">← All projects</a></p><h1>{html_escape(project["title"])}</h1>
    <p>Language: {html_escape(project["language"])}</p>
    <h2>Add final script</h2><form method="post" action="/projects/{project_id}/scripts">
    <label>Paste script<textarea name="text" rows="14" required></textarea></label>
    <button type="submit">Save original script</button></form>
    {"<h2>Run scene analysis</h2><form method='post' action='/projects/" + project_id + "/analyse'><label>Choose script version<select name='script_id'>" + script_options + "</select></label><button type='submit'>Create scene plan</button></form>" if scripts else ""}
    <h2>Script versions</h2><ul>{"".join(f'<li>Version {s["version_number"]} · SHA-256 {s["content_sha256"][:12]}…</li>' for s in scripts) or "<li>No script saved yet.</li>"}</ul>
    <h2>Analyses</h2><ul>{analysis_links or "<li>No analysis yet.</li>"}</ul></main></body></html>"""


@app.post("/projects/{project_id}/scripts")
def web_add_script(project_id: str, text: str = Form(...)) -> RedirectResponse:
    save_script(project_id, text, "pasted_text")
    return RedirectResponse(url=f"/projects/{project_id}", status_code=303)


@app.post("/projects/{project_id}/analyse")
def web_analyse(project_id: str, script_id: str = Form(...)) -> RedirectResponse:
    result = run_analysis(project_id, script_id)
    return RedirectResponse(url=f"/projects/{project_id}/analysis/{result['analysis']['id']}", status_code=303)


@app.get("/projects/{project_id}/analysis/{analysis_id}", response_class=HTMLResponse)
def analysis_page(project_id: str, analysis_id: str) -> str:
    result = get_analysis(project_id, analysis_id)
    scene_cards = "".join(
        f'<article class="scene"><h3>Scene {s["order_index"]}</h3><p class="muted">Characters {s["source_start"]}–{s["source_end"]}</p><pre>{html_escape(s["narration_excerpt"])}</pre><p>{html_escape(s["visual_intent"])}</p></article>'
        for s in result["scenes"]
    )
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1"><title>Scene plan</title>
    <link rel="stylesheet" href="/static/app.css"></head><body><main>
    <p><a href="/projects/{project_id}">← Project</a></p><h1>Draft scene plan</h1>
    <p>Status: {html_escape(result["analysis"]["status"])}</p>
    <p>This is a paragraph-based draft. Narration excerpts are copied directly from the saved script.</p>
    {scene_cards}</main></body></html>"""
