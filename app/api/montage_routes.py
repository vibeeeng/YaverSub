import shutil
from pathlib import Path

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    UploadFile,
)
from pydantic import ValidationError

from app.api.routes import get_settings, get_store
from app.audio.ffmpeg_utils import VIDEO_EXTENSIONS
from app.config import Settings
from app.jobs.store import JobStore
from app.models import JobMetadata, JobStatus, relative_to_job
from app.montage.models import (
    MAX_MONTAGE_ASSETS,
    MontageManifest,
    MontageProgress,
)
from app.montage.probe import (
    MontageValidationError,
    probe_media,
    validate_manifest_against_probes,
)
from app.montage.service import MontageService, MontageServiceError
from app.translation_models import (
    configured_translation_model,
    validate_translation_model,
)


router = APIRouter()
UPLOAD_CHUNK_BYTES = 1024 * 1024
DISK_CHECK_INTERVAL_BYTES = 64 * 1024 * 1024


class _UploadGuardError(RuntimeError):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _failed_montage(
    store: JobStore,
    metadata: JobMetadata,
    message: str,
) -> None:
    safe_message = " ".join(message.split())[:500]
    metadata = store.get(metadata.job_id)
    metadata.status = JobStatus.FAILED
    metadata.error = safe_message
    metadata.extra["montage_progress"] = MontageProgress(
        state="failed",
        percent=0,
        detail=safe_message,
    ).model_dump(mode="json")
    store.save(metadata)


def _require_disk_space(job_dir: Path, settings: Settings) -> None:
    if shutil.disk_usage(job_dir).free < settings.min_free_disk_bytes:
        raise _UploadGuardError(507, "Yetersiz bos disk alani.")


def _parse_manifest(timeline: str) -> MontageManifest:
    try:
        return MontageManifest.model_validate_json(timeline)
    except (ValidationError, ValueError):
        raise HTTPException(status_code=400, detail="Invalid montage timeline")


def _selected_translation_model(
    translation_model: str | None,
    settings: Settings,
) -> str:
    if translation_model and translation_model.strip():
        try:
            return validate_translation_model(translation_model.strip())
        except ValueError:
            raise HTTPException(
                status_code=400, detail="Unknown translation model"
            )
    return configured_translation_model(settings.groq_chat_model)


