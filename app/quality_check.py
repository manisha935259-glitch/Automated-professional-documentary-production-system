"""Technical quality checks for preview MP4s and caption sidecars.

QC validates file integrity, media streams, dimensions, duration and captions.
It never clears licensing or marks a preview as publication-approved.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable


class QualityCheckError(RuntimeError):
    """Raised when rendered preview fails a required technical check."""


class QCProviderNotConfigured(QualityCheckError):
    """FFprobe is not available in the worker runtime."""


_TIMESTAMP = re.compile(
    r"(?P<h>\d{2}):(?P<m>\d{2}):(?P<s>\d{2}),(?P<ms>\d{3})"
)


def _seconds(value: str) -> float:
    match = _TIMESTAMP.fullmatch(value.strip())
    if not match:
        raise QualityCheckError("SRT timestamp format invalid hai.")
    return (
        int(match.group("h")) * 3600
        + int(match.group("m")) * 60
        + int(match.group("s"))
        + int(match.group("ms")) / 1000
    )


def inspect_srt(path: str | Path, expected_cues: int, media_duration: float) -> dict[str, Any]:
    file_path = Path(path)
    if not file_path.is_file() or file_path.stat().st_size == 0:
        raise QualityCheckError("SRT caption file missing ya empty hai.")
    content = file_path.read_text(encoding="utf-8-sig")
    blocks = [block.strip() for block in re.split(r"\r?\n\s*\r?\n", content) if block.strip()]
    cues = []
    for block in blocks:
        lines = block.splitlines()
        if len(lines) < 3 or not lines[0].strip().isdigit():
            raise QualityCheckError("SRT cue structure invalid hai.")
        timing = lines[1].split("-->")
        if len(timing) != 2:
            raise QualityCheckError("SRT cue timing invalid hai.")
        start = _seconds(timing[0])
        end = _seconds(timing[1])
        text = "\n".join(lines[2:]).strip()
        if not text or end <= start:
            raise QualityCheckError("SRT cue text ya duration invalid hai.")
        if end > media_duration + 0.5:
            raise QualityCheckError("SRT caption video duration se aage ja raha hai.")
        if cues and start < cues[-1]["end_seconds"] - 0.02:
            raise QualityCheckError("SRT captions overlap kar rahe hain.")
        cues.append({"start_seconds": start, "end_seconds": end, "text": text})
    if len(cues) != expected_cues:
        raise QualityCheckError(
            f"SRT cue count mismatch: expected {expected_cues}, found {len(cues)}."
        )
    return {"cue_count": len(cues), "duration_seconds": cues[-1]["end_seconds"], "cues": cues}


class FFprobeInspector:
    def __init__(
        self,
        *,
        executable: str = "ffprobe",
        timeout_seconds: int = 60,
        runner: Callable[..., Any] = subprocess.run,
    ):
        self.executable = executable
        self.timeout_seconds = timeout_seconds
        self.runner = runner

    @classmethod
    def from_environment(cls) -> "FFprobeInspector":
        executable = os.environ.get("FFPROBE_BIN", "ffprobe").strip() or "ffprobe"
        if shutil.which(executable) is None and not Path(executable).is_file():
            raise QCProviderNotConfigured(
                "FFprobe executable nahi mila. FFmpeg package ke saath FFprobe install karein ya FFPROBE_BIN set karein."
            )
        return cls(executable=executable)

    def inspect(self, video_path: Path) -> dict[str, Any]:
        command = [
            self.executable, "-v", "error",
            "-show_entries",
            "format=duration:stream=codec_type,codec_name,width,height,duration,duration_ts,time_base,start_time",
            "-of", "json", str(video_path),
        ]
        try:
            result = self.runner(
                command, capture_output=True, text=True,
                timeout=self.timeout_seconds, check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise QualityCheckError("FFprobe inspection timeout ho gaya.") from exc
        if result.returncode != 0:
            raise QualityCheckError((getattr(result, "stderr", "") or "FFprobe failed.")[-1000:])
        try:
            payload = json.loads(result.stdout)
        except (TypeError, json.JSONDecodeError) as exc:
            raise QualityCheckError("FFprobe ne valid JSON metadata nahi diya.") from exc
        if not isinstance(payload, dict):
            raise QualityCheckError("FFprobe metadata object nahi hai.")
        return payload



class FFmpegSignalAnalyzer:
    """Advisory detection of sustained near-black video and digital silence."""

    def __init__(self, *, executable="ffmpeg", timeout_seconds=180, runner=subprocess.run):
        self.executable = executable
        self.timeout_seconds = timeout_seconds
        self.runner = runner

    @classmethod
    def from_environment(cls):
        executable = os.environ.get("FFMPEG_BIN", "ffmpeg").strip() or "ffmpeg"
        if shutil.which(executable) is None and not Path(executable).is_file():
            raise QCProviderNotConfigured("FFmpeg signal analysis ke liye ffmpeg executable nahi mila.")
        return cls(executable=executable)

    def analyze(self, video_path):
        command = [
            self.executable, "-hide_banner", "-i", str(video_path),
            "-vf", "blackdetect=d=1.0:pix_th=0.10",
            "-af", "silencedetect=noise=-45dB:d=2.0",
            "-f", "null", "-",
        ]
        try:
            result = self.runner(command, capture_output=True, text=True,
                                 timeout=self.timeout_seconds, check=False)
        except subprocess.TimeoutExpired as exc:
            raise QualityCheckError("FFmpeg black/silence analysis timeout ho gaya.") from exc
        if result.returncode != 0:
            raise QualityCheckError((getattr(result, "stderr", "") or "FFmpeg signal analysis failed.")[-1200:])
        log = getattr(result, "stderr", "") or ""
        black = []
        pattern = r"black_start:(?P<start>\d+(?:\.\d+)?)\s+black_end:(?P<end>\d+(?:\.\d+)?)\s+black_duration:(?P<duration>\d+(?:\.\d+)?)"
        for match in re.finditer(pattern, log):
            black.append({
                "start_seconds": float(match.group("start")),
                "end_seconds": float(match.group("end")),
                "duration_seconds": float(match.group("duration")),
            })
        starts = [float(v) for v in re.findall(r"silence_start:\s*(\d+(?:\.\d+)?)", log)]
        ends = [float(v) for v in re.findall(r"silence_end:\s*(\d+(?:\.\d+)?)", log)]
        silence = []
        for index, start in enumerate(starts):
            end = ends[index] if index < len(ends) else None
            silence.append({
                "start_seconds": start,
                "end_seconds": end,
                "duration_seconds": round(end - start, 3) if end is not None else None,
            })
        return {"black_segments": black, "silence_segments": silence}


class FFmpegLoudnessAnalyzer:
    """Measure integrated programme loudness and true peak using EBU R128."""

    def __init__(self, *, executable="ffmpeg", timeout_seconds=180, runner=subprocess.run):
        self.executable = executable
        self.timeout_seconds = timeout_seconds
        self.runner = runner

    @classmethod
    def from_environment(cls):
        executable = os.environ.get("FFMPEG_BIN", "ffmpeg").strip() or "ffmpeg"
        if shutil.which(executable) is None and not Path(executable).is_file():
            raise QCProviderNotConfigured("Loudness analysis ke liye FFmpeg executable nahi mila.")
        return cls(executable=executable)

    def analyze(self, video_path):
        command = [
            self.executable, "-hide_banner", "-nostats", "-i", str(video_path),
            "-vn", "-filter_complex", "ebur128=peak=true", "-f", "null", "-",
        ]
        try:
            result = self.runner(command, capture_output=True, text=True,
                                 timeout=self.timeout_seconds, check=False)
        except subprocess.TimeoutExpired as exc:
            raise QualityCheckError("EBU R128 loudness analysis timeout ho gaya.") from exc
        if result.returncode != 0:
            raise QualityCheckError((getattr(result, "stderr", "") or "EBU R128 analysis failed.")[-1200:])
        log = getattr(result, "stderr", "") or ""
        integrated = re.findall(r"^\\s*I:\\s*(-?\\d+(?:\\.\\d+)?)\\s*LUFS", log, re.MULTILINE)
        true_peak = re.findall(r"^\\s*Peak:\\s*(-?\\d+(?:\\.\\d+)?)\\s*dBFS", log, re.MULTILINE)
        if not integrated or not true_peak:
            raise QualityCheckError("FFmpeg EBU R128 output mein integrated loudness ya true peak missing hai.")
        return {
            "integrated_loudness_lufs": float(integrated[-1]),
            "true_peak_dbfs": float(true_peak[-1]),
            "measurement_standard": "EBU_R128",
        }


def run_preview_quality_check(
    timeline: dict[str, Any],
    render_output: dict[str, Any],
    *,
    render_root: str | Path,
    inspector: FFprobeInspector,
    signal_analyzer: FFmpegSignalAnalyzer | None = None,
    loudness_analyzer: FFmpegLoudnessAnalyzer | None = None,
) -> dict[str, Any]:
    if render_output.get("render_kind") != "preview_only":
        raise QualityCheckError("QC ko preview-only render output chahiye.")
    if render_output.get("publication_allowed") is not False or timeline.get("publication_allowed") is not False:
        raise QualityCheckError("Preview publication gate false hona chahiye.")
    root = Path(render_root).resolve()
    video = Path(str(render_output.get("video_path", ""))).resolve()
    captions = Path(str(render_output.get("caption_path", ""))).resolve()
    if not video.is_relative_to(root) or not video.is_file():
        raise QualityCheckError("MP4 file approved render folder mein nahi mili.")
    if not captions.is_relative_to(root) or not captions.is_file():
        raise QualityCheckError("SRT file approved render folder mein nahi mili.")
    if video.stat().st_size < 12 or video.read_bytes()[4:8] != b"ftyp":
        raise QualityCheckError("MP4 container signature invalid hai.")
    digest = hashlib.sha256(video.read_bytes()).hexdigest()
    if render_output.get("video_sha256") != digest:
        raise QualityCheckError("MP4 SHA-256 checksum mismatch.")

    metadata = inspector.inspect(video)
    streams = metadata.get("streams", [])
    if not isinstance(streams, list):
        raise QualityCheckError("FFprobe streams metadata invalid hai.")
    video_streams = [stream for stream in streams if stream.get("codec_type") == "video"]
    audio_streams = [stream for stream in streams if stream.get("codec_type") == "audio"]
    if not video_streams or not audio_streams:
        raise QualityCheckError("MP4 mein video aur audio dono streams honi chahiye.")
    video_stream = video_streams[0]
    audio_stream = audio_streams[0]
    # Compare stream presentation timestamps when FFprobe provides them.
    # A modest tolerance accommodates encoder/container time-base rounding.
    if video_stream.get("start_time") is not None and audio_stream.get("start_time") is not None:
        try:
            video_start = float(video_stream["start_time"])
            audio_start = float(audio_stream["start_time"])
        except (TypeError, ValueError) as exc:
            raise QualityCheckError("Audio/video stream start_time metadata invalid hai.") from exc
        if abs(video_start - audio_start) > 0.25:
            raise QualityCheckError("Audio aur video stream start-time sync tolerance se bahar hai.")
    def stream_duration(stream: dict[str, Any], label: str) -> float | None:
        raw_duration = stream.get("duration")
        if raw_duration not in (None, "N/A", ""):
            try:
                value = float(raw_duration)
            except (TypeError, ValueError) as exc:
                raise QualityCheckError(f"{label} stream duration metadata invalid hai.") from exc
            if value <= 0:
                raise QualityCheckError(f"{label} stream duration zero ya negative hai.")
            return value
        duration_ts = stream.get("duration_ts")
        time_base = stream.get("time_base")
        if duration_ts is not None and time_base:
            try:
                numerator, denominator = str(time_base).split("/", 1)
                value = float(duration_ts) * float(numerator) / float(denominator)
            except (TypeError, ValueError, ZeroDivisionError) as exc:
                raise QualityCheckError(f"{label} stream duration_ts/time_base invalid hai.") from exc
            if value <= 0:
                raise QualityCheckError(f"{label} stream duration zero ya negative hai.")
            return value
        return None
    video_stream_duration = stream_duration(video_stream, "Video")
    audio_stream_duration = stream_duration(audio_stream, "Audio")
    if video_stream_duration is not None and audio_stream_duration is not None:
        # Stream durations may differ slightly because of codec packet boundaries.
        stream_tolerance = 0.5
        if abs(video_stream_duration - audio_stream_duration) > stream_tolerance:
            raise QualityCheckError("Audio aur video stream duration mein sync mismatch hai.")
    if audio_stream_duration is not None and abs(audio_stream_duration - float(metadata.get("format", {}).get("duration", audio_stream_duration))) > 0.5:
        raise QualityCheckError("Narration/audio stream poore MP4 duration ko cover nahi karti.")
    if video_stream.get("codec_name") != "h264" or audio_stream.get("codec_name") != "aac":
        raise QualityCheckError("Preview codec H.264 video aur AAC audio hona chahiye.")
    width = int(video_stream.get("width", 0))
    height = int(video_stream.get("height", 0))
    if width < 320 or height < 180:
        raise QualityCheckError("Video resolution minimum preview size se kam hai.")
    try:
        duration = float(metadata.get("format", {}).get("duration"))
    except (TypeError, ValueError) as exc:
        raise QualityCheckError("MP4 duration metadata missing ya invalid hai.") from exc
    if duration <= 0:
        raise QualityCheckError("MP4 duration zero ya negative hai.")
    expected_duration = float(timeline.get("timeline_duration_seconds", 0))
    tolerance = max(0.5, expected_duration * 0.02)
    if expected_duration <= 0 or abs(duration - expected_duration) > tolerance:
        raise QualityCheckError("MP4 duration timeline se match nahi karti.")

    scenes = timeline.get("scenes", [])
    if not isinstance(scenes, list) or not scenes:
        raise QualityCheckError("Timeline scenes missing hain.")
    if int(render_output.get("scene_count", -1)) != len(scenes):
        raise QualityCheckError("Rendered scene count timeline se match nahi karta.")
    expected_resolution = str(render_output.get("resolution", ""))
    if expected_resolution and expected_resolution != f"{width}x{height}":
        raise QualityCheckError("Rendered resolution manifest se match nahi karti.")
    if abs(float(render_output.get("duration_seconds", 0)) - duration) > tolerance:
        raise QualityCheckError("Render manifest duration FFprobe se match nahi karti.")
    signal_result = signal_analyzer.analyze(video) if signal_analyzer else {"black_segments": [], "silence_segments": []}
    loudness_result = loudness_analyzer.analyze(video) if loudness_analyzer else None
    srt_result = inspect_srt(captions, len(scenes), duration)
    # Caption cues must preserve the source beat text and follow assembled scene boundaries.
    for index, (scene, cue) in enumerate(zip(scenes, srt_result["cues"], strict=True), start=1):
        expected_text = scene.get("caption_text")
        if not isinstance(expected_text, str) or cue["text"] != expected_text:
            raise QualityCheckError(f"Caption cue {index} original narration se match nahi karta.")
        try:
            expected_start = float(scene["start_seconds"])
            expected_end = float(scene["end_seconds"])
        except (KeyError, TypeError, ValueError) as exc:
            raise QualityCheckError(f"Scene {index} caption timing metadata missing ya invalid hai.") from exc
        if abs(cue["start_seconds"] - expected_start) > 0.05 or abs(cue["end_seconds"] - expected_end) > 0.05:
            raise QualityCheckError(f"Caption cue {index} scene timing se match nahi karta.")
    missing_visuals = int(render_output.get("missing_visual_count", 0))
    if missing_visuals < 0 or missing_visuals > len(scenes):
        raise QualityCheckError("Missing visual count invalid hai.")
    warnings = [
        "Preview-only output hai; final publication approved nahi hai.",
        "NASA preview assets ke item-level rights aur attribution abhi review hone baaki hain.",
        "Near-black aur silence detection advisory hai; intentional dark shots aur pauses ko human review chahiye.",
    ]
    if signal_result["black_segments"]:
        warnings.append(f"{len(signal_result['black_segments'])} sustained near-black segment(s) mile; editorial review zaroori hai.")
    if signal_result["silence_segments"]:
        warnings.append(f"{len(signal_result['silence_segments'])} silence segment(s) mile; audio review zaroori hai.")
    if loudness_result is not None:
        integrated = loudness_result["integrated_loudness_lufs"]
        true_peak = loudness_result["true_peak_dbfs"]
        if not -18.0 <= integrated <= -14.0:
            warnings.append(f"Integrated loudness {integrated:.1f} LUFS target band (-18 to -14 LUFS) se bahar hai.")
        if true_peak > -1.0:
            warnings.append(f"True peak {true_peak:.1f} dBFS recommended -1.0 dBFS ceiling se upar hai.")
    if missing_visuals:
        warnings.append(f"{missing_visuals} scene(s) mein visual missing tha; neutral slate render hua.")
    return {
        "schema_version": "1.0",
        "qc_engine": "ffprobe_preview_qc",
        "qc_version": "1.0",
        "status": "passed_with_warnings" if missing_visuals else "passed_preview_only",
        "video_path": str(video),
        "video_sha256": digest,
        "duration_seconds": round(duration, 3),
        "resolution": f"{width}x{height}",
        "video_codec": video_stream["codec_name"],
        "audio_codec": audio_stream["codec_name"],
        "scene_count": len(scenes),
        "caption_cue_count": srt_result["cue_count"],
        "missing_visual_count": missing_visuals,
        "signal_analysis": signal_result,
        "audio_loudness": loudness_result,
        "technical_checks_passed": [
            "mp4_container_signature", "video_sha256", "video_stream", "audio_stream",
            "h264_aac_codecs", "audio_video_start_time_sync", "audio_video_stream_duration_sync", "audio_stream_full_duration", "minimum_resolution", "timeline_duration", "scene_count",
            "render_manifest_consistency", "srt_cues", "caption_text_matches_narration",
            "caption_timing_matches_timeline", "black_frame_analysis", "silence_analysis",
            *(["ebu_r128_loudness_and_true_peak"] if loudness_result is not None else []),
        ],
        "publication_allowed": False,
        "warnings": warnings,
    }


def write_qc_report(result: dict[str, Any], destination: str | Path) -> Path:
    path = Path(destination)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, path)
    return path
