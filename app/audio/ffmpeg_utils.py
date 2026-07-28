import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable

from app.models import RenderPreset


LINUX_BINARY_DIRS = (
    "/usr/bin",
    "/usr/local/bin",
    "/snap/bin",
    "/home/linuxbrew/.linuxbrew/bin",
)

VIDEO_EXTENSIONS = {".mp4", ".mov", ".webm", ".mkv"}
FFMPEG_REQUIRED_FORMATS = {".m4a", ".aac", ".mp4", ".mkv", ".webm", ".wma", ".opus", ".mov"}
AUDIO_EXTENSIONS = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".wma"}
GPU_RENDER_ENCODERS = ("h264_nvenc", "h264_qsv", "h264_amf")
CPU_RENDER_ENCODER = "libx264"
RENDER_ENCODER_PRIORITY = (*GPU_RENDER_ENCODERS, CPU_RENDER_ENCODER)


class FFmpegError(RuntimeError):
    pass


def resolve_binary(binary_name: str) -> str | None:
    resolved = shutil.which(binary_name)
    if resolved:
        return resolved

    if sys.platform.startswith("linux"):
        for directory in LINUX_BINARY_DIRS:
            candidate = Path(directory) / binary_name
            if candidate.is_file() and os.access(candidate, os.X_OK):
                return str(candidate)
    return None


def get_ffmpeg_path() -> str | None:
    return resolve_binary("ffmpeg")


def get_ffprobe_path() -> str | None:
    return resolve_binary("ffprobe")


