"""Create consistent, transparent editorial overlays for documentary scenes.

The graphics are intentionally metadata-led: chapter, scene title, scene type,
keywords and progress. They do not invent scientific data or alter narration.
"""
from __future__ import annotations

import math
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



def _chart_spec(scene: dict[str, Any]) -> dict[str, Any] | None:
    direction = scene.get("visual_direction", {})
    data = direction.get("data", {}) if isinstance(direction, dict) else {}
    if not isinstance(data, dict) or "chart" not in data:
        return None
    chart = data["chart"]
    if not isinstance(chart, dict):
        raise GraphicOverlayError("show.data.chart object hona chahiye.")
    chart_type = chart.get("type")
    if chart_type not in {"bar", "line"}:
        raise GraphicOverlayError("Chart type sirf bar ya line ho sakta hai.")
    title = _clean(chart.get("title"), 72)
    points = chart.get("points")
    if not title or not isinstance(points, list) or not 2 <= len(points) <= 6:
        raise GraphicOverlayError("Chart title aur 2 se 6 data points zaroori hain.")
    normalized = []
    labels_seen = set()
    for point in points:
        if not isinstance(point, dict):
            raise GraphicOverlayError("Chart ka har point object hona chahiye.")
        label = _clean(point.get("label"), 20)
        value = point.get("value")
        if (
            not label or label in labels_seen or isinstance(value, bool)
            or not isinstance(value, (int, float)) or not math.isfinite(float(value))
            or float(value) < 0
        ):
            raise GraphicOverlayError("Chart labels unique aur values finite non-negative numbers honi chahiye.")
        labels_seen.add(label)
        normalized.append({"label": label, "value": float(value)})
    return {
        "type": chart_type,
        "title": title,
        "unit": _clean(chart.get("unit"), 18),
        "points": normalized,
    }


