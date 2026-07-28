import json
import re
import shutil
import threading
import time
import unicodedata
import uuid
from datetime import UTC, datetime
from pathlib import Path

from app.models import JobFiles, JobMetadata, JobStatus
from app.translation_models import DEFAULT_TRANSLATION_MODEL


PROGRESS_STAGES = ("upload", "audio", "chunk", "transcription", "translation", "subtitle", "render", "edit", "separate")

PROGRESS_LABELS = {
    "upload": "Upload",
    "audio": "Audio",
    "chunk": "Chunk",
    "transcription": "Transcript",
    "translation": "Translation",
    "subtitle": "SRT",
    "render": "Render",
    "edit": "Edit",
    "separate": "Audio extraction",
}

ACTIVE_DELETE_STATUSES = {
    JobStatus.CREATED,
    JobStatus.MONTAGE_RENDERING,
    JobStatus.AUDIO_EXTRACTING,
    JobStatus.CHUNKING,
    JobStatus.TRANSCRIBING,
    JobStatus.TRANSLATING,
    JobStatus.SUBTITLE_GENERATING,
    JobStatus.RENDERING,
}

_METADATA_LOCKS: dict[str, threading.RLock] = {}
_METADATA_LOCKS_GUARD = threading.Lock()


class ActiveJobDeleteError(RuntimeError):
    pass


def utc_now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _metadata_lock(path: Path) -> threading.RLock:
    key = str(path.resolve())
    with _METADATA_LOCKS_GUARD:
        lock = _METADATA_LOCKS.get(key)
        if lock is None:
            lock = threading.RLock()
            _METADATA_LOCKS[key] = lock
        return lock


# Minimum seconds between disk writes for transient (running) progress updates.
_PROGRESS_WRITE_THROTTLE = 1.0


