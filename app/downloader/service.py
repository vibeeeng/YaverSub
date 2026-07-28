import os
import subprocess
import threading
import time
from collections import deque
from pathlib import Path

from app.downloader.commands import (
    build_download_args,
    build_preview_args,
    parse_output_path,
    parse_preview_json,
    parse_progress_line,
)
from app.downloader.models import (
    DownloadCreateRequest,
    DownloadProgress,
    DownloadRecord,
    DownloadStatus,
)
from app.downloader.store import DownloadStore
from app.downloader.validation import (
    ensure_output_path,
    validate_download_range,
    validate_public_url,
)


_PROCESSES: dict[str, subprocess.Popen] = {}
_PROCESS_LOCK = threading.RLock()


class ActiveDownloadError(RuntimeError):
    pass


def classify_ytdlp_error(text: str) -> tuple[str, str]:
    lower = text.lower()
    mappings = [
        (
            ("sign in", "login", "authentication", "age-restricted"),
            "authentication_required",
            "This content requires sign-in.",
        ),
        (
            ("geo", "country", "region"),
            "region_restricted",
            "This content is unavailable in your region.",
        ),
        (
            ("requested format",),
            "format_unavailable",
            "The selected download format is not available for this content.",
        ),
        (
            ("ffmpeg",),
            "ffmpeg_error",
            "FFmpeg merge or conversion failed.",
        ),
        (
            ("no space", "disk full"),
            "disk_full",
            "There is not enough space in the download folder.",
        ),
        (
            ("permission denied", "access is denied"),
            "permission_denied",
            "The download folder could not be written to.",
        ),
        (
            ("unsupported url",),
            "unsupported_url",
            "This link is not supported by yt-dlp.",
        ),
        (
            ("video unavailable", "removed", "not available"),
            "media_unavailable",
            "This content has been removed or is unavailable.",
        ),
        (
            ("timed out", "network", "connection", "fragment"),
            "network_error",
            "The download could not be completed because of a network connection problem.",
        ),
    ]
    for needles, code, message in mappings:
        if any(needle in lower for needle in needles):
            return code, message
    return "download_failed", "The download could not be completed."


def _progress_from_payload(
    phase: str,
    payload: dict[str, object],
) -> DownloadProgress:
    downloaded = payload.get("downloaded_bytes")
    total = payload.get("total_bytes") or payload.get("total_bytes_estimate")
    percent = (
        float(downloaded) / float(total) * 100
        if downloaded is not None and total
        else 0
    )
    return DownloadProgress(
        phase=phase,
        percent=max(0, min(100, percent)),
        downloaded_bytes=downloaded,
        total_bytes=total,
        speed=payload.get("speed"),
        eta=payload.get("eta"),
    )


def _terminate_process_tree(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            capture_output=True,
            check=False,
            shell=False,
        )
    else:
        try:
            os.killpg(process.pid, 15)
        except ProcessLookupError:
            return


def stop_active_downloads(store: DownloadStore) -> int:
    with _PROCESS_LOCK:
        processes = list(_PROCESSES.items())
        _PROCESSES.clear()
    stopped = 0
    for download_id, process in processes:
        _terminate_process_tree(process)
        try:
            record = store.get(download_id)
        except (FileNotFoundError, ValueError):
            continue
        if record.status in {
            DownloadStatus.CREATED,
            DownloadStatus.DOWNLOADING,
            DownloadStatus.POSTPROCESSING,
        }:
            record.status = DownloadStatus.INTERRUPTED
            record.error_code = "app_shutdown"
            record.error_detail = "The download was interrupted because the app closed."
            record.progress.detail = "App closed"
            store.save(record)
            stopped += 1
    return stopped


