from pathlib import Path

from app.jobs.store import JobStore
from app.models import JobMetadata, JobStatus, relative_to_job
from app.subtitles.editing import active_subtitle_path, parse_srt_cues


_STATUS_ORDER = [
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


def sync_manual_srt_files(store: JobStore, metadata: JobMetadata) -> JobMetadata:
    """Adopt safe manually-added SRT files into metadata without failing the job."""
    job_dir = store.job_dir(metadata.job_id)
    subtitles_dir = job_dir / "subtitles"
    if not subtitles_dir.exists() or not subtitles_dir.is_dir():
        return metadata

    signatures = metadata.extra.get("subtitle_file_signatures")
    if not isinstance(signatures, dict):
        signatures = {}

    changed = False
    stale_langs: set[str] = set()

    changed_for_source, stale_source = _sync_source_edited_srt(metadata, job_dir, signatures)
    changed = changed or changed_for_source
    if stale_source:
        stale_langs.add("source")

    for lang in metadata.target_languages:
        if not _is_safe_lang_code(lang):
            continue
        changed_for_lang, stale_lang = _sync_target_srt(metadata, job_dir, lang, signatures)
        changed = changed or changed_for_lang
        if stale_lang:
            stale_langs.add(lang)

    if not changed:
        return metadata

    if signatures:
        metadata.extra["subtitle_file_signatures"] = signatures
    for lang in stale_langs:
        _clear_stale_render_links(metadata, job_dir, lang)
    if stale_langs and metadata.status == JobStatus.RENDERED:
        metadata.status = JobStatus.SUBTITLE_GENERATED
    if _has_any_subtitle(metadata) and _is_before_subtitle_generated(metadata.status):
        metadata.status = JobStatus.SUBTITLE_GENERATED
    store.save(metadata)
    return store.get(metadata.job_id)


def _sync_source_edited_srt(metadata: JobMetadata, job_dir: Path, signatures: dict) -> tuple[bool, bool]:
    path = job_dir / "subtitles" / "source.edited.srt"
    if not _is_valid_srt(path):
        return False, False

    before_path, _ = active_subtitle_path(metadata, "source")
    relative_path = relative_to_job(path, job_dir)
    changed = metadata.files.edited_source_subtitle != relative_path
    metadata.files.edited_source_subtitle = relative_path
    signature_changed = _update_signature(signatures, "source", path, relative_path)
    after_path, _ = active_subtitle_path(metadata, "source")
    stale = "source" in metadata.files.renders and (
        before_path != after_path or signature_changed or _render_is_older_than_subtitle(metadata, job_dir, "source", path)
    )
    return changed or signature_changed, stale


def _sync_target_srt(metadata: JobMetadata, job_dir: Path, lang: str, signatures: dict) -> tuple[bool, bool]:
    before_path, _ = active_subtitle_path(metadata, lang)
    changed = False
    signature_changed = False

    edited_path = job_dir / "subtitles" / f"{lang}.edited.srt"
    if _is_valid_srt(edited_path):
        relative_path = relative_to_job(edited_path, job_dir)
        changed = metadata.files.edited_subtitles.get(lang) != relative_path
        metadata.files.edited_subtitles[lang] = relative_path
        signature_changed = _update_signature(signatures, lang, edited_path, relative_path)
    else:
        generated_path = job_dir / "subtitles" / f"{lang}.srt"
        if _is_valid_srt(generated_path):
            relative_path = relative_to_job(generated_path, job_dir)
            if lang not in metadata.files.subtitles:
                metadata.files.subtitles[lang] = relative_path
                changed = True
            if active_subtitle_path(metadata, lang)[0] == relative_path:
                signature_changed = _update_signature(signatures, lang, generated_path, relative_path)

    after_path, _ = active_subtitle_path(metadata, lang)
    subtitle_path = job_dir / after_path if after_path else None
    stale = lang in metadata.files.renders and (
        before_path != after_path
        or signature_changed
        or (subtitle_path is not None and _render_is_older_than_subtitle(metadata, job_dir, lang, subtitle_path))
    )
    return changed or signature_changed, stale


def _is_valid_srt(path: Path) -> bool:
    if not path.exists() or not path.is_file():
        return False
    try:
        return bool(parse_srt_cues(path.read_text(encoding="utf-8-sig")))
    except (OSError, UnicodeDecodeError, ValueError):
        return False


def _update_signature(signatures: dict, lang: str, path: Path, relative_path: str) -> bool:
    stat = path.stat()
    signature = {"path": relative_path, "mtime_ns": stat.st_mtime_ns, "size": stat.st_size}
    previous = signatures.get(lang)
    signatures[lang] = signature
    return isinstance(previous, dict) and previous != signature


def _clear_stale_render_links(metadata: JobMetadata, job_dir: Path, lang: str) -> None:
    metadata.files.renders.pop(lang, None)
    metadata.files.separated_videos.pop(lang, None)
    metadata.files.separated_audios.pop(lang, None)
    for output_path in (
        job_dir / "renders" / f"final_{lang}.mp4",
        job_dir / "separated" / lang / "video.mp4",
        job_dir / "separated" / lang / "audio.m4a",
        job_dir / "separated" / f"final_{lang}.silent.mp4",
        job_dir / "separated" / f"final_{lang}.audio.m4a",
    ):
        if output_path.exists() and output_path.is_file():
            output_path.unlink()
    separated_dir = job_dir / "separated" / lang
    if separated_dir.exists() and separated_dir.is_dir() and not any(separated_dir.iterdir()):
        separated_dir.rmdir()


def _render_is_older_than_subtitle(metadata: JobMetadata, job_dir: Path, lang: str, subtitle_path: Path) -> bool:
    relative_render = metadata.files.renders.get(lang)
    if not relative_render:
        return False
    render_path = job_dir / relative_render
    try:
        return render_path.exists() and render_path.stat().st_mtime_ns < subtitle_path.stat().st_mtime_ns
    except OSError:
        return False


def _has_any_subtitle(metadata: JobMetadata) -> bool:
    return bool(metadata.files.edited_source_subtitle or metadata.files.source_subtitle or metadata.files.subtitles or metadata.files.edited_subtitles)


def _is_before_subtitle_generated(status: JobStatus) -> bool:
    return status in _STATUS_ORDER and _STATUS_ORDER.index(status) < _STATUS_ORDER.index(JobStatus.SUBTITLE_GENERATED)


def _is_safe_lang_code(lang: str) -> bool:
    return bool(lang) and "/" not in lang and "\\" not in lang and lang not in {".", ".."}