def _draw_chart(
    draw: ImageDraw.ImageDraw,
    chart: dict[str, Any],
    *,
    width: int,
    height: int,
    margin: int,
    scale: float,
) -> None:
    panel_width = round(width * 0.39)
    panel_height = round(height * 0.40)
    left = width - margin - panel_width
    top = margin + round(55 * scale)
    right = width - margin
    bottom = top + panel_height
    draw.rounded_rectangle(
        (left, top, right, bottom),
        radius=max(8, round(14 * scale)),
        fill=(7, 15, 24, 205),
        outline=(255, 255, 255, 65),
        width=max(1, round(scale)),
    )
    pad = round(20 * scale)
    title_font = _font(max(12, round(18 * scale)))
    label_font = _font(max(9, round(11 * scale)))
    title = _fit_text(draw, chart["title"], title_font, panel_width - 2 * pad)
    draw.text((left + pad, top + pad // 2), title, font=title_font, fill=(248, 250, 252, 255))
    unit = chart["unit"]
    if unit:
        unit_text = _fit_text(draw, unit, label_font, panel_width // 3)
        unit_width = draw.textbbox((0, 0), unit_text, font=label_font)[2]
        draw.text((right - pad - unit_width, top + pad), unit_text,
                  font=label_font, fill=(195, 207, 218, 255))

    plot_left = left + pad
    plot_right = right - pad
    plot_top = top + round(55 * scale)
    plot_bottom = bottom - round(42 * scale)
    plot_height = max(1, plot_bottom - plot_top)
    values = [point["value"] for point in chart["points"]]
    maximum = max(values) or 1.0
    grid_color = (255, 255, 255, 48)
    for level in range(1, 4):
        y = plot_bottom - round(plot_height * level / 4)
        draw.line((plot_left, y, plot_right, y), fill=grid_color, width=max(1, round(scale)))

    count = len(values)
    positions = []
    if chart["type"] == "bar":
        slot = (plot_right - plot_left) / count
        bar_width = max(3, round(slot * 0.48))
        for index, value in enumerate(values):
            center = plot_left + round(slot * (index + 0.5))
            bar_height = round(plot_height * value / maximum)
            y = plot_bottom - bar_height
            draw.rounded_rectangle(
                (center - bar_width // 2, y, center + bar_width // 2, plot_bottom),
                radius=max(2, round(3 * scale)),
                fill=(75, 190, 220, 230),
            )
            positions.append((center, y))
    else:
        step = (plot_right - plot_left) / max(1, count - 1)
        for index, value in enumerate(values):
            x = plot_left + round(step * index)
            y = plot_bottom - round(plot_height * value / maximum)
            positions.append((x, y))
        if len(positions) > 1:
            draw.line(positions, fill=(75, 190, 220, 255), width=max(2, round(3 * scale)))
        radius = max(3, round(5 * scale))
        for x, y in positions:
            draw.ellipse((x-radius, y-radius, x+radius, y+radius), fill=(248, 250, 252, 255),
                         outline=(75, 190, 220, 255), width=max(1, round(2 * scale)))

    labels = chart["points"]
    for index, point in enumerate(labels):
        if chart["type"] == "bar":
            slot = (plot_right - plot_left) / count
            center = plot_left + round(slot * (index + 0.5))
        else:
            step = (plot_right - plot_left) / max(1, count - 1)
            center = plot_left + round(step * index)
        text = _fit_text(draw, point["label"], label_font, max(20, round((plot_right - plot_left) / count)))
        text_width = draw.textbbox((0, 0), text, font=label_font)[2]
        draw.text((center - text_width // 2, plot_bottom + round(8 * scale)),
                  text, font=label_font, fill=(195, 207, 218, 255))



def _diagram_spec(scene: dict[str, Any]) -> dict[str, Any] | None:
    direction = scene.get("visual_direction", {})
    data = direction.get("data", {}) if isinstance(direction, dict) else {}
    if not isinstance(data, dict) or "diagram" not in data:
        return None
    diagram = data["diagram"]
    if not isinstance(diagram, dict):
        raise GraphicOverlayError("show.data.diagram object hona chahiye.")
    title = _clean(diagram.get("title"), 72)
    nodes = diagram.get("nodes")
    edges = diagram.get("edges")
    if not title or not isinstance(nodes, list) or not 2 <= len(nodes) <= 5:
        raise GraphicOverlayError("Diagram title aur 2 se 5 nodes zaroori hain.")
    normalized_nodes = []
    node_ids = []
    for node in nodes:
        if not isinstance(node, dict):
            raise GraphicOverlayError("Diagram node object hona chahiye.")
        node_id = _clean(node.get("id"), 32)
        label = _clean(node.get("label"), 42)
        if not node_id or not label or node_id in node_ids:
            raise GraphicOverlayError("Diagram node IDs unique aur labels non-empty hone chahiye.")
        node_ids.append(node_id)
        normalized_nodes.append({"id": node_id, "label": label})
    if not isinstance(edges, list) or len(edges) != len(nodes) - 1:
        raise GraphicOverlayError("Linear diagram mein har agle node ke liye ek edge zaroori hai.")
    normalized_edges = []
    for index, edge in enumerate(edges):
        if not isinstance(edge, dict):
            raise GraphicOverlayError("Diagram edge object hona chahiye.")
        source = edge.get("from")
        target = edge.get("to")
        if source != node_ids[index] or target != node_ids[index + 1]:
            raise GraphicOverlayError("Diagram edges nodes ko diye gaye order mein jodein.")
        normalized_edges.append({"label": _clean(edge.get("label"), 24)})
    return {"title": title, "nodes": normalized_nodes, "edges": normalized_edges}


def _draw_diagram(
    draw: ImageDraw.ImageDraw,
    diagram: dict[str, Any],
    *,
    width: int,
    height: int,
    margin: int,
    scale: float,
) -> None:
    panel_width = round(width * 0.43)
    panel_height = round(height * 0.40)
    left = width - margin - panel_width
    top = margin + round(55 * scale)
    right = width - margin
    bottom = top + panel_height
    draw.rounded_rectangle(
        (left, top, right, bottom),
        radius=max(8, round(14 * scale)),
        fill=(7, 15, 24, 210),
        outline=(255, 255, 255, 65),
        width=max(1, round(scale)),
    )
    pad = round(18 * scale)
    title_font = _font(max(12, round(17 * scale)))
    title = _fit_text(draw, diagram["title"], title_font, panel_width - 2 * pad)
    draw.text((left + pad, top + pad // 2), title,
              font=title_font, fill=(248, 250, 252, 255))
    nodes = diagram["nodes"]
    edges = diagram["edges"]
    available_width = panel_width - 2 * pad
    gap = max(10, round(14 * scale))
    node_width = (available_width - gap * (len(nodes) - 1)) // len(nodes)
    node_height = round(panel_height * 0.39)
    node_y = top + round(panel_height * 0.39)
    node_font = _font(max(9, round(11 * scale)))
    for index, node in enumerate(nodes):
        x = left + pad + index * (node_width + gap)
        draw.rounded_rectangle(
            (x, node_y, x + node_width, node_y + node_height),
            radius=max(5, round(8 * scale)),
            fill=(26, 55, 72, 235),
            outline=(75, 190, 220, 220),
            width=max(1, round(2 * scale)),
        )
        label = _fit_text(draw, node["label"], node_font, node_width - round(10 * scale))
        bounds = draw.textbbox((0, 0), label, font=node_font)
        text_x = x + (node_width - (bounds[2] - bounds[0])) // 2
        text_y = node_y + (node_height - (bounds[3] - bounds[1])) // 2 - bounds[1]
        draw.text((text_x, text_y), label, font=node_font, fill=(248, 250, 252, 255))
        if index < len(edges):
            next_x = x + node_width + gap
            start_x = x + node_width + round(2 * scale)
            end_x = next_x - round(4 * scale)
            center_y = node_y + node_height // 2
            draw.line((start_x, center_y, end_x, center_y),
                      fill=(75, 190, 220, 255), width=max(2, round(2 * scale)))
            arrow = max(4, round(6 * scale))
            draw.polygon(
                [(end_x, center_y), (end_x - arrow, center_y - arrow // 2),
                 (end_x - arrow, center_y + arrow // 2)],
                fill=(75, 190, 220, 255),
            )
            edge_label = edges[index]["label"]
            if edge_label:
                edge_label = _fit_text(draw, edge_label, node_font, gap + round(8 * scale))
                text_w = draw.textbbox((0, 0), edge_label, font=node_font)[2]
                draw.text((start_x - max(0, (text_w - gap) // 2), node_y + node_height + round(9 * scale)),
                          edge_label, font=node_font, fill=(195, 207, 218, 255))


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
    chart = _chart_spec(scene)
    diagram = _diagram_spec(scene)
    if chart is not None and diagram is not None:
        raise GraphicOverlayError("Ek scene mein chart ya diagram mein se ek hi visual data panel rakhein.")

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

    if chart is not None:
        _draw_chart(draw, chart, width=width, height=height, margin=margin, scale=scale)
    if diagram is not None:
        _draw_diagram(draw, diagram, width=width, height=height, margin=margin, scale=scale)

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
        "chart_type": chart["type"] if chart else None,
        "chart_title": chart["title"] if chart else None,
        "diagram_title": diagram["title"] if diagram else None,
    }