def _check_binary(binary_path: str | None) -> bool:
    if binary_path is None:
        return False
    try:
        result = subprocess.run([binary_path, "-version"], capture_output=True, timeout=5, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0


def is_ffmpeg_available() -> bool:
    return _check_binary(get_ffmpeg_path())


def is_ffprobe_available() -> bool:
    return _check_binary(get_ffprobe_path())


def parse_ffmpeg_video_encoders(output: str) -> set[str]:
    encoders: set[str] = set()
    for line in output.splitlines():
        stripped = line.strip()
        if not stripped or not stripped.startswith("V"):
            continue
        parts = stripped.split()
        if len(parts) >= 2:
            encoders.add(parts[1])
    return encoders


def get_available_video_encoders(ffmpeg: str | None = None) -> set[str]:
    ffmpeg = ffmpeg or get_ffmpeg_path()
    if ffmpeg is None:
        return set()
    try:
        result = subprocess.run(
            [ffmpeg, "-hide_banner", "-encoders"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return set()
    if result.returncode != 0:
        return set()
    return parse_ffmpeg_video_encoders(f"{result.stdout}\n{result.stderr}")


def select_render_encoder(available_encoders: set[str]) -> str:
    for encoder in RENDER_ENCODER_PRIORITY:
        if encoder == CPU_RENDER_ENCODER or encoder in available_encoders:
            return encoder
    return CPU_RENDER_ENCODER


def get_render_encoder_info() -> dict[str, list[str] | str]:
    ffmpeg = get_ffmpeg_path()
    available_encoders = get_available_video_encoders(ffmpeg)
    available = [encoder for encoder in RENDER_ENCODER_PRIORITY if encoder in available_encoders]
    if CPU_RENDER_ENCODER not in available:
        available.append(CPU_RENDER_ENCODER)
    return {
        "available": available,
        "preferred": select_render_encoder(available_encoders),
    }


def get_edit_transform_encoder_info() -> dict[str, list[str] | str | bool]:
    ffmpeg = get_ffmpeg_path()
    if ffmpeg is None:
        return {"available": [], "preferred": "", "gpu_available": False}
    available_encoders = get_available_video_encoders(ffmpeg)
    candidates = [encoder for encoder in GPU_RENDER_ENCODERS if encoder in available_encoders]
    verified = [encoder for encoder in candidates if _encoder_smoke_test(ffmpeg, encoder)]
    return {
        "available": verified,
        "preferred": verified[0] if verified else "",
        "gpu_available": bool(verified),
    }


def _encoder_smoke_test(ffmpeg: str, encoder: str) -> bool:
    if encoder == CPU_RENDER_ENCODER:
        return True
    try:
        result = subprocess.run(
            [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=c=black:s=256x256:d=0.1",
                "-an",
                "-c:v",
                encoder,
                "-f",
                "null",
                "-",
            ],
            capture_output=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0


def iter_render_encoder_candidates(ffmpeg: str, render_preset: RenderPreset = RenderPreset.SOURCE) -> list[str]:
    if render_preset == RenderPreset.CPU_QUALITY:
        return [CPU_RENDER_ENCODER]
    available_encoders = get_available_video_encoders(ffmpeg)
    candidates = [encoder for encoder in GPU_RENDER_ENCODERS if encoder in available_encoders]
    verified = [encoder for encoder in candidates if _encoder_smoke_test(ffmpeg, encoder)]
    # Always add the CPU encoder as a fallback so rendering continues on the
    # CPU instead of failing silently when no GPU is available.
    verified.append(CPU_RENDER_ENCODER)
    return verified


def require_ffmpeg() -> str:
    ffmpeg = get_ffmpeg_path()
    if not _check_binary(ffmpeg):
        raise FFmpegError("FFmpeg was not found. Install it from https://ffmpeg.org/download.html")
    return str(ffmpeg)


def require_ffprobe() -> str:
    ffprobe = get_ffprobe_path()
    if not _check_binary(ffprobe):
        raise FFmpegError("ffprobe was not found. Install it from https://ffmpeg.org/download.html")
    return str(ffprobe)


ProgressCallback = Callable[[float], None]


def _run_ffmpeg(args: list[str], timeout: int = 600) -> None:
    result = subprocess.run(args, capture_output=True, timeout=timeout, check=False)
    if result.returncode != 0:
        stderr = result.stderr.decode("utf-8", errors="ignore")
        raise FFmpegError(f"FFmpeg error: {stderr[:500]}")


def _run_ffmpeg_with_progress(
    args: list[str],
    duration_seconds: float,
    progress_callback: ProgressCallback,
    timeout: int = 600,
) -> None:
    process = subprocess.Popen(
        args,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="ignore",
    )
    progress: dict[str, str] = {}
    try:
        assert process.stdout is not None
        for line in process.stdout:
            key, _, value = line.strip().partition("=")
            if not key:
                continue
            progress[key] = value
            if key == "progress":
                percent = parse_ffmpeg_progress_percent(progress, duration_seconds)
                if percent is not None:
                    progress_callback(percent)
                if value == "end":
                    progress_callback(100)
                progress = {}
        _, stderr = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        _, stderr = process.communicate()
        raise FFmpegError(f"FFmpeg timed out: {stderr[:500]}")
    if process.returncode != 0:
        raise FFmpegError(f"FFmpeg error: {stderr[:500]}")


def parse_ffmpeg_progress_percent(progress: dict[str, str], duration_seconds: float) -> float | None:
    if duration_seconds <= 0:
        return None
    seconds: float | None = None
    if "out_time_us" in progress:
        seconds = _parse_float(progress["out_time_us"]) / 1_000_000
    elif "out_time_ms" in progress:
        seconds = _parse_float(progress["out_time_ms"]) / 1_000_000
    elif "out_time" in progress:
        seconds = _parse_timecode(progress["out_time"])
    if seconds is None:
        return None
    return max(0.0, min(100.0, seconds / duration_seconds * 100))


def _parse_float(value: str) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _parse_timecode(value: str) -> float | None:
    parts = value.split(":")
    if len(parts) != 3:
        return None
    try:
        hours = float(parts[0])
        minutes = float(parts[1])
        seconds = float(parts[2])
    except ValueError:
        return None
    return hours * 3600 + minutes * 60 + seconds


def extract_audio(input_path: Path, output_path: Path, progress_callback: ProgressCallback | None = None) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg = require_ffmpeg()
    args = [
        ffmpeg,
        "-y",
        "-i",
        str(input_path),
        "-vn",
        "-acodec",
        "pcm_s16le",
        "-ar",
        "16000",
        "-ac",
        "1",
    ]
    if progress_callback is None:
        _run_ffmpeg([*args, str(output_path)], timeout=900)
    else:
        duration_seconds = get_duration_ffprobe(input_path)
        _run_ffmpeg_with_progress(
            [
                ffmpeg,
                "-y",
                "-nostats",
                "-loglevel",
                "error",
                "-progress",
                "pipe:1",
                *args[2:],
                str(output_path),
            ],
            duration_seconds,
            progress_callback,
            timeout=900,
        )
    if not output_path.exists() or output_path.stat().st_size == 0:
        raise FFmpegError("Audio extraction completed but output file was not created.")


def cut_audio_chunk(input_path: Path, output_path: Path, start_seconds: float, duration_seconds: float) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg = require_ffmpeg()
    _run_ffmpeg(
        [
            ffmpeg,
            "-y",
            "-ss",
            f"{start_seconds:.3f}",
            "-t",
            f"{duration_seconds:.3f}",
            "-i",
            str(input_path),
            "-vn",
            "-acodec",
            "pcm_s16le",
            "-ar",
            "16000",
            "-ac",
            "1",
            str(output_path),
        ],
        timeout=300,
    )


def get_duration_ffprobe(filepath: Path) -> float:
    ffprobe = require_ffprobe()
    result = subprocess.run(
        [
            ffprobe,
            "-v",
            "quiet",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(filepath),
        ],
        capture_output=True,
        timeout=30,
        check=False,
    )
    if result.returncode != 0:
        stderr = result.stderr.decode("utf-8", errors="ignore")
        raise FFmpegError(f"ffprobe error: {stderr[:500]}")
    return float(result.stdout.decode("utf-8").strip())


def parse_ffprobe_video_dimensions(output: str) -> tuple[int, int]:
    try:
        payload = json.loads(output)
        stream = payload["streams"][0]
        width = int(stream["width"])
        height = int(stream["height"])
    except (KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise FFmpegError("Video dimensions could not be read from ffprobe output.") from exc

    rotation = _ffprobe_stream_rotation(stream)
    if abs(rotation) % 180 == 90:
        width, height = height, width
    if width <= 0 or height <= 0:
        raise FFmpegError("Video dimensions in ffprobe output are invalid.")
    return width, height


def get_video_dimensions_ffprobe(filepath: Path) -> tuple[int, int]:
    ffprobe = require_ffprobe()
    result = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_streams",
            "-of",
            "json",
            str(filepath),
        ],
        capture_output=True,
        timeout=30,
        check=False,
    )
    if result.returncode != 0:
        stderr = result.stderr.decode("utf-8", errors="ignore")
        raise FFmpegError(f"ffprobe error: {stderr[:500]}")
    return parse_ffprobe_video_dimensions(result.stdout.decode("utf-8", errors="ignore"))


def _ffprobe_stream_rotation(stream: dict) -> int:
    tags = stream.get("tags") if isinstance(stream, dict) else None
    if isinstance(tags, dict) and "rotate" in tags:
        return _parse_rotation(tags["rotate"])
    side_data_list = stream.get("side_data_list") if isinstance(stream, dict) else None
    if isinstance(side_data_list, list):
        for side_data in side_data_list:
            if isinstance(side_data, dict) and "rotation" in side_data:
                return _parse_rotation(side_data["rotation"])
    return 0


def _parse_rotation(value: object) -> int:
    try:
        return int(round(float(str(value))))
    except (TypeError, ValueError):
        return 0


def has_audio_stream(filepath: Path) -> bool:
    ffprobe = require_ffprobe()
    result = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-select_streams",
            "a:0",
            "-show_entries",
            "stream=index",
            "-of",
            "csv=p=0",
            str(filepath),
        ],
        capture_output=True,
        timeout=30,
        check=False,
    )
    if result.returncode != 0:
        stderr = result.stderr.decode("utf-8", errors="ignore")
        raise FFmpegError(f"ffprobe error: {stderr[:500]}")
    return bool(result.stdout.decode("utf-8", errors="ignore").strip())


def extract_thumbnail(video_path: Path, output_path: Path, seek_seconds: float = 5.0) -> None:
    """Extract a single JPEG frame from the video at seek_seconds."""
    ffmpeg = require_ffmpeg()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    _run_ffmpeg(
        [
            ffmpeg,
            "-y",
            "-ss",
            f"{seek_seconds:.3f}",
            "-i",
            str(video_path),
            "-vframes",
            "1",
            "-vf",
            "scale='min(1280,iw)':-2",
            "-q:v",
            "4",
            str(output_path),
        ],
        timeout=30,
    )


def escape_subtitles_filter_path(path: Path) -> str:
    text = str(path.resolve())
    return text.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")


def _render_filter_args(subtitle_path: Path, render_preset: RenderPreset) -> list[str]:
    subtitle_filter = f"subtitles='{escape_subtitles_filter_path(subtitle_path)}'"
    filters = []
    if render_preset == RenderPreset.FULLHD_1080P_60:
        filters.extend(["scale='min(1920,iw)':'min(1080,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2", "fps=60"])
    elif render_preset == RenderPreset.FULLHD_1080P_30:
        filters.extend(["scale='min(1920,iw)':'min(1080,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2", "fps=30"])
    elif render_preset == RenderPreset.HD_720P_60:
        filters.extend(["scale='min(1280,iw)':'min(720,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2", "fps=60"])
    elif render_preset == RenderPreset.HD_720P_30:
        filters.extend(["scale='min(1280,iw)':'min(720,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2", "fps=30"])
    elif render_preset == RenderPreset.SD_480P_30:
        filters.extend(["scale='min(854,iw)':'min(480,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2", "fps=30"])
    filters.append(subtitle_filter)
    return ["-vf", ",".join(filters)]


def _render_output_args(render_preset: RenderPreset, encoder: str) -> list[str]:
    args = ["-c:v", encoder]
    if encoder == CPU_RENDER_ENCODER:
        if render_preset == RenderPreset.CPU_QUALITY:
            args.extend(["-preset", "slow", "-crf", "18"])
        else:
            args.extend(["-preset", "medium", "-crf", "23"])
    args.extend(["-pix_fmt", "yuv420p"])
    args.extend(["-c:a", "aac"])
    args.extend(["-movflags", "+faststart"])
    return args


def _burn_in_subtitles_once(
    video_path: Path,
    subtitle_path: Path,
    output_path: Path,
    render_preset: RenderPreset,
    encoder: str,
    progress_callback: ProgressCallback | None,
) -> None:
    ffmpeg = require_ffmpeg()
    args = [
        ffmpeg,
        "-y",
        "-i",
        str(video_path),
        *_render_filter_args(subtitle_path, render_preset),
        *_render_output_args(render_preset, encoder),
    ]
    if progress_callback is None:
        _run_ffmpeg([*args, str(output_path)], timeout=1800)
    else:
        duration_seconds = get_duration_ffprobe(video_path)
        _run_ffmpeg_with_progress(
            [
                ffmpeg,
                "-y",
                "-nostats",
                "-loglevel",
                "error",
                "-progress",
                "pipe:1",
                *args[2:],
                str(output_path),
            ],
            duration_seconds,
            progress_callback,
            timeout=1800,
        )
    if not output_path.exists() or output_path.stat().st_size == 0:
        raise FFmpegError("Render completed but output file was not created.")


def burn_in_subtitles(
    video_path: Path,
    subtitle_path: Path,
    output_path: Path,
    render_preset: RenderPreset = RenderPreset.SOURCE,
    progress_callback: ProgressCallback | None = None,
) -> str:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg = require_ffmpeg()
    candidates = iter_render_encoder_candidates(ffmpeg, render_preset)
    last_error: Exception | None = None
    for encoder in candidates:
        try:
            _burn_in_subtitles_once(video_path, subtitle_path, output_path, render_preset, encoder, progress_callback)
            return encoder
        except Exception as exc:
            last_error = exc
            if encoder == CPU_RENDER_ENCODER:
                break
            if output_path.exists():
                output_path.unlink()
    if last_error is not None:
        raise last_error
    if render_preset == RenderPreset.CPU_QUALITY:
        raise FFmpegError("No CPU render encoder was found: libx264 is not available in ffmpeg.")
    raise FFmpegError("No GPU render encoder was found. Try the CPU Quality preset.")


def separate_rendered_media(render_path: Path, silent_video_path: Path, audio_path: Path) -> None:
    ffmpeg = require_ffmpeg()
    if not has_audio_stream(render_path):
        raise FFmpegError("No audio stream was found to separate in the rendered MP4.")
    silent_video_path.parent.mkdir(parents=True, exist_ok=True)
    audio_path.parent.mkdir(parents=True, exist_ok=True)
    _run_ffmpeg(
        [
            ffmpeg,
            "-y",
            "-i",
            str(render_path),
            "-map",
            "0:v:0",
            "-c:v",
            "copy",
            "-an",
            str(silent_video_path),
        ],
        timeout=1800,
    )
    _run_ffmpeg(
        [
            ffmpeg,
            "-y",
            "-i",
            str(render_path),
            "-map",
            "0:a:0",
            "-c:a",
            "aac",
            str(audio_path),
        ],
        timeout=1800,
    )
    if not silent_video_path.exists() or silent_video_path.stat().st_size == 0:
        raise FFmpegError("Silent MP4 output was not created.")
    if not audio_path.exists() or audio_path.stat().st_size == 0:
        raise FFmpegError("Audio M4A output was not created.")


def replace_video_audio(video_path: Path, audio_path: Path, output_path: Path) -> None:
    ffmpeg = require_ffmpeg()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    _run_ffmpeg(
        [
            ffmpeg,
            "-y",
            "-i",
            str(video_path),
            "-i",
            str(audio_path),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-shortest",
            "-movflags",
            "+faststart",
            str(output_path),
        ],
        timeout=1800,
    )
    if not output_path.exists() or output_path.stat().st_size == 0:
        raise FFmpegError("Edited MP4 output was not created.")


def concat_videos(video_paths: list[Path], output_path: Path) -> None:
    if len(video_paths) < 2:
        raise FFmpegError("Concat requires at least two videos.")
    ffmpeg = require_ffmpeg()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    list_path = output_path.with_suffix(".concat.txt")
    list_path.write_text(
        "\n".join(f"file '{_escape_concat_file(path)}'" for path in video_paths) + "\n",
        encoding="utf-8",
    )
    copy_args = [
        ffmpeg,
        "-y",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(list_path),
        "-c",
        "copy",
        "-movflags",
        "+faststart",
        str(output_path),
    ]
    try:
        _run_ffmpeg(copy_args, timeout=1800)
    except FFmpegError:
        if output_path.exists():
            output_path.unlink()
        _run_ffmpeg(
            [
                ffmpeg,
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(list_path),
                "-c:v",
                CPU_RENDER_ENCODER,
                "-preset",
                "veryfast",
                "-crf",
                "20",
                "-c:a",
                "aac",
                "-movflags",
                "+faststart",
                str(output_path),
            ],
            timeout=1800,
        )
    finally:
        if list_path.exists():
            list_path.unlink()
    if not output_path.exists() or output_path.stat().st_size == 0:
        raise FFmpegError("Concatenated MP4 output was not created.")


def trim_and_speed_video(
    video_path: Path,
    output_path: Path,
    start_seconds: float | None,
    end_seconds: float | None,
    speed: float,
    allow_cpu_fallback: bool = False,
) -> str:
    if speed < 0.25 or speed > 4.0:
        raise FFmpegError("Speed must be between 0.25 and 4.0.")
    if start_seconds is not None and end_seconds is not None and end_seconds <= start_seconds:
        raise FFmpegError("end_seconds must be greater than start_seconds.")
    ffmpeg = require_ffmpeg()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    gpu_encoders = _gpu_edit_encoder_candidates(ffmpeg)
    if not gpu_encoders and not allow_cpu_fallback:
        raise FFmpegError(
            "No GPU edit encoder was found. h264_nvenc, h264_qsv, or h264_amf is required for the transform; CPU fallback is disabled."
        )
    encoders = gpu_encoders if not allow_cpu_fallback else [*gpu_encoders, CPU_RENDER_ENCODER]
    last_error: Exception | None = None
    for encoder in encoders:
        try:
            _trim_and_speed_video_once(video_path, output_path, start_seconds, end_seconds, speed, ffmpeg, encoder)
            return encoder
        except Exception as exc:
            last_error = exc
            if output_path.exists():
                output_path.unlink()
            if encoder == CPU_RENDER_ENCODER:
                break
    if last_error is not None:
        raise last_error
    raise FFmpegError("No CPU edit encoder was found: libx264 is not available in ffmpeg.")


def _trim_and_speed_video_once(
    video_path: Path,
    output_path: Path,
    start_seconds: float | None,
    end_seconds: float | None,
    speed: float,
    ffmpeg: str,
    encoder: str,
) -> None:
    trim_parts = []
    if start_seconds is not None:
        trim_parts.append(f"start={start_seconds:.3f}")
    if end_seconds is not None:
        trim_parts.append(f"end={end_seconds:.3f}")
    video_trim = f"trim={':'.join(trim_parts)}" if trim_parts else "trim"
    audio_trim = f"atrim={':'.join(trim_parts)}" if trim_parts else "atrim"
    atempo_chain = ",".join(f"atempo={value:.6g}" for value in _atempo_values(speed))
    filter_complex = (
        f"[0:v:0]{video_trim},setpts=(PTS-STARTPTS)/{speed:.6g}[v];"
        f"[0:a:0]{audio_trim},asetpts=PTS-STARTPTS,{atempo_chain}[a]"
    )
    _run_ffmpeg(
        [
            ffmpeg,
            "-y",
            "-i",
            str(video_path),
            "-filter_complex",
            filter_complex,
            "-map",
            "[v]",
            "-map",
            "[a]",
            "-c:v",
            encoder,
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-movflags",
            "+faststart",
            str(output_path),
        ],
        timeout=1800,
    )
    if not output_path.exists() or output_path.stat().st_size == 0:
        raise FFmpegError("Edited MP4 output was not created.")


def _select_gpu_edit_encoder(ffmpeg: str) -> str:
    candidates = _gpu_edit_encoder_candidates(ffmpeg)
    if not candidates:
        raise FFmpegError(
            "No GPU edit encoder was found. h264_nvenc, h264_qsv, or h264_amf is required for the transform; CPU fallback is disabled."
        )
    return candidates[0]


def _gpu_edit_encoder_candidates(ffmpeg: str) -> list[str]:
    return [encoder for encoder in iter_render_encoder_candidates(ffmpeg, RenderPreset.SOURCE) if encoder in GPU_RENDER_ENCODERS]


def _atempo_values(speed: float) -> list[float]:
    values: list[float] = []
    remaining = speed
    while remaining > 2.0:
        values.append(2.0)
        remaining /= 2.0
    while remaining < 0.5:
        values.append(0.5)
        remaining /= 0.5
    values.append(remaining)
    return values


def _escape_concat_file(path: Path) -> str:
    return str(path.resolve()).replace("\\", "/").replace("'", "'\\''")
