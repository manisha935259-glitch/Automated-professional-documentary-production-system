"""Beat-preserving narration audio generation through a local Piper CLI.

No narration text is rewritten. One WAV is generated per original JSON beat.
A configured voice model is required; this module never fabricates audio.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Any, Callable

from app.script_json import parse_documentary_json


class NarrationAudioError(RuntimeError):
    """Audio generation or validation failed."""


class TTSProviderNotConfigured(NarrationAudioError):
    """The requested local TTS provider is not configured."""


class PiperCLIProvider:
    provider_id = "piper_cli"
    provider_version = "1.0"

    def __init__(
        self,
        model_path: str | Path,
        *,
        executable: str = "piper",
        timeout_seconds: int = 180,
        runner: Callable[..., Any] = subprocess.run,
    ):
        self.model_path = Path(model_path).expanduser()
        self.executable = executable
        self.timeout_seconds = timeout_seconds
        self.runner = runner
        if timeout_seconds < 1:
            raise ValueError("timeout_seconds positive hona chahiye.")

    @classmethod
    def from_environment(cls) -> "PiperCLIProvider":
        model = os.environ.get("PIPER_MODEL", "").strip()
        executable = os.environ.get("PIPER_BIN", "piper").strip() or "piper"
        if not model:
            raise TTSProviderNotConfigured(
                "PIPER_MODEL configured nahi hai. Piper voice model ka local path set karein."
            )
        provider = cls(model, executable=executable)
        provider.validate_configuration()
        return provider

    def validate_configuration(self) -> None:
        if not self.model_path.is_file():
            raise TTSProviderNotConfigured(
                f"Piper voice model file nahi mili: {self.model_path}"
            )
        executable_path = shutil.which(self.executable)
        if executable_path is None and not Path(self.executable).is_file():
            raise TTSProviderNotConfigured(
                f"Piper executable nahi mila: {self.executable}"
            )

    def synthesize(self, text: str, destination: str | Path) -> dict[str, Any]:
        if not isinstance(text, str) or not text.strip():
            raise NarrationAudioError("Beat narration khaali hai.")
        if len(text) > 20000:
            raise NarrationAudioError("Ek beat ka narration 20,000 characters se zyada hai.")
        self.validate_configuration()
        output = Path(destination)
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", suffix=".txt", delete=False
        ) as text_file:
            text_file.write(text)
            text_path = Path(text_file.name)
        temporary_wav = output.with_name(output.stem + ".partial.wav")
        try:
            result = self.runner(
                [
                    self.executable,
                    "--model", str(self.model_path),
                    "--output_file", str(temporary_wav),
                ],
                input=text,
                text=True,
                capture_output=True,
                timeout=self.timeout_seconds,
                check=False,
            )
            if result.returncode != 0:
                detail = (getattr(result, "stderr", "") or "Piper command failed.")[-1000:]
                raise NarrationAudioError(detail)
            metadata = inspect_wav(temporary_wav)
            os.replace(temporary_wav, output)
            return {
                "path": str(output),
                "sha256": _sha256(output),
                **metadata,
            }
        except subprocess.TimeoutExpired as exc:
            raise NarrationAudioError("Piper audio generation timeout ho gaya.") from exc
        finally:
            text_path.unlink(missing_ok=True)
            temporary_wav.unlink(missing_ok=True)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def inspect_wav(path: str | Path) -> dict[str, Any]:
    audio_path = Path(path)
    if not audio_path.is_file() or audio_path.stat().st_size < 44:
        raise NarrationAudioError("TTS output valid WAV file nahi hai.")
    try:
        with wave.open(str(audio_path), "rb") as wav:
            channels = wav.getnchannels()
            sample_width = wav.getsampwidth()
            sample_rate = wav.getframerate()
            frames = wav.getnframes()
            compression = wav.getcomptype()
            if channels not in (1, 2) or sample_width not in (2, 3, 4):
                raise NarrationAudioError("WAV channel ya sample width supported nahi hai.")
            if sample_rate < 16000 or sample_rate > 96000 or frames <= 0:
                raise NarrationAudioError("WAV sample rate ya duration invalid hai.")
            if compression != "NONE":
                raise NarrationAudioError("Compressed WAV output supported nahi hai.")
            return {
                "channels": channels,
                "sample_width_bytes": sample_width,
                "sample_rate_hz": sample_rate,
                "frames": frames,
                "duration_seconds": round(frames / sample_rate, 3),
                "size_bytes": audio_path.stat().st_size,
                "format": "wav_pcm",
            }
    except (wave.Error, EOFError) as exc:
        raise NarrationAudioError("TTS output WAV read nahi ho saka.") from exc


def synthesize_documentary_beats(
    raw_json: str,
    provider: PiperCLIProvider,
    output_dir: str | Path,
) -> dict[str, Any]:
    """Generate one validated WAV per beat while preserving exact source text."""
    script = parse_documentary_json(raw_json)
    root = Path(output_dir)
    root.mkdir(parents=True, exist_ok=True)
    beat_results: list[dict[str, Any]] = []
    for index, beat in enumerate(script.beats, start=1):
        beat_id = str(beat["id"])
        safe_id = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in beat_id)[:80]
        filename = f"{index:03d}_{safe_id or 'beat'}.wav"
        text = beat["text"]
        output = provider.synthesize(text, root / filename)
        beat_results.append({
            "beat_id": beat_id,
            "chapter": beat["chapter"],
            "narration": text,
            "narration_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "audio": output,
        })
    return {
        "schema_version": "1.0",
        "provider_id": provider.provider_id,
        "provider_version": provider.provider_version,
        "voice_model": provider.model_path.name,
        "script_title": script.title,
        "beat_count": len(beat_results),
        "narration_preserved": True,
        "combined_audio_created": False,
        "audio_format": "wav_pcm",
        "beats": beat_results,
        "warnings": [
            "Audio is generated separately for each original JSON beat.",
            "No narration rewriting, timing alignment, background music or final mix is performed.",
            "Voice consistency depends on using the same Piper model and runtime configuration.",
        ],
    }


def write_audio_manifest(result: dict[str, Any], destination: str | Path) -> Path:
    path = Path(destination)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    os.replace(temporary, path)
    return path
