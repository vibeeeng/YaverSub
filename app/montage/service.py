from collections import deque
from fractions import Fraction
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable

from app.audio.ffmpeg_utils import (
    iter_render_encoder_candidates,
    parse_ffmpeg_progress_percent,
    require_ffmpeg,
)
from app.config import Settings
from app.jobs.pipeline import SubtitlePipeline
from app.jobs.store import JobStore
from app.models import JobMetadata, JobStatus, relative_to_job
from app.montage.ffmpeg import (
    build_filter_graph,
    build_render_args,
)
from app.montage.models import (
    MediaProbe,
    MontageManifest,
    MontageProgress,
    profile_dimensions,
)
from app.montage.probe import (
    probe_media,
    validate_manifest_against_probes,
)


MAX_RENDER_ERROR_CHARS = 65_536
MAX_CLIENT_ERROR_CHARS = 500
_MONTAGE_PROGRESS_WRITE_THROTTLE = 1.0
_MONTAGE_PROGRESS_LAST_WRITE: dict[str, float] = {}


class MontageServiceError(RuntimeError):
    def __init__(self, message: str, *, diagnostic: str | None = None):
        super().__init__(message)
        self.diagnostic = (
            diagnostic[-MAX_RENDER_ERROR_CHARS:] if diagnostic else None
        )


