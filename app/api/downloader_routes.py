import shutil
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException

from app.api.routes import get_store
from app.audio.ffmpeg_utils import VIDEO_EXTENSIONS, get_ffmpeg_path
from app.config import Settings, get_settings
from app.downloader.models import (
    DownloadCreateRequest,
    DownloadPreview,
    DownloadPreviewRequest,
    DownloadProjectRequest,
    DownloadRecordView,
    DownloadStatus,
)
from app.downloader.service import ActiveDownloadError, DownloaderService
from app.downloader.store import DownloadStore
from app.jobs.pipeline import SubtitlePipeline
from app.jobs.store import JobStore
from app.models import JobMetadata, JobStatus, relative_to_job
from app.translation_models import (
    configured_translation_model,
    validate_translation_model,
)


router = APIRouter()


def get_download_store(
    settings: Settings = Depends(get_settings),
) -> DownloadStore:
    return DownloadStore(settings.download_state_dir, settings.downloads_dir)


def get_downloader_service(
    settings: Settings = Depends(get_settings),
    store: DownloadStore = Depends(get_download_store),
) -> DownloaderService:
    ffmpeg_path = get_ffmpeg_path()
    ffmpeg_dir = Path(ffmpeg_path).parent if ffmpeg_path else None
    return DownloaderService(
        store,
        settings.ytdlp_path,
        ffmpeg_dir=ffmpeg_dir,
    )


def _record_view(record) -> DownloadRecordView:
    return DownloadRecordView.from_record(record)


@router.post("/downloads/preview", response_model=DownloadPreview)
def preview_download(
    request: DownloadPreviewRequest,
    service: DownloaderService = Depends(get_downloader_service),
) -> DownloadPreview:
    try:
        return service.preview(request.url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post(
    "/downloads",
    response_model=DownloadRecordView,
    status_code=202,
)
def create_download(
    request: DownloadCreateRequest,
    background_tasks: BackgroundTasks,
    service: DownloaderService = Depends(get_downloader_service),
) -> DownloadRecordView:
    try:
        record = service.create_download(request)
    except ActiveDownloadError:
        raise HTTPException(status_code=409, detail="Another download is active")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    background_tasks.add_task(service.run, record.download_id)
    return _record_view(record)


@router.get("/downloads", response_model=list[DownloadRecordView])
def list_downloads(
    store: DownloadStore = Depends(get_download_store),
) -> list[DownloadRecordView]:
    return [_record_view(record) for record in store.list()]


@router.get("/downloads/{download_id}", response_model=DownloadRecordView)
def get_download(
    download_id: str,
    store: DownloadStore = Depends(get_download_store),
) -> DownloadRecordView:
    try:
        return _record_view(store.get(download_id))
    except (FileNotFoundError, ValueError):
        raise HTTPException(status_code=404, detail="Download not found")


@router.post(
    "/downloads/{download_id}/cancel",
    response_model=DownloadRecordView,
)
def cancel_download(
    download_id: str,
    service: DownloaderService = Depends(get_downloader_service),
) -> DownloadRecordView:
    try:
        return _record_view(service.cancel(download_id))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Download not found")
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.post(
    "/downloads/{download_id}/retry",
    response_model=DownloadRecordView,
    status_code=202,
)
def retry_download(
    download_id: str,
    background_tasks: BackgroundTasks,
    service: DownloaderService = Depends(get_downloader_service),
) -> DownloadRecordView:
    try:
        record = service.retry(download_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Download not found")
    except ActiveDownloadError:
        raise HTTPException(status_code=409, detail="Another download is active")
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    background_tasks.add_task(service.run, record.download_id)
    return _record_view(record)


@router.post(
    "/downloads/{download_id}/project",
    response_model=JobMetadata,
)
def create_project_from_download(
    download_id: str,
    request: DownloadProjectRequest,
    background_tasks: BackgroundTasks,
    download_store: DownloadStore = Depends(get_download_store),
    job_store: JobStore = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> JobMetadata:
    try:
        record = download_store.get(download_id)
    except (FileNotFoundError, ValueError):
        raise HTTPException(status_code=404, detail="Download not found")
    if record.status is not DownloadStatus.COMPLETED:
        raise HTTPException(status_code=409, detail="Download is not complete")
    if not record.preset.is_video:
        raise HTTPException(
            status_code=409,
            detail="Audio downloads cannot create YaverSub projects",
        )
    try:
        source = download_store.resolve_output(record)
    except (FileNotFoundError, ValueError):
        raise HTTPException(status_code=404, detail="Downloaded file not found")
    extension = source.suffix.lower()
    if extension not in VIDEO_EXTENSIONS:
        raise HTTPException(
            status_code=409,
            detail="Downloaded file is not a supported video",
        )

    if request.translation_model and request.translation_model.strip():
        try:
            translation_model = validate_translation_model(
                request.translation_model.strip()
            )
        except ValueError:
            raise HTTPException(status_code=400, detail="Unknown translation model")
    else:
        translation_model = configured_translation_model(settings.groq_chat_model)

    project_name = (
        request.project_name.strip()
        if request.project_name and request.project_name.strip()
        else record.title
    )
    metadata = job_store.create(
        source_lang=request.source_lang,
        target_languages=request.target_languages,
        project_name=project_name,
        translation_model=translation_model,
        translation_enabled=request.translation_enabled,
    )
    job_dir = job_store.job_dir(metadata.job_id)
    destination = job_dir / "input" / f"original_video{extension}"
    try:
        shutil.copy2(source, destination)
        metadata.files.video = relative_to_job(destination, job_dir)
        job_store.save(metadata)
        job_store.update_progress(
            metadata.job_id,
            "upload",
            100,
            state="completed",
        )
    except OSError as exc:
        metadata.status = JobStatus.FAILED
        metadata.error = "Downloaded video could not be copied into the project."
        job_store.save(metadata)
        job_store.update_progress(
            metadata.job_id,
            "upload",
            100,
            detail=metadata.error,
            state="failed",
        )
        raise HTTPException(status_code=500, detail=metadata.error) from exc

    background_tasks.add_task(
        SubtitlePipeline(job_store, settings).run,
        metadata.job_id,
    )
    return job_store.get(metadata.job_id)
