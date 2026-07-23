import shutil
from pathlib import Path
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Body, Depends, File, Form, HTTPException, Response, UploadFile, status
from fastapi.responses import FileResponse
from pydantic import ValidationError

from app.audio.ffmpeg_utils import (
    AUDIO_EXTENSIONS,
    VIDEO_EXTENSIONS,
    extract_thumbnail,
    get_duration_ffprobe,
    get_edit_transform_encoder_info,
    get_render_encoder_info,
    is_ffmpeg_available,
    is_ffprobe_available,
)
from app.config import Settings, get_settings
from app.jobs.pipeline import (
    SubtitlePipeline,
    active_edit_video_path,
    active_edit_video_relative_path,
    add_edit_import,
    clear_stale_render_output,
    clear_stale_separated_output,
    edit_import_video_paths,
    load_transcript,
)
from app.jobs.recovery import interrupt_stale_job, is_stale
from app.jobs.store import ACTIVE_DELETE_STATUSES, ActiveJobDeleteError, JobStore
from app.jobs.subtitle_sync import sync_manual_srt_files
from app.models import EditTransformRequest, JobMetadata, JobStatus, RenderRequest, SubtitleEditDocument, SubtitleEditRequest, relative_to_job
from app.subtitles.editing import (
    active_subtitle_path,
    edit_request_to_srt,
    edited_transcript_from_cue_request,
    generated_transcript_path,
    parse_srt_cues,
    srt_to_edit_document,
    transcript_to_edit_document,
    validate_cue_edit_request,
    write_edited_outputs,
)
from app.translation_models import (
    TranslationModelCatalog,
    configured_translation_model,
    translation_model_catalog,
    validate_translation_model,
)


router = APIRouter()


def get_store(settings: Settings = Depends(get_settings)) -> JobStore:
    return JobStore(settings.jobs_dir)


@router.get("/health")
def health(settings: Settings = Depends(get_settings)) -> dict[str, Any]:
    ffmpeg = is_ffmpeg_available()
    ffprobe = is_ffprobe_available()
    return {
        "status": "ok",
        "groq_configured": bool(settings.groq_api_key and settings.groq_api_key.strip()),
        "ffmpeg_ready": ffmpeg and ffprobe,
        "dependencies": {
            "ffmpeg": ffmpeg,
            "ffprobe": ffprobe,
        },
        "render_encoders": get_render_encoder_info() if ffmpeg else {"available": [], "preferred": "libx264"},
        "edit_transform_encoders": get_edit_transform_encoder_info()
        if ffmpeg
        else {"available": [], "preferred": "", "gpu_available": False},
    }


@router.get("/translation-models", response_model=TranslationModelCatalog)
def translation_models() -> TranslationModelCatalog:
    return translation_model_catalog()


@router.post("/jobs", response_model=JobMetadata)
async def create_job(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    project_name: str | None = Form(default=None),
    source_lang: str | None = Form(default=None),
    target_languages: str = Form(default=""),
    translation_enabled: bool = Form(default=True),
    translation_model: str | None = Form(default=None),
    settings: Settings = Depends(get_settings),
    store: JobStore = Depends(get_store),
) -> JobMetadata:
    extension = Path(file.filename or "").suffix.lower()
    if extension not in VIDEO_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"Unsupported video extension: {extension}")

    languages = [item.strip() for item in target_languages.split(",") if item.strip()]
    if translation_model and translation_model.strip():
        try:
            selected_translation_model = validate_translation_model(translation_model.strip())
        except ValueError:
            raise HTTPException(status_code=400, detail="Unknown translation model")
    else:
        selected_translation_model = configured_translation_model(settings.groq_chat_model)
    display_project_name = project_name.strip() if project_name and project_name.strip() else Path(file.filename or "project").stem
    metadata = store.create(
        source_lang=source_lang,
        target_languages=languages,
        project_name=display_project_name,
        translation_model=selected_translation_model,
        translation_enabled=translation_enabled,
    )
    job_dir = store.job_dir(metadata.job_id)
    output_path = job_dir / "input" / f"original_video{extension}"

    size = 0
    with output_path.open("wb") as output_file:
        while chunk := await file.read(1024 * 1024):
            size += len(chunk)
            if size > settings.max_upload_bytes:
                metadata.status = JobStatus.FAILED
                metadata.error = f"Upload exceeds MAX_UPLOAD_MB={settings.max_upload_mb}"
                store.save(metadata)
                store.update_progress(metadata.job_id, "upload", 100, detail=metadata.error, state="failed")
                raise HTTPException(status_code=413, detail=metadata.error)
            output_file.write(chunk)

    metadata.files.video = relative_to_job(output_path, job_dir)
    store.save(metadata)
    store.update_progress(metadata.job_id, "upload", 100, state="completed")
    background_tasks.add_task(SubtitlePipeline(store, settings).run, metadata.job_id)
    return store.get(metadata.job_id)


