# Automated Professional Documentary Production System

A staged system for producing professional faceless documentaries from a user-supplied final narration. The user's narration remains the source of truth and is never silently rewritten.

## Current status

- Master architecture: `docs/MASTER_BLUEPRINT.md`
- Phase 1 behavior: `docs/phases/PHASE_01_PROJECT_INTAKE_AND_SCRIPT_ANALYSIS.md`
- Phase 1 technical contract: `docs/phases/PHASE_01_TECHNICAL_DESIGN.md`
- Simple operator guide: `docs/phases/PHASE_01_USER_GUIDE.md`
- Active implementation branch: `feature/phase-1-mvp`
- Pull request: [#1 — Phase 1 intake MVP](https://github.com/manisha935259-glitch/Automated-professional-documentary-production-system/pull/1)

## Phase 1 prototype features

- Create and list documentary projects.
- Paste a final narration or upload a UTF-8 `.txt` / `.md` script.
- Preserve exact script text and create a SHA-256 fingerprint.
- Keep later script edits as new versions; old versions remain intact.
- Generate a draft scene plan from paragraph boundaries.
- Preserve exact source ranges and all original characters.
- Estimate scene reading time using a configurable words-per-minute assumption. Estimates are not measured narration timing.
- Edit each scene's visual idea and approve the current plan.
- Mark older analyses stale when a new script version is created.
- Run the app locally with SQLite.

## Run locally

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

## Run tests

```bash
pytest -q
```

GitHub Actions is configured to run the test suite on branch pushes and pull requests.

## Current limits

- The first segmentation is paragraph-based; it does not yet understand documentary story structure semantically.
- No AI provider is connected. No AI analysis is claimed.
- Claim verification, source research, asset search/licensing, 3D, maps, motion graphics, audio production and video rendering belong to later phases.
- Scene split/combine and full approval audit UI remain future Phase 1 work.
