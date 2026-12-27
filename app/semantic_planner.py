"""Transparent, deterministic semantic cues for documentary scene planning.

This is deliberately heuristic, not an AI model. It never changes source text.
"""
from __future__ import annotations

import re
from typing import Any

BOUNDARY = re.compile(r"(?<=[.!?।])(?:[\"'”’)]*)[ \t]+")
CUE_GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("map", (
        "map", "location", "country", "city", "region", "orbit", "earth", "planet",
        "जगह", "शहर", "देश", "क्षेत्र", "कक्षा", "धरती", "पृथ्वी",
    )),
    ("chart", (
        "percent", "percentage", "data", "statistics", "comparison", "compared",
        "increase", "decrease", "million", "billion", "km", "kilometer", "year",
        "प्रतिशत", "आंकड़े", "तुलना", "लाख", "करोड़", "किलोमीटर", "साल", "वर्ष",
    )),
    ("archive", (
        "in 19", "in 20", "history", "historical", "launched", "discovered",
        "mission", "telescope", "scientist", "astronaut", "पहले", "इतिहास",
        "लॉन्च", "खोज", "मिशन", "वैज्ञानिक", "अंतरिक्ष यात्री",
    )),
    ("3d", (
        "inside", "structure", "cross-section", "layers", "engine", "mirror",
        "lens", "black hole", "galaxy", "satellite", "spacecraft", "hubble",
        "अंदर", "संरचना", "परत", "इंजन", "दर्पण", "लेंस", "ब्लैक होल",
        "आकाशगंगा", "उपग्रह", "अंतरिक्ष यान",
    )),
    ("diagram", (
        "how it works", "process", "mechanism", "because", "therefore", "caused",
        "works", "system", "signal", "light travels", "कैसे काम", "प्रक्रिया",
        "तंत्र", "क्योंकि", "इसलिए", "कारण", "काम करता", "संकेत", "प्रकाश",
    )),
)

INTENT_TEMPLATES = {
    "map": "Show the referenced place or spatial relationship on a clean, labelled map.",
    "chart": "Visualise the stated quantities or comparison; verify every value against a source before publishing.",
    "archive": "Use a historically relevant archival image or mission record; verify date and provenance.",
    "3d": "Build or source a scientifically accurate 3D view of the named object or structure.",
    "diagram": "Explain the described process with a clear step-by-step scientific diagram.",
    "footage": "Use realistic documentary footage that illustrates the narration without adding unsupported claims.",
}


def _classify(text: str) -> tuple[str, str, list[str]]:
    lowered = text.casefold()
    for visual_type, cues in CUE_GROUPS:
        matched = [cue for cue in cues if cue.casefold() in lowered]
        if matched:
            return (
                visual_type,
                INTENT_TEMPLATES[visual_type],
                ["heuristic_visual_classification", f"matched_cues:{','.join(matched[:4])}", "human_visual_review_required"],
            )
    return (
        "footage",
        INTENT_TEMPLATES["footage"],
        ["low_confidence_visual_classification", "human_visual_review_required"],
    )


def sentence_ranges(source: str) -> list[tuple[int, int]]:
    """Split at sentence punctuation while retaining every source character."""
    if not source:
        return []
    boundaries = [match.end() for match in BOUNDARY.finditer(source)]
    ranges: list[tuple[int, int]] = []
    start = 0
    for end in boundaries:
        if source[start:end].strip():
            ranges.append((start, end))
            start = end
    if start < len(source):
        if source[start:].strip():
            ranges.append((start, len(source)))
        elif ranges:
            left, _ = ranges[-1]
            ranges[-1] = (left, len(source))
    if not ranges:
        return [(0, len(source))]
    # Defensive fallback: never emit a partial or overlapping partition.
    cursor = 0
    for start, end in ranges:
        if start != cursor or end <= start:
            return [(0, len(source))]
        cursor = end
    return ranges if cursor == len(source) else [(0, len(source))]


class HeuristicSemanticProvider:
    """Offline scene planner using explicit bilingual keyword cues."""

    provider_id = "heuristic_semantic"
    provider_version = "1.0"

    def plan(self, request: dict[str, Any]) -> dict[str, Any]:
        source = request["source_text"]
        scenes = []
        for order, (start, end) in enumerate(sentence_ranges(source), 1):
            excerpt = source[start:end]
            visual_type, visual_intent, flags = _classify(excerpt)
            word_count = len(excerpt.split())
            duration = round((word_count / max(int(request["timing_rate_wpm"]), 1)) * 60, 1)
            scenes.append({
                "scene_id": f"scene-{order}",
                "order_index": order,
                "source_start": start,
                "source_end": end,
                "narration_excerpt": excerpt,
                "visual_intent": visual_intent,
                "visual_type": visual_type,
                "duration_seconds": duration,
                "duration_type": "estimated",
                "review_flags": flags,
            })
        return {
            "contract_version": "1.0",
            "project_id": request["project_id"],
            "script_id": request["script_id"],
            "script_sha256": request["script_sha256"],
            "planner_id": self.provider_id,
            "planner_version": self.provider_version,
            "status": "warning",
            "scenes": scenes,
            "warnings": [
                "Offline keyword heuristics selected visual categories; this is not an AI model.",
                "Verify scientific accuracy, visual suitability, dates, and all numeric values before approval.",
            ],
            "unresolved_items": [
                "Human review is required for scene boundaries and every visual suggestion.",
                "Low-confidence scenes may need a different visual category.",
            ],
        }