def _terminate_render_process(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def update_montage_progress(
    store: JobStore,
    job_id: str,
    *,
    state: str,
    percent: int,
    detail: str | None = None,
    attempt: int = 0,
    encoder: str | None = None,
) -> JobMetadata:
    now = time.monotonic()
    if state == "running" and percent < 100:
        last = _MONTAGE_PROGRESS_LAST_WRITE.get(job_id, 0.0)
        if now - last < _MONTAGE_PROGRESS_WRITE_THROTTLE:
            return store.get(job_id)
    metadata = store.get(job_id)
    metadata.extra["montage_progress"] = MontageProgress(
        state=state,
        percent=percent,
        detail=detail,
        attempt=attempt,
        encoder=encoder,
    ).model_dump(mode="json")
    store.save(metadata)
    if state == "running":
        _MONTAGE_PROGRESS_LAST_WRITE[job_id] = now
    else:
        _MONTAGE_PROGRESS_LAST_WRITE.pop(job_id, None)
    return metadata


def run_render_process(
    args: list[str],
    total_duration_ms: int,
    progress_callback: Callable[[int], None],
) -> None:
    process = subprocess.Popen(
        args,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        shell=False,
    )
    if process.stdout is None or process.stderr is None:
        _terminate_render_process(process)
        raise MontageServiceError("FFmpeg process pipes could not be opened.")

    stderr_chunks: deque[str] = deque(maxlen=16)

    def drain_stderr() -> None:
        while True:
            chunk = process.stderr.read(4096)
            if not chunk:
                break
            stderr_chunks.append(chunk)

    stderr_thread = threading.Thread(target=drain_stderr, daemon=True)
    stderr_thread.start()
    progress: dict[str, str] = {}
    try:
        for raw_line in process.stdout:
            key, separator, value = raw_line.strip().partition("=")
            if not separator or not key:
                continue
            progress[key] = value
            if key != "progress":
                continue
            parsed = parse_ffmpeg_progress_percent(
                progress, total_duration_ms / 1000
            )
            if parsed is not None:
                progress_callback(min(99, max(1, round(parsed))))
            if value == "end":
                progress_callback(100)
            progress = {}

        returncode = process.wait()
    except BaseException:
        _terminate_render_process(process)
        raise
    finally:
        stderr_thread.join(timeout=5)
        if stderr_thread.is_alive():
            process.stderr.close()
            stderr_thread.join(timeout=1)
    if returncode != 0:
        stderr = "".join(stderr_chunks)[-MAX_RENDER_ERROR_CHARS:]
        raise MontageServiceError(
            "FFmpeg render failed.",
            diagnostic=stderr,
        )


def _fraction(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return float(Fraction(value))
    except (ValueError, ZeroDivisionError):
        return None


def validate_rendered_output(
    output_path: Path,
    manifest: MontageManifest,
) -> None:
    if (
        not output_path.exists()
        or not output_path.is_file()
        or output_path.stat().st_size <= 0
    ):
        raise MontageServiceError("Montage output could not be verified.")
    probe = probe_media(output_path)
    width, height, fps = profile_dimensions(manifest.output_profile)
    average_fps = _fraction(probe.avg_frame_rate)
    valid = all(
        [
            abs(probe.duration_ms - manifest.total_duration_ms) <= 250,
            (probe.display_width, probe.display_height) == (width, height),
            probe.video_codec.lower() == "h264",
            average_fps is not None and abs(average_fps - fps) <= 0.05,
            probe.pixel_format == "yuv420p",
            probe.sample_aspect_ratio == "1:1",
            probe.has_audio,
            (probe.audio_codec or "").lower() == "aac",
            probe.audio_sample_rate == 48_000,
            probe.audio_channels == 2,
        ]
    )
    if not valid:
        raise MontageServiceError("Montage output could not be verified.")


def _safe_job_file(job_dir: Path, relative_path: str) -> Path:
    root = job_dir.resolve()
    path = (job_dir / relative_path).resolve()
    if (
        not path.is_relative_to(root)
        or not path.exists()
        or not path.is_file()
    ):
        raise MontageServiceError("Montage retry inputs are incomplete.")
    return path


def _safe_temporary_paths(job_dir: Path) -> tuple[Path, Path]:
    montage_dir = (job_dir / "montage").resolve()
    part_path = job_dir / "montage" / "source.part.mp4"
    filter_path = job_dir / "montage" / "filter_complex.txt"
    if (
        part_path.resolve().parent != montage_dir
        or part_path.name != "source.part.mp4"
        or filter_path.resolve().parent != montage_dir
        or filter_path.name != "filter_complex.txt"
    ):
        raise MontageServiceError("Unsafe montage temporary path.")
    return part_path, filter_path


def _sanitize_error(error: object, job_dir: Path) -> str:
    text = str(error).replace(str(job_dir.resolve()), "[job]")
    text = re.sub(r"[A-Za-z]:[\\/][^\s\"'<>|]+", "[path]", text)
    text = re.sub(r"(?<!\w)/[^\s\"'<>|]+", "[path]", text)
    text = " ".join(text.split())
    if not text:
        text = "The montage could not be created."
    return text[:MAX_CLIENT_ERROR_CHARS]


def _persist_internal_error_log(job_dir: Path, error: object) -> None:
    montage_dir = (job_dir / "montage").resolve()
    log_path = job_dir / "montage" / "render_error.log"
    if (
        log_path.resolve().parent != montage_dir
        or log_path.name != "render_error.log"
    ):
        return
    diagnostic = getattr(error, "diagnostic", None)
    text = diagnostic if isinstance(diagnostic, str) else str(error)
    try:
        log_path.write_text(
            text[-MAX_RENDER_ERROR_CHARS:],
            encoding="utf-8",
        )
    except OSError:
        pass


def _load_manifest(metadata: JobMetadata, job_dir: Path) -> MontageManifest:
    if not metadata.files.montage_manifest:
        raise MontageServiceError("Montage retry manifest is missing.")
    manifest_path = _safe_job_file(
        job_dir, metadata.files.montage_manifest
    )
    try:
        return MontageManifest.model_validate_json(
            manifest_path.read_text(encoding="utf-8")
        )
    except ValueError as exc:
        raise MontageServiceError("Montage retry manifest is invalid.") from exc


def _load_asset_paths(
    metadata: JobMetadata,
    manifest: MontageManifest,
    job_dir: Path,
) -> dict[str, Path]:
    persisted = metadata.extra.get("montage_assets")
    if not isinstance(persisted, dict):
        raise MontageServiceError("Montage retry assets are missing.")
    expected = {asset.id for asset in manifest.assets}
    if set(persisted) != expected or not all(
        isinstance(value, str) for value in persisted.values()
    ):
        raise MontageServiceError("Montage retry assets are incomplete.")
    return {
        asset_id: _safe_job_file(job_dir, relative_path)
        for asset_id, relative_path in persisted.items()
    }


def _load_probes(
    metadata: JobMetadata,
    manifest: MontageManifest,
) -> dict[str, MediaProbe]:
    persisted = metadata.extra.get("montage_probes")
    if not isinstance(persisted, dict):
        raise MontageServiceError("Montage probes are missing.")
    expected = {asset.id for asset in manifest.assets}
    if set(persisted) != expected:
        raise MontageServiceError("Montage probes are incomplete.")
    try:
        return {
            asset_id: MediaProbe.model_validate(value)
            for asset_id, value in persisted.items()
        }
    except ValueError as exc:
        raise MontageServiceError("Montage probes are invalid.") from exc


class MontageService:
    def __init__(self, store: JobStore, settings: Settings):
        self.store = store
        self.settings = settings

    def _require_disk_space(self, job_dir: Path) -> None:
        if shutil.disk_usage(job_dir).free < self.settings.min_free_disk_bytes:
            raise MontageServiceError("Yetersiz bos disk alani.")

    def _mark_failed(
        self,
        job_id: str,
        job_dir: Path,
        error: object,
        *,
        attempt: int,
        encoder: str | None,
    ) -> None:
        safe_error = _sanitize_error(error, job_dir)
        _persist_internal_error_log(job_dir, error)
        metadata = self.store.get(job_id)
        metadata.status = JobStatus.FAILED
        metadata.error = safe_error
        metadata.extra.pop("montage_error_log", None)
        self.store.save(metadata)
        update_montage_progress(
            self.store,
            job_id,
            state="failed",
            percent=metadata.extra.get("montage_progress", {}).get(
                "percent", 0
            ),
            detail=safe_error,
            attempt=attempt,
            encoder=encoder,
        )

    def run(self, job_id: str) -> None:
        job_dir = self.store.job_dir(job_id)
        part_path: Path | None = None
        filter_path: Path | None = None
        published = False
        attempt = 0
        encoder: str | None = None
        try:
            metadata = self.store.get(job_id)
            metadata.status = JobStatus.MONTAGE_RENDERING
            self.store.save(metadata)
            manifest = _load_manifest(metadata, job_dir)
            asset_paths = _load_asset_paths(
                metadata, manifest, job_dir
            )
            probes = _load_probes(metadata, manifest)
            validate_manifest_against_probes(manifest, probes)
            self._require_disk_space(job_dir)
            part_path, filter_path = _safe_temporary_paths(job_dir)
            filter_path.write_text(
                build_filter_graph(manifest, probes), encoding="utf-8"
            )

            ffmpeg = require_ffmpeg()
            candidates = iter_render_encoder_candidates(ffmpeg)
            preferred = candidates[0] if candidates else "libx264"
            encoders = (
                [preferred]
                if preferred == "libx264"
                else [preferred, "libx264"]
            )
            last_error: Exception | None = None
            for attempt, encoder in enumerate(encoders, start=1):
                part_path.unlink(missing_ok=True)
                update_montage_progress(
                    self.store,
                    job_id,
                    state="running",
                    percent=0,
                    detail="Montage render in progress.",
                    attempt=attempt,
                    encoder=encoder,
                )
                args = build_render_args(
                    ffmpeg=ffmpeg,
                    manifest=manifest,
                    asset_paths=asset_paths,
                    probes_by_asset_id=probes,
                    filter_script_path=filter_path,
                    output_path=part_path,
                    encoder=encoder,
                )
                try:
                    run_render_process(
                        args,
                        manifest.total_duration_ms,
                        lambda percent, current_attempt=attempt,
                        current_encoder=encoder: update_montage_progress(
                            self.store,
                            job_id,
                            state="running",
                            percent=percent,
                            detail=f"Montage {percent}%.",
                            attempt=current_attempt,
                            encoder=current_encoder,
                        ),
                    )
                    validate_rendered_output(part_path, manifest)
                    last_error = None
                    break
                except Exception as exc:
                    last_error = exc
                    part_path.unlink(missing_ok=True)
                    if encoder != "libx264":
                        update_montage_progress(
                            self.store,
                            job_id,
                            state="running",
                            percent=0,
                            detail="GPU render failed; trying CPU.",
                            attempt=attempt,
                            encoder=encoder,
                        )
            if last_error is not None:
                raise last_error
            if not part_path.exists():
                raise MontageServiceError("Montage output could not be verified.")

            final_path = job_dir / "input" / "source.mp4"
            if final_path.exists():
                raise MontageServiceError("Montage source is already published.")
            final_path.parent.mkdir(parents=True, exist_ok=True)
            part_path.replace(final_path)
            metadata = self.store.get(job_id)
            metadata.files.video = relative_to_job(final_path, job_dir)
            metadata.error = None
            metadata.extra.pop("montage_error_log", None)
            self.store.save(metadata)
            update_montage_progress(
                self.store,
                job_id,
                state="completed",
                percent=100,
                detail="Montage completed.",
                attempt=attempt,
                encoder=encoder,
            )
            published = True
        except Exception as exc:
            self._mark_failed(
                job_id,
                job_dir,
                exc,
                attempt=attempt,
                encoder=encoder,
            )
        finally:
            if part_path is not None:
                part_path.unlink(missing_ok=True)
            if filter_path is not None:
                filter_path.unlink(missing_ok=True)

        if published:
            SubtitlePipeline(self.store, self.settings).run(job_id)

    def prepare_retry(self, job_id: str) -> JobMetadata:
        metadata = self.store.get(job_id)
        job_dir = self.store.job_dir(job_id)
        progress = metadata.extra.get("montage_progress")
        source_path = job_dir / "input" / "source.mp4"
        if (
            metadata.status not in {JobStatus.FAILED, JobStatus.INTERRUPTED}
            or not isinstance(progress, dict)
            or progress.get("state") not in {"failed", "interrupted"}
            or metadata.files.video is not None
            or source_path.exists()
        ):
            raise MontageServiceError(
                "Montage retry kosullari saglanmiyor."
            )

        manifest = _load_manifest(metadata, job_dir)
        asset_paths = _load_asset_paths(metadata, manifest, job_dir)
        self._require_disk_space(job_dir)
        probes = {
            asset_id: probe_media(path)
            for asset_id, path in asset_paths.items()
        }
        validate_manifest_against_probes(manifest, probes)
        part_path, filter_path = _safe_temporary_paths(job_dir)
        part_path.unlink(missing_ok=True)
        filter_path.unlink(missing_ok=True)

        metadata = self.store.get(job_id)
        metadata.status = JobStatus.MONTAGE_RENDERING
        metadata.error = None
        metadata.extra.pop("montage_error_log", None)
        metadata.extra["montage_probes"] = {
            asset_id: probe.model_dump(mode="json")
            for asset_id, probe in probes.items()
        }
        metadata.extra["montage_progress"] = MontageProgress(
            state="pending",
            percent=0,
            detail="Montage queued.",
        ).model_dump(mode="json")
        self.store.save(metadata)
        return self.store.get(job_id)
