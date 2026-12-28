import hashlib
import json
import wave
from pathlib import Path

import pytest

from app.scene_assembly import (
    SceneAssemblyError,
    assemble_scene_timeline,
    write_timeline_manifest,
)


def make_wav(path: Path, seconds=2, rate=22050):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(b"\x00\x00" * seconds * rate)
    return path


def sample_script():
    return json.dumps({
        "title": "Moon documentary",
        "roadmap": [], "terms": [], "verify": [], "sources": [],
        "target_sec": 10,
        "beats": [
            {
                "id": "moon", "chapter": "Opening", "text": "The Moon has craters.",
                "show": {"type": "footage", "scene": "Moon crater closeup", "data": {}},
                "visual": {"keywords": ["moon", "crater"], "must": [], "avoid": ["cartoon"],
                           "title_must": [], "kind": "footage", "mood": "cinematic"},
            },
            {
                "id": "earth", "chapter": "Next", "text": "Earth appears in the distance.",
                "show": {"type": "footage", "scene": "Earth from lunar orbit", "data": {}},
                "visual": {"keywords": ["earth", "lunar orbit"], "must": [], "avoid": [],
                           "title_must": [], "kind": "footage", "mood": "calm"},
            },
        ],
    }, ensure_ascii=False)


def make_inputs(tmp_path):
    audio_root = tmp_path / "audio" / "job-1"
    asset_root = tmp_path / "assets"
    moon_audio = make_wav(audio_root / "beats" / "001_moon.wav")
    earth_audio = make_wav(audio_root / "beats" / "002_earth.wav")
    moon_asset = asset_root / "cache" / "moon.jpg"
    earth_asset = asset_root / "cache" / "earth.jpg"
    moon_asset.parent.mkdir(parents=True, exist_ok=True)
    moon_asset.write_bytes(b"moon-preview")
    earth_asset.write_bytes(b"earth-preview")

    def audio_entry(beat_id, text, path):
        import wave
        with wave.open(str(path), "rb") as wav:
            frames = wav.getnframes()
            rate = wav.getframerate()
            metadata = {
                "channels": wav.getnchannels(),
                "sample_width_bytes": wav.getsampwidth(),
                "sample_rate_hz": rate,
                "frames": frames,
                "duration_seconds": round(frames / rate, 3),
                "size_bytes": path.stat().st_size,
                "format": "wav_pcm",
            }
        return {
            "beat_id": beat_id,
            "narration": text,
            "narration_sha256": hashlib.sha256(text.encode()).hexdigest(),
            "audio": {
                "path": str(path),
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                **metadata,
            },
        }

    audio = {
        "provider_id": "piper_cli",
        "narration_preserved": True,
        "beats": [
            audio_entry("moon", "The Moon has craters.", moon_audio),
            audio_entry("earth", "Earth appears in the distance.", earth_audio),
        ],
    }
    assets = {
        "assets": [
            {"asset_id": "moon-1", "title": "Moon crater surface", "description": "Lunar craters",
             "status": "prepared", "local_path": str(moon_asset), "sha256": hashlib.sha256(moon_asset.read_bytes()).hexdigest()},
            {"asset_id": "earth-1", "title": "Earth from lunar orbit", "description": "Blue Earth",
             "status": "prepared", "local_path": str(earth_asset), "sha256": hashlib.sha256(earth_asset.read_bytes()).hexdigest()},
        ]
    }
    return audio_root, asset_root, audio, assets


