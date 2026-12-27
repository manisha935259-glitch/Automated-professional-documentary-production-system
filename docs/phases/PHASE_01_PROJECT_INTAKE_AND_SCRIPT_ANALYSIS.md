# Phase 1 — Project Intake and Script Analysis

**Status:** Detailed design draft v1.0  
**Parent document:** `docs/MASTER_BLUEPRINT.md`  
**Phase boundary:** This phase accepts a documentary project and its final narration, preserves the source, and produces an editable analysis/scene-plan draft. It does not produce the finished video.

---

## 1. Purpose

Give the operator one simple starting point: create a project, provide the final script, set a few project preferences, and receive a structured scene plan that can be reviewed and approved.

The system should handle technical complexity internally. The operator should not need to understand JSON, APIs, databases, or rendering tools.

## 2. Core operating rules

1. **The supplied narration is authoritative.** Never silently rewrite, paraphrase, correct, reorder, translate, shorten, or expand it.
2. **Keep an immutable original.** Store the exact imported text and a content hash. Edits made later belong to a separate working version.
3. **Analysis is a proposal.** Scene boundaries, timings, visual ideas and extracted claims are suggestions until approved.
4. **Do not invent missing information.** Unknown values remain unknown and are shown as warnings or questions.
5. **Keep traceability.** Every scene and extracted item must point back to the relevant source-script passage.
6. **Make it understandable.** Show plain-language explanations, not raw technical errors.
7. **No external action without approval.** This phase must not download assets, spend API credits, publish content, or start rendering.

## 3. Operator workflow

### Step 1 — Create a project

The operator enters a project title. The system creates a unique project ID and records the creation time.

### Step 2 — Add the final script

Accept:
- Pasted plain text.
- A supported text document upload.
- A structured script file, if a supported importer is available.

The system displays the imported text for confirmation. It must not silently discard headings, punctuation, paragraph breaks or special characters.

### Step 3 — Set essential project preferences

Keep the first screen short. Required:
- Project title.
- Script/narration language.

Optional, with sensible defaults:
- Target duration.
- Aspect ratio.
- Intended frame rate.
- Output quality target.
- Narration audio file (may be added later).

Do not ask for settings that belong to later phases, such as codecs, bitrate, storage provider, or Blender render samples.

### Step 4 — Analyse the script

The analysis engine:
- Detects paragraphs and likely narration beats.
- Proposes scene boundaries.
- Extracts named entities, places, dates, numbers, measurements and factual claims.
- Detects visual cues and suggests visual categories.
- Estimates reading duration only when actual narration audio is unavailable.
- Flags ambiguous wording, unsupported claims and uncertain interpretation.

### Step 5 — Review and approve

Show the script and scene plan side by side. The operator can:
- Accept or change scene boundaries.
- Combine or split proposed scenes.
- Correct extracted labels.
- Mark a visual suggestion as accepted, rejected or needs research.
- Add or replace narration text only through an explicit edit action that creates a new script version.

Approval applies to a specific scene-plan version. Any later change to the script invalidates approval for the affected analysis and requires re-analysis.

## 4. Inputs

| Input | Required? | Notes |
|---|---|---|
| Project title | Yes | Human-readable name |
| Final script text | Yes | Exact original preserved |
| Script language | Yes | Explicit selection or clearly labelled detection proposal |
| Target duration | No | Used as a planning target, not a promise |
| Aspect ratio | No | Default may be 16:9, but remains editable |
| Frame rate | No | A project preference; final export settings are decided later |
| Narration audio | No | If supplied, duration and timing can be measured from it |
| Additional notes | No | Editorial instructions, must-include visuals, exclusions |

The system must validate file type, file size, encoding and empty input before accepting a script. Limits should be configurable rather than hard-coded into the interface.

## 5. Outputs

A successful Phase 1 run produces:

1. **Project record** — project ID, title, language, settings and status.
2. **Original script record** — exact source text, import metadata, version and content hash.
3. **Analysis report** — paragraphs/beats, detected entities, claims, dates/numbers and warnings.
4. **Draft scene plan** — ordered scenes linked to exact script ranges.
5. **Review state** — draft, needs review, approved, or blocked.
6. **Audit trail** — who/what changed a working version and when.

No footage, 3D model, final audio mix or video file is produced in this phase.