class JobStore:
    def __init__(self, jobs_dir: Path):
        self.jobs_dir = jobs_dir
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        # job_id -> metadata.json Path; populated on first lookup, cleared on delete.
        self._path_cache: dict[str, Path] = {}
        # job_id -> monotonic timestamp of last progress disk write; used for throttling.
        self._progress_last_write: dict[str, float] = {}


    def create(
        self,
        source_lang: str | None,
        target_languages: list[str],
        project_name: str | None = None,
        translation_model: str | None = None,
        translation_enabled: bool = True,
    ) -> JobMetadata:
        job_id = f"job_{uuid.uuid4().hex}"
        display_name = project_name.strip() if project_name and project_name.strip() else job_id
        project_slug = self._unique_project_slug(_slugify(display_name))
        job_dir = self.jobs_dir / project_slug
        for child in ("input", "audio", "chunks", "transcripts", "translations", "subtitles", "edits", "renders", "edited", "separated", "montage"):
            (job_dir / child).mkdir(parents=True, exist_ok=True)
        now = utc_now()
        metadata = JobMetadata(
            job_id=job_id,
            project_name=display_name,
            project_slug=project_slug,
            storage_dir=project_slug,
            status=JobStatus.CREATED,
            source_lang=source_lang,
            target_languages=target_languages,
            translation_enabled=translation_enabled,
            translation_model=translation_model or DEFAULT_TRANSLATION_MODEL,
            created_at=now,
            updated_at=now,
            files=JobFiles(),
        )
        self.save(metadata)
        return metadata

    def job_dir(self, job_id: str) -> Path:
        _validate_job_id(job_id)
        metadata_path = self._find_metadata_path(job_id)
        if metadata_path is not None:
            return metadata_path.parent
        return self.jobs_dir / job_id

    def metadata_path(self, job_id: str) -> Path:
        _validate_job_id(job_id)
        metadata_path = self._find_metadata_path(job_id)
        if metadata_path is not None:
            return metadata_path
        return self.jobs_dir / job_id / "metadata.json"

    def get(self, job_id: str) -> JobMetadata:
        path = self.metadata_path(job_id)
        if not path.exists():
            raise FileNotFoundError(job_id)
        with _metadata_lock(path):
            return JobMetadata.model_validate(json.loads(path.read_text(encoding="utf-8")))

    def list(self) -> list[JobMetadata]:
        jobs = []
        for path in self.jobs_dir.glob("*/metadata.json"):
            if not path.is_file():
                continue
            try:
                metadata = JobMetadata.model_validate(json.loads(path.read_text(encoding="utf-8")))
                _validate_job_id(metadata.job_id)
            except (ValueError, json.JSONDecodeError):
                continue
            jobs.append(metadata)
        return sorted(jobs, key=lambda item: item.updated_at, reverse=True)

    def save(self, metadata: JobMetadata) -> None:
        metadata.updated_at = utc_now()
        path = self._metadata_path_for_save(metadata)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")
        with _metadata_lock(path):
            try:
                tmp_path.write_text(metadata.model_dump_json(indent=2), encoding="utf-8")
                for attempt in range(3):
                    try:
                        tmp_path.replace(path)
                        break
                    except PermissionError:
                        if attempt == 2:
                            raise
                        time.sleep(0.05 * (attempt + 1))
            finally:
                if tmp_path.exists():
                    tmp_path.unlink()
        # Keep path cache in sync so subsequent lookups stay fast.
        self._path_cache[metadata.job_id] = path

    def update_status(self, job_id: str, status: JobStatus, error: str | None = None) -> JobMetadata:
        metadata = self.get(job_id)
        metadata.status = status
        metadata.error = error
        self.save(metadata)
        return metadata

    def update_progress(
        self,
        job_id: str,
        stage: str,
        percent: float,
        *,
        label: str | None = None,
        detail: str | None = None,
        state: str = "running",
        force: bool = False,
    ) -> JobMetadata:
        if stage not in PROGRESS_STAGES:
            raise ValueError(f"Unknown progress stage: {stage}")
        # For transient (running) updates, throttle disk writes to at most once per
        # _PROGRESS_WRITE_THROTTLE seconds so that high-frequency ffmpeg progress
        # callbacks (render phase) do not saturate disk I/O.
        # The key is (job_id, stage) so the *first* running write for each stage
        # always goes through — this ensures fail_progress sees the correct state.
        now = time.monotonic()
        cache_key = (job_id, stage)
        if state == "running" and not force:
            last = self._progress_last_write.get(cache_key, 0.0)
            if now - last < _PROGRESS_WRITE_THROTTLE:
                return self.get(job_id)
        metadata = self.get(job_id)
        metadata.extra["progress"] = _updated_progress(
            metadata.extra.get("progress"),
            stage,
            percent,
            label=label,
            detail=detail,
            state=state,
        )
        self.save(metadata)
        if state == "running":
            self._progress_last_write[cache_key] = now
        return metadata

    def fail_progress(self, job_id: str, stage: str | None, detail: str | None = None) -> JobMetadata:
        metadata = self.get(job_id)
        progress = metadata.extra.get("progress")
        if stage is None and isinstance(progress, dict):
            stage = progress.get("current_stage")
        if stage in PROGRESS_STAGES:
            metadata.extra["progress"] = _updated_progress(
                progress,
                stage,
                _stage_percent(progress, stage),
                detail=detail,
                state="failed",
            )
        self.save(metadata)
        return metadata

    def delete(self, job_id: str) -> None:
        _validate_job_id(job_id)
        metadata_path = self._find_metadata_path(job_id)
        if metadata_path is None or not metadata_path.exists():
            raise FileNotFoundError(job_id)

        try:
            metadata = JobMetadata.model_validate(json.loads(metadata_path.read_text(encoding="utf-8")))
        except (ValueError, json.JSONDecodeError):
            raise FileNotFoundError(job_id)
        if metadata.status in ACTIVE_DELETE_STATUSES:
            raise ActiveJobDeleteError(job_id)

        jobs_root = self.jobs_dir.resolve()
        job_dir = metadata_path.parent.resolve()
        if not job_dir.is_relative_to(jobs_root):
            raise FileNotFoundError(job_id)
        if job_dir == jobs_root:
            raise FileNotFoundError(job_id)

        shutil.rmtree(job_dir)
        # Clear all caches for this job so stale entries don't linger.
        self._path_cache.pop(job_id, None)
        self._progress_last_write.pop(job_id, None)

    def resolve_output(self, job_id: str, relative_path: str) -> Path:
        job_dir = self.job_dir(job_id).resolve()
        path = (job_dir / relative_path).resolve()
        if not path.is_relative_to(job_dir) or not path.exists() or not path.is_file():
            raise FileNotFoundError(relative_path)
        return path

    def _find_metadata_path(self, job_id: str) -> Path | None:
        # Fast path: return cached path if it still exists on disk.
        if job_id in self._path_cache:
            cached = self._path_cache[job_id]
            if cached.exists():
                return cached
            # Stale cache entry (e.g. deleted externally) — evict and fall through.
            del self._path_cache[job_id]

        old_path = self.jobs_dir / job_id / "metadata.json"
        if old_path.exists():
            self._path_cache[job_id] = old_path
            return old_path

        for path in self.jobs_dir.glob("*/metadata.json"):
            if path.parent.name == job_id:
                continue
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if payload.get("job_id") == job_id:
                self._path_cache[job_id] = path
                return path
        return None

    def _unique_project_slug(self, base_slug: str) -> str:
        slug = base_slug or "project"
        candidate = slug
        index = 2
        while (self.jobs_dir / candidate).exists():
            candidate = f"{slug}-{index}"
            index += 1
        return candidate

    def _metadata_path_for_save(self, metadata: JobMetadata) -> Path:
        existing_path = self._find_metadata_path(metadata.job_id)
        if existing_path is not None:
            return existing_path
        if metadata.storage_dir and _is_safe_storage_dir(metadata.storage_dir):
            return self.jobs_dir / metadata.storage_dir / "metadata.json"
        if metadata.project_slug and _is_safe_storage_dir(metadata.project_slug):
            return self.jobs_dir / metadata.project_slug / "metadata.json"
        return self.jobs_dir / metadata.job_id / "metadata.json"


