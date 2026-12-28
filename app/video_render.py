"""FFmpeg-based preview renderer for beat-level scene timelines.

Produces a playable editorial preview plus an SRT sidecar. This is not the
final motion-graphics/3D renderer and does not clear asset publication rights.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Callable

from app.narration_audio import inspect_wav
from app.visual_graphics import create_scene_overlay


class RenderError(RuntimeError):
    """Raised when preview rendering fails or produces invalid output."""


class RenderProviderNotConfigured(RenderError):
    """FFmpeg is missing from the worker runtime."""


def _safe_file(path_value: Any, root: Path, label: str) -> Path:
    if not isinstance(path_value, str) or not path_value.strip():
        raise RenderError(f"{label} path missing hai.")
    path = Path(path_value).resolve()
    if not path.is_relative_to(root.resolve()):
        raise RenderError(f"{label} approved storage folder ke bahar hai.")
    if not path.is_file():
        raise RenderError(f"{label} file nahi mili.")
    return path


def _srt_timestamp(seconds: float) -> str:
    milliseconds = max(0, round(seconds * 1000))
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    whole_seconds, millis = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{whole_seconds:02d},{millis:03d}"


def build_srt(scenes: list[dict[str, Any]]) -> str:
    blocks: list[str] = []
    for index, scene in enumerate(scenes, start=1):
        start = float(scene["start_seconds"])
        end = start + float(scene["duration_seconds"])
        caption = str(scene.get("caption_text", "")).strip()
        if not caption:
            continue
        blocks.append(
            f"{index}\n{_srt_timestamp(start)} --> {_srt_timestamp(end)}\n{caption}"
        )
    return "\n\n".join(blocks) + ("\n" if blocks else "")


class FFmpegPreviewRenderer:
    provider_id = "ffmpeg_preview"
    provider_version = "1.0"

    def __init__(
        self,
        *,
        executable: str = "ffmpeg",
        timeout_seconds: int = 900,
        runner: Callable[..., Any] = subprocess.run,
    ):
        if timeout_seconds < 1:
            raise ValueError("timeout_seconds positive hona chahiye.")
        self.executable = executable
        self.timeout_seconds = timeout_seconds
        self.runner = runner

    @classmethod
    def from_environment(cls) -> "FFmpegPreviewRenderer":
        executable = os.environ.get("FFMPEG_BIN", "ffmpeg").strip() or "ffmpeg"
        if shutil.which(executable) is None and not Path(executable).is_file():
            raise RenderProviderNotConfigured(
                "FFmpeg executable nahi mila. Worker machine par FFmpeg install karein ya FFMPEG_BIN set karein."
            )
        return cls(executable=executable)

    def _run(self, command: list[str]) -> None:
        try:
            result = self.runner(
                command,
                capture_output=True,
                text=True,
                timeout=self.timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise RenderError("FFmpeg preview render timeout ho gaya.") from exc
        if result.returncode != 0:
            detail = (getattr(result, "stderr", "") or "FFmpeg command failed.")[-1500:]
            raise RenderError(detail)

    def render(
        self,
        timeline: dict[str, Any],
        output_dir: str | Path,
        *,
        audio_root: str | Path,
        asset_root: str | Path,
        width: int = 1280,
        height: int = 720,
        fps: int = 30,
    ) -> dict[str, Any]:
        if width < 320 or height < 180 or width > 3840 or height > 2160:
            raise ValueError("Preview resolution 320x180 se 3840x2160 ke beech honi chahiye.")
        if fps not in (24, 25, 30, 50, 60):
            raise ValueError("Unsupported preview frame rate.")
        scenes = timeline.get("scenes")
        if not isinstance(scenes, list) or not scenes:
            raise RenderError("Timeline mein render karne ke liye scenes nahi hain.")
        if timeline.get("publication_allowed") is not False:
            raise RenderError("Preview renderer ko explicit rights-pending timeline chahiye.")
        destination = Path(output_dir).resolve()
        destination.mkdir(parents=True, exist_ok=True)
        audio_base = Path(audio_root).resolve()
        asset_base = Path(asset_root).resolve()
        segment_paths: list[Path] = []
        missing_visuals = 0
        total_duration = 0.0
        overlay_manifests: list[dict[str, Any]] = []

        with tempfile.TemporaryDirectory(prefix="doc-render-", dir=destination) as temp_dir:
            temp_root = Path(temp_dir)
            for index, scene in enumerate(scenes, start=1):
                duration = float(scene.get("duration_seconds", 0))
                if duration <= 0 or duration > 900:
                    raise RenderError(f"Scene {index} duration invalid hai.")
                audio_path = _safe_file(scene.get("audio_path"), audio_base, f"Scene {index} audio")
                audio_metadata = inspect_wav(audio_path)
                expected_audio_hash = scene.get("audio_sha256")
                actual_audio_hash = hashlib.sha256(audio_path.read_bytes()).hexdigest()
                if expected_audio_hash != actual_audio_hash:
                    raise RenderError(f"Scene {index} audio checksum mismatch.")
                if abs(audio_metadata["duration_seconds"] - duration) > 0.02:
                    raise RenderError(f"Scene {index} audio duration timeline se match nahi karti.")

                segment = temp_root / f"scene_{index:04d}.mp4"
                overlay_path = temp_root / f"overlay_{index:04d}.png"
                overlay_manifest = create_scene_overlay(scene, overlay_path, width=width, height=height, scene_number=index, total_scenes=len(scenes))
                overlay_manifests.append(overlay_manifest)
                asset = scene.get("visual_asset")
                if asset:
                    image_path = _safe_file(asset.get("path"), asset_base, f"Scene {index} visual")
                    expected_image_hash = asset.get("sha256")
                    actual_image_hash = hashlib.sha256(image_path.read_bytes()).hexdigest()
                    if expected_image_hash != actual_image_hash:
                        raise RenderError(f"Scene {index} visual checksum mismatch.")
                    video_input = ["-loop", "1", "-framerate", str(fps), "-i", str(image_path)]
                    video_filter = (
                        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
                        f"crop={width}:{height},"
                        f"zoompan=z='min(zoom+0.00035,1.06)':"
                        f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
                        f"d=1:s={width}x{height}:fps={fps},"
                        "format=yuv420p"
                    )
                else:
                    missing_visuals += 1
                    video_input = [
                        "-f", "lavfi", "-i",
                        f"color=c=0x101820:s={width}x{height}:r={fps}:d={duration}",
                    ]
                    video_filter = "format=yuv420p"

                command = [
                    self.executable, "-y", *video_input,
                    "-loop", "1", "-framerate", str(fps), "-i", str(overlay_path),
                    "-i", str(audio_path),
                    "-filter_complex",
                    f"[0:v]{video_filter}[base];[1:v]format=rgba[overlay];"
                    "[base][overlay]overlay=0:0:format=auto,format=yuv420p[vout]",
                    "-map", "[vout]", "-map", "2:a:0",
                    "-t", f"{duration:.3f}",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                    "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "192k",
                    "-movflags", "+faststart",
                    str(segment),
                ]
                self._run(command)
                if not segment.is_file() or segment.stat().st_size < 12:
                    raise RenderError(f"Scene {index} ka MP4 segment create nahi hua.")
                segment_paths.append(segment)
                total_duration += duration

            concat_file = temp_root / "concat.txt"
            concat_entries = []
            for path in segment_paths:
                normalized_path = path.as_posix()
                if "'" in normalized_path or "\n" in normalized_path:
                    raise RenderError("Temporary render path concat format ke liye supported nahi hai.")
                concat_entries.append(f"file '{normalized_path}'\n")
            concat_file.write_text("".join(concat_entries), encoding="utf-8")
            final_path = destination / "preview.mp4"
            temporary_output = destination / "preview.partial.mp4"
            concat_command = [
                self.executable, "-y",
                "-f", "concat", "-safe", "0", "-i", str(concat_file),
                "-c", "copy", "-movflags", "+faststart",
                str(temporary_output),
            ]
            self._run(concat_command)
            if not temporary_output.is_file() or temporary_output.stat().st_size < 12:
                raise RenderError("Final MP4 preview create nahi hua.")
            signature = temporary_output.read_bytes()[:12]
            if len(signature) < 8 or signature[4:8] != b"ftyp":
                raise RenderError("FFmpeg output valid MP4 container nahi hai.")
            os.replace(temporary_output, final_path)

        srt_path = destination / "captions.srt"
        srt_path.write_text(build_srt(scenes), encoding="utf-8")
        return {
            "provider_id": self.provider_id,
            "provider_version": self.provider_version,
            "video_path": str(final_path),
            "video_sha256": hashlib.sha256(final_path.read_bytes()).hexdigest(),
            "video_size_bytes": final_path.stat().st_size,
            "caption_path": str(srt_path),
            "scene_count": len(scenes),
            "missing_visual_count": missing_visuals,
            "graphics_engine": "editorial_lower_third_v1",
            "graphics_scene_count": len(overlay_manifests),
            "chart_scene_count": sum(item["chart_type"] is not None for item in overlay_manifests),
            "diagram_scene_count": sum(item["diagram_title"] is not None for item in overlay_manifests),
            "graphics_types": sorted({item["graphic_type"] for item in overlay_manifests}),
            "duration_seconds": round(total_duration, 3),
            "resolution": f"{width}x{height}",
            "fps": fps,
            "codec": "h264+aac",
            "render_kind": "preview_only",
            "publication_allowed": False,
            "warnings": [
                "Preview uses still images with subtle Ken Burns movement and generated chapter/title/keyword lower-thirds; advanced motion graphics and 3D scenes are not rendered.",
                "Captions are provided as an SRT sidecar and are not word-aligned.",
                "Missing visuals render as a neutral slate and must be fixed before publication.",
                "All NASA preview assets remain rights-review-required.",
            ],
        }
