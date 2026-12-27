# Automated Professional Documentary Production System

A staged system for turning a user-supplied documentary script into a professional faceless documentary. The user's narration remains the source of truth and is never silently rewritten.

## Current status

- Master architecture: `docs/MASTER_BLUEPRINT.md`
- Phase 1 behavior: `docs/phases/PHASE_01_PROJECT_INTAKE_AND_SCRIPT_ANALYSIS.md`
- Phase 1 technical contract: `docs/phases/PHASE_01_TECHNICAL_DESIGN.md`
- Phase 1 prototype branch: `feature/phase-1-mvp`
- Prototype includes project creation, script storage with SHA-256 fingerprint, and paragraph-based draft scene planning.

## Run the Phase 1 prototype

Requires Python 3.12 or newer.

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

pip install -e ".[dev]"
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000 in your browser.

The app stores its local SQLite database under `data/` by default. Do not expose this prototype to the public internet. Local project data and scripts are ignored by Git.

## Current prototype limits

- Script input is pasted as text; document-file import is not implemented yet.
- Scene planning is deterministic and paragraph-based, not AI-powered.
- Visual ideas are placeholders for human review.
- Timing, claim verification, asset search, 3D, audio and video rendering are not implemented in Phase 1 yet.
