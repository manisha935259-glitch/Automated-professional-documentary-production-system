"""Validation boundary for structured scene-planner providers.

Provider output is untrusted. This module validates references to the immutable
source script; it never edits or normalises narration.
"""
from __future__ import annotations

import math
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError


VisualType = Literal[
    "footage", "3d", "diagram", "map", "chart", "archive",
    "typography", "mixed", "unknown",
]
DurationType = Literal["measured", "estimated", "unestimated"]


class SceneProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scene_id: str = Field(min_length=1, max_length=100)
    order_index: int = Field(ge=1)
    source_start: int = Field(ge=0)
    source_end: int = Field(gt=0)
    narration_excerpt: str
    visual_intent: str = Field(min_length=1, max_length=1000)
    visual_type: VisualType = "unknown"
    duration_seconds: float | None = Field(default=None, ge=0)
    duration_type: DurationType = "unestimated"
    review_flags: list[str] = Field(default_factory=list)


class ScenePlanProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contract_version: Literal["1.0"]
    project_id: str = Field(min_length=1)
    script_id: str = Field(min_length=1)
    script_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    planner_id: str = Field(min_length=1)
    planner_version: str = Field(min_length=1)
    status: Literal["completed", "warning", "failed"]
    scenes: list[SceneProposal]
    warnings: list[str] = Field(default_factory=list)
    unresolved_items: list[str] = Field(default_factory=list)


class ScenePlanValidationError(ValueError):
    """Raised when a syntactically valid plan does not match its source script."""


def validate_scene_plan(
    payload: dict,
    *,
    source_text: str,
    expected_sha256: str,
    expected_project_id: str,
    expected_script_id: str,
) -> ScenePlanProposal:
    """Parse and validate a provider response against the exact source text."""
    try:
        plan = ScenePlanProposal.model_validate(payload)
    except ValidationError as exc:
        raise ScenePlanValidationError(f"Invalid structured scene plan: {exc}") from exc

    if plan.project_id != expected_project_id or plan.script_id != expected_script_id:
        raise ScenePlanValidationError("Project or script identifier does not match the request.")
    if plan.script_sha256 != expected_sha256:
        raise ScenePlanValidationError("SCRIPT_FINGERPRINT_MISMATCH: source script fingerprint changed.")
    if not source_text:
        raise ScenePlanValidationError("Scene plan cannot be validated against an empty source script.")
    if not plan.scenes:
        raise ScenePlanValidationError("Scene plan must contain at least one scene.")

    cursor = 0
    for expected_order, scene in enumerate(plan.scenes, start=1):
        if scene.order_index != expected_order:
            raise ScenePlanValidationError("Scene order indexes must be consecutive and start at one.")
        if scene.source_start != cursor:
            raise ScenePlanValidationError("SCENE_RANGE_GAP_OR_OVERLAP: scene ranges must cover source text in order.")
        if scene.source_end <= scene.source_start or scene.source_end > len(source_text):
            raise ScenePlanValidationError("Scene range is empty, reversed, or outside the source script.")
        exact_excerpt = source_text[scene.source_start:scene.source_end]
        if scene.narration_excerpt != exact_excerpt:
            raise ScenePlanValidationError("NARRATION_EXCERPT_MISMATCH: narration must be an exact source substring.")
        if not exact_excerpt.strip():
            raise ScenePlanValidationError("A scene cannot contain only whitespace.")
        if scene.duration_seconds is not None and not math.isfinite(scene.duration_seconds):
            raise ScenePlanValidationError("Scene duration must be a finite number.")
        if scene.duration_type == "measured" and scene.duration_seconds is None:
            raise ScenePlanValidationError("Measured duration requires a numeric duration value.")
        cursor = scene.source_end

    if cursor != len(source_text):
        raise ScenePlanValidationError("SCENE_RANGE_GAP_OR_OVERLAP: scene ranges do not cover the full source script.")
    return plan
