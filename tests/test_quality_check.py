import hashlib
import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.quality_check import (
    FFprobeInspector,
    FFmpegLoudnessAnalyzer,
    QCProviderNotConfigured,
    QualityCheckError,
    inspect_srt,
    run_preview_quality_check,
)
from app.video_render import build_srt


def create_render_inputs(tmp_path, missing_visuals=0):
    render_root = tmp_path / "renders" / "job-1"
    render_root.mkdir(parents=True)
    video = render_root / "preview.mp4"
    video.write_bytes(b"\x00\x00\x00\x18ftypisom-preview")
    captions = render_root / "captions.srt"
    captions.write_text(
        build_srt([
            {"start_seconds": 0.0, "duration_seconds": 2.0, "caption_text": "Beat one."},
            {"start_seconds": 2.0, "duration_seconds": 1.0, "caption_text": "Beat two."},
        ]),
        encoding="utf-8",
    )
    timeline = {
        "timeline_duration_seconds": 3.0,
        "scenes": [
            {"beat_id": "one", "caption_text": "Beat one.", "start_seconds": 0.0, "end_seconds": 2.0},
            {"beat_id": "two", "caption_text": "Beat two.", "start_seconds": 2.0, "end_seconds": 3.0},
        ],
        "publication_allowed": False,
    }
    render_output = {
        "video_path": str(video),
        "video_sha256": hashlib.sha256(video.read_bytes()).hexdigest(),
        "caption_path": str(captions),
        "render_kind": "preview_only",
        "publication_allowed": False,
        "missing_visual_count": missing_visuals,
        "scene_count": 2,
        "duration_seconds": 3.0,
        "resolution": "1280x720",
    }
    metadata = {
        "format": {"duration": "3.0"},
        "streams": [
            {"codec_type": "video", "codec_name": "h264", "width": 1280, "height": 720, "duration": "3.0"},
            {"codec_type": "audio", "codec_name": "aac", "sample_rate": "22050", "duration": "3.0"},
        ],
    }
    return render_root, timeline, render_output, metadata


def inspector(metadata):
    def runner(command, **kwargs):
        return SimpleNamespace(returncode=0, stdout=json.dumps(metadata), stderr="")
    return FFprobeInspector(executable="ffprobe-test", runner=runner)


def test_preview_qc_passes_technical_checks_but_keeps_publication_blocked(tmp_path):
    root, timeline, render_output, metadata = create_render_inputs(tmp_path)
    result = run_preview_quality_check(
        timeline, render_output, render_root=root, inspector=inspector(metadata)
    )
    assert result["status"] == "passed_preview_only"
    assert result["technical_checks_passed"]
    assert result["duration_seconds"] == 3.0
    assert result["resolution"] == "1280x720"
    assert result["caption_cue_count"] == 2
    assert result["publication_allowed"] is False


def test_missing_visuals_are_reported_as_warning_not_hidden(tmp_path):
    root, timeline, render_output, metadata = create_render_inputs(tmp_path, missing_visuals=1)
    result = run_preview_quality_check(
        timeline, render_output, render_root=root, inspector=inspector(metadata)
    )
    assert result["status"] == "passed_with_warnings"
    assert result["missing_visual_count"] == 1
    assert any("neutral slate" in warning for warning in result["warnings"])


def test_rejects_mp4_checksum_mismatch(tmp_path):
    root, timeline, render_output, metadata = create_render_inputs(tmp_path)
    render_output["video_sha256"] = "wrong"
    with pytest.raises(QualityCheckError, match="checksum mismatch"):
        run_preview_quality_check(
            timeline, render_output, render_root=root, inspector=inspector(metadata)
        )


def test_rejects_missing_audio_or_video_stream(tmp_path):
    root, timeline, render_output, metadata = create_render_inputs(tmp_path)
    metadata["streams"] = [{"codec_type": "video", "codec_name": "h264", "width": 1280, "height": 720}]
    with pytest.raises(QualityCheckError, match="video aur audio"):
        run_preview_quality_check(
            timeline, render_output, render_root=root, inspector=inspector(metadata)
        )


def test_rejects_wrong_codec(tmp_path):
    root, timeline, render_output, metadata = create_render_inputs(tmp_path)
    metadata["streams"][0]["codec_name"] = "mpeg4"
    with pytest.raises(QualityCheckError, match="H.264"):
        run_preview_quality_check(
            timeline, render_output, render_root=root, inspector=inspector(metadata)
        )


def test_rejects_duration_mismatch(tmp_path):
    root, timeline, render_output, metadata = create_render_inputs(tmp_path)
    metadata["format"]["duration"] = "9.0"
    with pytest.raises(QualityCheckError, match="duration"):
        run_preview_quality_check(
            timeline, render_output, render_root=root, inspector=inspector(metadata)
        )


