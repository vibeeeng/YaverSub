from pathlib import Path

import pytest

from app.montage.ffmpeg import build_filter_graph, build_render_args
from app.montage.models import MediaProbe, MontageManifest


def montage_probes(*, audio_for_a=True, audio_for_b=False):
    return {
        "asset-a": MediaProbe(
            duration_ms=3000,
            video_codec="h264",
            width=1280,
            height=720,
            has_audio=audio_for_a,
        ),
        "asset-b": MediaProbe(
            duration_ms=3000,
            video_codec="h264",
            width=720,
            height=1280,
            has_audio=audio_for_b,
        ),
    }


def test_filter_graph_normalizes_every_clip_and_keeps_manifest_order(
    valid_montage_payload,
):
    manifest = MontageManifest.model_validate(valid_montage_payload)

    graph = build_filter_graph(manifest, montage_probes())

    assert "[0:v:0]trim=duration=1.000000,setpts=PTS-STARTPTS" in graph
    assert (
        "scale=w='max(2,trunc(iw*sar*min(1920/(iw*sar),"
        "1080/ih)/2)*2)':h='max(2,trunc(ih*min(1920/(iw*sar),"
        "1080/ih)/2)*2)'"
    ) in graph
    assert "pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=black" in graph
    assert "reset_sar" not in graph
    assert "setsar=1,pad=1920:1080" in graph
    assert "fps=30,format=yuv420p[v0]" in graph
    assert "anullsrc=r=48000:cl=stereo,atrim=duration=1.000000" in graph
    assert "[1:a:0]atrim=duration=0.500000,asetpts=PTS-STARTPTS" in graph
    assert (
        "[v0][a0][v1][a1][v2][a2]"
        "concat=n=3:v=1:a=1[vout][aout]"
    ) in graph


@pytest.mark.parametrize(
    ("profile", "dimensions"),
    [
        ("portrait_1080p30", "1080:1920"),
        ("square_1080p30", "1080:1080"),
    ],
)
def test_filter_graph_uses_selected_profile(
    valid_montage_payload, profile, dimensions
):
    valid_montage_payload["output_profile"] = profile
    manifest = MontageManifest.model_validate(valid_montage_payload)

    graph = build_filter_graph(manifest, montage_probes())

    width, height = dimensions.split(":")
    assert f"min({width}/(iw*sar),{height}/ih)" in graph
    assert f"pad={dimensions}:" in graph


def test_filter_graph_rejects_incomplete_probe_mapping(valid_montage_payload):
    manifest = MontageManifest.model_validate(valid_montage_payload)

    with pytest.raises(ValueError, match="probe"):
        build_filter_graph(manifest, {"asset-a": montage_probes()["asset-a"]})


def test_filter_graph_resets_anamorphic_sar_before_padding(
    valid_montage_payload,
):
    manifest = MontageManifest.model_validate(valid_montage_payload)
    probes = montage_probes()
    probes["asset-b"] = probes["asset-b"].model_copy(
        update={"sample_aspect_ratio": "4:3"}
    )

    graph = build_filter_graph(manifest, probes)

    assert (
        "scale=w='max(2,trunc(iw*sar*min(1920/(iw*sar),"
        "1080/ih)/2)*2)':h='max(2,trunc(ih*min(1920/(iw*sar),"
        "1080/ih)/2)*2)',setsar=1,pad=1920:1080"
    ) in graph


def test_render_args_are_closed_and_do_not_use_shell_strings(
    tmp_path: Path, valid_montage_payload
):
    manifest = MontageManifest.model_validate(valid_montage_payload)
    assets = {
        "asset-a": tmp_path / "source one.mp4",
        "asset-b": tmp_path / "source two.mov",
    }

    args = build_render_args(
        ffmpeg="ffmpeg",
        manifest=manifest,
        asset_paths=assets,
        probes_by_asset_id=montage_probes(audio_for_b=True),
        filter_script_path=tmp_path / "filter.txt",
        output_path=tmp_path / "source.part.mp4",
        encoder="libx264",
    )

    assert isinstance(args, list)
    assert args[:3] == ["ffmpeg", "-hide_banner", "-y"]
    assert args.count("-i") == 3
    assert args.count(str(assets["asset-b"])) == 2
    assert args[:12] == [
        "ffmpeg",
        "-hide_banner",
        "-y",
        "-ss",
        "0.200000",
        "-t",
        "1.000000",
        "-i",
        str(assets["asset-b"]),
        "-ss",
        "0.000000",
        "-t",
    ]
    assert args[args.index("-progress") + 1] == "pipe:1"
    assert "-filter_complex_script" in args
    assert args[args.index("-c:v") + 1] == "libx264"
    assert args[args.index("-preset") + 1] == "medium"
    assert args[args.index("-crf") + 1] == "23"
    assert args[args.index("-c:a") + 1] == "aac"
    assert args[args.index("-ar") + 1] == "48000"
    assert args[args.index("-ac") + 1] == "2"
    assert args[args.index("-movflags") + 1] == "+faststart"
    assert args[-1].endswith("source.part.mp4")


@pytest.mark.parametrize("encoder", ["h264_nvenc", "h264_qsv", "h264_amf"])
def test_gpu_render_args_do_not_receive_x264_only_flags(
    tmp_path, valid_montage_payload, encoder
):
    manifest = MontageManifest.model_validate(valid_montage_payload)
    assets = {
        "asset-a": tmp_path / "a.mp4",
        "asset-b": tmp_path / "b.mp4",
    }

    args = build_render_args(
        ffmpeg="ffmpeg",
        manifest=manifest,
        asset_paths=assets,
        probes_by_asset_id=montage_probes(),
        filter_script_path=tmp_path / "filter.txt",
        output_path=tmp_path / "source.part.mp4",
        encoder=encoder,
    )

    assert args[args.index("-c:v") + 1] == encoder
    assert "-preset" not in args
    assert "-crf" not in args


def test_render_args_reject_unknown_encoder(tmp_path, valid_montage_payload):
    manifest = MontageManifest.model_validate(valid_montage_payload)
    assets = {
        "asset-a": tmp_path / "a.mp4",
        "asset-b": tmp_path / "b.mp4",
    }

    with pytest.raises(ValueError, match="encoder"):
        build_render_args(
            ffmpeg="ffmpeg",
            manifest=manifest,
            asset_paths=assets,
            probes_by_asset_id=montage_probes(),
            filter_script_path=tmp_path / "filter.txt",
            output_path=tmp_path / "source.part.mp4",
            encoder="user supplied",
        )
