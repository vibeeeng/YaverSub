from pathlib import Path
import socket

import pytest
from pydantic import ValidationError

from app.downloader.commands import build_download_args, parse_progress_line
from app.downloader.models import (
    DownloadCreateRequest,
    DownloadPreset,
    DownloadRecord,
    DownloadRecordView,
    DownloadStatus,
)
from app.downloader.validation import ensure_output_path, validate_download_range, validate_public_url


def public_resolver(_host, _port, type=socket.SOCK_STREAM):
    return [(socket.AF_INET, type, 6, "", ("142.250.184.46", 443))]


def private_resolver(_host, _port, type=socket.SOCK_STREAM):
    return [(socket.AF_INET, type, 6, "", ("127.0.0.1", 443))]


def test_public_https_url_is_normalized():
    assert validate_public_url(" https://www.youtube.com/watch?v=abc ", public_resolver) == (
        "https://www.youtube.com/watch?v=abc"
    )


@pytest.mark.parametrize(
    "url",
    ["file:///tmp/a", "data:text/plain,x", "http://localhost/a", "javascript:alert(1)"],
)
def test_unsafe_url_is_rejected(url):
    with pytest.raises(ValueError):
        validate_public_url(url, public_resolver)


def test_private_dns_result_is_rejected():
    with pytest.raises(ValueError, match="public"):
        validate_public_url("https://media.example/video", private_resolver)


def test_host_without_dns_results_is_rejected():
    with pytest.raises(ValueError, match="resolved"):
        validate_public_url("https://missing.example/video", lambda *_args, **_kwargs: [])


def test_range_requires_order_and_known_duration_bound():
    assert validate_download_range(8, 24.5, 30) == (8.0, 24.5)
    with pytest.raises(ValueError):
        validate_download_range(25, 8, 30)
    with pytest.raises(ValueError):
        validate_download_range(8, 31, 30)


def test_range_accepts_explicit_media_end():
    assert validate_download_range(75.25, None, 120, True) == (75.25, None)


@pytest.mark.parametrize(
    ("start", "end"),
    [(None, None), (75, 90), (120, None)],
)
def test_range_rejects_invalid_media_end_combinations(start, end):
    with pytest.raises(ValueError):
        validate_download_range(start, end, 120, True)


def test_output_path_must_stay_inside_downloads_dir(tmp_path):
    downloads = tmp_path / "downloads"
    downloads.mkdir()
    target = downloads / "video.mp4"
    target.write_bytes(b"x")
    assert ensure_output_path(downloads, target) == target.resolve()
    with pytest.raises(ValueError):
        ensure_output_path(downloads, tmp_path / "outside.mp4")


def test_create_request_uses_closed_preset_enum():
    request = DownloadCreateRequest(url="https://example.com/v", preset="mp4_1080")
    assert request.preset is DownloadPreset.MP4_1080
    with pytest.raises(ValidationError):
        DownloadCreateRequest(url="https://example.com/v", preset="raw_cli")


def test_1080_command_is_single_video_config_free_and_bounded(tmp_path):
    record = DownloadRecord(
        download_id="download_0123456789abcdef0123456789abcdef",
        url="https://example.com/v",
        title="Example",
        preset=DownloadPreset.MP4_1080,
        status=DownloadStatus.CREATED,
    )
    args = build_download_args(Path("yt-dlp"), record, tmp_path, None)
    assert "--no-config" in args
    assert "--no-playlist" in args
    assert "height<=1080" in args[args.index("-f") + 1]
    assert "--merge-output-format" in args
    assert "--cookies-from-browser" not in args


def test_progress_parser_accepts_only_tagged_json():
    parsed = parse_progress_line(
        'YAVERSUB_PROGRESS:{"status":"downloading","downloaded_bytes":50,"total_bytes":100}'
    )
    assert parsed == (
        "download",
        {"status": "downloading", "downloaded_bytes": 50, "total_bytes": 100},
    )
    assert parse_progress_line("[download] 50%") is None


def test_public_record_view_hides_absolute_output_path():
    record = DownloadRecord(
        download_id="download_0123456789abcdef0123456789abcdef",
        url="https://example.com/v",
        title="Example",
        preset=DownloadPreset.BEST_MP4,
        status=DownloadStatus.COMPLETED,
        output_path="D:/downloads/Example.mp4",
    )
    payload = DownloadRecordView.from_record(record).model_dump()
    assert "output_path" not in payload
    assert payload["output_name"] == "Example.mp4"
