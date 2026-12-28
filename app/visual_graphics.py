"""Create consistent, transparent editorial overlays for documentary scenes.

The graphics are intentionally metadata-led: chapter, scene title, scene type,
keywords and progress. They do not invent scientific data or alter narration.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont


class GraphicOverlayError(RuntimeError):
    """Raised when an editorial overlay cannot be generated safely."""


def _font(size: int) -> ImageFont.ImageFont:
    candidates = [
        os.environ.get("DOC_GRAPHICS_FONT", ""),
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed.ttf",
        "C:/Windows/Fonts/arial.ttf",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            try:
                return ImageFont.truetype(candidate, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def _clean(value: Any, limit: int = 100) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return text[:limit]


def _fit_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont, max_width: int) -> str:
    if not text:
        return ""
    if draw.textbbox((0, 0), text, font=font)[2] <= max_width:
        return text
    shortened = text
    while shortened and draw.textbbox((0, 0), shortened + "…", font=font)[2] > max_width:
        shortened = shortened[:-1]
    return shortened.rstrip() + "…" if shortened else "…"


def create_scene_overlay(
    scene: dict[str, Any],
    destination: str | Path,
    *,
    width: int,
    height: int,
    scene_number: int,
    total_scenes: int,
) -> dict[str, Any]:
    """Write a transparent PNG with a chapter marker, lower-third and progress."""
    if width < 320 or height < 180 or scene_number < 1 or total_scenes < scene_number:
        raise GraphicOverlayError("Overlay dimensions ya scene numbering invalid hai.")

    direction = scene.get("visual_direction", {})
    if not isinstance(direction, dict):
        direction = {}
    chapter = _clean(scene.get("chapter"), 48) or "DOCUMENTARY"
    title_candidates = direction.get("title_must", [])
    if not isinstance(title_candidates, list):
        title_candidates = []
    title = next((_clean(item, 120) for item in title_candidates if _clean(item)), "")
    if not title:
        title = _clean(direction.get("scene"), 120) or "Scene"
    scene_kind = _clean(direction.get("kind") or direction.get("show_type"), 32).upper()
    keywords = direction.get("keywords", [])
    if not isinstance(keywords, list):
        keywords = []
    labels = [_clean(item, 28) for item in keywords if _clean(item)]
    labels = labels[:3]

    image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image, "RGBA")
    scale = width / 1280
    margin = max(22, round(54 * scale))
    accent = (75, 190, 220, 255)
    white = (248, 250, 252, 255)
    muted = (195, 207, 218, 255)

    # Small editorial chapter marker.
    top_y = max(18, round(28 * scale))
    draw.rounded_rectangle(
        (margin, top_y, margin + round(9 * scale), top_y + round(30 * scale)),
        radius=max(2, round(4 * scale)), fill=accent,
    )
    chapter_font = _font(max(12, round(17 * scale)))
    chapter_text = _fit_text(draw, chapter.upper(), chapter_font, width // 2)
    draw.text((margin + round(22 * scale), top_y + round(4 * scale)),
              chapter_text, font=chapter_font, fill=white, stroke_width=0)
    count_font = _font(max(11, round(15 * scale)))
    count = f"{scene_number:02d} / {total_scenes:02d}"
    count_width = draw.textbbox((0, 0), count, font=count_font)[2]
    draw.text((width - margin - count_width, top_y + round(5 * scale)),
              count, font=count_font, fill=muted)

    # Restrained lower-third panel; keep the image's center unobstructed.
    panel_height = round(height * 0.205)
    panel_top = height - margin - panel_height
    panel_bottom = height - margin
    draw.rounded_rectangle(
        (margin, panel_top, width - margin, panel_bottom),
        radius=max(8, round(15 * scale)),
        fill=(7, 15, 24, 190),
        outline=(255, 255, 255, 45),
        width=max(1, round(scale)),
    )
    stripe_x = margin + round(20 * scale)
    draw.rounded_rectangle(
        (stripe_x, panel_top + round(18 * scale),
         stripe_x + round(5 * scale), panel_bottom - round(18 * scale)),
        radius=max(2, round(2 * scale)), fill=accent,
    )
    title_font = _font(max(18, round(31 * scale)))
    title_max_width = width - (stripe_x - margin) - round(58 * scale)
    title_text = _fit_text(draw, title, title_font, title_max_width)
    title_y = panel_top + round(23 * scale)
    draw.text((stripe_x + round(20 * scale), title_y), title_text,
              font=title_font, fill=white)

    meta_font = _font(max(10, round(13 * scale)))
    meta_parts = [part for part in (scene_kind, "  •  ".join(labels)) if part]
    meta_text = "   /   ".join(meta_parts)
    meta_text = _fit_text(draw, meta_text, meta_font, title_max_width)
    draw.text((stripe_x + round(20 * scale), panel_bottom - round(34 * scale)),
              meta_text, font=meta_font, fill=muted)

    # Thin progress rail at the bottom edge of the panel.
    rail_y = panel_bottom - max(5, round(7 * scale))
    rail_left = margin + round(20 * scale)
    rail_right = width - margin - round(20 * scale)
    draw.rounded_rectangle((rail_left, rail_y, rail_right, rail_y + max(2, round(3 * scale))),
                           radius=2, fill=(255, 255, 255, 65))
    progress_x = rail_left + round((rail_right - rail_left) * scene_number / total_scenes)
    draw.rounded_rectangle((rail_left, rail_y, progress_x, rail_y + max(2, round(3 * scale))),
                           radius=2, fill=accent)

    path = Path(destination)
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, format="PNG", optimize=True)
    return {
        "path": str(path),
        "width": width,
        "height": height,
        "chapter": chapter,
        "title": title,
        "scene_kind": scene_kind,
        "keyword_labels": labels,
        "scene_number": scene_number,
        "total_scenes": total_scenes,
        "graphic_type": "editorial_lower_third_v1",
    }
