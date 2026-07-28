import json
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path

from app.downloader.models import (
    DownloadCreateRequest,
    DownloadPreview,
    DownloadRecord,
    DownloadStatus,
)
from app.downloader.validation import ensure_output_path


ACTIVE_DOWNLOAD_STATUSES = {
    DownloadStatus.DOWNLOADING,
    DownloadStatus.POSTPROCESSING,
}


def utc_now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def validate_download_id(download_id: str) -> str:
    if not download_id.startswith("download_") or len(download_id) != 41:
        raise ValueError("Invalid download ID")
    int(download_id[9:], 16)
    return download_id


class DownloadStore:
    def __init__(self, state_dir: Path, downloads_dir: Path):
        self.state_dir = state_dir
        self.downloads_dir = downloads_dir
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.downloads_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()

    def path(self, download_id: str) -> Path:
        return self.state_dir / f"{validate_download_id(download_id)}.json"

    def create(
        self,
        preview: DownloadPreview,
        request: DownloadCreateRequest,
    ) -> DownloadRecord:
        now = utc_now()
        record = DownloadRecord(
            download_id=f"download_{uuid.uuid4().hex}",
            url=preview.url,
            title=preview.title,
            preset=request.preset,
            status=DownloadStatus.CREATED,
            extractor=preview.extractor,
            media_id=preview.media_id,
            duration=preview.duration,
            thumbnail_url=preview.thumbnail_url,
            start_seconds=request.start_seconds,
            end_seconds=request.end_seconds,
            end_at_media_end=request.end_at_media_end,
            created_at=now,
            updated_at=now,
        )
        self.save(record)
        return record

    def get(self, download_id: str) -> DownloadRecord:
        path = self.path(download_id)
        if not path.exists():
            raise FileNotFoundError(download_id)
        with self._lock:
            return DownloadRecord.model_validate_json(
                path.read_text(encoding="utf-8")
            )

    def list(self) -> list[DownloadRecord]:
        records = []
        with self._lock:
            paths = list(self.state_dir.glob("download_*.json"))
            for path in paths:
                try:
                    records.append(
                        DownloadRecord.model_validate_json(
                            path.read_text(encoding="utf-8")
                        )
                    )
                except (ValueError, OSError, json.JSONDecodeError):
                    continue
        return sorted(records, key=lambda item: item.updated_at, reverse=True)

    def save(self, record: DownloadRecord) -> None:
        record.updated_at = utc_now()
        path = self.path(record.download_id)
        temporary = path.with_suffix(f".{uuid.uuid4().hex}.tmp")
        with self._lock:
            try:
                temporary.write_text(
                    record.model_dump_json(indent=2),
                    encoding="utf-8",
                )
                temporary.replace(path)
            finally:
                if temporary.exists():
                    temporary.unlink()

    def active(self) -> DownloadRecord | None:
        return next(
            (
                record
                for record in self.list()
                if record.status in ACTIVE_DOWNLOAD_STATUSES
            ),
            None,
        )

    def resolve_output(self, record: DownloadRecord) -> Path:
        if not record.output_path:
            raise FileNotFoundError(record.download_id)
        return ensure_output_path(self.downloads_dir, Path(record.output_path))


def recover_interrupted_downloads(store: DownloadStore) -> int:
    recovered = 0
    for record in store.list():
        if record.status in ACTIVE_DOWNLOAD_STATUSES:
            record.status = DownloadStatus.INTERRUPTED
            record.error_code = "app_restarted"
            record.error_detail = "The download was interrupted because the app closed."
            store.save(record)
            recovered += 1
    return recovered