class DownloaderService:
    def __init__(
        self,
        store: DownloadStore,
        ytdlp_path: Path,
        ffmpeg_dir: Path | None = None,
        popen_factory=subprocess.Popen,
    ):
        self.store = store
        self.ytdlp_path = ytdlp_path
        self.ffmpeg_dir = ffmpeg_dir
        self._popen_factory = popen_factory
        self._create_lock = threading.RLock()

    def _start_process(self, args: list[str]):
        kwargs = {
            "stdout": subprocess.PIPE,
            "stderr": subprocess.STDOUT,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
            "shell": False,
        }
        if os.name == "nt":
            kwargs["creationflags"] = getattr(
                subprocess,
                "CREATE_NEW_PROCESS_GROUP",
                0,
            )
        else:
            kwargs["start_new_session"] = True
        return self._popen_factory(args, **kwargs)

    def preview(self, url: str):
        normalized_url = validate_public_url(url)
        process = self._start_process(
            build_preview_args(self.ytdlp_path, normalized_url)
        )
        try:
            output, _ = process.communicate(timeout=30)
        except subprocess.TimeoutExpired as exc:
            _terminate_process_tree(process)
            process.wait(timeout=5)
            raise ValueError("The media preview timed out.") from exc

        lines = [line.strip() for line in (output or "").splitlines() if line.strip()]
        if process.returncode != 0:
            _, message = classify_ytdlp_error("\n".join(lines[-20:])[-4000:])
            raise ValueError(message)
        if not lines:
            raise ValueError("Media preview information could not be retrieved.")
        try:
            preview = parse_preview_json(lines[-1])
            preview.url = validate_public_url(preview.url)
            if preview.thumbnail_url:
                preview.thumbnail_url = validate_public_url(preview.thumbnail_url)
            return preview
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("Media preview information is invalid.") from exc

    def create_download(
        self,
        request: DownloadCreateRequest,
    ) -> DownloadRecord:
        with self._create_lock:
            active = next(
                (
                    record
                    for record in self.store.list()
                    if record.status
                    in {
                        DownloadStatus.CREATED,
                        DownloadStatus.DOWNLOADING,
                        DownloadStatus.POSTPROCESSING,
                    }
                ),
                None,
            )
            if active is not None:
                raise ActiveDownloadError(active.download_id)
            preview = self.preview(request.url)
            start, end = validate_download_range(
                request.start_seconds,
                request.end_seconds,
                preview.duration,
                request.end_at_media_end,
            )
            normalized_request = request.model_copy(
                update={
                    "url": preview.url,
                    "start_seconds": start,
                    "end_seconds": end,
                }
            )
            return self.store.create(preview, normalized_request)

    def run(self, download_id: str) -> None:
        record = self.store.get(download_id)
        if record.status is not DownloadStatus.CREATED:
            return

        record.status = DownloadStatus.DOWNLOADING
        record.progress = DownloadProgress(phase="download")
        record.error_code = None
        record.error_detail = None
        self.store.save(record)
        process = None
        output_path = None
        error_lines: deque[str] = deque(maxlen=20)
        last_save = 0.0

        try:
            args = build_download_args(
                self.ytdlp_path,
                record,
                self.store.downloads_dir,
                self.ffmpeg_dir,
            )
            process = self._start_process(args)
            with _PROCESS_LOCK:
                _PROCESSES[download_id] = process

            if process.stdout is None:
                raise RuntimeError("yt-dlp output stream is unavailable")

            for raw_line in process.stdout:
                line = raw_line.strip()
                if not line:
                    continue
                parsed = parse_progress_line(line)
                if parsed is not None:
                    phase, payload = parsed
                    record.progress = _progress_from_payload(phase, payload)
                    if phase == "postprocess":
                        record.status = DownloadStatus.POSTPROCESSING
                    now = time.monotonic()
                    if now - last_save >= 1:
                        self.store.save(record)
                        last_save = now
                    continue
                candidate = parse_output_path(line)
                if candidate is not None:
                    output_path = ensure_output_path(
                        self.store.downloads_dir,
                        Path(candidate),
                    )
                    continue
                error_lines.append(line[:500])

            return_code = process.wait()
            current = self.store.get(download_id)
            if current.status in {
                DownloadStatus.CANCELLED,
                DownloadStatus.INTERRUPTED,
            }:
                return
            if return_code != 0:
                code, message = classify_ytdlp_error("\n".join(error_lines)[-4000:])
                record.status = DownloadStatus.FAILED
                record.error_code = code
                record.error_detail = message
                self.store.save(record)
                return
            if output_path is None:
                record.status = DownloadStatus.FAILED
                record.error_code = "output_missing"
                record.error_detail = "The downloaded file could not be verified."
                self.store.save(record)
                return

            record.output_path = str(output_path)
            record.status = DownloadStatus.COMPLETED
            record.progress = DownloadProgress(phase="completed", percent=100)
            self.store.save(record)
        except Exception as exc:
            current = self.store.get(download_id)
            if current.status in {
                DownloadStatus.CANCELLED,
                DownloadStatus.INTERRUPTED,
            }:
                return
            code, message = classify_ytdlp_error(str(exc)[:1000])
            record.status = DownloadStatus.FAILED
            record.error_code = code
            record.error_detail = message
            self.store.save(record)
        finally:
            with _PROCESS_LOCK:
                if process is not None and _PROCESSES.get(download_id) is process:
                    _PROCESSES.pop(download_id, None)

    def cancel(self, download_id: str) -> DownloadRecord:
        record = self.store.get(download_id)
        if record.status not in {
            DownloadStatus.CREATED,
            DownloadStatus.DOWNLOADING,
            DownloadStatus.POSTPROCESSING,
        }:
            raise ValueError("Download is not active")
        with _PROCESS_LOCK:
            process = _PROCESSES.get(download_id)
        if process is not None:
            _terminate_process_tree(process)
        record.status = DownloadStatus.CANCELLED
        record.error_code = "cancelled"
        record.error_detail = "The download was cancelled."
        record.progress.detail = "Cancelled"
        self.store.save(record)
        return record

    def retry(self, download_id: str) -> DownloadRecord:
        record = self.store.get(download_id)
        if record.status not in {
            DownloadStatus.FAILED,
            DownloadStatus.CANCELLED,
            DownloadStatus.INTERRUPTED,
        }:
            raise ValueError("Download cannot be retried")
        if next(
            (
                item
                for item in self.store.list()
                if item.download_id != download_id
                and item.status
                in {
                    DownloadStatus.CREATED,
                    DownloadStatus.DOWNLOADING,
                    DownloadStatus.POSTPROCESSING,
                }
            ),
            None,
        ):
            raise ActiveDownloadError("active")
        record.status = DownloadStatus.CREATED
        record.error_code = None
        record.error_detail = None
        record.output_path = None
        record.progress = DownloadProgress()
        self.store.save(record)
        return record