@router.post("/jobs/{job_id}/subtitles/{lang}/upload", response_model=JobMetadata)
async def upload_subtitle(
    job_id: str,
    lang: str,
    file: UploadFile = File(...),
    store: JobStore = Depends(get_store),
) -> JobMetadata:
    try:
        metadata = sync_manual_srt_files(store, store.get(job_id))
    except (FileNotFoundError, ValueError):
        raise HTTPException(status_code=404, detail="Job not found")
    _ensure_edit_language(metadata, lang)
    _ensure_subtitle_ready(metadata)

    extension = Path(file.filename or "").suffix.lower()
    if extension != ".srt":
        raise HTTPException(status_code=400, detail=f"Unsupported subtitle extension: {extension}")

    raw = await file.read()
    try:
        srt_text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(status_code=400, detail="Subtitle file must be UTF-8 encoded")
    try:
        cues = parse_srt_cues(srt_text)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not cues:
        raise HTTPException(status_code=400, detail="Subtitle file is empty")

    job_dir = store.job_dir(job_id)
    subtitles_dir = job_dir / "subtitles"
    subtitles_dir.mkdir(parents=True, exist_ok=True)
    if lang == "source":
        output_path = subtitles_dir / "source.edited.srt"
    else:
        output_path = subtitles_dir / f"{lang}.edited.srt"
    output_path.write_text(_normalize_uploaded_srt(cues), encoding="utf-8")
    return sync_manual_srt_files(store, store.get(job_id))


