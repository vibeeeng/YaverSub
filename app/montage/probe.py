import json
import math
import subprocess
from pathlib import Path
from typing import Any

from app.audio.ffmpeg_utils import FFmpegError, require_ffprobe
from app.montage.models import MediaProbe, MontageManifest


HDR_TRANSFERS = {"smpte2084", "arib-std-b67"}


class MontageValidationError(ValueError):
    pass


def _optional_int(value: Any) -> int | None:
    if value in (None, ""):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _time_ms(value: Any) -> int | None:
    if value in (None, ""):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed):
        return None
    return round(parsed * 1000)


def _rotation(stream: dict[str, Any]) -> int:
    raw: Any = None
    side_data = stream.get("side_data_list")
    if isinstance(side_data, list):
        for item in side_data:
            if isinstance(item, dict) and "rotation" in item:
                raw = item["rotation"]
                break
    if raw is None:
        tags = stream.get("tags")
        if isinstance(tags, dict):
            raw = tags.get("rotate")
    try:
        normalized = round(float(raw)) % 360
    except (TypeError, ValueError):
        return 0
    return min(
        (0, 90, 180, 270),
        key=lambda angle: abs((angle - normalized + 180) % 360 - 180),
    )


def parse_probe_json(raw: str) -> MediaProbe:
    try:
        payload = json.loads(raw)
        streams = payload["streams"]
        format_data = payload["format"]
        if not isinstance(streams, list) or not isinstance(format_data, dict):
            raise TypeError
        video = next(
            stream
            for stream in streams
            if isinstance(stream, dict) and stream.get("codec_type") == "video"
        )
        duration_seconds = float(format_data["duration"])
        width = int(video["width"])
        height = int(video["height"])
        video_codec = str(video["codec_name"]).strip()
    except (
        json.JSONDecodeError,
        KeyError,
        StopIteration,
        TypeError,
        ValueError,
    ) as exc:
        raise MontageValidationError("Video metadata could not be read.") from exc

    if (
        not math.isfinite(duration_seconds)
        or duration_seconds <= 0
        or width <= 0
        or height <= 0
        or not video_codec
    ):
        raise MontageValidationError("Video metadata could not be read.")

    transfer = video.get("color_transfer")
    if isinstance(transfer, str) and transfer.lower() in HDR_TRANSFERS:
        raise MontageValidationError(
            "HDR sources are not supported in this version."
        )

    audio = next(
        (
            stream
            for stream in streams
            if isinstance(stream, dict) and stream.get("codec_type") == "audio"
        ),
        None,
    )
    try:
        return MediaProbe(
            duration_ms=round(duration_seconds * 1000),
            container_name=format_data.get("format_name"),
            video_codec=video_codec,
            width=width,
            height=height,
            rotation=_rotation(video),
            sample_aspect_ratio=video.get("sample_aspect_ratio"),
            r_frame_rate=video.get("r_frame_rate"),
            avg_frame_rate=video.get("avg_frame_rate"),
            pixel_format=video.get("pix_fmt"),
            bits_per_raw_sample=_optional_int(video.get("bits_per_raw_sample")),
            video_start_time_ms=_time_ms(video.get("start_time")),
            has_audio=audio is not None,
            audio_codec=audio.get("codec_name") if audio else None,
            audio_sample_rate=_optional_int(audio.get("sample_rate"))
            if audio
            else None,
            audio_channels=_optional_int(audio.get("channels"))
            if audio
            else None,
            audio_channel_layout=audio.get("channel_layout")
            if audio
            else None,
            color_transfer=transfer,
            color_primaries=video.get("color_primaries"),
            color_space=video.get("color_space"),
        )
    except ValueError as exc:
        raise MontageValidationError("Video metadata could not be read.") from exc


def probe_media(path: Path) -> MediaProbe:
    try:
        ffprobe = require_ffprobe()
        result = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "format=duration,format_name:"
                "stream=index,codec_type,codec_name,width,height,"
                "sample_aspect_ratio,r_frame_rate,avg_frame_rate,pix_fmt,"
                "bits_per_raw_sample,start_time,sample_rate,channels,"
                "channel_layout,color_transfer,color_primaries,color_space:"
                "stream_tags=rotate:"
                "stream_side_data=rotation",
                "-of",
                "json",
                str(path),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=30,
            check=False,
        )
    except (FFmpegError, OSError, subprocess.TimeoutExpired) as exc:
        raise MontageValidationError("Video metadata could not be read.") from exc
    if result.returncode != 0:
        raise MontageValidationError("Video metadata could not be read.")
    stdout = result.stdout
    if isinstance(stdout, bytes):
        raw = stdout.decode("utf-8", errors="replace")
    else:
        raw = str(stdout)
    return parse_probe_json(raw)


def validate_manifest_against_probes(
    manifest: MontageManifest,
    probes_by_asset_id: dict[str, MediaProbe],
    tolerance_ms: int = 50,
) -> None:
    expected = {asset.id for asset in manifest.assets}
    if set(probes_by_asset_id) != expected:
        raise MontageValidationError("Asset probe mapping is incomplete.")
    durations = {
        asset_id: probe.duration_ms
        for asset_id, probe in probes_by_asset_id.items()
    }
    for clip in manifest.clips:
        if clip.out_ms > durations[clip.asset_id] + tolerance_ms:
            raise MontageValidationError(
                f"Clip {clip.id} exceeds its source duration."
            )
