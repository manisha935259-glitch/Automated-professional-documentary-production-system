import hashlib
import json
import sys
import wave
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.narration_audio import (
    NarrationAudioError,
    PiperCLIProvider,
    TTSProviderNotConfigured,
    inspect_wav,
    synthesize_documentary_beats,
    write_audio_manifest,
)


RAW_JSON = json.dumps({
    "title": "Audio test",
    "roadmap": [],
    "terms": [],
    "verify": [],
    "sources": [],
    "target_sec": 12,
    "beats": [
        {"id": "one", "chapter": "Opening", "text": "Exact narration stays here.",
         "show": {"type": "footage", "scene": "A scene", "data": {}},
         "visual": {"keywords": [], "must": [], "avoid": [], "title_must": [], "kind": "footage", "mood": "calm"}},
        {"id": "two", "chapter": "Main", "text": "Second beat, unchanged.",
         "show": {"type": "diagram", "scene": "A diagram", "data": {}},
         "visual": {"keywords": [], "must": [], "avoid": [], "title_must": [], "kind": "diagram", "mood": "neutral"}},
    ],
}, ensure_ascii=False)


def make_wav(path, frames=16000, rate=22050):
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(b"\x00\x00" * frames)


def provider(tmp_path, runner=None):
    model = tmp_path / "voice.onnx"
    model.write_bytes(b"model-placeholder")
    return PiperCLIProvider(
        model, executable=sys.executable, runner=runner or fake_runner
    )


def fake_runner(args, **kwargs):
    output = Path(args[args.index("--output_file") + 1])
    make_wav(output)
    return SimpleNamespace(returncode=0, stderr="")


def test_generates_one_wav_for_each_original_json_beat(tmp_path):
    seen = []
    def runner(args, **kwargs):
        seen.append(kwargs["input"])
        return fake_runner(args, **kwargs)

    result = synthesize_documentary_beats(
        RAW_JSON, provider(tmp_path, runner), tmp_path / "audio"
    )
    assert result["beat_count"] == 2
    assert result["narration_preserved"] is True
    assert result["combined_audio_created"] is False
    assert seen == ["Exact narration stays here.", "Second beat, unchanged."]
    assert [beat["narration"] for beat in result["beats"]] == seen
    for beat in result["beats"]:
        audio = Path(beat["audio"]["path"])
        assert audio.is_file()
        assert beat["audio"]["format"] == "wav_pcm"
        assert beat["audio"]["duration_seconds"] > 0
        assert beat["audio"]["sha256"] == hashlib.sha256(audio.read_bytes()).hexdigest()


def test_rejects_missing_voice_model_configuration(monkeypatch):
    monkeypatch.delenv("PIPER_MODEL", raising=False)
    with pytest.raises(TTSProviderNotConfigured, match="PIPER_MODEL"):
        PiperCLIProvider.from_environment()


def test_rejects_missing_model_file(tmp_path):
    item = PiperCLIProvider(tmp_path / "missing.onnx")
    with pytest.raises(TTSProviderNotConfigured, match="model file"):
        item.validate_configuration()


def test_rejects_empty_text_and_oversized_beat(tmp_path):
    item = provider(tmp_path)
    with pytest.raises(NarrationAudioError, match="khaali"):
        item.synthesize(" ", tmp_path / "empty.wav")
    with pytest.raises(NarrationAudioError, match="20,000"):
        item.synthesize("x" * 20001, tmp_path / "large.wav")


def test_rejects_invalid_wav_output(tmp_path):
    model = tmp_path / "voice.onnx"
    model.write_bytes(b"model")
    def bad_runner(args, **kwargs):
        Path(args[args.index("--output_file") + 1]).write_bytes(b"not wav")
        return SimpleNamespace(returncode=0, stderr="")
    item = PiperCLIProvider(model, executable=sys.executable, runner=bad_runner)
    with pytest.raises(NarrationAudioError, match="valid WAV"):
        item.synthesize("Hello", tmp_path / "bad.wav")


def test_propagates_piper_failure(tmp_path):
    model = tmp_path / "voice.onnx"
    model.write_bytes(b"model")
    def failed_runner(args, **kwargs):
        return SimpleNamespace(returncode=2, stderr="voice runtime error")
    item = PiperCLIProvider(model, executable=sys.executable, runner=failed_runner)
    with pytest.raises(NarrationAudioError, match="voice runtime error"):
        item.synthesize("Hello", tmp_path / "failed.wav")


def test_audio_manifest_is_persisted(tmp_path):
    path = write_audio_manifest({"beat_count": 2}, tmp_path / "manifest.json")
    assert json.loads(path.read_text(encoding="utf-8"))["beat_count"] == 2


def test_inspect_wav_rejects_missing_file(tmp_path):
    with pytest.raises(NarrationAudioError):
        inspect_wav(tmp_path / "missing.wav")