def _validate_job_id(job_id: str) -> None:
    if not job_id.startswith("job_") or not all(ch.isalnum() or ch == "_" for ch in job_id):
        raise ValueError("Invalid job id")


def _slugify(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", normalized).strip("-").lower()
    return slug or "project"


def _is_safe_storage_dir(value: str) -> bool:
    return bool(value) and "/" not in value and "\\" not in value and value not in {".", ".."} and _slugify(value) == value


def _default_progress() -> dict:
    return {
        "overall_percent": 0,
        "current_stage": "upload",
        "stages": {
            stage: {
                "percent": 0,
                "label": PROGRESS_LABELS[stage],
                "detail": None,
                "state": "pending",
            }
            for stage in PROGRESS_STAGES
        },
    }


def _updated_progress(
    progress: object,
    stage: str,
    percent: float,
    *,
    label: str | None = None,
    detail: str | None = None,
    state: str = "running",
) -> dict:
    updated = _default_progress()
    if isinstance(progress, dict):
        existing_stages = progress.get("stages")
        if isinstance(existing_stages, dict):
            for name in PROGRESS_STAGES:
                existing_stage = existing_stages.get(name)
                if isinstance(existing_stage, dict):
                    updated["stages"][name].update(existing_stage)

    clamped_percent = _clamp_percent(percent)
    stage_payload = updated["stages"][stage]
    stage_payload["percent"] = clamped_percent
    stage_payload["label"] = label or stage_payload.get("label") or PROGRESS_LABELS[stage]
    stage_payload["detail"] = detail
    stage_payload["state"] = state

    if state == "running":
        stage_index = PROGRESS_STAGES.index(stage)
        for previous_stage in PROGRESS_STAGES[:stage_index]:
            previous = updated["stages"][previous_stage]
            if previous["state"] != "failed":
                previous["percent"] = 100
                previous["state"] = "completed"
        for next_stage in PROGRESS_STAGES[stage_index + 1 :]:
            next_payload = updated["stages"][next_stage]
            if next_payload["state"] not in {"completed", "failed"}:
                next_payload["state"] = "pending"

    if state == "completed" or clamped_percent >= 100:
        stage_payload["percent"] = 100
        stage_payload["state"] = "completed"

    updated["current_stage"] = stage
    updated["overall_percent"] = round(
        sum(float(updated["stages"][name].get("percent", 0)) for name in PROGRESS_STAGES) / len(PROGRESS_STAGES),
        1,
    )
    return updated


def _stage_percent(progress: object, stage: str) -> float:
    if isinstance(progress, dict):
        stages = progress.get("stages")
        if isinstance(stages, dict):
            payload = stages.get(stage)
            if isinstance(payload, dict):
                try:
                    return float(payload.get("percent", 0))
                except (TypeError, ValueError):
                    return 0
    return 0


def _clamp_percent(value: float) -> int:
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        numeric = 0
    return max(0, min(100, int(round(numeric))))
