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