## 6. Scene planning rules

- Preserve the script's original order.
- Every narration passage must be accounted for exactly once in the proposed scene plan; do not silently omit or duplicate text.
- Scene boundaries should follow changes in idea, location, time, evidence, or visual purpose—not arbitrary equal-sized chunks.
- A scene may contain multiple shots later. Phase 1 proposes scenes, not detailed edit cuts.
- A scene may have more than one visual option.
- Visual suggestions must be labelled as suggestions, not confirmed available assets.
- A visual that requires factual research must be marked `needs_research`.
- Do not create a 3D task merely because a topic is scientific. 3D is only a possible visual treatment.
- Scene duration is provisional. If audio exists, use measured narration timing; otherwise estimate from word count and a configurable speaking-rate assumption, and label it as an estimate.
- Pauses, music, sound effects and transitions are not reliably inferred from text alone.

## 7. Draft data model

This is a logical contract, not a final database schema. Implementation may use relational tables or another suitable storage design, but the meaning of the fields must remain stable.

```json
{
  "contract_version": "1.0",
  "project": {
    "project_id": "generated-id",
    "title": "Example documentary",
    "language": "hi-Latn",
    "target_duration_seconds": null,
    "aspect_ratio": "16:9",
    "frame_rate": null,
    "status": "analysis_draft"
  },
  "script": {
    "script_id": "generated-id",
    "version": 1,
    "original_text": "Exact imported narration...",
    "content_hash": "generated-hash",
    "is_original_immutable": true
  },
  "analysis": {
    "analysis_id": "generated-id",
    "status": "needs_review",
    "language_detection": {
      "value": "hi-Latn",
      "confidence": null,
      "was_user_confirmed": true
    },
    "warnings": []
  },
  "scenes": [
    {
      "scene_id": "scene-001",
      "order": 1,
      "script_excerpt": "Exact excerpt from the source script.",
      "source_start": 0,
      "source_end": 44,
      "duration_seconds": null,
      "duration_type": "unestimated",
      "narration_text_changed": false,
      "visual_intent": "Introduce the central subject",
      "visual_options": [
        {
          "type": "real_footage",
          "description": "Possible establishing visual",
          "status": "suggested",
          "research_required": false
        }
      ],
      "entities": [],
      "claims": [],
      "review_flags": []
    }
  ]
}
```

**Important:** `source_start` and `source_end` must use a documented indexing convention (preferably character offsets into the immutable original text). The implementation must define whether the end offset is exclusive and test it. The excerpt is a convenience display field; offsets and source version provide traceability.

## 8. Claim and entity extraction

The analyser may identify:
- People, organisations, spacecraft, instruments and other named entities.
- Locations and geographic names.
- Dates, years, quantities, distances and units.
- Statements that appear to assert factual information.
- Questions, hypotheses, comparisons and opinions.

Extraction is not verification. A detected claim must initially be labelled `unverified` or `not_checked`. Phase 3 research will handle source verification.

Each extracted item should retain:
- Exact text span from the script.
- Normalised label, if one can be proposed safely.
- Extraction confidence or uncertainty.
- Review status.

Do not silently normalise or alter the narration when extracting a number, name or unit.

## 9. Timing estimation

Priority order:
1. If narration audio is supplied, measure its duration and, where feasible, align speech segments to the script.
2. If no audio is supplied, estimate from word count and a configurable speaking-rate assumption.
3. If language segmentation or word counting is unreliable, mark the estimate as low confidence.

The report must show whether a duration is measured or estimated. A target video duration must never cause the system to rewrite narration or force scenes into misleading timings. If the script is too long or short for the target, show the difference and let the operator decide.

## 10. Review states

| State | Meaning |
|---|---|
| `draft` | Imported, not yet analysed |
| `analysis_running` | Analysis is in progress |
| `needs_review` | Analysis completed; operator review required |
| `approved` | Operator approved this exact plan version |
| `failed` | Analysis could not complete |
| `stale` | Source script changed after this analysis |

Warnings should be separate from failures. A low-confidence language guess is a warning, not necessarily a reason to fail the entire project.

## 11. Error handling

Every error must include a stable code and a plain-language message. Initial cases:

