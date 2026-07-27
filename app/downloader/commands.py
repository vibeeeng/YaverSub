import json
from pathlib import Path

from app.downloader.models import DownloadPreset, DownloadPreview, DownloadRecord


FORMAT_SELECTORS = {
    DownloadPreset.BEST_MP4: "bv[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv+ba/b",
    DownloadPreset.MP4_1080: (
        "bv[height<=1080][ext=mp4]+ba[ext=m4a]/"
        "b[height<=1080][ext=mp4]/"
        "bv[height<=1080]+ba/b[height<=1080]"
    ),
    DownloadPreset.MP4_720: (
        "bv[height<=720][ext=mp4]+ba[ext=m4a]/"
        "b[height<=720][ext=mp4]/"
        "bv[height<=720]+ba/b[height<=720]"
    ),
    DownloadPreset.M4A: "m4a/bestaudio/best",
}


def build_preview_args(binary: Path, url: str) -> list[str]:
    return [
        str(binary),
        "--no-config",
        "--no-playlist",
        "--skip-download",
        "--no-warnings",
        "--print",
        "%(.{id,title,duration,thumbnail,extractor,webpage_url,live_status})j",
        url,
    ]


def build_download_args(
    binary: Path,
    record: DownloadRecord,
    downloads_dir: Path,
    ffmpeg_dir: Path | None,
) -> list[str]:
    args = [
        str(binary),
        "--no-config",
        "--no-playlist",
        "--newline",
        "--windows-filenames",
        "--progress-template",
        "download:YAVERSUB_PROGRESS:%(progress)j",
        "--progress-template",
        "postprocess:YAVERSUB_POSTPROCESS:%(progress)j",
        "--print",
        "after_move:YAVERSUB_FILE:%(filepath)j",
        "-P",
        str(downloads_dir),
        "-o",
        "%(title).180B [%(id)s].%(ext)s",
        "-f",
        FORMAT_SELECTORS[record.preset],
    ]
    if ffmpeg_dir is not None:
        args.extend(["--ffmpeg-location", str(ffmpeg_dir)])
    if record.preset is DownloadPreset.M4A:
        args.extend(["-x", "--audio-format", "m4a"])
    else:
        args.extend(["--merge-output-format", "mp4"])
    if record.start_seconds is not None and (
        record.end_seconds is not None or record.end_at_media_end
    ):
        section_end = (
            "inf" if record.end_at_media_end else str(record.end_seconds)
        )
        args.extend(
            [
                "--download-sections",
                f"*{record.start_seconds}-{section_end}",
            ]
        )
    return [*args, record.url]


def parse_preview_json(line: str) -> DownloadPreview:
    payload = json.loads(line)
    return DownloadPreview(
        url=str(payload["webpage_url"]),
        extractor=str(payload["extractor"]),
        media_id=str(payload["id"]),
        title=str(payload["title"]),
        duration=payload.get("duration"),
        thumbnail_url=payload.get("thumbnail"),
        live_status=payload.get("live_status"),
    )


def parse_progress_line(line: str) -> tuple[str, dict[str, object]] | None:
    prefixes = {
        "YAVERSUB_PROGRESS:": "download",
        "YAVERSUB_POSTPROCESS:": "postprocess",
    }
    for prefix, phase in prefixes.items():
        if line.startswith(prefix):
            payload = json.loads(line[len(prefix) :])
            return phase, payload
    return None


def parse_output_path(line: str) -> str | None:
    prefix = "YAVERSUB_FILE:"
    return json.loads(line[len(prefix) :]) if line.startswith(prefix) else None