@router.get("/jobs", response_model=list[JobMetadata])
def list_jobs(
    store: JobStore = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> list[JobMetadata]:
    return [sync_manual_srt_files(store, interrupt_stale_job(store, item, settings)) for item in store.list()]


@router.get("/jobs/{job_id}", response_model=JobMetadata)
def get_job(
    job_id: str,
    store: JobStore = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> JobMetadata:
    if not isinstance(settings, Settings):
        settings = get_settings()
    try:
        return sync_manual_srt_files(store, interrupt_stale_job(store, store.get(job_id), settings))
    except (FileNotFoundError, ValueError):
        raise HTTPException(status_code=404, detail="Job not found")


@router.post("/jobs/{job_id}/resume", response_model=JobMetadata)
def resume_job(
    job_id: str,
    background_tasks: BackgroundTasks,
    store: JobStore = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> JobMetadata:
    try:
        metadata = interrupt_stale_job(store, store.get(job_id), settings)
    except (FileNotFoundError, ValueError):
        raise HTTPException(status_code=404, detail="Job not found")
    if metadata.status in {JobStatus.SUBTITLE_GENERATED, JobStatus.RENDERED}:
        raise HTTPException(status_code=409, detail="Job is already complete")
    if metadata.status in ACTIVE_DELETE_STATUSES and not is_stale(metadata, settings):
        raise HTTPException(status_code=409, detail="Job is still running")
    if metadata.status not in {JobStatus.FAILED, JobStatus.INTERRUPTED} and not is_stale(metadata, settings):
        raise HTTPException(status_code=409, detail="Job cannot be resumed")
    if metadata.files.video is None:
        raise HTTPException(status_code=404, detail="Job has no source video.")

    metadata.error = None
    store.save(metadata)
    background_tasks.add_task(SubtitlePipeline(store, settings).run, job_id)
    return store.get(job_id)


@router.delete("/jobs/{job_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_job(job_id: str, store: JobStore = Depends(get_store)) -> Response:
    try:
        store.delete(job_id)
    except ActiveJobDeleteError:
        raise HTTPException(status_code=409, detail="Job is still running")
    except (FileNotFoundError, ValueError):
        raise HTTPException(status_code=404, detail="Job not found")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/jobs/{job_id}/thumbnail")
def job_thumbnail(job_id: str, store: JobStore = Depends(get_store)) -> FileResponse:
    metadata = get_job(job_id, store)
    if not metadata.files.video:
        raise HTTPException(status_code=404, detail="Video not available")
    try:
        video_path = store.resolve_output(job_id, metadata.files.video)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Video file not found")
    job_dir = store.job_dir(job_id)
    thumb_path = job_dir / "input" / "thumbnail.jpg"
    if not thumb_path.exists():
        try:
            duration = get_duration_ffprobe(video_path)
            seek = min(duration * 0.10, 10.0)
        except Exception:
            seek = 5.0
        try:
            extract_thumbnail(video_path, thumb_path, seek_seconds=seek)
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Thumbnail extraction failed: {exc}")
    return FileResponse(thumb_path, media_type="image/jpeg")


@router.get("/jobs/{job_id}/video")
def job_video(job_id: str, store: JobStore = Depends(get_store)) -> FileResponse:
    metadata = get_job(job_id, store)
    if not metadata.files.video:
        raise HTTPException(status_code=404, detail="Video not available")
    try:
        video_path = store.resolve_output(job_id, metadata.files.video)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Video file not found")
    return FileResponse(video_path, media_type="video/mp4")

@router.get("/jobs/{job_id}/download/{kind}")
def download_output(job_id: str, kind: str, lang: str | None = None, store: JobStore = Depends(get_store)) -> FileResponse:
    metadata = get_job(job_id, store)
    relative_path: str | None
    required_status: JobStatus | None = None
    if kind == "source_json":
        relative_path = metadata.files.edited_source_transcript or metadata.files.source_transcript
        required_status = JobStatus.TRANSCRIBED
    elif kind == "source_txt":
        relative_path = metadata.files.source_text
        required_status = JobStatus.TRANSCRIBED
    elif kind == "source_srt":
        relative_path = metadata.files.edited_source_subtitle or metadata.files.source_subtitle
        required_status = JobStatus.SUBTITLE_GENERATED
    elif kind == "translation" and lang:
        relative_path = metadata.files.edited_translations.get(lang) or metadata.files.translations.get(lang)
        required_status = JobStatus.TRANSLATED
    elif kind == "subtitle" and lang:
        relative_path = metadata.files.edited_subtitles.get(lang) or metadata.files.subtitles.get(lang)
        required_status = JobStatus.SUBTITLE_GENERATED
    elif kind == "render" and lang:
        relative_path = metadata.files.renders.get(lang)
        required_status = JobStatus.RENDERED
    elif kind == "edited_video" and lang:
        relative_path = metadata.files.edited_videos.get(lang)
    elif kind == "separated_video" and lang:
        relative_path = metadata.files.separated_videos.get(lang)
    elif kind == "separated_audio" and lang:
        relative_path = metadata.files.separated_audios.get(lang)
    else:
        raise HTTPException(status_code=400, detail="Unknown download kind or missing lang")

    if relative_path is None:
        if kind == "edited_video":
            if _is_progress_stage_running(metadata, "edit"):
                raise HTTPException(status_code=409, detail="Edited video is not ready yet")
            raise HTTPException(status_code=404, detail="Output is not available")
        if kind in {"separated_video", "separated_audio"}:
            if _is_progress_stage_running(metadata, "separate"):
                raise HTTPException(status_code=409, detail="Separated output is not ready yet")
            raise HTTPException(status_code=404, detail="Output is not available")
        if _is_output_not_ready(metadata.status, required_status):
            raise HTTPException(status_code=409, detail="Output is not ready yet")
        raise HTTPException(status_code=404, detail="Output is not available")
    try:
        path = store.resolve_output(job_id, relative_path)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Output file not found")
    headers = {"Cache-Control": "no-store"} if kind in {"render", "edited_video", "separated_video", "separated_audio"} else None
    return FileResponse(path, filename=path.name, headers=headers)


@router.get("/jobs/{job_id}/edit/{lang}/preview")
def preview_edit_video(job_id: str, lang: str, store: JobStore = Depends(get_store)) -> FileResponse:
    metadata = get_job(job_id, store)
    try:
        relative_path = active_edit_video_relative_path(metadata, lang)
    except FileNotFoundError:
        if metadata.status == JobStatus.RENDERING or _is_progress_stage_running(metadata, "render"):
            raise HTTPException(status_code=409, detail="Render is not ready yet")
        raise HTTPException(status_code=404, detail=f"Rendered MP4 for language '{lang}' is not available.")
    try:
        path = store.resolve_output(job_id, relative_path)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Preview video file not found")
    return FileResponse(path, media_type="video/mp4", headers={"Cache-Control": "no-store"})


@router.get("/jobs/{job_id}/subtitles/{lang}/edit", response_model=SubtitleEditDocument)
def get_subtitle_edit(job_id: str, lang: str, store: JobStore = Depends(get_store)) -> SubtitleEditDocument:
    metadata = get_job(job_id, store)
    _ensure_edit_language(metadata, lang)
    _ensure_subtitle_ready(metadata)
    relative_path, edited = active_subtitle_path(metadata, lang)
    if relative_path is None:
        raise HTTPException(status_code=404, detail="Subtitle is not available")
    try:
        srt_text = store.resolve_output(job_id, relative_path).read_text(encoding="utf-8")
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Subtitle file not found")
    try:
        return srt_to_edit_document(
            srt_text,
            job_id=metadata.job_id,
            lang=lang,
            source_lang=metadata.source_lang,
            target_lang=None if lang == "source" else lang,
            edited=edited,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.put("/jobs/{job_id}/subtitles/{lang}/edit", response_model=SubtitleEditDocument)
def save_subtitle_edit(
    job_id: str,
    lang: str,
    payload: SubtitleEditRequest,
    store: JobStore = Depends(get_store),
) -> SubtitleEditDocument:
    metadata = get_job(job_id, store)
    _ensure_edit_language(metadata, lang)
    _ensure_subtitle_ready(metadata)
    original_relative_path = generated_transcript_path(metadata, lang)
    if original_relative_path is None:
        raise HTTPException(status_code=404, detail="Subtitle is not available")
    try:
        original = load_transcript(store.resolve_output(job_id, original_relative_path))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Subtitle file not found")

    active_subtitle_relative_path, _ = active_subtitle_path(metadata, lang)
    if active_subtitle_relative_path is None:
        raise HTTPException(status_code=404, detail="Subtitle is not available")
    try:
        active_srt_text = store.resolve_output(job_id, active_subtitle_relative_path).read_text(encoding="utf-8")
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Subtitle file not found")

    try:
        validate_cue_edit_request(parse_srt_cues(active_srt_text), payload)
        edited_srt = edit_request_to_srt(payload)
        edited = edited_transcript_from_cue_request(original, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    job_dir = store.job_dir(job_id)
    write_edited_outputs(job_dir, metadata, lang, edited, edited_srt)
    if metadata.status == JobStatus.RENDERED:
        metadata.status = JobStatus.SUBTITLE_GENERATED
    store.save(metadata)
    return transcript_to_edit_document(edited, lang, edited=True)


def _is_output_not_ready(current: JobStatus, required: JobStatus | None) -> bool:
    if required is None or current == JobStatus.FAILED:
        return False
    status_order = [
        JobStatus.CREATED,
        JobStatus.AUDIO_EXTRACTING,
        JobStatus.AUDIO_EXTRACTED,
        JobStatus.CHUNKING,
        JobStatus.CHUNKED,
        JobStatus.TRANSCRIBING,
        JobStatus.TRANSCRIBED,
        JobStatus.TRANSLATING,
        JobStatus.TRANSLATED,
        JobStatus.SUBTITLE_GENERATING,
        JobStatus.SUBTITLE_GENERATED,
        JobStatus.RENDERING,
        JobStatus.RENDERED,
    ]
    if current not in status_order:
        return False
    return status_order.index(current) < status_order.index(required)


def _normalize_uploaded_srt(cues) -> str:
    entries = []
    for index, cue in enumerate(cues, start=1):
        entries.append("\n".join([str(index), f"{cue.start} --> {cue.end}", cue.text]))
    return "\n\n".join(entries) + "\n"


def _is_progress_stage_running(metadata: JobMetadata, stage: str) -> bool:
    progress = metadata.extra.get("progress")
    if not isinstance(progress, dict):
        return False
    stages = progress.get("stages")
    if not isinstance(stages, dict):
        return False
    stage_payload = stages.get(stage)
    return isinstance(stage_payload, dict) and stage_payload.get("state") == "running"


def _ensure_no_edit_conflict(metadata: JobMetadata) -> None:
    if metadata.status == JobStatus.RENDERING or _is_progress_stage_running(metadata, "render"):
        raise HTTPException(status_code=409, detail="Render is still running")
    if _is_progress_stage_running(metadata, "edit"):
        raise HTTPException(status_code=409, detail="Edit is still running")


def _ensure_active_edit_source(store: JobStore, metadata: JobMetadata, lang: str) -> None:
    try:
        active_edit_video_path(metadata, store.job_dir(metadata.job_id), lang)
    except FileNotFoundError:
        if metadata.status == JobStatus.RENDERING:
            raise HTTPException(status_code=409, detail="Render is not ready yet")
        raise HTTPException(status_code=404, detail=f"Rendered MP4 for language '{lang}' is not available.")


def _ensure_edit_language(metadata: JobMetadata, lang: str) -> None:
    if lang == "source":
        return
    known_languages = set(metadata.target_languages)
    known_languages.update(metadata.files.translations)
    known_languages.update(metadata.files.subtitles)
    known_languages.update(metadata.files.edited_translations)
    known_languages.update(metadata.files.edited_subtitles)
    if lang not in known_languages:
        raise HTTPException(status_code=404, detail="Subtitle language not found")


def _ensure_subtitle_ready(metadata: JobMetadata) -> None:
    if _is_output_not_ready(metadata.status, JobStatus.SUBTITLE_GENERATED):
        raise HTTPException(status_code=409, detail="Subtitle is not ready yet")


@router.post("/jobs/{job_id}/render/{lang}", response_model=JobMetadata)
def render(
    job_id: str,
    lang: str,
    background_tasks: BackgroundTasks,
    payload: dict | None = Body(default=None),
    store: JobStore = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> JobMetadata:
    try:
        request = RenderRequest.model_validate(payload or {})
    except ValidationError:
        raise HTTPException(status_code=400, detail="Invalid render request")

    # Pre-validate before queuing so the client gets a synchronous error for
    # obviously-wrong requests (missing job, missing subtitle, wrong status).
    try:
        metadata = sync_manual_srt_files(store, store.get(job_id))
    except (FileNotFoundError, ValueError):
        raise HTTPException(status_code=404, detail="Job not found")

    if metadata.files.video is None:
        raise HTTPException(status_code=404, detail="Job has no source video.")

    if lang == "source":
        subtitle_relative = metadata.files.edited_source_subtitle or metadata.files.source_subtitle
    else:
        subtitle_relative = metadata.files.edited_subtitles.get(lang) or metadata.files.subtitles.get(lang)
    if subtitle_relative is None:
        raise HTTPException(status_code=404, detail=f"Subtitle for language '{lang}' is not available.")

    if _is_output_not_ready(metadata.status, JobStatus.SUBTITLE_GENERATED):
        raise HTTPException(status_code=409, detail="Subtitle is not ready yet")

    if metadata.status == JobStatus.RENDERING or _is_progress_stage_running(metadata, "render"):
        raise HTTPException(status_code=409, detail="Render is still running")

    metadata = clear_stale_render_output(store, job_id, lang)

    # Queue the actual ffmpeg work as a background task so the HTTP worker is
    # not blocked for the duration of the render (which can take 10–30 minutes).
    # The client already polls /jobs/{job_id} every 2.5 s for status updates.
    background_tasks.add_task(
        SubtitlePipeline(store, settings).render,
        job_id,
        lang,
        preset=request.preset,
        style=request.style,
    )
    return metadata


@router.post("/jobs/{job_id}/separate/{lang}", response_model=JobMetadata)
def separate_render_audio(
    job_id: str,
    lang: str,
    background_tasks: BackgroundTasks,
    store: JobStore = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> JobMetadata:
    try:
        metadata = store.get(job_id)
    except (FileNotFoundError, ValueError):
        raise HTTPException(status_code=404, detail="Job not found")

    try:
        active_edit_video_path(metadata, store.job_dir(job_id), lang)
    except FileNotFoundError:
        if metadata.status == JobStatus.RENDERING:
            raise HTTPException(status_code=409, detail="Render is not ready yet")
        raise HTTPException(status_code=404, detail=f"Rendered MP4 for language '{lang}' is not available.")

    metadata = clear_stale_separated_output(store, job_id, lang)
    background_tasks.add_task(SubtitlePipeline(store, settings).separate, job_id, lang)
    return metadata


@router.post("/jobs/{job_id}/edit/{lang}/imports", response_model=JobMetadata)
async def import_edit_video(
    job_id: str,
    lang: str,
    file: UploadFile | None = File(default=None),
    import_id: str | None = Form(default=None),
    store: JobStore = Depends(get_store),
) -> JobMetadata:
    metadata = get_job(job_id, store)
    _ensure_no_edit_conflict(metadata)
    if import_id:
        imports = metadata.extra.get("edit_imports")
        items = imports.get(lang) if isinstance(imports, dict) else None
        if not isinstance(items, list) or not any(item.get("id") == import_id for item in items if isinstance(item, dict)):
            raise HTTPException(status_code=404, detail="Imported edit video not found")
        active_sources = metadata.extra.setdefault("active_edit_source", {})
        if not isinstance(active_sources, dict):
            active_sources = {}
            metadata.extra["active_edit_source"] = active_sources
        active_sources[lang] = {"kind": "import", "id": import_id}
        store.save(metadata)
        return store.get(job_id)
    if file is None:
        raise HTTPException(status_code=400, detail="Video file is required.")
    extension = Path(file.filename or "").suffix.lower()
    if extension not in VIDEO_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"Unsupported video extension: {extension}")
    job_dir = store.job_dir(job_id)
    input_path, size = await _save_unique_edit_upload(
        file,
        job_dir / "edited" / lang / "inputs" / "imports",
        "import",
        extension,
    )
    metadata = store.get(job_id)
    add_edit_import(metadata, job_dir, lang, input_path, file.filename or input_path.name, size)
    store.save(metadata)
    return store.get(job_id)


@router.post("/jobs/{job_id}/edit/{lang}/replace-audio", response_model=JobMetadata)
async def replace_edit_audio(
    job_id: str,
    lang: str,
    background_tasks: BackgroundTasks,
    audio: UploadFile = File(...),
    store: JobStore = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> JobMetadata:
    metadata = get_job(job_id, store)
    _ensure_no_edit_conflict(metadata)
    _ensure_active_edit_source(store, metadata, lang)
    extension = Path(audio.filename or "").suffix.lower()
    if extension not in AUDIO_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"Unsupported audio extension: {extension}")
    input_path = await _save_edit_upload(audio, store.job_dir(job_id) / "edited" / lang / "inputs", "audio", extension)
    store.update_progress(job_id, "edit", 0, detail=f"{lang} replace_audio")
    background_tasks.add_task(SubtitlePipeline(store, settings).replace_audio, job_id, lang, input_path)
    return store.get(job_id)


@router.post("/jobs/{job_id}/edit/{lang}/concat", response_model=JobMetadata)
async def concat_edit_videos(
    job_id: str,
    lang: str,
    background_tasks: BackgroundTasks,
    files: list[UploadFile] = File(default=[]),
    import_ids: list[str] = Form(default=[]),
    store: JobStore = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> JobMetadata:
    metadata = get_job(job_id, store)
    _ensure_no_edit_conflict(metadata)
    _ensure_active_edit_source(store, metadata, lang)
    if import_ids:
        imports = metadata.extra.get("edit_imports")
        items = imports.get(lang) if isinstance(imports, dict) else None
        if not isinstance(items, list):
            raise HTTPException(status_code=400, detail="Unknown imported edit video")
        by_id = {item.get("id"): item for item in items if isinstance(item, dict)}
        if any(import_id not in by_id for import_id in import_ids):
            raise HTTPException(status_code=400, detail="Unknown imported edit video")
        ordered = [by_id[import_id] for import_id in import_ids]
        ordered.extend(item for item in items if isinstance(item, dict) and item.get("id") not in import_ids)
        imports[lang] = ordered
        store.save(metadata)
        metadata = store.get(job_id)
    persisted_imports = edit_import_video_paths(metadata, store.job_dir(job_id), lang, exclude_active_import=True)
    if not files and not persisted_imports:
        raise HTTPException(status_code=400, detail="At least one video is required.")
    input_paths = []
    for index, upload in enumerate(files, start=1):
        extension = Path(upload.filename or "").suffix.lower()
        if extension not in VIDEO_EXTENSIONS:
            raise HTTPException(status_code=400, detail=f"Unsupported video extension: {extension}")
        input_paths.append(await _save_edit_upload(upload, store.job_dir(job_id) / "edited" / lang / "inputs", f"concat_{index:03d}", extension))
    store.update_progress(job_id, "edit", 0, detail=f"{lang} concat")
    background_tasks.add_task(SubtitlePipeline(store, settings).concat, job_id, lang, input_paths)
    return store.get(job_id)


@router.post("/jobs/{job_id}/edit/{lang}/transform", response_model=JobMetadata)
def transform_edit_video(
    job_id: str,
    lang: str,
    background_tasks: BackgroundTasks,
    payload: dict | None = Body(default=None),
    store: JobStore = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> JobMetadata:
    try:
        request = EditTransformRequest.model_validate(payload or {})
    except ValidationError:
        raise HTTPException(status_code=400, detail="Invalid edit transform request")
    metadata = get_job(job_id, store)
    _ensure_no_edit_conflict(metadata)
    _ensure_active_edit_source(store, metadata, lang)
    store.update_progress(job_id, "edit", 0, detail=f"{lang} transform")
    background_tasks.add_task(
        SubtitlePipeline(store, settings).transform,
        job_id,
        lang,
        request.start_seconds,
        request.end_seconds,
        request.speed,
        request.allow_cpu_fallback,
    )
    return store.get(job_id)


@router.delete("/jobs/{job_id}/edit/{lang}", response_model=JobMetadata)
def reset_edit_video(
    job_id: str,
    lang: str,
    store: JobStore = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> JobMetadata:
    metadata = get_job(job_id, store)
    _ensure_no_edit_conflict(metadata)
    imports = metadata.extra.get("edit_imports")
    has_imports = isinstance(imports, dict) and bool(imports.get(lang))
    if lang not in metadata.files.renders and lang not in metadata.files.edited_videos and not has_imports:
        raise HTTPException(status_code=404, detail=f"Rendered MP4 for language '{lang}' is not available.")
    return SubtitlePipeline(store, settings).reset_edit(job_id, lang)


def copy_upload_file(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)


async def _save_edit_upload(upload: UploadFile, directory: Path, stem: str, extension: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    output_path = directory / f"{stem}{extension}"
    with output_path.open("wb") as output_file:
        while chunk := await upload.read(1024 * 1024):
            output_file.write(chunk)
    return output_path


async def _save_unique_edit_upload(upload: UploadFile, directory: Path, stem: str, extension: str) -> tuple[Path, int]:
    directory.mkdir(parents=True, exist_ok=True)
    index = 1
    output_path = directory / f"{stem}_{index:04d}{extension}"
    while output_path.exists():
        index += 1
        output_path = directory / f"{stem}_{index:04d}{extension}"
    size = 0
    with output_path.open("wb") as output_file:
        while chunk := await upload.read(1024 * 1024):
            size += len(chunk)
            output_file.write(chunk)
    return output_path, size