def test_rejects_srt_cue_count_mismatch(tmp_path):
    root, timeline, render_output, metadata = create_render_inputs(tmp_path)
    render_output["caption_path"] = str(root / "wrong.srt")
    (root / "wrong.srt").write_text("1\n00:00:00,000 --> 00:00:03,000\nOnly one caption\n", encoding="utf-8")
    with pytest.raises(QualityCheckError, match="cue count mismatch"):
        run_preview_quality_check(
            timeline, render_output, render_root=root, inspector=inspector(metadata)
        )


def test_rejects_caption_overlap(tmp_path):
    path = tmp_path / "overlap.srt"
    path.write_text(
        "1\n00:00:00,000 --> 00:00:02,000\nFirst\n\n"
        "2\n00:00:01,500 --> 00:00:03,000\nSecond\n",
        encoding="utf-8",
    )
    with pytest.raises(QualityCheckError, match="overlap"):
        inspect_srt(path, 2, 3.0)


def test_rejects_caption_past_video_end(tmp_path):
    path = tmp_path / "late.srt"
    path.write_text("1\n00:00:00,000 --> 00:00:04,000\nLate\n", encoding="utf-8")
    with pytest.raises(QualityCheckError, match="aage"):
        inspect_srt(path, 1, 3.0)


def test_blocks_when_ffprobe_is_not_installed(monkeypatch):
    monkeypatch.delenv("FFPROBE_BIN", raising=False)
    monkeypatch.setattr(shutil, "which", lambda executable: None)
    with pytest.raises(QCProviderNotConfigured, match="FFprobe"):
        FFprobeInspector.from_environment()


def test_rejects_non_preview_or_publication_enabled_render(tmp_path):
    root, timeline, render_output, metadata = create_render_inputs(tmp_path)
    render_output["publication_allowed"] = True
    with pytest.raises(QualityCheckError, match="publication gate"):
        run_preview_quality_check(
            timeline, render_output, render_root=root, inspector=inspector(metadata)
        )


def test_rejects_caption_text_that_does_not_preserve_source_narration(tmp_path):
    root, timeline, render_output, metadata = create_render_inputs(tmp_path)
    captions = Path(render_output["caption_path"])
    captions.write_text(
        "1\n00:00:00,000 --> 00:00:02,000\nChanged words.\n\n"
        "2\n00:00:02,000 --> 00:00:03,000\nBeat two.\n",
        encoding="utf-8",
    )
    with pytest.raises(QualityCheckError, match="original narration"):
        run_preview_quality_check(
            timeline, render_output, render_root=root, inspector=inspector(metadata)
        )


def test_rejects_caption_timing_that_does_not_match_scene_timeline(tmp_path):
    root, timeline, render_output, metadata = create_render_inputs(tmp_path)
    captions = Path(render_output["caption_path"])
    captions.write_text(
        "1\n00:00:00,200 --> 00:00:02,000\nBeat one.\n\n"
        "2\n00:00:02,000 --> 00:00:03,000\nBeat two.\n",
        encoding="utf-8",
    )
    with pytest.raises(QualityCheckError, match="scene timing"):
        run_preview_quality_check(
            timeline, render_output, render_root=root, inspector=inspector(metadata)
        )


def test_ffmpeg_signal_analyzer_parses_black_and_silence_segments(tmp_path):
    from app.quality_check import FFmpegSignalAnalyzer

    def runner(command, **kwargs):
        return SimpleNamespace(
            returncode=0, stdout="",
            stderr=(
                "[blackdetect] black_start:1.000 black_end:2.500 black_duration:1.500\n"
                "[silencedetect] silence_start:3.000\n"
                "[silencedetect] silence_end:5.250 | silence_duration:2.250\n"
            ),
        )

    result = FFmpegSignalAnalyzer(runner=runner).analyze(tmp_path / "preview.mp4")
    assert result["black_segments"] == [
        {"start_seconds": 1.0, "end_seconds": 2.5, "duration_seconds": 1.5}
    ]
    assert result["silence_segments"] == [
        {"start_seconds": 3.0, "end_seconds": 5.25, "duration_seconds": 2.25}
    ]


def test_ffmpeg_signal_analyzer_reports_unclosed_trailing_silence(tmp_path):
    from app.quality_check import FFmpegSignalAnalyzer

    def runner(command, **kwargs):
        return SimpleNamespace(returncode=0, stdout="", stderr="silence_start:8.000")

    result = FFmpegSignalAnalyzer(runner=runner).analyze(tmp_path / "preview.mp4")
    assert result["silence_segments"] == [
        {"start_seconds": 8.0, "end_seconds": None, "duration_seconds": None}
    ]


def test_qc_records_black_and_silence_as_advisory_warnings(tmp_path):
    class SignalAnalyzer:
        def analyze(self, video_path):
            return {
                "black_segments": [{"start_seconds": 0.0, "end_seconds": 1.2, "duration_seconds": 1.2}],
                "silence_segments": [{"start_seconds": 4.0, "end_seconds": 6.5, "duration_seconds": 2.5}],
            }

    root, timeline, render_output, metadata = create_render_inputs(tmp_path)
    result = run_preview_quality_check(
        timeline, render_output, render_root=root, inspector=inspector(metadata),
        signal_analyzer=SignalAnalyzer(),
    )
    assert result["status"] == "passed_preview_only"
    assert len(result["signal_analysis"]["black_segments"]) == 1
    assert len(result["signal_analysis"]["silence_segments"]) == 1
    assert any("near-black" in warning for warning in result["warnings"])
    assert any("silence segment" in warning for warning in result["warnings"])
    assert result["publication_allowed"] is False


