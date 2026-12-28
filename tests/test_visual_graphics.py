from pathlib import Path

from PIL import Image

from app.visual_graphics import GraphicOverlayError, create_scene_overlay


def test_creates_transparent_editorial_overlay_with_scene_metadata(tmp_path):
    scene = {
        "chapter": "The Mystery",
        "visual_direction": {
            "scene": "A close view of a lunar crater",
            "kind": "diagram",
            "title_must": ["Inside a lunar crater"],
            "keywords": ["Moon", "crater", "impact"],
        },
    }
    path = tmp_path / "overlay.png"
    result = create_scene_overlay(
        scene, path, width=1280, height=720, scene_number=2, total_scenes=8
    )
    assert path.is_file()
    with Image.open(path) as image:
        assert image.mode == "RGBA"
        assert image.size == (1280, 720)
        assert image.getbbox() is not None
    assert result["chapter"] == "The Mystery"
    assert result["title"] == "Inside a lunar crater"
    assert result["scene_kind"] == "DIAGRAM"
    assert result["keyword_labels"] == ["Moon", "crater", "impact"]
    assert result["scene_number"] == 2
    assert result["graphic_type"] == "editorial_lower_third_v1"


def test_falls_back_to_scene_description_when_no_required_title(tmp_path):
    result = create_scene_overlay(
        {"chapter": "", "visual_direction": {"scene": "Earth from space"}},
        tmp_path / "fallback.png",
        width=640,
        height=360,
        scene_number=1,
        total_scenes=1,
    )
    assert result["title"] == "Earth from space"
    assert result["chapter"] == "DOCUMENTARY"


def test_rejects_invalid_overlay_dimensions_and_numbering(tmp_path):
    try:
        create_scene_overlay(
            {}, tmp_path / "bad.png", width=100, height=100,
            scene_number=1, total_scenes=1,
        )
    except GraphicOverlayError:
        pass
    else:
        raise AssertionError("Invalid dimensions must be rejected")



def test_renders_bar_chart_from_explicit_show_data(tmp_path):
    scene = {
        "chapter": "Evidence",
        "visual_direction": {
            "scene": "Compare measured values",
            "kind": "chart",
            "data": {
                "chart": {
                    "type": "bar",
                    "title": "Observed values",
                    "unit": "km",
                    "points": [
                        {"label": "A", "value": 12},
                        {"label": "B", "value": 18},
                        {"label": "C", "value": 9},
                    ],
                }
            },
        },
    }
    result = create_scene_overlay(
        scene, tmp_path / "bar.png", width=1280, height=720,
        scene_number=1, total_scenes=1,
    )
    assert result["chart_type"] == "bar"
    assert result["chart_title"] == "Observed values"
    with Image.open(tmp_path / "bar.png") as image:
        assert image.mode == "RGBA"
        assert image.getbbox() is not None


def test_renders_line_chart_from_explicit_show_data(tmp_path):
    scene = {
        "visual_direction": {
            "data": {
                "chart": {
                    "type": "line",
                    "title": "Change over time",
                    "unit": "%",
                    "points": [
                        {"label": "Year 1", "value": 2.0},
                        {"label": "Year 2", "value": 3.5},
                    ],
                }
            }
        }
    }
    result = create_scene_overlay(
        scene, tmp_path / "line.png", width=1280, height=720,
        scene_number=1, total_scenes=1,
    )
    assert result["chart_type"] == "line"


def test_rejects_unsupported_or_malformed_chart_data(tmp_path):
    scene = {
        "visual_direction": {
            "data": {
                "chart": {
                    "type": "pie",
                    "title": "Unsupported",
                    "points": [{"label": "A", "value": 1}, {"label": "B", "value": 2}],
                }
            }
        }
    }
    try:
        create_scene_overlay(
            scene, tmp_path / "invalid.png", width=1280, height=720,
            scene_number=1, total_scenes=1,
        )
    except GraphicOverlayError as exc:
        assert "bar ya line" in str(exc)
    else:
        raise AssertionError("Unsupported chart type must be rejected")


def test_rejects_non_finite_chart_values(tmp_path):
    scene = {
        "visual_direction": {
            "data": {
                "chart": {
                    "type": "bar",
                    "title": "Bad values",
                    "points": [{"label": "A", "value": 1}, {"label": "B", "value": float("nan")}],
                }
            }
        }
    }
    try:
        create_scene_overlay(
            scene, tmp_path / "invalid.png", width=1280, height=720,
            scene_number=1, total_scenes=1,
        )
    except GraphicOverlayError as exc:
        assert "finite" in str(exc)
    else:
        raise AssertionError("Non-finite chart values must be rejected")
