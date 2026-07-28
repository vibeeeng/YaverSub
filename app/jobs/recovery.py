from datetime import UTC, datetime

from app.config import Settings
from app.jobs.store import ACTIVE_DELETE_STATUSES, JobStore
from app.models import JobMetadata, JobStatus


INTERRUPTED_JOB_MESSAGE = (
    "The application closed or the job was interrupted. "
    "Resume continues from the checkpoint."
)


def interrupt_active_job(store: JobStore, metadata: JobMetadata, message: str = INTERRUPTED_JOB_MESSAGE) -> JobMetadata:
    if metadata.status not in ACTIVE_DELETE_STATUSES:
        return metadata
    montage = metadata.extra.get("montage_progress")
    if (
        metadata.status == JobStatus.MONTAGE_RENDERING
        and isinstance(montage, dict)
    ):
        montage["state"] = "interrupted"
        montage["detail"] = message
        metadata.extra["montage_progress"] = montage
        metadata.status = JobStatus.INTERRUPTED
        metadata.error = message
        store.save(metadata)
        return store.get(metadata.job_id)
    metadata.status = JobStatus.INTERRUPTED
    metadata.error = message
    store.save(metadata)
    store.fail_progress(metadata.job_id, None, message)
    return store.get(metadata.job_id)


def interrupt_stale_job(store: JobStore, metadata: JobMetadata, settings: Settings) -> JobMetadata:
    if metadata.status not in ACTIVE_DELETE_STATUSES or not is_stale(metadata, settings):
        return metadata
    return interrupt_active_job(store, metadata)


def recover_active_jobs_after_restart(store: JobStore) -> list[JobMetadata]:
    recovered: list[JobMetadata] = []
    for metadata in store.list():
        if metadata.status in ACTIVE_DELETE_STATUSES:
            recovered.append(interrupt_active_job(store, metadata))
    return recovered


def is_stale(metadata: JobMetadata, settings: Settings) -> bool:
    try:
        updated_at = parse_utc(metadata.updated_at)
    except ValueError:
        return False
    return (datetime.now(UTC) - updated_at).total_seconds() > settings.job_stale_seconds


def parse_utc(value: str) -> datetime:
    text = value.strip()
    if text.endswith("Z"):
        text = f"{text[:-1]}+00:00"
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)