def test_rejects_audio_video_stream_start_time_offset(tmp_path):
    root, timeline, render_output, metadata = create_render_inputs(tmp_path)
    metadata["streams"][0]["start_time"] = "0.000000"
    metadata["streams"][1]["start_time"] = "0.500000"
    with pytest.raises(QualityCheckError, match="start-time sync"):
        run_preview_quality_check(
            timeline, render_output, render_root=root, inspector=inspector(metadata)
        )


def test_accepts_audio_video_stream_start_time_within_tolerance(tmp_path):
    root, timeline, render_output, metadata = create_render_inputs(tmp_path)
    metadata["streams"][0]["start_time"] = "0.000000"
    metadata["streams"][1]["start_time"] = "0.100000"
    result = run_preview_quality_check(
        timeline, render_output, render_root=root, inspector=inspector(metadata)
    )
    assert "audio_video_start_time_sync" in result["technical_checks_passed"]


def test_rejects_audio_stream_that_ends_before_video(tmp_path):
    root, timeline, render_output, metadata = create_render_inputs(tmp_path)
    metadata["streams"][0]["duration"] = "3.0"
    metadata["streams"][1]["duration"] = "2.2"
    with pytest.raises(QualityCheckError, match="stream duration mein sync mismatch"):
        run_preview_quality_check(
            timeline, render_output, render_root=root, inspector=inspector(metadata)
        )


def test_accepts_audio_video_stream_durations_within_tolerance(tmp_path):
    root, timeline, render_output, metadata = create_render_inputs(tmp_path)
    metadata["streams"][0]["duration"] = "3.0"
    metadata["streams"][1]["duration"] = "2.9"
    result = run_preview_quality_check(
        timeline, render_output, render_root=root, inspector=inspector(metadata)
    )
    assert "audio_video_stream_duration_sync" in result["technical_checks_passed"]
    assert "audio_stream_full_duration" in result["technical_checks_passed"]


def test_reads_stream_duration_from_duration_ts_and_time_base(tmp_path):
    root, timeline, render_output, metadata = create_render_inputs(tmp_path)
    metadata["streams"][0].update({"duration_ts": 3000, "time_base": "1/1000"})
    metadata["streams"][1].update({"duration_ts": 3000, "time_base": "1/1000"})
    result = run_preview_quality_check(
        timeline, render_output, render_root=root, inspector=inspector(metadata)
    )
    assert "audio_video_stream_duration_sync" in result["technical_checks_passed"]


def test_ebu_r128_analyzer_parses_integrated_loudness_and_true_peak(tmp_path):
    def runner(command, **kwargs):
        assert "ebur128=peak=true" in command
        return SimpleNamespace(
            returncode=0, stdout="",
            stderr=(
                "Integrated loudness:\\n"
                "    I:         -16.2 LUFS\\n"
                "    LRA:         3.1 LU\\n"
                "True peak:\\n"
                "    Peak:      -1.4 dBFS\\n"
            ),
        )

    result = FFmpegLoudnessAnalyzer(runner=runner).analyze(tmp_path / "preview.mp4")
    assert result == {
        "integrated_loudness_lufs": -16.2,
        "true_peak_dbfs": -1.4,
        "measurement_standard": "EBU_R128",
    }


def test_loudness_outside_editorial_target_band_is_reported_as_warning(tmp_path):
    class LoudnessAnalyzer:
        def analyze(self, video_path):
            return {
                "integrated_loudness_lufs": -22.0,
                "true_peak_dbfs": -0.2,
                "measurement_standard": "EBU_R128",
            }

    root, timeline, render_output, metadata = create_render_inputs(tmp_path)
    result = run_preview_quality_check(
        timeline, render_output, render_root=root, inspector=inspector(metadata),
        loudness_analyzer=LoudnessAnalyzer(),
    )
    assert result["audio_loudness"]["integrated_loudness_lufs"] == -22.0
    assert any("Integrated loudness" in warning for warning in result["warnings"])
    assert any("True peak" in warning for warning in result["warnings"])
    assert "ebu_r128_loudness_and_true_peak" in result["technical_checks_passed"]


def test_loudness_measurement_failure_blocks_qc(tmp_path):
    class LoudnessAnalyzer:
        def analyze(self, video_path):
            raise QualityCheckError("EBU R128 measurement failed")

    root, timeline, render_output, metadata = create_render_inputs(tmp_path)
    with pytest.raises(QualityCheckError, match="EBU R128 measurement failed"):
        run_preview_quality_check(
            timeline, render_output, render_root=root, inspector=inspector(metadata),
            loudness_analyzer=LoudnessAnalyzer(),
        )

