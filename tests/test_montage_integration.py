import os
from pathlib import Path
import subprocess

import pytest

from app.audio.ffmpeg_utils import require_ffmpeg
from app.montage.ffmpeg import build_filter_graph, build_render_args
from app.montage.models import MontageManifest
from app.montage.probe import (
    probe_media,
    validate_manifest_against_probes,
)
from app.montage.service import validate_rendered_output


RUN_FFMPEG_INTEGRATION = os.getenv("RUN_FFMPEG_INTEGRATION") == "1"
pytestmark = pytest.mark.skipif(
    not RUN_FFMPEG_INTEGRATION,
    reason="set RUN_FFMPEG_INTEGRATION=1 for local synthetic FFmpeg test",
)


def _run(args: list[str], *, timeout: int = 180) -> subprocess.CompletedProcess:
    return subprocess.run(
        args,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=timeout,
        check=True,
    )


def _center_pixel(ffmpeg: str, video: Path, seconds: float) -> bytes:
    result = _run(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            f"{seconds:.3f}",
            "-i",
            str(video),
            "-vf",
            "crop=1:1,format=rgb24",
            "-frames:v",
            "1",
            "-f",
            "rawvideo",
            "pipe:1",
        ]
    )
    return result.stdout[:3]


def test_synthetic_montage_normalizes_silence_and_repeated_cut_order(tmp_path):
    ffmpeg = require_ffmpeg()
    landscape_with_audio = tmp_path / "landscape.mp4"
    portrait_silent = tmp_path / "portrait.mp4"
    _run(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=red:size=640x360:rate=24:duration=2",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=44100:duration=2",
            "-shortest",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(landscape_with_audio),
        ]
    )
    _run(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:size=360x640:rate=25:duration=2",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(portrait_silent),
        ]
    )

    manifest = MontageManifest.model_validate(
        {
            "version": 1,
            "output_profile": "square_1080p30",
            "background": "#000000",
            "assets": [
                {"id": "red", "file_index": 0, "original_name": "red.mp4"},
                {"id": "blue", "file_index": 1, "original_name": "blue.mp4"},
            ],
            "clips": [
                {"id": "red-1", "asset_id": "red", "in_ms": 0, "out_ms": 500},
                {"id": "blue-1", "asset_id": "blue", "in_ms": 0, "out_ms": 500},
                {
                    "id": "red-2",
                    "asset_id": "red",
                    "in_ms": 1000,
                    "out_ms": 1500,
                },
            ],
        }
    )
    assets = {"red": landscape_with_audio, "blue": portrait_silent}
    probes = {asset_id: probe_media(path) for asset_id, path in assets.items()}
    validate_manifest_against_probes(manifest, probes)
    filter_script = tmp_path / "filter_complex.txt"
    filter_script.write_text(
        build_filter_graph(manifest, probes), encoding="utf-8"
    )
    output = tmp_path / "montage.mp4"
    args = build_render_args(
        ffmpeg=ffmpeg,
        manifest=manifest,
        asset_paths=assets,
        probes_by_asset_id=probes,
        filter_script_path=filter_script,
        output_path=output,
        encoder="libx264",
    )

    _run(args, timeout=600)
    validate_rendered_output(output, manifest)
    probe = probe_media(output)

    assert probe.duration_ms == pytest.approx(1500, abs=250)
    assert (probe.display_width, probe.display_height) == (1080, 1080)
    assert probe.video_codec == "h264"
    assert probe.audio_codec == "aac"
    assert probe.audio_sample_rate == 48000
    assert probe.audio_channels == 2

    red_first = _center_pixel(ffmpeg, output, 0.25)
    blue = _center_pixel(ffmpeg, output, 0.75)
    red_last = _center_pixel(ffmpeg, output, 1.25)
    assert red_first[0] > red_first[2] + 80
    assert blue[2] > blue[0] + 80
    assert red_last[0] > red_last[2] + 80
