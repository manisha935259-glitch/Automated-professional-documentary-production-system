import hashlib
import re

import pytest

from app.scene_planner import ScenePlanValidationError, validate_scene_plan


def make_plan(source: str) -> dict:
    separator = re.search(r"(?:\r?\n)[ \t]*(?:\r?\n)", source)
    assert separator is not None
    split = separator.end()
    spans = [(0, split), (split, len(source))]
    return {
        "contract_version": "1.0",
        "project_id": "project-1",
        "script_id": "script-1",
        "script_sha256": hashlib.sha256(source.encode("utf-8")).hexdigest(),
        "planner_id": "test-provider",
        "planner_version": "0.1",
        "status": "completed",
        "scenes": [
            {
                "scene_id": f"scene-{i}",
                "order_index": i,
                "source_start": start,
                "source_end": end,
                "narration_excerpt": source[start:end],
                "visual_intent": "Show the idea clearly",
                "visual_type": "diagram",
                "duration_seconds": 4.0,
                "duration_type": "estimated",
                "review_flags": [],
            }
            for i, (start, end) in enumerate(spans, start=1)
        ],
        "warnings": [],
        "unresolved_items": [],
    }


def validate(payload: dict, source: str):
    return validate_scene_plan(
        payload,
        source_text=source,
        expected_sha256=hashlib.sha256(source.encode("utf-8")).hexdigest(),
        expected_project_id="project-1",
        expected_script_id="script-1",
    )


def test_valid_plan_preserves_roman_hinglish_devanagari_emoji_and_crlf():
    source = "Hubble ka mirror. 🌌\r\n\r\nयह असली narration है।"
    plan = validate(make_plan(source), source)
    assert "".join(scene.narration_excerpt for scene in plan.scenes) == source


def test_fingerprint_mismatch_is_rejected():
    source = "First paragraph.\n\nSecond paragraph."
    payload = make_plan(source)
    payload["script_sha256"] = "0" * 64
    with pytest.raises(ScenePlanValidationError, match="FINGERPRINT_MISMATCH"):
        validate(payload, source)


def test_missing_source_range_is_rejected():
    source = "First paragraph.\n\nSecond paragraph."
    payload = make_plan(source)
    payload["scenes"][1]["source_start"] += 1
    with pytest.raises(ScenePlanValidationError, match="GAP_OR_OVERLAP"):
        validate(payload, source)


def test_changed_narration_excerpt_is_rejected():
    source = "First paragraph.\n\nSecond paragraph."
    payload = make_plan(source)
    payload["scenes"][0]["narration_excerpt"] = "Rewritten narration."
    with pytest.raises(ScenePlanValidationError, match="EXCERPT_MISMATCH"):
        validate(payload, source)


def test_out_of_order_scenes_are_rejected():
    source = "First paragraph.\n\nSecond paragraph."
    payload = make_plan(source)
    payload["scenes"][1]["order_index"] = 3
    with pytest.raises(ScenePlanValidationError, match="order indexes"):
        validate(payload, source)


def test_unknown_visual_type_is_rejected():
    source = "First paragraph.\n\nSecond paragraph."
    payload = make_plan(source)
    payload["scenes"][0]["visual_type"] = "invented_visual"
    with pytest.raises(ScenePlanValidationError, match="Invalid structured"):
        validate(payload, source)


def test_extra_provider_fields_are_rejected():
    source = "First paragraph.\n\nSecond paragraph."
    payload = make_plan(source)
    payload["scenes"][0]["rewritten_script"] = "Not allowed"
    with pytest.raises(ScenePlanValidationError, match="Invalid structured"):
        validate(payload, source)
