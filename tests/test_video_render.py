import hashlib
import json
import os
import shutil
import wave
from pathlib import Path
from types import SimpleNamespace
import subprocess

import pytest
from PIL import Image

from app.video_render import (
    FFmpegPreviewRenderer,
    RenderError,
    RenderProviderNotConfigured,
    build_srt,
)


def make_wav(path: Path, seconds=2, rate=22050):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(b"\x00\x00" * seconds * rate)
    return path


def sample_timeline(tmp_path, with_visual=True):
    audio_root = tmp_path / "audio"
    asset_root = tmp_path / "assets"
    audio = make_wav(audio_root / "beats" / "one.wav")
    scene = {
        "scene_index": 1,
        "beat_id": "one",
        "start_seconds": 0.0,
        "duration_seconds": 2.0,
        "audio_path": str(audio),
        "audio_sha256": hashlib.sha256(audio.read_bytes()).hexdigest(),
        "caption_text": "A simple caption.",
        "visual_asset": None,
    }
    if with_visual:
        image = asset_root / "cache" / "preview.jpg"
        image.parent.mkdir(parents=True, exist_ok=True)
        image.write_bytes(b"preview image")
        scene["visual_asset"] = {
            "path": str(image),
            "sha256": hashlib.sha256(image.read_bytes()).hexdigest(),
        }
    timeline = {
        "publication_allowed": False,
        "scenes": [scene],
    }
    return timeline, audio_root, asset_root


def fake_runner(calls):
    def run(command, **kwargs):
        calls.append(command)
        output = Path(command[-1])
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(b"\x00\x00\x00\x18ftypisom-preview")
        return SimpleNamespace(returncode=0, stderr="")
    return run


def test_builds_srt_with_exact_caption_text():
    result = build_srt([
        {"start_seconds": 0, "duration_seconds": 2.5, "caption_text": "First beat"},
        {"start_seconds": 2.5, "duration_seconds": 1, "caption_text": "Doosra beat"},
    ])
    assert "00:00:00,000 --> 00:00:02,500" in result
    assert "First beat" in result
    assert "Doosra beat" in result


def test_renders_mp4_preview_and_caption_sidecar(tmp_path):
    timeline, audio_root, asset_root = sample_timeline(tmp_path)
    calls = []
    renderer = FFmpegPreviewRenderer(executable="ffmpeg-test", runner=fake_runner(calls))
    result = renderer.render(
        timeline, tmp_path / "renders", audio_root=audio_root, asset_root=asset_root
    )
    video = Path(result["video_path"])
    caption = Path(result["caption_path"])
    assert video.is_file()
    assert video.read_bytes()[4:8] == b"ftyp"
    assert caption.is_file()
    assert result["render_kind"] == "preview_only"
    assert result["publication_allowed"] is False
    assert result["scene_count"] == 1
    assert result["missing_visual_count"] == 0
    assert len(calls) == 2
    assert "zoompan" in calls[0][calls[0].index("-filter_complex") + 1]
    assert "overlay=0:0" in calls[0][calls[0].index("-filter_complex") + 1]
    assert result["graphics_engine"] == "editorial_lower_third_v1"
    assert result["graphics_scene_count"] == 1


def test_renders_missing_visual_as_neutral_slate(tmp_path):
    timeline, audio_root, asset_root = sample_timeline(tmp_path, with_visual=False)
    calls = []
    renderer = FFmpegPreviewRenderer(executable="ffmpeg-test", runner=fake_runner(calls))
    result = renderer.render(
        timeline, tmp_path / "renders", audio_root=audio_root, asset_root=asset_root
    )
    assert result["missing_visual_count"] == 1
    assert "lavfi" in calls[0]
    assert result["publication_allowed"] is False


def test_rejects_timeline_without_explicit_rights_gate(tmp_path):
    timeline, audio_root, asset_root = sample_timeline(tmp_path)
    timeline["publication_allowed"] = True
    renderer = FFmpegPreviewRenderer(executable="ffmpeg-test", runner=fake_runner([]))
    with pytest.raises(RenderError, match="rights-pending"):
        renderer.render(
            timeline, tmp_path / "renders", audio_root=audio_root, asset_root=asset_root
        )


def test_rejects_audio_checksum_mismatch(tmp_path):
    timeline, audio_root, asset_root = sample_timeline(tmp_path)
    timeline["scenes"][0]["audio_sha256"] = "bad"
    renderer = FFmpegPreviewRenderer(executable="ffmpeg-test", runner=fake_runner([]))
    with pytest.raises(RenderError, match="checksum mismatch"):
        renderer.render(
            timeline, tmp_path / "renders", audio_root=audio_root, asset_root=asset_root
        )


def test_rejects_audio_path_outside_approved_root(tmp_path):
    timeline, audio_root, asset_root = sample_timeline(tmp_path)
    outside = make_wav(tmp_path / "outside.wav")
    timeline["scenes"][0]["audio_path"] = str(outside)
    renderer = FFmpegPreviewRenderer(executable="ffmpeg-test", runner=fake_runner([]))
    with pytest.raises(RenderError, match="bahar"):
        renderer.render(
            timeline, tmp_path / "renders", audio_root=audio_root, asset_root=asset_root
        )


