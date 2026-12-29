"""Deterministic editorial shot planning from the user's existing beat metadata.

This layer chooses a visual treatment, not factual content. It never rewrites
narration or invents scientific values, locations, or evidence.
"""
from __future__ import annotations

from typing import Any


def plan_editorial_shot(beat: dict[str, Any]) -> dict[str, Any]:
    visual = beat.get("visual", {}) if isinstance(beat.get("visual"), dict) else {}
    show = beat.get("show", {}) if isinstance(beat.get("show"), dict) else {}
    data = show.get("data", {}) if isinstance(show.get("data"), dict) else {}
    narration = str(beat.get("text", "")).casefold()
    show_type = str(show.get("type", "")).casefold()
    kind = str(visual.get("kind", "")).casefold()
    mood = str(visual.get("mood", "neutral")).casefold()
    terms = " ".join(
        str(value) for key in ("keywords", "must", "title_must")
        for value in (visual.get(key, []) if isinstance(visual.get(key), list) else [])
    ).casefold()
    scene_text = str(show.get("scene", "")).casefold()
    combined = terms + " " + scene_text

    if isinstance(data.get("chart"), dict):
        archetype = "data_explainer"
        visual_layer = "chart"
    elif isinstance(data.get("diagram"), dict):
        archetype = "process_explainer"
        visual_layer = "diagram"
    elif any(word in combined for word in ("map", "location", "orbit path", "trajectory", "route")):
        archetype = "geographic_or_spatial"
        visual_layer = "map_candidate"
    elif any(word in combined for word in ("timeline", "year", "century", "history", "mission sequence")):
        archetype = "historical_context"
        visual_layer = "timeline_candidate"
    elif any(word in combined for word in ("cross section", "inside", "interior", "structure", "layer")):
        archetype = "scientific_detail"
        visual_layer = "callout_candidate"
    elif show_type in {"diagram", "3d", "3d_model", "animation"} or kind in {"diagram", "3d", "animation"}:
        archetype = "scientific_explainer"
        visual_layer = "graphic_candidate"
    elif show_type in {"footage", "photo", "image", "video"} or kind in {"footage", "photo", "image"}:
        archetype = "cinematic_observation"
        visual_layer = "photography"
    else:
        archetype = "editorial_bridge"
        visual_layer = "typography"

    # Narrative role is a transparent cue-based estimate, never a rewrite of narration.
    if "?" in narration or narration.startswith(("what if", "socho", "kya")):
        story_role = "hook"
    elif any(cue in narration for cue in ("because", "this is why", "the reason", "kyunki", "isliye")):
        story_role = "explanation"
    elif any(cue in narration for cue in ("however", "but ", "yet ", "lekin", "magar")):
        story_role = "contrast"
    elif any(cue in narration for cue in ("as a result", "therefore", "consequently", "natija", "iske karan")):
        story_role = "consequence"
    elif any(cue in narration for cue in ("finally", "in the end", "today", "aaj", "akhir")):
        story_role = "resolution"
    else:
        story_role = "development"

    motion_by_archetype = {
        "data_explainer": "staggered_data_reveal",
        "process_explainer": "sequential_node_reveal",
        "geographic_or_spatial": "measured_camera_drift",
        "historical_context": "timeline_reveal",
        "scientific_detail": "slow_detail_push",
        "scientific_explainer": "layered_diagram_reveal",
        "cinematic_observation": "subtle_dolly",
        "editorial_bridge": "restrained_title_reveal",
    }
    # Moving footage already contains camera motion. Use a near-static drift
    # instead of applying the stronger still-photo dolly on top of it.
    motion_preset = motion_by_archetype[archetype]
    if archetype == "cinematic_observation" and show_type in {"footage", "video"}:
        motion_preset = "measured_camera_drift"
    mood_grade = (
        "warm_neutral" if any(word in mood for word in ("warm", "human", "hope"))
        else "cool_neutral" if any(word in mood for word in ("cold", "tense", "mysterious", "space"))
        else "neutral_documentary"
    )
    return {
        "planner": "deterministic_editorial_rules",
        "planner_version": "1.0",
        "archetype": archetype,
        "story_role": story_role,
        "visual_layer": visual_layer,
        "motion_preset": motion_preset,
        "mask_preset": "soft_directional_reveal" if visual_layer == "photography" else "clean_graphic_reveal",
        "grade_preset": mood_grade,
        "transition_in": "match_cut" if archetype in {"cinematic_observation", "scientific_detail"} else "dissolve",
        "transition_out": "match_cut" if archetype in {"cinematic_observation", "scientific_detail"} else "dissolve",
        "layout": "split_editorial" if visual_layer in {"chart", "diagram", "map_candidate", "timeline_candidate", "callout_candidate"} else "full_bleed_editorial",
        "confidence": "rule_based_not_semantic_ai",
        "review_flags": ["editorial_shot_choice_is_heuristic", "verify_visual_matches_narration"],
    }
