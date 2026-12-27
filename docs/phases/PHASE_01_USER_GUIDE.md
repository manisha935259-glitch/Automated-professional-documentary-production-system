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

The current baseline makes one draft scene per paragraph. It also:
- Keeps every original character in the ordered scene ranges.
- Shows the original narration excerpt for each scene.
- Estimates reading time using the configured words-per-minute assumption.
- Lets you edit a scene's visual idea.
- Suggests a split point and allows you to combine a scene with the next scene.

A split must be between words. The suggested split point is only a starting point; check that the resulting two scenes make editorial sense.

## Approve a plan

Read the scene excerpts and review the visual ideas. When the plan is ready, choose **Scene plan approve karein**.

An approved plan is locked against scene edits. If you create a new narration version, the older plan becomes stale and must be analysed again.

## Where project data is stored

By default, the local database is stored in the `data/` folder. This folder is excluded from Git so private scripts and project data are not committed to the repository.

Do not expose this early prototype directly to the public internet. Authentication, user accounts, backups and production deployment are later engineering tasks.

## Demo narration

An original Roman Hinglish Hubble Telescope sample is included at:

`examples/demo_script_hubble_hi_latn.txt`

Use it to test the first workflow without needing to prepare a script yourself.
