"""Strict importer for the user's documentary JSON script format.

The JSON is treated as production input. Narration is extracted from beats[].text
without rewriting its characters; metadata remains available to downstream stages.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class DocumentaryScript:
    title: str
    target_seconds: int
    narration: str
    beats: tuple[dict[str, Any], ...]
    metadata: dict[str, Any]


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def parse_documentary_json(raw: str) -> DocumentaryScript:
    """Validate the canonical title/roadmap/terms/verify/sources/target_sec/beats format."""
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("JSON script khaali hai.")
    try:
        data = json.loads(raw, object_pairs_hook=_unique_object)
    except (json.JSONDecodeError, ValueError) as exc:
        raise ValueError(f"Valid JSON parse nahi hua: {exc}") from exc

    if not isinstance(data, dict):
        raise ValueError("JSON ka top-level ek object hona chahiye.")
    required = {"title", "roadmap", "terms", "verify", "sources", "target_sec", "beats"}
    missing = sorted(required - data.keys())
    if missing:
        raise ValueError("Required top-level keys missing: " + ", ".join(missing))
    if not isinstance(data["title"], str) or not data["title"].strip():
        raise ValueError("title non-empty string hona chahiye.")
    target = data["target_sec"]
    if isinstance(target, bool) or not isinstance(target, int) or target <= 0:
        raise ValueError("target_sec positive integer hona chahiye.")
    for key in ("roadmap", "terms", "verify", "sources"):
        if not isinstance(data[key], (list, dict)):
            raise ValueError(f"{key} array ya object hona chahiye.")
    beats = data["beats"]
    if not isinstance(beats, list) or not beats:
        raise ValueError("beats non-empty array hona chahiye.")

    narration_parts: list[str] = []
    beat_ids: set[str] = set()
    for index, beat in enumerate(beats, start=1):
        if not isinstance(beat, dict):
            raise ValueError(f"beats[{index - 1}] object hona chahiye.")
        for key in ("id", "chapter", "text", "show", "visual"):
            if key not in beat:
                raise ValueError(f"beats[{index - 1}].{key} missing hai.")
        beat_id = beat["id"]
        if not isinstance(beat_id, (str, int)) or str(beat_id) in beat_ids:
            raise ValueError(f"beats[{index - 1}].id invalid ya duplicate hai.")
        beat_ids.add(str(beat_id))
        text = beat["text"]
        if not isinstance(text, str) or not text.strip():
            raise ValueError(f"beats[{index - 1}].text non-empty string hona chahiye.")
        if not isinstance(beat["chapter"], str):
            raise ValueError(f"beats[{index - 1}].chapter string hona chahiye.")
        if not isinstance(beat["show"], dict) or not isinstance(beat["visual"], dict):
            raise ValueError(f"beats[{index - 1}].show aur visual objects hone chahiye.")
        narration_parts.append(text)

    # Join only the beat narration strings. Do not paraphrase, normalize, or rewrite them.
    narration = "\n\n".join(narration_parts)
    metadata = {key: value for key, value in data.items() if key != "beats"}
    return DocumentaryScript(
        title=data["title"].strip(),
        target_seconds=target,
        narration=narration,
        beats=tuple(beats),
        metadata=metadata,
    )
