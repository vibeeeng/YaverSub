from pathlib import Path

from app.montage.models import MediaProbe, MontageManifest, profile_dimensions


ALLOWED_MONTAGE_ENCODERS = {
    "h264_nvenc",
    "h264_qsv",
    "h264_amf",
    "libx264",
}


def _require_exact_ids(
    manifest: MontageManifest,
    values: dict[str, object],
    kind: str,
) -> None:
    expected = {asset.id for asset in manifest.assets}
    if set(values) != expected:
        raise ValueError(f"Montage {kind} mapping is incomplete.")


def build_filter_graph(
    manifest: MontageManifest,
    probes_by_asset_id: dict[str, MediaProbe],
) -> str:
    _require_exact_ids(manifest, probes_by_asset_id, "probe")
    width, height, fps = profile_dimensions(manifest.output_profile)
    branches: list[str] = []
    concat_inputs: list[str] = []

    for index, clip in enumerate(manifest.clips):
        duration = (clip.out_ms - clip.in_ms) / 1000
        duration_text = f"{duration:.6f}"
        scale_factor = f"min({width}/(iw*sar),{height}/ih)"
        branches.append(
            f"[{index}:v:0]trim=duration={duration_text},"
            "setpts=PTS-STARTPTS,"
            f"scale=w='max(2,trunc(iw*sar*{scale_factor}/2)*2)':"
            f"h='max(2,trunc(ih*{scale_factor}/2)*2)',"
            "setsar=1,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black,"
            f"fps={fps},format=yuv420p[v{index}]"
        )
        probe = probes_by_asset_id[clip.asset_id]
        if probe.has_audio:
            branches.append(
                f"[{index}:a:0]atrim=duration={duration_text},"
                "asetpts=PTS-STARTPTS,"
                "aresample=48000:async=1:first_pts=0,"
                "aformat=sample_fmts=fltp:sample_rates=48000:"
                "channel_layouts=stereo,"
                f"apad,atrim=duration={duration_text},"
                f"asetnsamples=n=1024:p=0[a{index}]"
            )
        else:
            branches.append(
                "anullsrc=r=48000:cl=stereo,"
                f"atrim=duration={duration_text},"
                f"asetpts=PTS-STARTPTS[a{index}]"
            )
        concat_inputs.extend([f"[v{index}]", f"[a{index}]"])

    branches.append(
        "".join(concat_inputs)
        + f"concat=n={len(manifest.clips)}:v=1:a=1[vout][aout]"
    )
    return ";\n".join(branches)


def build_render_args(
    *,
    ffmpeg: str,
    manifest: MontageManifest,
    asset_paths: dict[str, Path],
    probes_by_asset_id: dict[str, MediaProbe],
    filter_script_path: Path,
    output_path: Path,
    encoder: str,
) -> list[str]:
    _require_exact_ids(manifest, asset_paths, "asset path")
    _require_exact_ids(manifest, probes_by_asset_id, "probe")
    if encoder not in ALLOWED_MONTAGE_ENCODERS:
        raise ValueError("Unsupported montage encoder.")

    args = [ffmpeg, "-hide_banner", "-y"]
    for clip in manifest.clips:
        start = clip.in_ms / 1000
        duration = (clip.out_ms - clip.in_ms) / 1000
        args.extend(
            [
                "-ss",
                f"{start:.6f}",
                "-t",
                f"{duration:.6f}",
                "-i",
                str(asset_paths[clip.asset_id]),
            ]
        )

    video_args = ["-c:v", encoder]
    if encoder == "libx264":
        video_args.extend(["-preset", "medium", "-crf", "23"])
    args.extend(
        [
            "-filter_complex_script",
            str(filter_script_path),
            "-map",
            "[vout]",
            "-map",
            "[aout]",
            "-nostats",
            "-loglevel",
            "error",
            "-progress",
            "pipe:1",
            *video_args,
            "-pix_fmt",
            "yuv420p",
            "-r",
            "30",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-movflags",
            "+faststart",
            str(output_path),
        ]
    )
    return args