def test_rejects_visual_checksum_mismatch(tmp_path):
    timeline, audio_root, asset_root = sample_timeline(tmp_path)
    timeline["scenes"][0]["visual_asset"]["sha256"] = "bad"
    renderer = FFmpegPreviewRenderer(executable="ffmpeg-test", runner=fake_runner([]))
    with pytest.raises(RenderError, match="visual checksum"):
        renderer.render(
            timeline, tmp_path / "renders", audio_root=audio_root, asset_root=asset_root
        )


def test_rejects_invalid_scene_duration(tmp_path):
    timeline, audio_root, asset_root = sample_timeline(tmp_path)
    timeline["scenes"][0]["duration_seconds"] = 0
    renderer = FFmpegPreviewRenderer(executable="ffmpeg-test", runner=fake_runner([]))
    with pytest.raises(RenderError, match="duration invalid"):
        renderer.render(
            timeline, tmp_path / "renders", audio_root=audio_root, asset_root=asset_root
        )


def test_blocks_when_ffmpeg_is_not_installed(monkeypatch):
    monkeypatch.delenv("FFMPEG_BIN", raising=False)
    monkeypatch.setattr(shutil, "which", lambda executable: None)
    with pytest.raises(RenderProviderNotConfigured, match="FFmpeg"):
        FFmpegPreviewRenderer.from_environment()


def test_rejects_bad_ffmpeg_output(tmp_path):
    timeline, audio_root, asset_root = sample_timeline(tmp_path)
    def bad_runner(command, **kwargs):
        output = Path(command[-1])
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(b"not mp4 data")
        return SimpleNamespace(returncode=0, stderr="")
    renderer = FFmpegPreviewRenderer(executable="ffmpeg-test", runner=bad_runner)
    with pytest.raises(RenderError, match="valid MP4"):
        renderer.render(
            timeline, tmp_path / "renders", audio_root=audio_root, asset_root=asset_root
        )


def test_rejects_unsupported_resolution_and_fps(tmp_path):
    timeline, audio_root, asset_root = sample_timeline(tmp_path)
    renderer = FFmpegPreviewRenderer(executable="ffmpeg-test", runner=fake_runner([]))
    with pytest.raises(ValueError, match="resolution"):
        renderer.render(
            timeline, tmp_path / "renders", audio_root=audio_root, asset_root=asset_root,
            width=100, height=100,
        )
    with pytest.raises(ValueError, match="frame rate"):
        renderer.render(
            timeline, tmp_path / "renders", audio_root=audio_root, asset_root=asset_root,
            fps=29,
        )



@pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="Real FFmpeg integration test requires ffmpeg and ffprobe",
)
def test_real_ffmpeg_renders_overlay_and_data_chart(tmp_path):
    audio_root = tmp_path / "audio"
    asset_root = tmp_path / "assets"
    audio = make_wav(audio_root / "beats" / "real.wav", seconds=2, rate=22050)
    image_path = asset_root / "cache" / "sample.jpg"
    image_path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (640, 360), (35, 55, 75)).save(image_path, format="JPEG")
    scene = {
        "scene_index": 1,
        "beat_id": "real",
        "chapter": "Real render test",
        "start_seconds": 0.0,
        "duration_seconds": 2.0,
        "audio_path": str(audio),
        "audio_sha256": hashlib.sha256(audio.read_bytes()).hexdigest(),
        "caption_text": "Real FFmpeg overlay test.",
        "visual_direction": {
            "scene": "Sample visual",
            "kind": "chart",
            "title_must": ["A measured comparison"],
            "keywords": ["test", "values"],
            "data": {
                "chart": {
                    "type": "bar",
                    "title": "Sample values",
                    "unit": "units",
                    "points": [
                        {"label": "A", "value": 4},
                        {"label": "B", "value": 7},
                    ],
                }
            },
        },
        "visual_asset": {
            "path": str(image_path),
            "sha256": hashlib.sha256(image_path.read_bytes()).hexdigest(),
        },
    }
    renderer = FFmpegPreviewRenderer.from_environment()
    result = renderer.render(
        {"publication_allowed": False, "scenes": [scene]},
        tmp_path / "real-render",
        audio_root=audio_root,
        asset_root=asset_root,
        width=640,
        height=360,
        fps=24,
    )
    probe = subprocess.run(
        [
            shutil.which("ffprobe"), "-v", "error",
            "-show_entries", "format=duration:stream=codec_type,width,height",
            "-of", "json", result["video_path"],
        ],
        capture_output=True, text=True, check=True, timeout=30,
    )
    metadata = json.loads(probe.stdout)
    assert result["graphics_scene_count"] == 1
    assert result["chart_scene_count"] == 1
    assert metadata["format"]["duration"]
    assert any(stream.get("codec_type") == "video" for stream in metadata["streams"])
    assert any(stream.get("codec_type") == "audio" for stream in metadata["streams"])

    # CI can retain this real FFmpeg output as a downloadable Actions artifact.
    artifact_dir = os.environ.get("DOC_RENDER_TEST_ARTIFACT_DIR")
    if artifact_dir:
        destination = Path(artifact_dir)
        destination.mkdir(parents=True, exist_ok=True)
        shutil.copy2(result["video_path"], destination / "renderer-smoke-test.mp4")
        shutil.copy2(result["caption_path"], destination / "renderer-smoke-test.srt")
