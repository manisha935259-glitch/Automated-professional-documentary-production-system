# Phase 1 — Simple User Guide

This guide is for the person operating the documentary system, not for a software developer.

## What this first version does

It creates a documentary project, stores your final narration without silently changing it, divides the narration into a draft scene plan, suggests provisional scene timings, and lets you review the visual idea for each scene.

This version does **not** research facts, download footage, generate 3D models, create a finished video, or rewrite the narration.

## Start the application

A developer must first install Python 3.12 or newer and the project dependencies. Then start the app with:

```bash
uvicorn app.main:app --reload
```

Open the local address shown in the terminal (normally `http://127.0.0.1:8000`) in a browser.

## Create a documentary project

1. Enter a project name.
2. Keep the language as `hi-Latn` for Roman Hinglish, or select the language tag used by the narration.
3. Optionally enter the target duration in seconds.
4. Select **Project banayein**.

## Add your final narration

You can either paste the complete narration or upload a UTF-8 `.txt` / `.md` file.

The imported text is saved exactly as supplied. The app records a SHA-256 fingerprint so the stored version can be checked for accidental changes.

If you deliberately change the narration later, save it as a new version. The previous version remains available. Existing scene plans are marked stale because they refer to the earlier script.

## Review the scene plan

Choose a saved script version and create a scene plan.

The current default planner makes sentence-level draft scenes and uses English/Hindi keyword cues to suggest a visual category. It may suggest footage, 3D, diagrams, maps, charts, or archive material. These are provisional suggestions, not verified decisions. It also:
- Keeps every original character in the ordered scene ranges.
- Shows the original narration excerpt for each scene.
- Estimates reading time using the configured words-per-minute assumption.
- Shows the suggested visual category and why a human review is required.
- Preserves exact source text even when sentence boundaries include line breaks.
- Lets you edit a scene's visual idea.
- Suggests a split point and allows you to combine a scene with the next scene.

A split must be between words. The suggested split point is only a starting point; check that the resulting two scenes make editorial sense.

## Approve a plan

Read the scene excerpts and review the visual category, visual idea, and review flags. The offline planner uses simple keyword rules; it does not understand the full scientific context. Verify dates, numbers, scientific claims, and visual accuracy independently. When the plan is ready, choose **Scene plan approve karein**.

An approved plan is locked against scene edits. If you create a new narration version, the older plan becomes stale and must be analysed again.

## Optional AI scene planning

An OpenAI-compatible provider adapter is included but remains inactive until configured. A developer/operator can copy .env.example to a private .env file and set SCENE_PLANNER_API_KEY and SCENE_PLANNER_MODEL. The API key must never be pasted into source code or committed to Git. The original narration is sent to the configured provider, so check its privacy/data-handling terms first. If credentials are missing or the provider is unavailable, the offline planner is used. A remote response that fails source validation is rejected rather than silently repaired.

## Where project data is stored

By default, the local database is stored in the `data/` folder. This folder is excluded from Git so private scripts and project data are not committed to the repository.

Do not expose this early prototype directly to the public internet. Authentication, user accounts, backups and production deployment are later engineering tasks.

## Demo narration

An original Roman Hinglish Hubble Telescope sample is included at:

`examples/demo_script_hubble_hi_latn.txt`

Use it to test the first workflow without needing to prepare a script yourself.
