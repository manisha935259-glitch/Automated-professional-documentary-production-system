"""Beat-level timeline assembly from the original JSON, prepared previews and WAVs.

This creates a deterministic editorial timeline manifest. It does not render video,
clear asset rights, invent missing visuals, or modify narration.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

from app.narration_audio import inspect_wav
from app.editorial_shot_planner import plan_editorial_shot
from app.script_json import parse_documentary_json


class SceneAssemblyError(RuntimeError):
    """Raised when timeline inputs are missing, stale or inconsistent."""


def _read_json(path: str | Path, label: str) -> dict[str, Any]:
    file_path = Path(path)
    if not file_path.is_file():
        raise SceneAssemblyError(f"{label} manifest nahi mila: {file_path}")
    try:
        payload = json.loads(file_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SceneAssemblyError(f"{label} manifest valid JSON nahi hai.") from exc
    if not isinstance(payload, dict):
        raise SceneAssemblyError(f"{label} manifest object hona chahiye.")
    return payload


def _safe_child_path(path_value: Any, allowed_root: Path, label: str) -> Path:
    if not isinstance(path_value, str) or not path_value.strip():
        raise SceneAssemblyError(f"{label} path missing hai.")
    candidate = Path(path_value).resolve()
    root = allowed_root.resolve()
    if not candidate.is_relative_to(root):
        raise SceneAssemblyError(f"{label} path approved storage folder ke bahar hai.")
    if not candidate.is_file():
        raise SceneAssemblyError(f"{label} file nahi mili: {candidate}")
    return candidate


def _tokens(value: str) -> set[str]:
    return {
        token.casefold()
        for token in re.findall(r"[A-Za-z0-9]+|[\\u0900-\\u097F]+", value)
        if len(token) > 2
    }


def _phrase_values(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value.strip()] if value.strip() else []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    return []


def _beat_visual_terms(beat: dict[str, Any]) -> dict[str, list[str]]:
    visual = beat.get("visual", {})
    show = beat.get("show", {})
    visual = visual if isinstance(visual, dict) else {}
    show = show if isinstance(show, dict) else {}
    return {
        "required": _phrase_values(visual.get("must", [])),
        "title": _phrase_values(visual.get("title_must", [])),
        "keywords": _phrase_values(visual.get("keywords", [])),
        "scene": _phrase_values(show.get("scene", "")),
        "avoid": _phrase_values(visual.get("avoid", [])),
    }


def _asset_text(asset: dict[str, Any]) -> tuple[str, str]:
    return (
        str(asset.get("title", "")).casefold(),
        str(asset.get("description", "")).casefold(),
    )


def _select_asset(
    beat: dict[str, Any],
    assets: list[dict[str, Any]],
    used_ids: set[str],
) -> tuple[dict[str, Any] | None, int]:
    """Rank prepared assets using explicit visual intent, title relevance and exclusions.

    This is a deterministic editorial heuristic, not semantic AI. Explicit
    must/title terms carry more weight than broad scene keywords. Assets that
    match an explicit avoid term are rejected instead of being assigned.
    """
    terms = _beat_visual_terms(beat)
    required = _tokens(" ".join(terms["required"]))
    title_terms = _tokens(" ".join(terms["title"]))
    keywords = _tokens(" ".join(terms["keywords"]))
    scene_terms = _tokens(" ".join(terms["scene"]))
    desired = required | title_terms | keywords | scene_terms
    avoid = _tokens(" ".join(terms["avoid"]))
    if not desired:
        return None, 0

    ranked: list[tuple[float, str, dict[str, Any]]] = []
    for asset in assets:
        if asset.get("status") != "prepared" or not asset.get("local_path"):
            continue
        title, description = _asset_text(asset)
        title_tokens = _tokens(title)
        description_tokens = _tokens(description)
        candidate_terms = title_tokens | description_tokens
        if not candidate_terms or (avoid & candidate_terms):
            continue

        # Only score signals actually supplied by the beat. Treating absent
        # requirements as a perfect match creates a false 65% baseline and can
        # assign unrelated footage to a scene.
        signals = (
            (required, candidate_terms, 0.40),
            (title_terms, title_tokens, 0.25),
            (keywords, candidate_terms, 0.20),
            (scene_terms, candidate_terms, 0.15),
        )
        active_weight = sum(weight for desired_terms, _, weight in signals if desired_terms)
        if active_weight <= 0:
            continue
        score = sum(
            (len(desired_terms & available_terms) / len(desired_terms)) * weight
            for desired_terms, available_terms, weight in signals
            if desired_terms
        ) / active_weight
        required_score = (
            len(required & candidate_terms) / len(required) if required else 1.0
        )
        phrase_bonus = 0.0
        for phrase in (*terms["required"], *terms["title"], *terms["keywords"]):
            normalized = " ".join(token.casefold() for token in re.findall(r"[A-Za-z0-9]+|[\\u0900-\\u097F]+", phrase) if len(token) > 2)
            if normalized and normalized in title:
                phrase_bonus += 0.04
        score += min(0.12, phrase_bonus)
        if required and required_score < 0.5:
            score *= 0.55
        asset_id = str(asset.get("asset_id", ""))
        if asset_id in used_ids:
            score *= 0.55
        if score > 0:
            ranked.append((score, asset_id, asset))

    if not ranked:
        return None, 0
    ranked.sort(key=lambda item: (-item[0], item[1]))
    score, _, selected = ranked[0]
    return selected, min(100, round(score * 100))


def assemble_scene_timeline(
    raw_json: str,
    audio_manifest: dict[str, Any],
    asset_manifest: dict[str, Any],
    *,
    audio_root: str | Path,
    asset_root: str | Path,
) -> dict[str, Any]:
    """Create one timeline scene per source beat with exact narration and media links."""
    script = parse_documentary_json(raw_json)
    audio_beats = audio_manifest.get("beats")
    if not isinstance(audio_beats, list):
        raise SceneAssemblyError("Audio manifest mein beats list nahi hai.")
    audio_by_id = {
        str(item.get("beat_id")): item
        for item in audio_beats
        if isinstance(item, dict) and item.get("beat_id") is not None
    }
    source_ids = [str(beat["id"]) for beat in script.beats]
    if len(audio_by_id) != len(audio_beats) or set(audio_by_id) != set(source_ids):
        raise SceneAssemblyError("Audio beat IDs JSON script se exact match nahi karte.")
    if audio_manifest.get("narration_preserved") is not True:
        raise SceneAssemblyError("Audio manifest narration preservation confirm nahi karta.")

    prepared_assets = asset_manifest.get("assets", [])
    if not isinstance(prepared_assets, list):
        raise SceneAssemblyError("Asset manifest mein assets list nahi hai.")

    audio_base = Path(audio_root)
    asset_base = Path(asset_root)
    used_ids: set[str] = set()
    used_video_ids: set[str] = set()
    scenes: list[dict[str, Any]] = []
    cursor = 0.0
    for index, beat in enumerate(script.beats, start=1):
        beat_id = str(beat["id"])
        audio_entry = audio_by_id[beat_id]
        if audio_entry.get("narration") != beat["text"]:
            raise SceneAssemblyError(f"Beat {beat_id} ka narration audio se match nahi karta.")
        expected_hash = hashlib.sha256(beat["text"].encode("utf-8")).hexdigest()
        if audio_entry.get("narration_sha256") != expected_hash:
            raise SceneAssemblyError(f"Beat {beat_id} narration checksum mismatch.")
        audio_info = audio_entry.get("audio", {})
        audio_path = _safe_child_path(audio_info.get("path"), audio_base, f"Beat {beat_id} audio")
        actual_audio = inspect_wav(audio_path)
        if audio_info.get("sha256") != hashlib.sha256(audio_path.read_bytes()).hexdigest():
            raise SceneAssemblyError(f"Beat {beat_id} audio checksum mismatch.")
        # Cross-check manifest metadata against the WAV header, not just its hash.
        for field in ("channels", "sample_width_bytes", "sample_rate_hz", "frames", "size_bytes", "format"):
            if audio_info.get(field) != actual_audio[field]:
                raise SceneAssemblyError(f"Beat {beat_id} audio {field} metadata mismatch.")
        try:
            declared_duration = float(audio_info.get("duration_seconds"))
        except (TypeError, ValueError) as exc:
            raise SceneAssemblyError(f"Beat {beat_id} audio duration metadata missing ya invalid hai.") from exc
        duration = float(actual_audio["duration_seconds"])
        if abs(declared_duration - duration) > 0.001:
            raise SceneAssemblyError(f"Beat {beat_id} audio duration metadata mismatch.")
        if duration <= 0:
            raise SceneAssemblyError(f"Beat {beat_id} audio duration invalid hai.")

        image_assets = [item for item in prepared_assets if item.get("media_type", "image") == "image"]
        video_assets = [item for item in prepared_assets if item.get("media_type") == "video"]
        selected, match_score = _select_asset(beat, image_assets, used_ids)
        video_selected, video_match_score = _select_asset(beat, video_assets, used_video_ids)
        visual = beat.get("visual", {})
        show = beat.get("show", {})
        visual_asset = None
        if selected is not None:
            asset_path = _safe_child_path(
                selected.get("local_path"), asset_base, f"Beat {beat_id} visual"
            )
            asset_digest = hashlib.sha256(asset_path.read_bytes()).hexdigest()
            if selected.get("sha256") != asset_digest:
                raise SceneAssemblyError(f"Beat {beat_id} visual asset checksum mismatch.")
            used_ids.add(str(selected.get("asset_id", "")))
            visual_asset = {
                "asset_id": str(selected.get("asset_id", "")),
                "title": str(selected.get("title", "")),
                "path": str(asset_path),
                "sha256": selected.get("sha256"),
                "match_score_percent": match_score,
                "rights_status": "review_required",
                "usage_status": "preview_only_not_cleared_for_publication",
            }

        video_asset_candidate = None
        if video_selected is not None:
            video_path = _safe_child_path(
                video_selected.get("local_path"), asset_base, f"Beat {beat_id} video candidate"
            )
            video_digest = hashlib.sha256(video_path.read_bytes()).hexdigest()
            if video_selected.get("sha256") != video_digest:
                raise SceneAssemblyError(f"Beat {beat_id} video checksum mismatch.")
            used_video_ids.add(str(video_selected.get("asset_id", "")))
            video_asset_candidate = {
                "asset_id": str(video_selected.get("asset_id", "")),
                "title": str(video_selected.get("title", "")),
                "path": str(video_path),
                "sha256": video_selected.get("sha256"),
                "match_score_percent": video_match_score,
                "media_type": "video",
                "integration_status": "remotion_video_playback_supported_ffprobe_gated",
                "rights_status": "review_required",
                "usage_status": "preview_only_not_cleared_for_publication",
            }

        shot_plan = plan_editorial_shot(beat)
        scenes.append({
            "scene_index": index,
            "beat_id": beat_id,
            "chapter": beat["chapter"],
            "start_seconds": round(cursor, 3),
            "duration_seconds": round(duration, 3),
            "end_seconds": round(cursor + duration, 3),
            "narration": beat["text"],
            "narration_sha256": expected_hash,
            "audio_path": str(audio_path),
            "audio_sha256": audio_info["sha256"],
            "caption_text": beat["text"],
            "caption_status": "whole_beat_no_word_alignment",
            "visual_direction": {
                "scene": show.get("scene", "") if isinstance(show, dict) else "",
                "show_type": show.get("type", "unknown") if isinstance(show, dict) else "unknown",
                "keywords": visual.get("keywords", []) if isinstance(visual, dict) else [],
                "title_must": visual.get("title_must", []) if isinstance(visual, dict) else [],
                "data": show.get("data", {}) if isinstance(show, dict) else {},
                "must": visual.get("must", []) if isinstance(visual, dict) else [],
                "avoid": visual.get("avoid", []) if isinstance(visual, dict) else [],
                "kind": visual.get("kind", "unknown") if isinstance(visual, dict) else "unknown",
                "mood": visual.get("mood", "neutral") if isinstance(visual, dict) else "neutral",
            },
            "visual_asset": visual_asset,
            "video_asset_candidate": video_asset_candidate,
            "visual_status": (
                "preview_asset_assigned" if visual_asset
                else "video_ready_for_remotion_preview_ffprobe_gated" if video_asset_candidate
                else "missing_asset"
            ),
            "editorial_shot_plan": shot_plan,
            "transition_in": shot_plan["transition_in"],
            "transition_out": shot_plan["transition_out"],
            "review_flags": [
                "preview_asset_rights_review_required" if visual_asset
                else "video_asset_rights_review_required" if video_asset_candidate
                else "visual_asset_missing",
                "caption_timing_not_word_aligned",
                *shot_plan["review_flags"],
            ],
        })
        cursor += duration

    missing = sum(scene["visual_asset"] is None for scene in scenes)
    return {
        "schema_version": "1.0",
        "assembly_engine": "beat_timeline_assembler",
        "assembly_version": "1.0",
        "script_title": script.title,
        "script_target_seconds": script.target_seconds,
        "scene_count": len(scenes),
        "timeline_duration_seconds": round(cursor, 3),
        "audio_provider": audio_manifest.get("provider_id", "unknown"),
        "audio_beat_count": len(audio_beats),
        "prepared_asset_count": sum(item.get("status") == "prepared" for item in prepared_assets),
        "scenes_with_visuals": len(scenes) - missing,
        "scenes_missing_visuals": missing,
        "publication_allowed": False,
        "render_ready": False,
        "tracks": ["narration", "visual_preview", "captions"],
        "scenes": scenes,
        "warnings": [
            "This is an editorial timeline manifest, not a rendered video.",
            "NASA preview assets remain rights-review-required and cannot be treated as publication-cleared.",
            "Asset-to-beat matching is deterministic keyword overlap; shot treatment is rule-based and requires later semantic selection improvements.",
            "Captions currently use whole-beat text; word-level alignment is not available.",
            "Transitions are placeholders for the future renderer; no visual effects are rendered here.",
        ],
    }


def write_timeline_manifest(result: dict[str, Any], destination: str | Path) -> Path:
    path = Path(destination)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, path)
    return path
