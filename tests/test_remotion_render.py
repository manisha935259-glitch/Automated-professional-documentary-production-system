import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.remotion_render import RemotionPreviewRenderer
from app.video_render import RenderError


def make_file(path: Path, payload: bytes) -> tuple[Path, str]:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    return path, hashlib.sha256(payload).hexdigest()


def make_timeline(tmp_path: Path, *, with_visual: bool = True):
    audio, audio_hash = make_file(tmp_path / "audio" / "beat.wav", b"RIFF-test-wave-data")
    visual = None
    if with_visual:
        image, image_hash = make_file(tmp_path / "assets" / "preview.jpg", b"fake-jpeg-preview")
        visual = {"path": str(image), "sha256": image_hash}
    return {
        "publication_allowed": False,
        "script_title": "Remotion adapter test",
        "timeline_duration_seconds": 2.0,
        "scenes": [{
            "beat_id": "beat-1",
            "chapter": "Opening",
            "start_seconds": 0.0,
            "duration_seconds": 2.0,
            "audio_path": str(audio),
            "audio_sha256": audio_hash,
            "caption_text": "Original narration remains unchanged.",
            "visual_asset": visual,
            "visual_direction": {
                "scene": "A telescope in orbit",
                "title_must": ["A telescope in orbit"],
                "data": {
                    "chart": {
                        "title": "Measured values",
                        "unit": "units",
                        "points": [{"label": "A", "value": 3}, {"label": "B", "value": 6}],
                    }
                },
            },
        }],
    }


def fake_runner(calls):
    def run(command, **kwargs):
        calls.append((command, kwargs))
        if command[0] == "ffprobe":
            metadata = {
                "streams": [
                    {"codec_type": "video", "codec_name": "h264", "width": 1280, "height": 720, "r_frame_rate": "30/1"},
                    {"codec_type": "audio", "codec_name": "aac"},
                ],
                "format": {"duration": "2.0"},
            }
            return SimpleNamespace(returncode=0, stderr="", stdout=json.dumps(metadata))
        output = next(item.split("=", 1)[1] for item in command if item.startswith("--output="))
        path = Path(output)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"\x00\x00\x00\x18ftypisom-remotion")
        return SimpleNamespace(returncode=0, stderr="", stdout="")
    return run


def test_remotion_adapter_copies_verified_media_and_builds_props(tmp_path):
    timeline = make_timeline(tmp_path)
    calls = []
    renderer = RemotionPreviewRenderer(
        project_root=tmp_path / "remotion",
        npm_executable="npm-test",
        runner=fake_runner(calls),
    )

    result = renderer.render(
        timeline,
        tmp_path / "renders",
        audio_root=tmp_path / "audio",
        asset_root=tmp_path / "assets",
    )

    props = json.loads((tmp_path / "renders" / "remotion_input_props.json").read_text())
    scene = props["scenes"][0]
    assert scene["id"] == "beat-1"
    assert scene["title"] == "A telescope in orbit"
    assert scene["audio_src"].startswith("audio/")
    assert scene["visual_src"].startswith("assets/")
    assert (tmp_path / "renders" / "remotion-public" / scene["audio_src"]).is_file()
    assert (tmp_path / "renders" / "remotion-public" / scene["visual_src"]).is_file()
    assert result["renderer"] == "remotion_preview"
    assert result["publication_allowed"] is False
    assert result["scene_count"] == 1
    assert result["missing_visual_count"] == 0
    assert result["video_codec"] == "h264"
    assert result["audio_codec"] == "aac"
    assert result["probed_duration_seconds"] == 2.0
    assert len(calls) == 2
    assert calls[1][0][0] == "ffprobe"
    assert Path(result["caption_path"]).read_text().find("Original narration remains unchanged.") >= 0
    assert len(calls) == 1
    assert "--codec=h264" in calls[0][0]
    assert any(item.startswith("--public-dir=") for item in calls[0][0])


def test_remotion_adapter_handles_missing_visual_but_keeps_narration(tmp_path):
    timeline = make_timeline(tmp_path, with_visual=False)
    renderer = RemotionPreviewRenderer(
        project_root=tmp_path / "remotion",
        runner=fake_runner([]),
    )

    result = renderer.render(
        timeline,
        tmp_path / "renders",
        audio_root=tmp_path / "audio",
        asset_root=tmp_path / "assets",
    )

    props = json.loads((tmp_path / "renders" / "remotion_input_props.json").read_text())
    assert "visual_src" not in props["scenes"][0]
    assert props["scenes"][0]["audio_src"]
    assert result["missing_visual_count"] == 1


def test_remotion_adapter_rejects_visual_checksum_mismatch(tmp_path):
    timeline = make_timeline(tmp_path)
    timeline["scenes"][0]["visual_asset"]["sha256"] = "incorrect"
    renderer = RemotionPreviewRenderer(
        project_root=tmp_path / "remotion",
        runner=fake_runner([]),
    )
    with pytest.raises(RenderError, match="checksum mismatch"):
        renderer.render(
            timeline,
            tmp_path / "renders",
            audio_root=tmp_path / "audio",
            asset_root=tmp_path / "assets",
        )


def test_remotion_adapter_rejects_paths_outside_approved_roots(tmp_path):
    timeline = make_timeline(tmp_path)
    outside, digest = make_file(tmp_path / "outside.wav", b"RIFF-outside")
    timeline["scenes"][0]["audio_path"] = str(outside)
    timeline["scenes"][0]["audio_sha256"] = digest
    renderer = RemotionPreviewRenderer(
        project_root=tmp_path / "remotion",
        runner=fake_runner([]),
    )
    with pytest.raises(RenderError, match="bahar"):
        renderer.render(
            timeline,
            tmp_path / "renders",
            audio_root=tmp_path / "audio",
            asset_root=tmp_path / "assets",
        )


def test_remotion_adapter_rejects_publication_enabled_timeline(tmp_path):
    timeline = make_timeline(tmp_path)
    timeline["publication_allowed"] = True
    renderer = RemotionPreviewRenderer(
        project_root=tmp_path / "remotion",
        runner=fake_runner([]),
    )
    with pytest.raises(RenderError, match="rights-pending"):
        renderer.render(
            timeline,
            tmp_path / "renders",
            audio_root=tmp_path / "audio",
            asset_root=tmp_path / "assets",
        )
