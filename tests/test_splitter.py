from pathlib import Path

import pytest
from pydantic import ValidationError

from app.audio import ffmpeg_utils
from app.audio.splitter import AudioSplitter
from app.models import RenderPreset, SubtitleRenderStyle
from app.subtitles.ass import srt_to_ass


def test_build_manifest_uses_four_minute_chunks_with_three_second_overlap():
    splitter = AudioSplitter(chunk_duration_seconds=240, overlap_seconds=3)

    manifest = splitter.build_manifest(Path("audio.wav"), Path("chunks"), duration_seconds=500)

    assert manifest.chunk_duration_seconds == 240
    assert manifest.overlap_seconds == 3
    assert [chunk.offset_seconds for chunk in manifest.chunks] == [0, 237, 474]
    assert [chunk.duration_seconds for chunk in manifest.chunks] == [240, 240, 26]


def test_extract_audio_builds_expected_ffmpeg_command(monkeypatch, tmp_path):
    calls = []

    def fake_run(args, timeout):
        calls.append((args, timeout))
        Path(args[-1]).write_bytes(b"wav")

    monkeypatch.setattr(ffmpeg_utils, "require_ffmpeg", lambda: "/bin/ffmpeg")
    monkeypatch.setattr(ffmpeg_utils, "_run_ffmpeg", fake_run)

    ffmpeg_utils.extract_audio(tmp_path / "video.mp4", tmp_path / "audio" / "audio.wav")

    args, timeout = calls[0]
    assert timeout == 900
    assert args == [
        "/bin/ffmpeg",
        "-y",
        "-i",
        str(tmp_path / "video.mp4"),
        "-vn",
        "-acodec",
        "pcm_s16le",
        "-ar",
        "16000",
        "-ac",
        "1",
        str(tmp_path / "audio" / "audio.wav"),
    ]


def test_cut_audio_chunk_builds_expected_ffmpeg_command(monkeypatch, tmp_path):
    calls = []

    def fake_run(args, timeout):
        calls.append((args, timeout))

    monkeypatch.setattr(ffmpeg_utils, "require_ffmpeg", lambda: "/bin/ffmpeg")
    monkeypatch.setattr(ffmpeg_utils, "_run_ffmpeg", fake_run)

    ffmpeg_utils.cut_audio_chunk(tmp_path / "audio.wav", tmp_path / "chunks" / "chunk.wav", 1.23456, 9.87654)

    args, timeout = calls[0]
    assert timeout == 300
    assert args == [
        "/bin/ffmpeg",
        "-y",
        "-ss",
        "1.235",
        "-t",
        "9.877",
        "-i",
        str(tmp_path / "audio.wav"),
        "-vn",
        "-acodec",
        "pcm_s16le",
        "-ar",
        "16000",
        "-ac",
        "1",
        str(tmp_path / "chunks" / "chunk.wav"),
    ]


def test_burn_in_subtitles_builds_command_and_escapes_filter_path(monkeypatch, tmp_path):
    calls = []

    def fake_run(args, timeout):
        calls.append((args, timeout))
        Path(args[-1]).write_bytes(b"mp4")

    monkeypatch.setattr(ffmpeg_utils, "require_ffmpeg", lambda: "/bin/ffmpeg")
    monkeypatch.setattr(ffmpeg_utils, "iter_render_encoder_candidates", lambda ffmpeg, render_preset=RenderPreset.SOURCE: ["h264_nvenc"])
    monkeypatch.setattr(ffmpeg_utils, "_run_ffmpeg", fake_run)

    subtitle_path = tmp_path / "subs:quote's.srt"
    ffmpeg_utils.burn_in_subtitles(tmp_path / "video.mp4", subtitle_path, tmp_path / "renders" / "final.mp4")

    args, timeout = calls[0]
    assert timeout == 1800
    assert args[:4] == ["/bin/ffmpeg", "-y", "-i", str(tmp_path / "video.mp4")]
    assert args[4] == "-vf"
    assert args[5].startswith("subtitles='")
    assert "\\:" in args[5]
    assert "\\'" in args[5]
    assert args[args.index("-c:v") + 1] == "h264_nvenc"
    assert args[-1] == str(tmp_path / "renders" / "final.mp4")