@router.post("/jobs/montage", response_model=JobMetadata)
async def create_montage_job(
    background_tasks: BackgroundTasks,
    files: list[UploadFile] = File(...),
    timeline: str = Form(...),
    project_name: str | None = Form(default=None),
    source_lang: str | None = Form(default=None),
    target_languages: str = Form(default=""),
    translation_enabled: bool = Form(default=True),
    translation_model: str | None = Form(default=None),
    settings: Settings = Depends(get_settings),
    store: JobStore = Depends(get_store),
) -> JobMetadata:
    manifest = _parse_manifest(timeline)
    if len(files) > MAX_MONTAGE_ASSETS:
        raise HTTPException(
            status_code=400,
            detail=f"At most {MAX_MONTAGE_ASSETS} files are supported",
        )
    expected_indexes = list(range(len(files)))
    actual_indexes = sorted(asset.file_index for asset in manifest.assets)
    if (
        len(manifest.assets) != len(files)
        or actual_indexes != expected_indexes
    ):
        raise HTTPException(
            status_code=400,
            detail="Asset file_index mapping must match uploaded files",
        )

    extensions: list[str] = []
    for upload in files:
        extension = Path(upload.filename or "").suffix.lower()
        if extension not in VIDEO_EXTENSIONS:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported video extension: {extension}",
            )
        extensions.append(extension)

    selected_model = _selected_translation_model(
        translation_model, settings
    )
    languages = [
        item.strip() for item in target_languages.split(",") if item.strip()
    ]
    fallback_name = Path(files[0].filename or "montage").stem
    display_name = (
        project_name.strip()
        if project_name and project_name.strip()
        else fallback_name
    )
    metadata = store.create(
        source_lang=source_lang,
        target_languages=languages,
        project_name=display_name,
        translation_model=selected_model,
        translation_enabled=translation_enabled,
    )
    job_dir = store.job_dir(metadata.job_id)
    source_dir = job_dir / "input" / "montage_sources"
    source_dir.mkdir(parents=True, exist_ok=True)
    source_root = source_dir.resolve()
    total_size = 0
    next_disk_check = DISK_CHECK_INTERVAL_BYTES
    path_by_asset_id: dict[str, Path] = {}

    try:
        _require_disk_space(job_dir, settings)
        for asset in sorted(manifest.assets, key=lambda item: item.file_index):
            upload = files[asset.file_index]
            extension = extensions[asset.file_index]
            asset_path = (
                source_dir
                / f"asset_{asset.file_index + 1:04d}{extension}"
            )
            if asset_path.resolve().parent != source_root:
                raise _UploadGuardError(
                    400, "Unsafe montage asset destination"
                )
            file_size = 0
            with asset_path.open("wb") as output_file:
                while chunk := await upload.read(UPLOAD_CHUNK_BYTES):
                    file_size += len(chunk)
                    total_size += len(chunk)
                    if file_size > settings.max_upload_bytes:
                        raise _UploadGuardError(
                            413,
                            "Upload exceeds "
                            f"MAX_UPLOAD_MB={settings.max_upload_mb}",
                        )
                    if (
                        total_size
                        > settings.max_montage_total_upload_bytes
                    ):
                        raise _UploadGuardError(
                            413,
                            "Upload exceeds "
                            "MAX_MONTAGE_TOTAL_UPLOAD_MB="
                            f"{settings.max_montage_total_upload_mb}",
                        )
                    output_file.write(chunk)
                    if total_size >= next_disk_check:
                        _require_disk_space(job_dir, settings)
                        while total_size >= next_disk_check:
                            next_disk_check += DISK_CHECK_INTERVAL_BYTES
            path_by_asset_id[asset.id] = asset_path

        probes_by_asset_id = {
            asset_id: probe_media(path)
            for asset_id, path in path_by_asset_id.items()
        }
        validate_manifest_against_probes(manifest, probes_by_asset_id)

        manifest_path = job_dir / "montage" / "timeline.json"
        manifest_path.write_text(
            manifest.model_dump_json(indent=2), encoding="utf-8"
        )
        metadata = store.get(metadata.job_id)
        metadata.files.montage_manifest = relative_to_job(
            manifest_path, job_dir
        )
        metadata.extra["montage_assets"] = {
            asset.id: relative_to_job(path_by_asset_id[asset.id], job_dir)
            for asset in manifest.assets
        }
        metadata.extra["montage_probes"] = {
            asset_id: probe.model_dump(mode="json")
            for asset_id, probe in probes_by_asset_id.items()
        }
        metadata.extra["montage_progress"] = MontageProgress(
            state="pending",
            percent=0,
            detail="Montage queued.",
        ).model_dump(mode="json")
        metadata.status = JobStatus.MONTAGE_RENDERING
        store.save(metadata)
    except _UploadGuardError as exc:
        _failed_montage(store, metadata, exc.message)
        raise HTTPException(
            status_code=exc.status_code, detail=exc.message
        )
    except MontageValidationError as exc:
        _failed_montage(store, metadata, str(exc))
        raise HTTPException(status_code=400, detail=str(exc))
    except OSError:
        message = "Montage sources could not be stored."
        _failed_montage(store, metadata, message)
        raise HTTPException(status_code=500, detail=message)

    background_tasks.add_task(
        MontageService(store, settings).run, metadata.job_id
    )
    return store.get(metadata.job_id)


@router.post(
    "/jobs/{job_id}/montage/retry",
    response_model=JobMetadata,
)
def retry_montage_job(
    job_id: str,
    background_tasks: BackgroundTasks,
    settings: Settings = Depends(get_settings),
    store: JobStore = Depends(get_store),
) -> JobMetadata:
    service = MontageService(store, settings)
    try:
        metadata = service.prepare_retry(job_id)
    except (MontageServiceError, MontageValidationError):
        raise HTTPException(
            status_code=409, detail="Montage cannot be retried"
        )
    except (FileNotFoundError, ValueError):
        raise HTTPException(status_code=404, detail="Job not found")
    background_tasks.add_task(service.run, job_id)
    return metadata
