"""Render validated documentary timelines through the Remotion scene engine.

The adapter copies only checksum-verified media into a job-scoped public
directory and passes relative public URLs to Remotion. It never exposes
arbitrary filesystem paths to the browser composition.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import subprocess
from fractions import Fraction
from pathlib import Path
from typing import Any, Callable

from app.video_render import (
    FFmpegPreviewRenderer,
    RenderError,
    RenderProviderNotConfigured,
    build_srt,
)


class RemotionProviderNotConfigured(RenderProviderNotConfigured):
    """Node, npm, or the installed Remotion project is missing."""


def _safe_file(path_value: Any, root: Path, label: str) -> Path:
    if not isinstance(path_value, str) or not path_value.strip():
        raise RenderError(f"{label} path missing hai.")
    path = Path(path_value).resolve()
    if not path.is_relative_to(root.resolve()):
        raise RenderError(f"{label} approved storage folder ke bahar hai.")
    if not path.is_file():
        raise RenderError(f"{label} file nahi mili.")
    return path


def _copy_verified(
    path_value: Any,
    expected_sha256: Any,
    *,
    approved_root: Path,
    public_root: Path,
    subdirectory: str,
    label: str,
    allowed_extensions: set[str],
) -> tuple[str, dict[str, Any]]:
    source = _safe_file(path_value, approved_root, label)
    extension = source.suffix.lower()
    if extension not in allowed_extensions:
        raise RenderError(f"{label} file format supported nahi hai: {extension}")
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    if not isinstance(expected_sha256, str) or digest != expected_sha256:
        raise RenderError(f"{label} checksum mismatch.")
    target_dir = public_root / subdirectory
    target_dir.mkdir(parents=True, exist_ok=True)
    filename = digest + extension
    target = target_dir / filename
    if not target.exists():
        shutil.copy2(source, target)
    elif hashlib.sha256(target.read_bytes()).hexdigest() != digest:
        raise RenderError(f"{label} public cache checksum mismatch.")
    relative = subdirectory + "/" + filename
    return relative, {
        "kind": label,
        "source_sha256": digest,
        "public_path": relative,
        "size_bytes": target.stat().st_size,
    }


def _scene_title(scene: dict[str, Any]) -> str:
    direction = scene.get("visual_direction", {})
    if isinstance(direction, dict):
        titles = direction.get("title_must", [])
        if isinstance(titles, list):
            for item in titles:
                if isinstance(item, str) and item.strip():
                    return item.strip()
        description = direction.get("scene")
        if isinstance(description, str) and description.strip():
            return description.strip()
    chapter = scene.get("chapter")
    return chapter.strip() if isinstance(chapter, str) and chapter.strip() else "Scene"


def _chart_props(data: Any) -> dict[str, Any] | None:
    if not isinstance(data, dict) or "chart" not in data:
        return None
    chart = data["chart"]
    if not isinstance(chart, dict) or not isinstance(chart.get("title"), str):
        raise RenderError("Remotion chart title/object invalid hai.")
    points = chart.get("points")
    if not isinstance(points, list) or not 2 <= len(points) <= 6:
        raise RenderError("Remotion chart mein 2 se 6 points hone chahiye.")
    labels: set[str] = set()
    normalized = []
    for point in points:
        if not isinstance(point, dict):
            raise RenderError("Remotion chart point object hona chahiye.")
        label = point.get("label")
        value = point.get("value")
        if (
            not isinstance(label, str) or not label.strip() or label in labels
            or isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(float(value)) or float(value) < 0
        ):
            raise RenderError("Remotion chart labels unique aur values valid hone chahiye.")
        labels.add(label)
        normalized.append({"label": label, "value": float(value)})
    return {
        "title": chart["title"],
        "unit": chart.get("unit", ""),
        "points": normalized,
    }


def _diagram_props(data: Any) -> dict[str, Any] | None:
    if not isinstance(data, dict) or "diagram" not in data:
        return None
    diagram = data["diagram"]
    if not isinstance(diagram, dict) or not isinstance(diagram.get("title"), str):
        raise RenderError("Remotion diagram title/object invalid hai.")
    nodes = diagram.get("nodes")
    if not isinstance(nodes, list) or not 2 <= len(nodes) <= 5:
        raise RenderError("Remotion diagram mein 2 se 5 nodes hone chahiye.")
    normalized = []
    seen: set[str] = set()
    for node in nodes:
        if not isinstance(node, dict):
            raise RenderError("Remotion diagram node object hona chahiye.")
        node_id = node.get("id")
        label = node.get("label")
        if (
            not isinstance(node_id, str) or not node_id.strip() or node_id in seen
            or not isinstance(label, str) or not label.strip()
        ):
            raise RenderError("Remotion diagram node IDs unique aur labels non-empty hone chahiye.")
        seen.add(node_id)
        normalized.append({"id": node_id, "label": label})
    return {"title": diagram["title"], "nodes": normalized}


def _callout_props(data: Any) -> list[dict[str, Any]]:
    if not isinstance(data, dict) or "callouts" not in data:
        return []
    callouts = data["callouts"]
    if not isinstance(callouts, list) or not 1 <= len(callouts) <= 3:
        raise RenderError("Remotion callouts mein 1 se 3 annotations hone chahiye.")
    normalized = []
    for item in callouts:
        if not isinstance(item, dict):
            raise RenderError("Remotion callout object hona chahiye.")
        label = item.get("label")
        x, y = item.get("x"), item.get("y")
        if (
            not isinstance(label, str) or not label.strip() or len(label) > 72
            or isinstance(x, bool) or not isinstance(x, (int, float))
            or isinstance(y, bool) or not isinstance(y, (int, float))
            or not math.isfinite(float(x)) or not math.isfinite(float(y))
            or not 3 <= float(x) <= 97 or not 5 <= float(y) <= 90
        ):
            raise RenderError("Callout label aur normalized x/y coordinates invalid hain.")
        detail = item.get("detail", "")
        if not isinstance(detail, str) or len(detail) > 140:
            raise RenderError("Callout detail string aur 140 characters se kam hona chahiye.")
        normalized.append({"label": label.strip(), "detail": detail.strip(), "x": float(x), "y": float(y)})
    return normalized


def _route_map_props(data: Any) -> dict[str, Any] | None:
    """Validate an offline vector route map with 2–8 ordered geographic points."""
    if not isinstance(data, dict) or "route_map" not in data:
        return None
    route_map = data["route_map"]
    if not isinstance(route_map, dict):
        raise RenderError("Remotion route_map object hona chahiye.")
    title, points = route_map.get("title"), route_map.get("points")
    if not isinstance(title, str) or not title.strip() or len(title) > 90:
        raise RenderError("Remotion route_map title invalid hai.")
    if not isinstance(points, list) or not 2 <= len(points) <= 8:
        raise RenderError("Remotion route_map mein 2 se 8 ordered points hone chahiye.")
    normalized, seen = [], set()
    for point in points:
        if not isinstance(point, dict):
            raise RenderError("Remotion route_map point object hona chahiye.")
        pid, label, lat, lon = point.get("id"), point.get("label"), point.get("lat"), point.get("lon")
        if (not isinstance(pid, str) or not pid.strip() or pid in seen
            or not isinstance(label, str) or not label.strip() or len(label) > 64
            or isinstance(lat, bool) or not isinstance(lat, (int, float))
            or isinstance(lon, bool) or not isinstance(lon, (int, float))
            or not math.isfinite(float(lat)) or not math.isfinite(float(lon))
            or not -90 <= float(lat) <= 90 or not -180 <= float(lon) <= 180):
            raise RenderError("Remotion route_map point IDs, labels ya geographic coordinates invalid hain.")
        seen.add(pid)
        normalized.append({"id": pid, "label": label.strip(), "lat": float(lat), "lon": float(lon)})
    return {"title": title.strip(), "points": normalized}


class RemotionPreviewRenderer:
    provider_id = "remotion_preview"
    provider_version = "4.0.551"

    def __init__(
        self,
        *,
        project_root: str | Path,
        npm_executable: str = "npm",
        ffprobe_executable: str = "ffprobe",
        timeout_seconds: int = 3600,
        runner: Callable[..., Any] = subprocess.run,
    ):
        if timeout_seconds < 1:
            raise ValueError("timeout_seconds positive hona chahiye.")
        self.project_root = Path(project_root).resolve()
        self.npm_executable = npm_executable
        self.ffprobe_executable = ffprobe_executable
        self.timeout_seconds = timeout_seconds
        self.runner = runner

    @classmethod
    def from_environment(cls) -> "RemotionPreviewRenderer":
        project_root = Path(
            os.environ.get(
                "REMOTION_PROJECT_DIR",
                Path(__file__).resolve().parents[1] / "remotion",
            )
        ).resolve()
        npm_executable = os.environ.get("NPM_BIN", "npm").strip() or "npm"
        node_executable = os.environ.get("NODE_BIN", "node").strip() or "node"
        if shutil.which(node_executable) is None:
            raise RemotionProviderNotConfigured(
                "Node.js nahi mila. Remotion render ke liye Node.js 22 install karein."
            )
        if shutil.which(npm_executable) is None:
            raise RemotionProviderNotConfigured(
                "npm nahi mila. Node.js ke saath npm install hona chahiye."
            )
        ffprobe_executable = os.environ.get("FFPROBE_BIN", "ffprobe").strip() or "ffprobe"
        if shutil.which(ffprobe_executable) is None:
            raise RemotionProviderNotConfigured(
                "ffprobe nahi mila. MP4 audio/video quality check ke liye FFmpeg install karein."
            )
        package_file = project_root / "package.json"
        remotion_cli = project_root / "node_modules" / ".bin" / "remotion"
        if not package_file.is_file() or not remotion_cli.is_file():
            raise RemotionProviderNotConfigured(
                "Remotion dependencies install nahi hain. remotion folder mein npm install chalayein."
            )
        return cls(project_root=project_root, npm_executable=npm_executable, ffprobe_executable=ffprobe_executable)

    def _probe_source_video(self, path: Path) -> dict[str, Any]:
        command = [
            self.ffprobe_executable, "-v", "error", "-show_entries",
            "format=duration:stream=codec_type,codec_name,width,height,r_frame_rate",
            "-of", "json", str(path),
        ]
        try:
            result = self.runner(
                command, capture_output=True, text=True,
                timeout=min(self.timeout_seconds, 120), check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise RenderError("Source video ffprobe timeout ho gaya.") from exc
        if result.returncode != 0:
            raise RenderError(
                "Source video metadata read nahi ho saka: "
                + (getattr(result, "stderr", "") or "")[-1200:]
            )
        try:
            metadata = json.loads(result.stdout or "{}")
            streams = metadata["streams"]
            video = next(item for item in streams if item.get("codec_type") == "video")
            duration = float(metadata["format"]["duration"])
            width = int(video["width"])
            height = int(video["height"])
            fps = float(Fraction(video["r_frame_rate"]))
            codec = video["codec_name"]
        except (KeyError, TypeError, ValueError, StopIteration, ZeroDivisionError) as exc:
            raise RenderError("Source video mein valid duration/video metadata nahi hai.") from exc
        if (
            not math.isfinite(duration) or duration <= 0
            or width < 320 or height < 180
            or not math.isfinite(fps) or fps <= 0
            or codec != "h264"
        ):
            raise RenderError(
                "Source video unsupported hai: H.264, valid duration aur kam se kam 320x180 chahiye."
            )
        return {
            "duration_seconds": round(duration, 3),
            "width": width,
            "height": height,
            "fps": round(fps, 3),
            "video_codec": codec,
        }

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
        if timeline.get("publication_allowed") is not False:
            raise RenderError("Remotion preview rights-pending gate false hona chahiye.")
        if width < 320 or height < 180 or width * 9 != height * 16:
            raise ValueError("Remotion preview resolution 16:9 aur kam se kam 320x180 honi chahiye.")
        if not 1 <= fps <= 60:
            raise ValueError("Remotion frame rate 1 se 60 ke beech hona chahiye.")
        scenes = timeline.get("scenes")
        if not isinstance(scenes, list) or not scenes:
            raise RenderError("Remotion timeline mein scenes hone chahiye.")

        destination = Path(output_dir).resolve()
        destination.mkdir(parents=True, exist_ok=True)
        public_root = destination / "remotion-public"
        public_root.mkdir(parents=True, exist_ok=True)
        audio_base = Path(audio_root).resolve()
        asset_base = Path(asset_root).resolve()
        props_scenes = []
        copied_media = []
        missing_visuals = 0
        video_source_metadata: list[dict[str, Any]] = []
        short_video_fallback_count = 0

        for index, scene in enumerate(scenes, start=1):
            if not isinstance(scene, dict):
                raise RenderError("Remotion timeline ka har scene object hona chahiye.")
            duration = scene.get("duration_seconds")
            if isinstance(duration, bool) or not isinstance(duration, (int, float)) or not math.isfinite(float(duration)) or duration <= 0:
                raise RenderError(f"Scene {index} duration invalid hai.")
            audio_src, audio_record = _copy_verified(
                scene.get("audio_path"), scene.get("audio_sha256"),
                approved_root=audio_base, public_root=public_root,
                subdirectory="audio", label="Narration audio",
                allowed_extensions={".wav"},
            )
            copied_media.append(audio_record)

            visual_src = None
            visual = scene.get("visual_asset")
            if visual is None:
                missing_visuals += 1
            else:
                visual_src, visual_record = _copy_verified(
                    visual.get("path"), visual.get("sha256"),
                    approved_root=asset_base, public_root=public_root,
                    subdirectory="assets", label="Visual asset",
                    allowed_extensions={".jpg", ".jpeg", ".png", ".webp"},
                )
                copied_media.append(visual_record)

            video_src = None
            video_asset = scene.get("video_asset_candidate")
            if video_asset is not None:
                video_src, video_record = _copy_verified(
                    video_asset.get("path"), video_asset.get("sha256"),
                    approved_root=asset_base, public_root=public_root,
                    subdirectory="videos", label="Moving footage",
                    allowed_extensions={".mp4"},
                )
                copied_media.append(video_record)
                source_path = public_root / video_src
                source_metadata = self._probe_source_video(source_path)
                source_metadata["scene_id"] = str(scene.get("beat_id") or "scene-" + str(index))
                source_metadata["public_path"] = video_src
                required_duration = float(duration)
                source_metadata["required_scene_duration_seconds"] = round(required_duration, 3)
                video_source_metadata.append(source_metadata)
                # Never let Remotion freeze on the final frame of a short clip.
                # Without an editorially approved loop, use the still-image fallback.
                if source_metadata["duration_seconds"] + (1.0 / fps) < required_duration:
                    video_src = None
                    short_video_fallback_count += 1
                    source_metadata["playback_decision"] = "still_image_fallback_clip_too_short"
                else:
                    source_metadata["playback_decision"] = "play_from_start_full_scene_coverage"
            if visual is None and video_src is not None:
                missing_visuals = max(0, missing_visuals - 1)

            direction = scene.get("visual_direction", {})
            data = direction.get("data", {}) if isinstance(direction, dict) else {}
            chart = _chart_props(data)
            diagram = _diagram_props(data)
            callouts = _callout_props(data)
            route_map = _route_map_props(data)
            if sum(item is not None for item in (chart, diagram, route_map)) > 1:
                raise RenderError("Ek Remotion scene mein chart, diagram ya route_map mein se ek hi panel allowed hai.")
            props_scene = {
                "id": str(scene.get("beat_id") or "scene-" + str(index)),
                "chapter": str(scene.get("chapter") or "DOCUMENTARY"),
                "title": _scene_title(scene),
                "caption": str(scene.get("caption_text") or ""),
                "duration_seconds": float(duration),
                "audio_src": audio_src,
                "visual_style": scene.get("editorial_shot_plan", {
                    "archetype": "editorial_bridge",
                    "motion_preset": "restrained_title_reveal",
                    "mask_preset": "clean_graphic_reveal",
                    "grade_preset": "neutral_documentary",
                    "layout": "full_bleed_editorial",
                }),
            }
            if visual_src:
                props_scene["visual_src"] = visual_src
            if video_src:
                props_scene["video_src"] = video_src
            if chart:
                props_scene["chart"] = chart
            if diagram:
                props_scene["diagram"] = diagram
            if callouts:
                props_scene["callouts"] = callouts
            if route_map:
                props_scene["route_map"] = route_map
            props_scenes.append(props_scene)

        props = {
            "title": str(timeline.get("script_title") or "Documentary preview"),
            "fps": fps,
            "scenes": props_scenes,
        }
        props_path = destination / "remotion_input_props.json"
        props_path.write_text(json.dumps(props, ensure_ascii=False, indent=2), encoding="utf-8")
        video_path = destination / "remotion-preview.mp4"
        scale = width / 1920
        command = [
            self.npm_executable, "run", "render", "--",
            "--props=" + str(props_path),
            "--output=" + str(video_path),
            "--public-dir=" + str(public_root),
            "--codec=h264",
            "--scale=" + repr(scale),
        ]
        try:
            result = self.runner(
                command, cwd=str(self.project_root), capture_output=True,
                text=True, timeout=self.timeout_seconds, check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise RenderError("Remotion render timeout ho gaya.") from exc
        if result.returncode != 0:
            detail = (getattr(result, "stderr", "") or getattr(result, "stdout", "") or "Remotion render failed.")
            raise RenderError(detail[-3000:])
        if not video_path.is_file() or video_path.stat().st_size < 12 or video_path.read_bytes()[4:8] != b"ftyp":
            raise RenderError("Remotion ne valid MP4 output nahi banaya.")

        # A valid MP4 container alone is not enough: verify real streams and metadata.
        probe_command = [
            self.ffprobe_executable, "-v", "error", "-show_entries",
            "format=duration:stream=codec_type,codec_name,width,height,r_frame_rate",
            "-of", "json", str(video_path),
        ]
        try:
            probe = self.runner(
                probe_command, capture_output=True, text=True,
                timeout=min(self.timeout_seconds, 120), check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise RenderError("ffprobe quality check timeout ho gaya.") from exc
        if probe.returncode != 0:
            raise RenderError("ffprobe MP4 ko verify nahi kar saka: " + (getattr(probe, "stderr", "") or "")[-1200:])
        try:
            metadata = json.loads(probe.stdout or "{}")
            streams = metadata["streams"]
            format_duration = float(metadata["format"]["duration"])
            video_stream = next(item for item in streams if item.get("codec_type") == "video")
            audio_stream = next(item for item in streams if item.get("codec_type") == "audio")
            actual_fps = float(Fraction(video_stream["r_frame_rate"]))
        except (KeyError, TypeError, ValueError, StopIteration, ZeroDivisionError) as exc:
            raise RenderError("Rendered MP4 mein required video/audio metadata missing hai.") from exc
        expected_duration = sum(float(scene["duration_seconds"]) for scene in scenes)
        if video_stream.get("codec_name") != "h264" or audio_stream.get("codec_name") != "aac":
            raise RenderError("Rendered MP4 mein H.264 video aur AAC narration audio dono hone chahiye.")
        if video_stream.get("width") != width or video_stream.get("height") != height:
            raise RenderError("Rendered MP4 resolution requested resolution se match nahi karti.")
        if abs(actual_fps - fps) > 0.01:
            raise RenderError("Rendered MP4 frame rate requested FPS se match nahi karti.")
        if abs(format_duration - expected_duration) > max(0.25, 1.0 / fps):
            raise RenderError("Rendered MP4 duration timeline se match nahi karti.")

        caption_path = destination / "captions.srt"
        caption_path.write_text(build_srt(scenes), encoding="utf-8")
        digest = hashlib.sha256(video_path.read_bytes()).hexdigest()
        duration = sum(float(scene["duration_seconds"]) for scene in scenes)
        manifest = {
            "schema_version": "1.0",
            "renderer": self.provider_id,
            "renderer_version": self.provider_version,
            "props_sha256": hashlib.sha256(props_path.read_bytes()).hexdigest(),
            "video_sha256": digest,
            "video_size_bytes": video_path.stat().st_size,
            "resolution": str(width) + "x" + str(height),
            "fps": fps,
            "video_codec": video_stream["codec_name"],
            "audio_codec": audio_stream["codec_name"],
            "probed_duration_seconds": round(format_duration, 3),
            "scene_count": len(scenes),
            "missing_visual_count": missing_visuals,
            "moving_footage_scene_count": sum(bool(item.get("video_src")) for item in props_scenes),
            "short_video_fallback_count": short_video_fallback_count,
            "video_source_metadata": video_source_metadata,
            "copied_media": copied_media,
            "publication_allowed": False,
        }
        manifest_path = destination / "remotion_render_manifest.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        return {
            "video_path": str(video_path),
            "video_sha256": digest,
            "video_size_bytes": video_path.stat().st_size,
            "caption_path": str(caption_path),
            "scene_count": len(scenes),
            "missing_visual_count": missing_visuals,
            "moving_footage_scene_count": sum(bool(item.get("video_src")) for item in props_scenes),
            "short_video_fallback_count": short_video_fallback_count,
            "duration_seconds": round(duration, 3),
            "probed_duration_seconds": round(format_duration, 3),
            "video_codec": video_stream["codec_name"],
            "audio_codec": audio_stream["codec_name"],
            "resolution": str(width) + "x" + str(height),
            "render_kind": "preview_only",
            "publication_allowed": False,
            "renderer": self.provider_id,
            "manifest_path": str(manifest_path),
        }