def test_burn_in_subtitles_hd_preset_adds_scale_fps_and_h264_args(monkeypatch, tmp_path):
    calls = []

    def fake_run(args, timeout):
        calls.append((args, timeout))
        Path(args[-1]).write_bytes(b"mp4")

    monkeypatch.setattr(ffmpeg_utils, "require_ffmpeg", lambda: "/bin/ffmpeg")
    monkeypatch.setattr(ffmpeg_utils, "iter_render_encoder_candidates", lambda ffmpeg, render_preset=RenderPreset.SOURCE: ["h264_nvenc"])
    monkeypatch.setattr(ffmpeg_utils, "_run_ffmpeg", fake_run)

    ffmpeg_utils.burn_in_subtitles(
        tmp_path / "video.mp4",
        tmp_path / "subtitle.srt",
        tmp_path / "renders" / "final.mp4",
        render_preset=RenderPreset.HD_720P_30,
    )

    args, _ = calls[0]
    filter_arg = args[args.index("-vf") + 1]
    assert "scale='min(1280,iw)':'min(720,ih)':force_original_aspect_ratio=decrease" in filter_arg
    assert "fps=30" in filter_arg
    assert "subtitles='" in filter_arg
    assert args[args.index("-c:v") + 1] == "h264_nvenc"
    assert args[args.index("-pix_fmt") + 1] == "yuv420p"
    assert args[args.index("-c:a") + 1] == "aac"


def test_burn_in_subtitles_always_keeps_audio(monkeypatch, tmp_path):
    calls = []

    def fake_run(args, timeout):
        calls.append((args, timeout))
        Path(args[-1]).write_bytes(b"mp4")

    monkeypatch.setattr(ffmpeg_utils, "require_ffmpeg", lambda: "/bin/ffmpeg")
    monkeypatch.setattr(ffmpeg_utils, "iter_render_encoder_candidates", lambda ffmpeg, render_preset=RenderPreset.SOURCE: ["h264_nvenc"])
    monkeypatch.setattr(ffmpeg_utils, "_run_ffmpeg", fake_run)

    ffmpeg_utils.burn_in_subtitles(
        tmp_path / "video.mp4",
        tmp_path / "subtitle.srt",
        tmp_path / "renders" / "final.mp4",
    )

    args, _ = calls[0]
    assert "-an" not in args
    assert args[args.index("-c:a") + 1] == "aac"


def test_separate_rendered_media_builds_silent_video_and_audio_commands(monkeypatch, tmp_path):
    calls = []

    def fake_run(args, timeout):
        calls.append((args, timeout))
        Path(args[-1]).write_bytes(b"out")

    monkeypatch.setattr(ffmpeg_utils, "require_ffmpeg", lambda: "/bin/ffmpeg")
    monkeypatch.setattr(ffmpeg_utils, "has_audio_stream", lambda path: True)
    monkeypatch.setattr(ffmpeg_utils, "_run_ffmpeg", fake_run)

    ffmpeg_utils.separate_rendered_media(
        tmp_path / "renders" / "final_source.mp4",
        tmp_path / "separated" / "source" / "video.mp4",
        tmp_path / "separated" / "source" / "audio.m4a",
    )

    silent_args, _ = calls[0]
    audio_args, _ = calls[1]
    assert ["-map", "0:v:0"] == silent_args[silent_args.index("-map") : silent_args.index("-map") + 2]
    assert silent_args[silent_args.index("-c:v") + 1] == "copy"
    assert "-an" in silent_args
    assert ["-map", "0:a:0"] == audio_args[audio_args.index("-map") : audio_args.index("-map") + 2]
    assert audio_args[audio_args.index("-c:a") + 1] == "aac"


def test_replace_video_audio_builds_command(monkeypatch, tmp_path):
    calls = []

    def fake_run(args, timeout):
        calls.append((args, timeout))
        Path(args[-1]).write_bytes(b"out")

    monkeypatch.setattr(ffmpeg_utils, "require_ffmpeg", lambda: "/bin/ffmpeg")
    monkeypatch.setattr(ffmpeg_utils, "_run_ffmpeg", fake_run)

    ffmpeg_utils.replace_video_audio(tmp_path / "video.mp4", tmp_path / "audio.wav", tmp_path / "edited" / "final.mp4")

    args, _ = calls[0]
    assert args[args.index("-map") + 1] == "0:v:0"
    second_map = args.index("-map", args.index("-map") + 1)
    assert args[second_map + 1] == "1:a:0"
    assert args[args.index("-c:v") + 1] == "copy"
    assert args[args.index("-c:a") + 1] == "aac"
    assert "-shortest" in args