| Code | Situation | Operator-facing message |
|---|---|---|
| `SCRIPT_EMPTY` | No usable text | “Script khaali hai. Text paste ya file upload karein.” |
| `SCRIPT_FORMAT_UNSUPPORTED` | Unsupported file | “Ye file format abhi support nahi hota.” |
| `SCRIPT_ENCODING_ERROR` | Text cannot be decoded | “File ka text sahi tarah read nahi ho paya.” |
| `SCRIPT_TOO_LARGE` | Configured limit exceeded | “Script abhi allowed limit se badi hai.” |
| `ANALYSIS_FAILED` | Analysis service failed | “Script save hai, lekin analysis complete nahi hua. Dobara try karein.” |
| `ANALYSIS_PARTIAL` | Some extraction steps unavailable | “Basic scene plan bana hai; kuch details review karni hongi.” |
| `SOURCE_RANGE_INVALID` | Scene points outside source | “Scene ka script reference match nahi kar raha.” |
| `APPROVAL_STALE` | Script changed after approval | “Script badli hai, isliye scene plan dobara approve karna hoga.” |

Never discard the saved original script because analysis failed. A retry must not create duplicate projects or corrupt the original version.

## 12. User interface requirements

The first version should have only three main screens:

1. **New Project:** title, script input/upload, language and optional basic settings.
2. **Analysis Review:** original script, proposed scene list, visual intent, timing labels and warnings.
3. **Project Summary:** current version, approval status, last analysis result and next available action.

Use everyday labels. For example, show “Scene ka idea” rather than “Visual intent” in the operator interface. Advanced technical details can be placed behind an optional details panel.

## 13. Phase boundaries and hand-off

### Phase 1 owns
- Project creation and basic settings.
- Script import and immutable source preservation.
- Script version tracking.
- Analysis and draft scene-plan generation.
- Operator review and approval.
- Stable IDs and source references.

### Phase 1 does not own
- Factual source research or final fact-checking (Phase 3).
- Asset search, downloads or licence approval (Phase 4 and later).
- Art-direction production documents.
- Blender, maps, charts, motion graphics or footage rendering.
- Audio generation, video assembly, final rendering or publishing.

### Handoff to the next phase

Phase 1 provides an approved, versioned scene plan and the exact script version it references. Later phases must reject or request re-approval if the source version does not match.

## 14. Acceptance tests

Phase 1 is not complete until all of the following pass:

1. A user can create a project with a title and language.
2. Plain text can be imported without changing its characters or paragraph order.
3. The original script remains retrievable after analysis failure.
4. A content hash is stored and can detect an altered source.
5. The analyser proposes scenes in the same order as the narration.
6. Every source-script character is accounted for by the scene ranges according to the documented range convention, with no unintended gaps or overlaps.
7. Every scene can be traced to the exact script version and source range.
8. The operator can split, combine and reorder proposed scenes without modifying the original script.
9. Any deliberate narration edit creates a new version and preserves the prior version.
10. Timing is clearly labelled measured or estimated.
11. Extracted claims are not presented as verified facts.
12. The operator can approve a scene-plan version.
13. Changing the source script marks the previous analysis/approval as stale.
14. Errors are shown in plain language and do not erase project data.
15. No asset download, paid API action, render or publication occurs during Phase 1.

## 15. Implementation order

Build in small, testable steps:

1. Project creation and project settings.
2. Script import, preview and immutable storage.
3. Script versioning and content hash.
4. Basic paragraph/beat segmentation.
5. Draft scene-plan structure and source references.
6. Entity, number and claim extraction.
7. Timing estimates and uncertainty labels.
8. Review/edit/approval interface.
9. Error handling, audit trail and acceptance tests.

Do not add complex AI agents or multiple providers at the beginning. First make import, preservation, traceability and a basic scene plan reliable.

## 16. Open decisions before coding

These can be decided when implementation begins; do not block the design by asking the operator many technical questions now:

- Which text-document formats should the first importer support beyond plain text?
- Should the first interface be a local web app or a hosted web app?
- Which analysis provider/model, if any, will be used, subject to cost and privacy controls?
- What configurable maximum script size is appropriate for the first prototype?
- Which default speaking-rate range should be used for provisional timing, and should it vary by language?

**Phase 1 completion definition:** A non-technical user can import a final script, see a traceable draft scene plan, review and approve it, and trust that the narration has not been silently changed.
