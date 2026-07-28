import json
from types import SimpleNamespace

import pytest

from app.audio.ffmpeg_utils import FFmpegError
from app.montage.models import MediaProbe, MontageManifest
from app.montage.probe import (
    MontageValidationError,
    parse_probe_json,
    probe_media,
    validate_manifest_against_probes,
)


def probe_json(*, audio=True, transfer="bt709", rotation=0, side_rotation=None):
    video = {
        "codec_type": "video",
        "codec_name": "h264",
        "width": 1920,
        "height": 1080,
        "sample_aspect_ratio": "1:1",
        "r_frame_rate": "30000/1001",
        "avg_frame_rate": "24000/1001",
        "pix_fmt": "yuv420p",
        "bits_per_raw_sample": "8",
        "start_time": "0.125000",
        "color_transfer": transfer,
        "color_primaries": "bt709",
        "color_space": "bt709",
        "tags": {"rotate": str(rotation)},
    }
    if side_rotation is not None:
        video["side_data_list"] = [{"rotation": side_rotation}]
    streams = [video]
    if audio:
        streams.append(
            {
                "codec_type": "audio",
                "codec_name": "aac",
                "sample_rate": "44100",
                "channels": 1,
                "channel_layout": "mono",
            }
        )
    return json.dumps(
        {
            "format": {
                "duration": "2.500",
                "format_name": "mov,mp4,m4a,3gp,3g2,mj2",
            },
            "streams": streams,
        }
    )


def test_parse_probe_reads_duration_rotation_and_optional_audio():
    probe = parse_probe_json(probe_json(rotation=90))

    assert probe.duration_ms == 2500
    assert (probe.width, probe.height, probe.rotation) == (1920, 1080, 90)
    assert (probe.display_width, probe.display_height) == (1080, 1920)
    assert probe.has_audio is True
    assert (probe.audio_sample_rate, probe.audio_channels) == (44100, 1)
    assert probe.video_start_time_ms == 125
    assert probe.r_frame_rate == "30000/1001"
    assert probe.avg_frame_rate == "24000/1001"


def test_parse_probe_prefers_and_normalizes_side_data_rotation():
    probe = parse_probe_json(probe_json(rotation=180, side_rotation=-90))

    assert probe.rotation == 270


def test_parse_probe_uses_circular_distance_near_full_rotation():
    probe = parse_probe_json(probe_json(side_rotation=359))

    assert probe.rotation == 0


def test_parse_probe_accepts_silent_source():
    assert parse_probe_json(probe_json(audio=False)).has_audio is False


@pytest.mark.parametrize("transfer", ["smpte2084", "arib-std-b67"])
def test_parse_probe_rejects_hdr_transfer(transfer):
    with pytest.raises(MontageValidationError, match="HDR"):
        parse_probe_json(probe_json(transfer=transfer))


@pytest.mark.parametrize(
    "payload",
    [
        "{",
        json.dumps({"format": {"duration": "2.0"}, "streams": []}),
        json.dumps(
            {
                "format": {"duration": "nan"},
                "streams": [
                    {
                        "codec_type": "video",
                        "codec_name": "h264",
                        "width": 640,
                        "height": 360,
                    }
                ],
            }
        ),
    ],
)
def test_parse_probe_rejects_malformed_or_unusable_payload(payload):
    with pytest.raises(MontageValidationError):
        parse_probe_json(payload)


def test_probe_media_uses_bounded_structured_ffprobe_call(tmp_path, monkeypatch):
    calls = []

    def fake_run(args, **kwargs):
        calls.append((args, kwargs))
        return SimpleNamespace(returncode=0, stdout=probe_json().encode(), stderr=b"")

    monkeypatch.setattr("app.montage.probe.require_ffprobe", lambda: "ffprobe-bin")
    monkeypatch.setattr("app.montage.probe.subprocess.run", fake_run)
    source = tmp_path / "source.mp4"

    probe = probe_media(source)

    assert probe.duration_ms == 2500
    args, kwargs = calls[0]
    assert args[0] == "ffprobe-bin"
    assert args[-1] == str(source)
    assert "-show_entries" in args
    assert kwargs["timeout"] == 30
    assert kwargs["check"] is False


def test_probe_media_maps_process_failure_to_client_safe_error(tmp_path, monkeypatch):
    monkeypatch.setattr("app.montage.probe.require_ffprobe", lambda: "ffprobe-bin")
    monkeypatch.setattr(
        "app.montage.probe.subprocess.run",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=1, stdout=b"", stderr=b"private local details"
        ),
    )

    with pytest.raises(MontageValidationError, match="Video metadata could not be read"):
        probe_media(tmp_path / "source.mp4")


def test_probe_media_maps_missing_ffprobe_to_client_safe_error(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        "app.montage.probe.require_ffprobe",
        lambda: (_ for _ in ()).throw(FFmpegError("private resolver detail")),
    )

    with pytest.raises(MontageValidationError, match="Video metadata could not be read"):
        probe_media(tmp_path / "source.mp4")


def test_validation_allows_50ms_boundary_tolerance(valid_montage_payload):
    manifest = MontageManifest.model_validate(valid_montage_payload)
    probes = {
        asset.id: MediaProbe(
            duration_ms=clip_end, video_codec="h264", width=640, height=360
        )
        for asset, clip_end in zip(manifest.assets, [450, 2150], strict=True)
    }

    validate_manifest_against_probes(manifest, probes, tolerance_ms=50)


def test_validation_rejects_cut_past_source(valid_montage_payload):
    manifest = MontageManifest.model_validate(valid_montage_payload)
    probes = {
        "asset-a": MediaProbe(
            duration_ms=449, video_codec="h264", width=640, height=360
        ),
        "asset-b": MediaProbe(
            duration_ms=2149, video_codec="h264", width=640, height=360
        ),
    }

    with pytest.raises(MontageValidationError, match="source duration"):
        validate_manifest_against_probes(manifest, probes, tolerance_ms=50)


def test_validation_rejects_incomplete_probe_mapping(valid_montage_payload):
    manifest = MontageManifest.model_validate(valid_montage_payload)

    with pytest.raises(MontageValidationError, match="incomplete"):
        validate_manifest_against_probes(
            manifest,
            {
                "asset-a": MediaProbe(
                    duration_ms=3000,
                    video_codec="h264",
                    width=640,
                    height=360,
                )
            },
        )