def test_concat_videos_builds_concat_list_command(monkeypatch, tmp_path):
    calls = []

    def fake_run(args, timeout):
        calls.append((args, timeout))
        Path(args[-1]).write_bytes(b"out")

    monkeypatch.setattr(ffmpeg_utils, "require_ffmpeg", lambda: "/bin/ffmpeg")
    monkeypatch.setattr(ffmpeg_utils, "_run_ffmpeg", fake_run)

    ffmpeg_utils.concat_videos([tmp_path / "a.mp4", tmp_path / "b.mp4"], tmp_path / "edited" / "final.mp4")

    args, _ = calls[0]
    assert ["-f", "concat"] == args[args.index("-f") : args.index("-f") + 2]
    assert ["-safe", "0"] == args[args.index("-safe") : args.index("-safe") + 2]
    assert args[args.index("-c") + 1] == "copy"


def test_trim_and_speed_video_builds_filter_command(monkeypatch, tmp_path):
    calls = []

    def fake_run(args, timeout):
        calls.append((args, timeout))
        Path(args[-1]).write_bytes(b"out")

    monkeypatch.setattr(ffmpeg_utils, "require_ffmpeg", lambda: "/bin/ffmpeg")
    monkeypatch.setattr(ffmpeg_utils, "iter_render_encoder_candidates", lambda ffmpeg, render_preset=RenderPreset.SOURCE: ["h264_nvenc"])
    monkeypatch.setattr(ffmpeg_utils, "_run_ffmpeg", fake_run)

    encoder = ffmpeg_utils.trim_and_speed_video(tmp_path / "video.mp4", tmp_path / "edited" / "final.mp4", 1, 5, 0.25)

    args, _ = calls[0]
    filter_complex = args[args.index("-filter_complex") + 1]
    assert "trim=start=1.000:end=5.000" in filter_complex
    assert "setpts=(PTS-STARTPTS)/0.25" in filter_complex
    assert "atempo=0.5,atempo=0.5" in filter_complex
    assert encoder == "h264_nvenc"
    assert args[args.index("-c:v") + 1] == "h264_nvenc"
    assert args[args.index("-pix_fmt") + 1] == "yuv420p"
    assert args[args.index("-c:a") + 1] == "aac"


def test_trim_and_speed_video_requires_gpu_encoder(monkeypatch, tmp_path):
    calls = []

    def fake_run(args, timeout):
        calls.append((args, timeout))

    monkeypatch.setattr(ffmpeg_utils, "require_ffmpeg", lambda: "/bin/ffmpeg")
    monkeypatch.setattr(ffmpeg_utils, "iter_render_encoder_candidates", lambda ffmpeg, render_preset=RenderPreset.SOURCE: [])
    monkeypatch.setattr(ffmpeg_utils, "_run_ffmpeg", fake_run)

    with pytest.raises(ffmpeg_utils.FFmpegError, match="No GPU edit encoder was found"):
        ffmpeg_utils.trim_and_speed_video(tmp_path / "video.mp4", tmp_path / "edited" / "final.mp4", None, None, 1)

    assert calls == []


def test_trim_and_speed_video_uses_cpu_when_allowed_and_no_gpu(monkeypatch, tmp_path):
    calls = []

    def fake_run(args, timeout):
        calls.append((args, timeout))
        Path(args[-1]).write_bytes(b"out")

    monkeypatch.setattr(ffmpeg_utils, "require_ffmpeg", lambda: "/bin/ffmpeg")
    monkeypatch.setattr(ffmpeg_utils, "iter_render_encoder_candidates", lambda ffmpeg, render_preset=RenderPreset.SOURCE: [])
    monkeypatch.setattr(ffmpeg_utils, "_run_ffmpeg", fake_run)

    encoder = ffmpeg_utils.trim_and_speed_video(
        tmp_path / "video.mp4",
        tmp_path / "edited" / "final.mp4",
        None,
        None,
        1,
        allow_cpu_fallback=True,
    )

    assert encoder == "libx264"
    assert [args[args.index("-c:v") + 1] for args, _ in calls] == ["libx264"]


