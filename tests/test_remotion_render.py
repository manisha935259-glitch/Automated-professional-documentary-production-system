import hashlib
import json
import math
import os
import subprocess
import struct
import wave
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
            "editorial_shot_plan": {
                "archetype": "cinematic_observation",
                "motion_preset": "subtle_dolly",
                "mask_preset": "soft_directional_reveal",
                "grade_preset": "cool_neutral",
                "layout": "full_bleed_editorial",
            },
            "visual_asset": visual,
            "visual_direction": {
                "scene": "A telescope in orbit",
                "title_must": ["A telescope in orbit"],
                "data": {
                    "chart": {
                        "title": "Measured values",
                        "unit": "units",
                        "points": [{"label": "A", "value": 3}, {"label": "B", "value": 6}],
                    },
                    "callouts": [
                        {"label": "Primary mirror", "detail": "Segmented optical surface", "x": 68, "y": 31}
                    ],
                    "route_map": {
                        "title": "Mission route",
                        "points": [
                            {"id": "a", "label": "Launch", "lat": 28.6, "lon": 77.2},
                            {"id": "b", "label": "Orbit", "lat": 19.1, "lon": 72.9},
                            {"id": "c", "label": "Landing", "lat": 13.1, "lon": 80.3}
                        ]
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
    assert scene["caption"] == "Original narration remains unchanged."
    assert scene["visual_style"]["motion_preset"] == "subtle_dolly"
    assert scene["visual_style"]["grade_preset"] == "cool_neutral"
    assert scene["callouts"] == [{"label": "Primary mirror", "detail": "Segmented optical surface", "x": 68.0, "y": 31.0}]
    assert scene["route_map"]["title"] == "Mission route"
    assert len(scene["route_map"]["points"]) == 3
    assert scene["audio_src"].startswith("audio/")
    assert scene["visual_src"].startswith("assets/")
    assert (tmp_path / "renders" / "remotion-public" / scene["audio_src"]).is_file()
    assert (tmp_path / "renders" / "remotion-public" / scene["visual_src"]).is_file()
    assert result["renderer"] == "remotion_preview"
    assert result["publication_allowed"] is False
    assert result["scene_count"] == 1
    assert result["missing_visual_count"] == 0
    assert result["moving_footage_scene_count"] == 0
    assert result["short_video_fallback_count"] == 0
    manifest = json.loads(Path(result["manifest_path"]).read_text())
    assert result["video_codec"] == "h264"
    assert result["audio_codec"] == "aac"
    assert result["probed_duration_seconds"] == 2.0
    assert len(calls) == 2
    assert calls[1][0][0] == "ffprobe"
    assert Path(result["caption_path"]).read_text().find("Original narration remains unchanged.") >= 0
    assert "--codec=h264" in calls[0][0]
    assert any(item.startswith("--public-dir=") for item in calls[0][0])


def test_callout_validation_rejects_out_of_frame_coordinates():
    from app.remotion_render import _callout_props

    with pytest.raises(RenderError, match="coordinates invalid"):
        _callout_props({"callouts": [{"label": "Bad anchor", "x": 120, "y": 30}]})




def test_route_map_validation_rejects_invalid_coordinates_and_duplicate_ids():
    from app.remotion_render import _route_map_props

    invalid = {"route_map": {"title": "Bad map", "points": [
        {"id": "a", "label": "A", "lat": 91, "lon": 0},
        {"id": "b", "label": "B", "lat": 0, "lon": 1},
    ]}}
    with pytest.raises(RenderError, match="geographic coordinates invalid"):
        _route_map_props(invalid)

    duplicate = {"route_map": {"title": "Bad map", "points": [
        {"id": "a", "label": "A", "lat": 0, "lon": 0},
        {"id": "a", "label": "B", "lat": 1, "lon": 1},
    ]}}
    with pytest.raises(RenderError, match="geographic coordinates invalid"):
        _route_map_props(duplicate)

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


@pytest.mark.skipif(
    os.environ.get("REMOTION_CI_INTEGRATION") != "1",
    reason="Real Remotion integration render runs in the dedicated GitHub Actions job.",
)
def test_real_remotion_render_contains_narration_and_visual(tmp_path):
    from PIL import Image, ImageDraw

    timeline = make_timeline(tmp_path)
    audio_path = Path(timeline["scenes"][0]["audio_path"])
    sample_rate = 24000
    with wave.open(str(audio_path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        samples = [
            struct.pack("<h", int(5000 * math.sin(2 * math.pi * 440 * i / sample_rate)))
            for i in range(sample_rate * 2)
        ]
        wav.writeframes(b"".join(samples))
    timeline["scenes"][0]["audio_sha256"] = hashlib.sha256(audio_path.read_bytes()).hexdigest()

    image_path = tmp_path / "assets" / "preview.jpg"
    image = Image.new("RGB", (640, 360), (12, 35, 54))
    draw = ImageDraw.Draw(image)
    draw.rectangle((380, 80, 590, 300), fill=(35, 110, 145))
    image.save(image_path, format="JPEG", quality=90)
    timeline["scenes"][0]["visual_asset"]["sha256"] = hashlib.sha256(image_path.read_bytes()).hexdigest()

    # Generate a tiny, synthetic H.264 clip so CI exercises the real Remotion
    # Video component and media-copy path without downloading copyrighted footage.
    video_path = tmp_path / "assets" / "moving-test-pattern.mp4"
    video_path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "lavfi", "-i",
            "testsrc2=size=640x360:rate=24:duration=2",
            "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", str(video_path),
        ],
        check=True, capture_output=True, text=True, timeout=60,
    )
    timeline["scenes"][0]["video_asset_candidate"] = {
        "asset_id": "synthetic-moving-footage",
        "path": str(video_path),
        "sha256": hashlib.sha256(video_path.read_bytes()).hexdigest(),
        "media_type": "video",
    }

    renderer = RemotionPreviewRenderer.from_environment()
    result = renderer.render(
        timeline,
        tmp_path / "real-render",
        audio_root=tmp_path / "audio",
        asset_root=tmp_path / "assets",
        width=640,
        height=360,
        fps=24,
    )

    assert Path(result["video_path"]).is_file()
    assert result["video_codec"] == "h264"
    assert result["audio_codec"] == "aac"
    assert result["resolution"] == "640x360"
    assert result["probed_duration_seconds"] == pytest.approx(2.0, abs=0.25)
    assert result["missing_visual_count"] == 0


def test_remotion_adapter_copies_prepared_mp4_and_passes_video_src(tmp_path):
    timeline = make_timeline(tmp_path)
    video_bytes = b"\\x00\\x00\\x00\\x18ftypisom-test-moving-footage"
    video_path, video_hash = make_file(tmp_path / "assets" / "moon.mp4", video_bytes)
    timeline["scenes"][0]["video_asset_candidate"] = {
        "asset_id": "NASA-MOON-CLIP",
        "path": str(video_path),
        "sha256": video_hash,
        "media_type": "video",
    }
    calls = []
    renderer = RemotionPreviewRenderer(
        project_root=tmp_path / "remotion",
        npm_executable="npm-test",
        runner=fake_runner(calls),
    )
    result = renderer.render(
        timeline, tmp_path / "renders",
        audio_root=tmp_path / "audio", asset_root=tmp_path / "assets",
    )
    props = json.loads((tmp_path / "renders" / "remotion_input_props.json").read_text())
    scene = props["scenes"][0]
    assert scene["video_src"].startswith("videos/")
    assert (tmp_path / "renders" / "remotion-public" / scene["video_src"]).read_bytes() == video_bytes
    assert result["moving_footage_scene_count"] == 1
    manifest = json.loads(Path(result["manifest_path"]).read_text())
    assert manifest["moving_footage_scene_count"] == 1
    assert any(item["kind"] == "Moving footage" for item in manifest["copied_media"])


def test_remotion_adapter_rejects_video_checksum_mismatch(tmp_path):
    timeline = make_timeline(tmp_path)
    video_path, _ = make_file(tmp_path / "assets" / "clip.mp4", b"\\x00\\x00\\x00\\x18ftypisom-clip")
    timeline["scenes"][0]["video_asset_candidate"] = {
        "path": str(video_path), "sha256": "incorrect",
    }
    renderer = RemotionPreviewRenderer(
        project_root=tmp_path / "remotion", runner=fake_runner([]),
    )
    with pytest.raises(RenderError, match="checksum mismatch"):
        renderer.render(
            timeline, tmp_path / "renders",
            audio_root=tmp_path / "audio", asset_root=tmp_path / "assets",
        )



def test_short_video_uses_still_image_fallback_instead_of_freezing(tmp_path):
    timeline = make_timeline(tmp_path)
    video_path, video_hash = make_file(
        tmp_path / "assets" / "short.mp4",
        b"\\x00\\x00\\x00\\x18ftypisom-short-clip",
    )
    timeline["scenes"][0]["video_asset_candidate"] = {
        "path": str(video_path), "sha256": video_hash,
    }
    calls = []
    base_runner = fake_runner(calls)
    source_probe_count = {"value": 0}

    def short_source_runner(command, **kwargs):
        if command[0] == "ffprobe":
            source_probe_count["value"] += 1
            result = base_runner(command, **kwargs)
            if source_probe_count["value"] == 1:
                metadata = json.loads(result.stdout)
                metadata["format"]["duration"] = "1.0"
                result.stdout = json.dumps(metadata)
            return result
        return base_runner(command, **kwargs)

    renderer = RemotionPreviewRenderer(
        project_root=tmp_path / "remotion", runner=short_source_runner,
    )
    result = renderer.render(
        timeline, tmp_path / "renders",
        audio_root=tmp_path / "audio", asset_root=tmp_path / "assets",
    )
    props = json.loads((tmp_path / "renders" / "remotion_input_props.json").read_text())
    manifest = json.loads(Path(result["manifest_path"]).read_text())
    assert "video_src" not in props["scenes"][0]
    assert props["scenes"][0]["visual_src"].startswith("assets/")
    assert result["moving_footage_scene_count"] == 0
    assert result["short_video_fallback_count"] == 1
    assert manifest["video_source_metadata"][0]["playback_decision"] == "still_image_fallback_clip_too_short"


def test_remotion_adapter_records_valid_source_video_metadata(tmp_path):
    timeline = make_timeline(tmp_path)
    video_path, video_hash = make_file(
        tmp_path / "assets" / "long.mp4",
        b"\\x00\\x00\\x00\\x18ftypisom-long-clip",
    )
    timeline["scenes"][0]["video_asset_candidate"] = {
        "path": str(video_path), "sha256": video_hash,
    }
    renderer = RemotionPreviewRenderer(
        project_root=tmp_path / "remotion", runner=fake_runner([]),
    )
    result = renderer.render(
        timeline, tmp_path / "renders",
        audio_root=tmp_path / "audio", asset_root=tmp_path / "assets",
    )
    manifest = json.loads(Path(result["manifest_path"]).read_text())
    source = manifest["video_source_metadata"][0]
    assert source["video_codec"] == "h264"
    assert source["width"] == 1280
    assert source["height"] == 720
    assert source["duration_seconds"] == 2.0
    assert source["playback_decision"] == "play_from_start_full_scene_coverage"