def test_assembles_one_timeline_scene_per_original_beat(tmp_path):
    audio_root, asset_root, audio, assets = make_inputs(tmp_path)
    result = assemble_scene_timeline(
        sample_script(), audio, assets, audio_root=audio_root, asset_root=asset_root
    )
    assert result["scene_count"] == 2
    assert result["scenes_with_visuals"] == 2
    assert result["scenes_missing_visuals"] == 0
    assert result["publication_allowed"] is False
    assert result["render_ready"] is False
    assert result["scenes"][0]["beat_id"] == "moon"
    assert result["scenes"][0]["visual_asset"]["asset_id"] == "moon-1"
    assert result["scenes"][1]["visual_asset"]["asset_id"] == "earth-1"
    assert result["scenes"][0]["narration"] == "The Moon has craters."
    assert result["scenes"][0]["caption_text"] == result["scenes"][0]["narration"]
    assert result["scenes"][0]["editorial_shot_plan"]["archetype"] == "cinematic_observation"
    assert result["scenes"][0]["editorial_shot_plan"]["motion_preset"] == "subtle_dolly"
    assert result["scenes"][0]["transition_in"] == "match_cut"
    assert result["scenes"][1]["start_seconds"] == 2.0
    assert result["timeline_duration_seconds"] == 4.0


def test_keeps_missing_visual_explicit_instead_of_fabricating(tmp_path):
    audio_root, asset_root, audio, _ = make_inputs(tmp_path)
    result = assemble_scene_timeline(
        sample_script(), audio, {"assets": []},
        audio_root=audio_root, asset_root=asset_root
    )
    assert result["scenes_missing_visuals"] == 2
    assert all(scene["visual_status"] == "missing_asset" for scene in result["scenes"])
    assert all(scene["visual_asset"] is None for scene in result["scenes"])


def test_rejects_audio_beat_id_mismatch(tmp_path):
    audio_root, asset_root, audio, assets = make_inputs(tmp_path)
    audio["beats"][1]["beat_id"] = "wrong"
    with pytest.raises(SceneAssemblyError, match="beat IDs"):
        assemble_scene_timeline(
            sample_script(), audio, assets, audio_root=audio_root, asset_root=asset_root
        )


def test_rejects_narration_mismatch(tmp_path):
    audio_root, asset_root, audio, assets = make_inputs(tmp_path)
    audio["beats"][0]["narration"] = "Changed narration."
    with pytest.raises(SceneAssemblyError, match="narration audio"):
        assemble_scene_timeline(
            sample_script(), audio, assets, audio_root=audio_root, asset_root=asset_root
        )


def test_rejects_narration_hash_mismatch(tmp_path):
    audio_root, asset_root, audio, assets = make_inputs(tmp_path)
    audio["beats"][0]["narration_sha256"] = "bad"
    with pytest.raises(SceneAssemblyError, match="checksum mismatch"):
        assemble_scene_timeline(
            sample_script(), audio, assets, audio_root=audio_root, asset_root=asset_root
        )


def test_rejects_audio_file_outside_approved_root(tmp_path):
    audio_root, asset_root, audio, assets = make_inputs(tmp_path)
    outside = make_wav(tmp_path / "outside.wav")
    audio["beats"][0]["audio"]["path"] = str(outside)
    with pytest.raises(SceneAssemblyError, match="bahar"):
        assemble_scene_timeline(
            sample_script(), audio, assets, audio_root=audio_root, asset_root=asset_root
        )


def test_rejects_asset_file_outside_approved_root(tmp_path):
    audio_root, asset_root, audio, assets = make_inputs(tmp_path)
    outside = tmp_path / "outside.jpg"
    outside.write_bytes(b"not real but path should be rejected first")
    assets["assets"][0]["local_path"] = str(outside)
    with pytest.raises(SceneAssemblyError, match="bahar"):
        assemble_scene_timeline(
            sample_script(), audio, assets, audio_root=audio_root, asset_root=asset_root
        )


def test_ignores_unprepared_assets(tmp_path):
    audio_root, asset_root, audio, assets = make_inputs(tmp_path)
    assets["assets"][0]["status"] = "failed"
    result = assemble_scene_timeline(
        sample_script(), audio, assets, audio_root=audio_root, asset_root=asset_root
    )
    assert result["scenes"][0]["visual_asset"] is None
    assert result["scenes"][1]["visual_asset"] is not None