def test_trim_and_speed_video_does_not_fall_back_to_cpu_when_gpu_encode_fails(monkeypatch, tmp_path):
    calls = []

    def fake_run(args, timeout):
        calls.append((args, timeout))
        raise ffmpeg_utils.FFmpegError("nvenc failed")

    monkeypatch.setattr(ffmpeg_utils, "require_ffmpeg", lambda: "/bin/ffmpeg")
    monkeypatch.setattr(
        ffmpeg_utils,
        "iter_render_encoder_candidates",
        lambda ffmpeg, render_preset=RenderPreset.SOURCE: ["h264_nvenc", "libx264"],
    )
    monkeypatch.setattr(ffmpeg_utils, "_run_ffmpeg", fake_run)

    with pytest.raises(ffmpeg_utils.FFmpegError, match="nvenc failed"):
        ffmpeg_utils.trim_and_speed_video(tmp_path / "video.mp4", tmp_path / "edited" / "final.mp4", None, None, 1)

    assert [args[args.index("-c:v") + 1] for args, _ in calls] == ["h264_nvenc"]


def test_trim_and_speed_video_falls_back_to_cpu_when_gpu_encode_fails_and_allowed(monkeypatch, tmp_path):
    calls = []

    def fake_run(args, timeout):
        calls.append((args, timeout))
        encoder = args[args.index("-c:v") + 1]
        if encoder == "h264_nvenc":
            raise ffmpeg_utils.FFmpegError("nvenc failed")
        Path(args[-1]).write_bytes(b"out")

    monkeypatch.setattr(ffmpeg_utils, "require_ffmpeg", lambda: "/bin/ffmpeg")
    monkeypatch.setattr(
        ffmpeg_utils,
        "iter_render_encoder_candidates",
        lambda ffmpeg, render_preset=RenderPreset.SOURCE: ["h264_nvenc", "libx264"],
    )
    monkeypatch.setattr(ffmpeg_utils, "_run_ffmpeg", fake_run)

    encoder = ffmpeg_utils.trim_and_speed_video(
        tmp_path / "video.mp4",
        tmp_path / "edited" / "final.mp4",
        None,
        None,
        1,
        allow_cpu_fallback=True,
    )

    assert encoder == "libx264"
    assert [args[args.index("-c:v") + 1] for args, _ in calls] == ["h264_nvenc", "libx264"]


def test_parse_ffmpeg_video_encoders_and_selects_preferred():
    output = """
     V....D h264_nvenc           NVIDIA NVENC H.264 encoder
     V..... h264_qsv             H.264 QSV encoder
     A..... aac                  AAC encoder
     V..... libx264              libx264 H.264
    """

    available = ffmpeg_utils.parse_ffmpeg_video_encoders(output)

    assert {"h264_nvenc", "h264_qsv", "libx264"}.issubset(available)
    assert ffmpeg_utils.select_render_encoder(available) == "h264_nvenc"
    assert ffmpeg_utils.select_render_encoder({"h264_amf", "libx264"}) == "h264_amf"
    assert ffmpeg_utils.select_render_encoder(set()) == "libx264"


def test_gpu_preset_candidates_include_cpu_fallback(monkeypatch):
    monkeypatch.setattr(ffmpeg_utils, "get_available_video_encoders", lambda ffmpeg: {"h264_nvenc", "libx264"})
    monkeypatch.setattr(ffmpeg_utils, "_encoder_smoke_test", lambda ffmpeg, encoder: True)

    candidates = ffmpeg_utils.iter_render_encoder_candidates("/bin/ffmpeg", RenderPreset.SOURCE)

    assert candidates == ["h264_nvenc", "libx264"]
    assert candidates[-1] == "libx264"


def test_encoder_smoke_test_uses_nvenc_compatible_frame_size(monkeypatch):
    calls = []

    class Result:
        returncode = 0

    def fake_run(args, **kwargs):
        calls.append((args, kwargs))
        return Result()

    monkeypatch.setattr(ffmpeg_utils.subprocess, "run", fake_run)

    assert ffmpeg_utils._encoder_smoke_test("/bin/ffmpeg", "h264_nvenc") is True

    args, kwargs = calls[0]
    assert "color=c=black:s=256x256:d=0.1" in args
    assert "color=c=black:s=16x16:d=0.1" not in args
    assert args[args.index("-c:v") + 1] == "h264_nvenc"
    assert kwargs["timeout"] == 15