def test_persists_timeline_manifest(tmp_path):
    audio_root, asset_root, audio, assets = make_inputs(tmp_path)
    result = assemble_scene_timeline(
        sample_script(), audio, assets, audio_root=audio_root, asset_root=asset_root
    )
    path = write_timeline_manifest(result, tmp_path / "timeline" / "timeline.json")
    assert json.loads(path.read_text(encoding="utf-8"))["scene_count"] == 2


def test_prepared_video_is_preserved_as_renderer_gated_candidate(tmp_path):
    audio_root, asset_root, audio, _ = make_inputs(tmp_path)
    video_path = asset_root / "video-cache" / "moon.mp4"
    video_path.parent.mkdir(parents=True, exist_ok=True)
    video_bytes = b"\\x00\\x00\\x00\\x18ftypisom-test-video"
    video_path.write_bytes(video_bytes)
    video_asset = {
        "asset_id": "NASA-MOON-VIDEO",
        "title": "Moon surface moving footage",
        "description": "Moving footage of lunar craters",
        "media_type": "video",
        "status": "prepared",
        "local_path": str(video_path),
        "sha256": hashlib.sha256(video_bytes).hexdigest(),
    }
    result = assemble_scene_timeline(
        sample_script(), audio, {"assets": [video_asset]},
        audio_root=audio_root, asset_root=asset_root,
    )
    scene = result["scenes"][0]
    assert scene["visual_asset"] is None
    assert scene["video_asset_candidate"]["asset_id"] == "NASA-MOON-VIDEO"
    assert scene["video_asset_candidate"]["integration_status"] == "remotion_video_playback_supported_ffprobe_gated"
    assert scene["visual_status"] == "video_ready_for_remotion_preview_ffprobe_gated"
    assert scene["video_asset_candidate"]["rights_status"] == "review_required"
    assert scene["video_asset_candidate"]["usage_status"] == "preview_only_not_cleared_for_publication"



def test_rejects_audio_manifest_duration_metadata_mismatch(tmp_path):
    audio_root, asset_root, audio, assets = make_inputs(tmp_path)
    audio["beats"][0]["audio"]["duration_seconds"] = 99.0
    with pytest.raises(SceneAssemblyError, match="duration metadata mismatch"):
        assemble_scene_timeline(
            sample_script(), audio, assets, audio_root=audio_root, asset_root=asset_root
        )

def test_asset_matching_prefers_explicit_visual_intent_and_rejects_avoided_content():
    from app.scene_assembly import _select_asset

    beat = {
        "visual": {
            "keywords": ["moon", "crater"],
            "must": ["lunar surface"],
            "title_must": ["Moon crater"],
            "avoid": ["cartoon", "illustration"],
        },
        "show": {"scene": "Moon crater closeup"},
    }
    assets = [
        {
            "asset_id": "generic",
            "title": "Moon from space",
            "description": "A view of the Moon.",
            "status": "prepared",
            "local_path": "/tmp/generic.jpg",
        },
        {
            "asset_id": "specific",
            "title": "Moon crater lunar surface",
            "description": "Real lunar terrain with impact craters.",
            "status": "prepared",
            "local_path": "/tmp/specific.jpg",
        },
        {
            "asset_id": "cartoon",
            "title": "Moon crater cartoon illustration",
            "description": "Stylized cartoon lunar surface.",
            "status": "prepared",
            "local_path": "/tmp/cartoon.jpg",
        },
    ]

    selected, score = _select_asset(beat, assets, set())

    assert selected is not None
    assert selected["asset_id"] == "specific"
    assert score >= 70


def test_asset_matching_returns_no_candidate_when_only_avoided_visual_exists():
    from app.scene_assembly import _select_asset

    beat = {
        "visual": {
            "keywords": ["moon", "crater"],
            "must": [],
            "title_must": [],
            "avoid": ["cartoon"],
        },
        "show": {"scene": "Moon crater"},
    }
    assets = [{
        "asset_id": "cartoon",
        "title": "Moon crater cartoon",
        "description": "Illustrated lunar surface",
        "status": "prepared",
        "local_path": "/tmp/cartoon.jpg",
    }]

    selected, score = _select_asset(beat, assets, set())

    assert selected is None
    assert score == 0