def test_burn_in_subtitles_uses_gpu_encoder_when_available(monkeypatch, tmp_path):
    calls = []

    def fake_run(args, timeout):
        calls.append((args, timeout))
        Path(args[-1]).write_bytes(b"mp4")

    monkeypatch.setattr(ffmpeg_utils, "require_ffmpeg", lambda: "/bin/ffmpeg")
    monkeypatch.setattr(ffmpeg_utils, "iter_render_encoder_candidates", lambda ffmpeg, render_preset=RenderPreset.SOURCE: ["h264_nvenc"])
    monkeypatch.setattr(ffmpeg_utils, "_run_ffmpeg", fake_run)

    encoder = ffmpeg_utils.burn_in_subtitles(
        tmp_path / "video.mp4",
        tmp_path / "subtitle.srt",
        tmp_path / "renders" / "final.mp4",
    )

    args, _ = calls[0]
    assert encoder == "h264_nvenc"
    assert args[args.index("-c:v") + 1] == "h264_nvenc"


def test_burn_in_subtitles_does_not_fall_back_to_cpu_when_gpu_render_fails(monkeypatch, tmp_path):
    calls = []

    def fake_run(args, timeout):
        calls.append((args, timeout))
        if args[args.index("-c:v") + 1] == "h264_nvenc":
            raise ffmpeg_utils.FFmpegError("nvenc failed")
        Path(args[-1]).write_bytes(b"mp4")

    monkeypatch.setattr(ffmpeg_utils, "require_ffmpeg", lambda: "/bin/ffmpeg")
    monkeypatch.setattr(ffmpeg_utils, "iter_render_encoder_candidates", lambda ffmpeg, render_preset=RenderPreset.SOURCE: ["h264_nvenc"])
    monkeypatch.setattr(ffmpeg_utils, "_run_ffmpeg", fake_run)

    with pytest.raises(ffmpeg_utils.FFmpegError, match="nvenc failed"):
        ffmpeg_utils.burn_in_subtitles(
            tmp_path / "video.mp4",
            tmp_path / "subtitle.srt",
            tmp_path / "renders" / "final.mp4",
        )

    assert [args[args.index("-c:v") + 1] for args, _ in calls] == ["h264_nvenc"]


def test_burn_in_subtitles_cpu_fallback_when_no_gpu_encoder(monkeypatch, tmp_path):
    calls = []

    def fake_run(args, timeout):
        calls.append((args, timeout))
        Path(args[-1]).write_bytes(b"mp4")

    monkeypatch.setattr(ffmpeg_utils, "require_ffmpeg", lambda: "/bin/ffmpeg")
    monkeypatch.setattr(ffmpeg_utils, "iter_render_encoder_candidates", lambda ffmpeg, render_preset=RenderPreset.SOURCE: ["libx264"])
    monkeypatch.setattr(ffmpeg_utils, "_run_ffmpeg", fake_run)

    encoder = ffmpeg_utils.burn_in_subtitles(
        tmp_path / "video.mp4",
        tmp_path / "subtitle.srt",
        tmp_path / "renders" / "final.mp4",
    )

    assert encoder == "libx264"
    args, _ = calls[0]
    assert args[args.index("-c:v") + 1] == "libx264"


def test_burn_in_subtitles_cpu_quality_uses_libx264_quality_args(monkeypatch, tmp_path):
    calls = []

    def fake_run(args, timeout):
        calls.append((args, timeout))
        Path(args[-1]).write_bytes(b"mp4")

    monkeypatch.setattr(ffmpeg_utils, "require_ffmpeg", lambda: "/bin/ffmpeg")
    monkeypatch.setattr(ffmpeg_utils, "_run_ffmpeg", fake_run)

    encoder = ffmpeg_utils.burn_in_subtitles(
        tmp_path / "video.mp4",
        tmp_path / "subtitle.srt",
        tmp_path / "renders" / "final.mp4",
        render_preset=RenderPreset.CPU_QUALITY,
    )

    assert encoder == "libx264"
    args, _ = calls[0]
    assert args[args.index("-c:v") + 1] == "libx264"
    assert args[args.index("-preset") + 1] == "slow"
    assert args[args.index("-crf") + 1] == "18"
    assert args[args.index("-c:a") + 1] == "aac"


def test_srt_to_ass_applies_position_color_and_box_style():
    srt = "1\n00:00:00,000 --> 00:00:01,250\nMerhaba\nDunya\n"
    style = SubtitleRenderStyle(
        style_preset="black_box",
        position_x=25,
        position_y=40,
        font_size=52,
        text_color="#ffcc00",
        outline_color="#111111",
        box_color="#222222",
        box_enabled=True,
    )

    ass = srt_to_ass(srt, style)

    assert "PlayResX: 1920" in ass
    assert "&H0000CCFF" in ass
    assert "&H66222222,&H66222222" in ass
    assert "Style: Default,Arial,52" in ass
    assert ",-1,0,0,0,100,100,0,0,3,12,0,5," in ass
    assert "{\\an5\\q2\\pos(480,432)}Merhaba Dunya" in ass
    assert "0:00:01.25" in ass


def test_srt_to_ass_applies_custom_outline():
    srt = "1\n00:00:00,000 --> 00:00:01,250\nMerhaba\nDunya\n"
    style = SubtitleRenderStyle(
        style_preset="black_box",
        position_x=25,
        position_y=40,
        font_size=52,
        text_color="#ffcc00",
        outline_color="#111111",
        outline=20,
        box_color="#222222",
        box_enabled=True,
    )

    ass = srt_to_ass(srt, style)
    assert ",-1,0,0,0,100,100,0,0,3,20,0,5," in ass

    no_box_ass = srt_to_ass(srt, SubtitleRenderStyle(box_enabled=False, outline=25))
    assert ",-1,0,0,0,100,100,0,0,1,25,2,5," in no_box_ass


def test_subtitle_render_style_validates_outline_and_hex_colors():
    assert SubtitleRenderStyle(outline=0).outline == 0
    assert SubtitleRenderStyle(outline=30).outline == 30
    assert SubtitleRenderStyle(text_color=" #ABCDEF ").text_color == "#abcdef"

    for outline in (-1, 31):
        with pytest.raises(ValidationError):
            SubtitleRenderStyle(outline=outline)

    for color in ("ffffff", "#fff", "#1234567", "#-12345", "#xyz123"):
        with pytest.raises(ValidationError):
            SubtitleRenderStyle(text_color=color)


def test_srt_to_ass_flattens_manual_srt_line_breaks():
    srt = "1\n00:00:00,000 --> 00:00:02,000\nBirinci satir\nIkinci satir\n"
    style = SubtitleRenderStyle()

    ass = srt_to_ass(srt, style)

    assert "Birinci satir Ikinci satir" in ass
    assert "\\N" not in ass


def test_srt_to_ass_scales_portrait_video_play_res_and_font():
    srt = "1\n00:00:00,000 --> 00:00:01,250\nUzun bir altyazi satiri\n"
    style = SubtitleRenderStyle(position_x=50, position_y=86, font_size=36)

    ass = srt_to_ass(srt, style, video_width=1080, video_height=1920)

    assert "PlayResX: 608" in ass
    assert "PlayResY: 1080" in ass
    assert "WrapStyle: 2" in ass
    assert "Style: Default,Arial,21" in ass
    assert "{\\an5\\q2\\pos(304,929)}Uzun bir altyazi satiri" in ass


def test_parse_ffprobe_video_dimensions_uses_rotation_metadata():
    output = """
    {
      "streams": [
        {
          "width": 1920,
          "height": 1080,
          "tags": {"rotate": "90"}
        }
      ]
    }
    """

    assert ffmpeg_utils.parse_ffprobe_video_dimensions(output) == (1080, 1920)


def test_parse_ffprobe_video_dimensions_rejects_missing_dimensions():
    with pytest.raises(ffmpeg_utils.FFmpegError, match="Video dimensions"):
        ffmpeg_utils.parse_ffprobe_video_dimensions('{"streams": [{}]}')


def test_ffmpeg_progress_parser_reads_out_time_ms_and_clamps():
    assert ffmpeg_utils.parse_ffmpeg_progress_percent({"out_time_ms": "5000000"}, 10) == 50
    assert ffmpeg_utils.parse_ffmpeg_progress_percent({"out_time_ms": "15000000"}, 10) == 100
    assert ffmpeg_utils.parse_ffmpeg_progress_percent({"out_time_ms": "-1"}, 10) == 0


def test_ffmpeg_progress_parser_reads_out_time():
    assert ffmpeg_utils.parse_ffmpeg_progress_percent({"out_time": "00:00:05.000000"}, 20) == 25
