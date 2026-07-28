import json
import shutil
from pathlib import Path
from uuid import uuid4

from app.audio.ffmpeg_utils import (
    burn_in_subtitles,
    concat_videos,
    extract_audio,
    get_video_dimensions_ffprobe,
    replace_video_audio,
    separate_rendered_media,
    trim_and_speed_video,
)
from app.audio.merge import merge_chunk_segments, offset_segments, offset_words
from app.audio.splitter import AudioSplitter, load_manifest
from app.config import Settings, get_settings
from app.jobs.store import JobStore
from app.models import JobMetadata, JobStatus, RenderPreset, SubtitleRenderStyle, Transcript, relative_to_job
from app.providers.groq_provider import GroqSpeechProvider, GroqTranslationProvider
from app.subtitles.ass import write_ass_from_srt
from app.subtitles.srt import transcript_to_srt


def _safe_video_dimensions(video_path: Path) -> tuple[int | None, int | None]:
    try:
        return get_video_dimensions_ffprobe(video_path)
    except Exception:
        return None, None


class SubtitlePipeline:
    def __init__(
        self,
        store: JobStore,
        settings: Settings | None = None,
        speech_provider: GroqSpeechProvider | None = None,
        translation_provider: GroqTranslationProvider | None = None,
    ):
        self.store = store
        self.settings = settings or get_settings()
        self.speech_provider = speech_provider
        self.translation_provider = translation_provider

    def run(self, job_id: str) -> None:
        try:
            self._run(job_id)
        except Exception as exc:
            self.store.fail_progress(job_id, None, str(exc))
            self.store.update_status(job_id, JobStatus.FAILED, str(exc))
            raise

    def _run(self, job_id: str) -> None:
        metadata = self.store.get(job_id)
        job_dir = self.store.job_dir(job_id)
        if metadata.files.video is None:
            raise ValueError("Job has no uploaded video file.")
        video_path = job_dir / metadata.files.video

        self.store.update_progress(job_id, "upload", 100, state="completed")
        audio_path = job_dir / "audio" / "audio.wav"
        if not audio_path.exists():
            self.store.update_status(job_id, JobStatus.AUDIO_EXTRACTING)
            self.store.update_progress(job_id, "audio", 0, detail="Extracting audio")
            extract_audio(
                video_path,
                audio_path,
                progress_callback=lambda percent: self.store.update_progress(
                    job_id,
                    "audio",
                    percent,
                    detail=f"{int(round(percent))}%",
                ),
            )
        else:
            self.store.update_progress(job_id, "audio", 100, state="completed", detail="Using existing audio")
        metadata = self.store.get(job_id)
        metadata.status = JobStatus.AUDIO_EXTRACTED
        metadata.files.audio = relative_to_job(audio_path, job_dir)
        self.store.save(metadata)
        self.store.update_progress(job_id, "audio", 100, state="completed")

        splitter = AudioSplitter(self.settings.chunk_duration_seconds, self.settings.chunk_overlap_seconds)
        manifest_path = job_dir / "chunks" / "manifest.json"
        if manifest_path.exists():
            manifest = load_manifest(manifest_path)
            self.store.update_progress(
                job_id,
                "chunk",
                100,
                state="completed",
                detail=f"{len(manifest.chunks)} chunks ready",
            )
        else:
            self.store.update_status(job_id, JobStatus.CHUNKING)
            self.store.update_progress(job_id, "chunk", 0, detail="Preparing chunks")
            manifest = splitter.split(
                audio_path,
                job_dir,
                progress_callback=lambda done, total: self.store.update_progress(
                    job_id,
                    "chunk",
                    done / total * 100,
                    detail=f"{done}/{total} chunk",
                ),
            )
        metadata = self.store.get(job_id)
        metadata.status = JobStatus.CHUNKED
        metadata.extra["chunk_manifest"] = "chunks/manifest.json"
        self.store.save(metadata)
        self.store.update_progress(job_id, "chunk", 100, state="completed", detail=f"{len(manifest.chunks)} chunk")

        total_chunks = len(manifest.chunks) or 1
        source_json = job_dir / "transcripts" / "source.json"
        source_txt = job_dir / "transcripts" / "source.txt"
        if source_json.exists():
            source = load_transcript(source_json)
            if not source_txt.exists():
                source_txt.write_text("\n".join(segment.text for segment in source.segments) + "\n", encoding="utf-8")
            self.store.update_progress(job_id, "transcription", 100, state="completed", detail="Source transcript ready")
        else:
            self.store.update_status(job_id, JobStatus.TRANSCRIBING)
            self.store.update_progress(job_id, "transcription", 0, detail=f"0/{total_chunks} chunk")
            speech_provider = self.speech_provider or GroqSpeechProvider(self.settings)
            per_chunk_segments = []
            all_words: list[dict] = []
            detected_language = metadata.source_lang
            for index, chunk in enumerate(manifest.chunks, start=1):
                chunk_checkpoint = _chunk_transcript_checkpoint(job_dir, chunk.index)
                if chunk_checkpoint.exists():
                    raw = json.loads(chunk_checkpoint.read_text(encoding="utf-8"))
                else:
                    raw = _transcribe_chunk_with_progress(
                        speech_provider,
                        job_dir / chunk.path,
                        language=metadata.source_lang,
                        progress_callback=lambda attempt, total, index=index: self.store.update_progress(
                            job_id,
                            "transcription",
                            (index - 1) / total_chunks * 100,
                            detail=f"{index}/{total_chunks} chunk attempt ({attempt}/{total})",
                        ),
                    )
                    chunk_checkpoint.parent.mkdir(parents=True, exist_ok=True)
                    chunk_checkpoint.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")
                detected_language = detected_language or raw.get("language")
                per_chunk_segments.append(offset_segments(raw.get("segments", []), chunk))
                all_words.extend(offset_words(raw.get("words", []), chunk))
                self.store.update_progress(
                    job_id,
                    "transcription",
                    index / total_chunks * 100,
                    detail=f"{index}/{total_chunks} chunk",
                )
            source = Transcript(
                job_id=job_id,
                source_lang=detected_language,
                duration=manifest.total_duration_seconds,
                provider="groq",
                segments=merge_chunk_segments(per_chunk_segments, all_words=all_words or None),
            )
            source_json.write_text(source.model_dump_json(indent=2), encoding="utf-8")
            source_txt.write_text("\n".join(segment.text for segment in source.segments) + "\n", encoding="utf-8")
        metadata = self.store.get(job_id)
        metadata.status = JobStatus.TRANSCRIBED
        metadata.source_lang = source.source_lang
        metadata.files.source_transcript = relative_to_job(source_json, job_dir)
        if source_txt.exists():
            metadata.files.source_text = relative_to_job(source_txt, job_dir)
        self.store.save(metadata)
        self.store.update_progress(job_id, "transcription", 100, state="completed")

        translations: dict[str, Transcript] = {}
        translation_detail: str | None = None
        if metadata.translation_enabled and metadata.target_languages:
            self.store.update_status(job_id, JobStatus.TRANSLATING)
            total_languages = len(metadata.target_languages)
            self.store.update_progress(job_id, "translation", 0, detail=f"0/{total_languages} languages", force=True)
            translation_provider = self.translation_provider or GroqTranslationProvider(self.settings)
            for index, lang in enumerate(metadata.target_languages, start=1):
                output = job_dir / "translations" / f"{lang}.json"
                if output.exists():
                    translated = load_transcript(output)
                    self.store.update_progress(
                        job_id,
                        "translation",
                        index / total_languages * 100,
                        detail=f"{index}/{total_languages} languages",
                    )
                else:
                    translated = _translate_with_optional_checkpoints(
                        translation_provider,
                        source,
                        lang,
                        output.with_suffix(".partial.json"),
                        metadata.translation_model,
                        progress_callback=lambda done, total, model, detail=None, index=index, lang=lang: self.store.update_progress(
                            job_id,
                            "translation",
                            ((index - 1) + (done / total)) / total_languages * 100,
                            detail=f"{lang} batch {done}/{total} {detail}" if detail else f"{lang} batch {done}/{total} ({model})",
                            force=True,
                        ),
                    )
                    output.write_text(translated.model_dump_json(indent=2), encoding="utf-8")
                translations[lang] = translated
                metadata = self.store.get(job_id)
                metadata.files.translations[lang] = relative_to_job(output, job_dir)
                used_models = _translation_used_models(translation_provider, lang, metadata.translation_model)
                model_usage = metadata.extra.setdefault("translation_model_usage", {})
                model_usage[lang] = used_models
                self.store.save(metadata)
                self.store.update_progress(
                    job_id,
                    "translation",
                    index / total_languages * 100,
                    detail=f"{index}/{total_languages} languages",
                )
        elif metadata.target_languages:
            translation_detail = "Translation disabled"
            self.store.update_progress(job_id, "translation", 100, state="completed", detail=translation_detail)
        else:
            translation_detail = "No target language"
            self.store.update_progress(job_id, "translation", 100, state="completed", detail=translation_detail)
        metadata = self.store.get(job_id)
        metadata.status = JobStatus.TRANSLATED
        self.store.save(metadata)
        self.store.update_progress(job_id, "translation", 100, state="completed", detail=translation_detail)

        self.store.update_status(job_id, JobStatus.SUBTITLE_GENERATING)
        total_srt = 1 + len(translations)
        written_srt = 0
        self.store.update_progress(job_id, "subtitle", 0, detail=f"0/{total_srt} SRT")
        source_srt = job_dir / "subtitles" / "source.srt"
        source_srt.write_text(transcript_to_srt(source), encoding="utf-8")
        written_srt += 1
        metadata = self.store.get(job_id)
        metadata.files.source_subtitle = relative_to_job(source_srt, job_dir)
        self.store.update_progress(job_id, "subtitle", written_srt / total_srt * 100, detail=f"{written_srt}/{total_srt} SRT")
        for lang, translated in translations.items():
            subtitle_path = job_dir / "subtitles" / f"{lang}.srt"
            subtitle_path.write_text(transcript_to_srt(translated), encoding="utf-8")
            metadata.files.subtitles[lang] = relative_to_job(subtitle_path, job_dir)
            written_srt += 1
            self.store.update_progress(job_id, "subtitle", written_srt / total_srt * 100, detail=f"{written_srt}/{total_srt} SRT")
        metadata.status = JobStatus.SUBTITLE_GENERATED
        self.store.save(metadata)
        self.store.update_progress(job_id, "subtitle", 100, state="completed")

    def render(
        self,
        job_id: str,
        lang: str,
        preset: RenderPreset = RenderPreset.SOURCE,
        style: SubtitleRenderStyle | None = None,
    ) -> Path:
        clear_stale_render_output(self.store, job_id, lang)
        metadata = self.store.update_status(job_id, JobStatus.RENDERING)
        self.store.update_progress(job_id, "render", 0, detail=f"{lang} render ({preset.value})")
        job_dir = self.store.job_dir(job_id)
        if metadata.files.video is None:
            raise ValueError("Job has no source video.")
        if lang == "source":
            subtitle_relative = metadata.files.edited_source_subtitle or metadata.files.source_subtitle
        else:
            subtitle_relative = metadata.files.edited_subtitles.get(lang) or metadata.files.subtitles.get(lang)
        if subtitle_relative is None:
            raise FileNotFoundError(f"Subtitle for language '{lang}' is not available.")

        output_path = job_dir / "renders" / f"final_{lang}.mp4"
        video_path = job_dir / metadata.files.video
        render_subtitle_path = job_dir / subtitle_relative
        transient_ass_path: Path | None = None
        resolved_style = style or SubtitleRenderStyle()
        try:
            transient_ass_path = output_path.with_suffix(".render.ass")
            video_width, video_height = _safe_video_dimensions(video_path)
            write_ass_from_srt(
                render_subtitle_path,
                transient_ass_path,
                resolved_style,
                video_width=video_width,
                video_height=video_height,
            )
            render_subtitle_path = transient_ass_path
            encoder = burn_in_subtitles(
                video_path,
                render_subtitle_path,
                output_path,
                render_preset=preset,
                progress_callback=lambda percent: self.store.update_progress(
                    job_id,
                    "render",
                    percent,
                    detail=f"{int(round(percent))}%",
                ),
            )
        except Exception as exc:
            self.store.update_status(job_id, JobStatus.SUBTITLE_GENERATED, str(exc))
            self.store.fail_progress(job_id, "render", str(exc))
            raise
        finally:
            if transient_ass_path is not None and transient_ass_path.exists():
                transient_ass_path.unlink()

        metadata = self.store.get(job_id)
        metadata.status = JobStatus.RENDERED
        metadata.files.renders[lang] = relative_to_job(output_path, job_dir)
        render_settings = metadata.extra.setdefault("render_settings", {})
        render_settings[lang] = {"preset": preset.value, "encoder": encoder or "libx264"}
        render_settings[lang]["style"] = resolved_style.model_dump(mode="json")
        self.store.save(metadata)
        self.store.update_progress(job_id, "render", 100, state="completed")
        return output_path

    def separate(self, job_id: str, lang: str) -> tuple[Path, Path]:
        clear_stale_separated_output(self.store, job_id, lang)
        metadata = self.store.get(job_id)
        job_dir = self.store.job_dir(job_id)
        render_path = active_edit_video_path(metadata, job_dir, lang)
        separated_dir = job_dir / "separated" / lang
        silent_video_path = separated_dir / "video.mp4"
        audio_path = separated_dir / "audio.m4a"
        self.store.update_progress(job_id, "separate", 0, detail=f"Extracting {lang} audio")
        try:
            separate_rendered_media(render_path, silent_video_path, audio_path)
        except Exception as exc:
            _remove_separated_files(silent_video_path, audio_path)
            metadata = self.store.get(job_id)
            metadata.error = str(exc)
            self.store.save(metadata)
            self.store.fail_progress(job_id, "separate", str(exc))
            raise
        metadata = self.store.get(job_id)
        metadata.files.separated_videos[lang] = relative_to_job(silent_video_path, job_dir)
        metadata.files.separated_audios[lang] = relative_to_job(audio_path, job_dir)
        self.store.save(metadata)
        self.store.update_progress(job_id, "separate", 100, state="completed")
        return silent_video_path, audio_path

    def replace_audio(self, job_id: str, lang: str, audio_path: Path) -> Path:
        return self._write_edit(
            job_id,
            lang,
            "replace_audio",
            lambda source_path, output_path: replace_video_audio(source_path, audio_path, output_path),
            {"audio": audio_path.name},
        )

    def concat(self, job_id: str, lang: str, video_paths: list[Path]) -> Path:
        metadata = self.store.get(job_id)
        job_dir = self.store.job_dir(job_id)
        imported_paths = edit_import_video_paths(metadata, job_dir, lang, exclude_active_import=True)
        return self._write_edit(
            job_id,
            lang,
            "concat",
            lambda source_path, output_path: concat_videos([source_path, *imported_paths, *video_paths], output_path),
            {"count": len(imported_paths) + len(video_paths)},
        )

    def transform(
        self,
        job_id: str,
        lang: str,
        start_seconds: float | None,
        end_seconds: float | None,
        speed: float,
        allow_cpu_fallback: bool = False,
    ) -> Path:
        return self._write_edit(
            job_id,
            lang,
            "transform",
            lambda source_path, output_path: _transform_edit_settings(
                source_path,
                output_path,
                start_seconds,
                end_seconds,
                speed,
                allow_cpu_fallback,
            ),
            {"start_seconds": start_seconds, "end_seconds": end_seconds, "speed": speed},
        )

    def reset_edit(self, job_id: str, lang: str) -> JobMetadata:
        metadata = clear_stale_edit_output(self.store, job_id, lang)
        edit_settings = metadata.extra.get("edit_settings")
        if isinstance(edit_settings, dict):
            edit_settings.pop(lang, None)
        self.store.save(metadata)
        return self.store.get(job_id)

    def _write_edit(self, job_id: str, lang: str, operation: str, writer, settings: dict) -> Path:
        metadata = self.store.get(job_id)
        job_dir = self.store.job_dir(job_id)
        source_path = active_edit_video_path(metadata, job_dir, lang)
        output_path = job_dir / "edited" / lang / "final.mp4"
        tmp_output_path = output_path.with_name("final.tmp.mp4")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        clear_stale_separated_output(self.store, job_id, lang)
        self.store.update_progress(job_id, "edit", 0, detail=f"{lang} {operation}")
        try:
            writer_settings = writer(source_path, tmp_output_path)
            tmp_output_path.replace(output_path)
        except Exception as exc:
            if tmp_output_path.exists():
                tmp_output_path.unlink()
            metadata = self.store.get(job_id)
            metadata.error = str(exc)
            self.store.save(metadata)
            self.store.fail_progress(job_id, "edit", str(exc))
            raise
        metadata = self.store.get(job_id)
        metadata.files.edited_videos[lang] = relative_to_job(output_path, job_dir)
        set_active_edit_source(metadata, lang, {"kind": "edited"})
        edit_settings = metadata.extra.setdefault("edit_settings", {})
        if isinstance(writer_settings, dict):
            settings = {**settings, **writer_settings}
        edit_settings[lang] = {"operation": operation, **settings}
        self.store.save(metadata)
        self.store.update_progress(job_id, "edit", 100, state="completed")
        return output_path


def active_edit_video_path(metadata: JobMetadata, job_dir: Path, lang: str) -> Path:
    relative_path = active_edit_video_relative_path(metadata, lang)
    path = job_dir / relative_path
    if not path.exists() or not path.is_file():
        raise FileNotFoundError(f"Rendered MP4 for language '{lang}' is not available.")
    return path


def _chunk_transcript_checkpoint(job_dir: Path, chunk_index: int) -> Path:
    return job_dir / "chunks" / "transcripts" / f"chunk_{chunk_index:03d}.json"


def _transcribe_chunk_with_progress(speech_provider, audio_path: Path, language: str | None, progress_callback):
    try:
        return speech_provider.transcribe_chunk(audio_path, language=language, progress_callback=progress_callback)
    except TypeError:
        return speech_provider.transcribe_chunk(audio_path, language=language)


def _translate_with_optional_checkpoints(
    translation_provider,
    source: Transcript,
    lang: str,
    checkpoint_path: Path,
    translation_model: str,
    progress_callback,
) -> Transcript:
    translate_with_checkpoints = getattr(translation_provider, "translate_with_checkpoints", None)
    if callable(translate_with_checkpoints):
        return translate_with_checkpoints(
            source,
            lang,
            checkpoint_path,
            translation_model=translation_model,
            progress_callback=progress_callback,
        )
    return translation_provider.translate(source, lang, translation_model=translation_model)


def active_edit_video_relative_path(metadata: JobMetadata, lang: str) -> str:
    active_source = active_edit_source(metadata, lang)
    if active_source and active_source.get("kind") == "import":
        import_id = active_source.get("id")
        for item in edit_imports(metadata, lang):
            if item.get("id") == import_id and item.get("path"):
                return str(item["path"])
        raise FileNotFoundError(f"Rendered MP4 for language '{lang}' is not available.")
    relative_path = metadata.files.edited_videos.get(lang) or metadata.files.renders.get(lang)
    if relative_path is None:
        raise FileNotFoundError(f"Rendered MP4 for language '{lang}' is not available.")
    return relative_path


def active_edit_source(metadata: JobMetadata, lang: str) -> dict | None:
    active_sources = metadata.extra.get("active_edit_source")
    if not isinstance(active_sources, dict):
        return None
    source = active_sources.get(lang)
    return source if isinstance(source, dict) else None


def set_active_edit_source(metadata: JobMetadata, lang: str, source: dict | None) -> None:
    active_sources = metadata.extra.setdefault("active_edit_source", {})
    if not isinstance(active_sources, dict):
        active_sources = {}
        metadata.extra["active_edit_source"] = active_sources
    if source is None:
        active_sources.pop(lang, None)
    else:
        active_sources[lang] = source


def edit_imports(metadata: JobMetadata, lang: str) -> list[dict]:
    imports_by_lang = metadata.extra.get("edit_imports")
    if not isinstance(imports_by_lang, dict):
        return []
    items = imports_by_lang.get(lang)
    return items if isinstance(items, list) else []


def add_edit_import(metadata: JobMetadata, job_dir: Path, lang: str, source_path: Path, name: str, size: int) -> dict:
    imports_by_lang = metadata.extra.setdefault("edit_imports", {})
    if not isinstance(imports_by_lang, dict):
        imports_by_lang = {}
        metadata.extra["edit_imports"] = imports_by_lang
    items = imports_by_lang.setdefault(lang, [])
    if not isinstance(items, list):
        items = []
        imports_by_lang[lang] = items
    item = {
        "id": uuid4().hex,
        "name": name,
        "path": relative_to_job(source_path, job_dir),
        "size": size,
    }
    items.append(item)
    set_active_edit_source(metadata, lang, {"kind": "import", "id": item["id"]})
    return item


def edit_import_video_paths(metadata: JobMetadata, job_dir: Path, lang: str, exclude_active_import: bool = False) -> list[Path]:
    active_import_id = None
    source = active_edit_source(metadata, lang)
    if exclude_active_import and source and source.get("kind") == "import":
        active_import_id = source.get("id")
    paths: list[Path] = []
    for item in edit_imports(metadata, lang):
        if active_import_id and item.get("id") == active_import_id:
            continue
        relative_path = item.get("path")
        if not relative_path:
            continue
        path = job_dir / str(relative_path)
        if path.exists() and path.is_file():
            paths.append(path)
    return paths


def clear_stale_render_output(store: JobStore, job_id: str, lang: str) -> JobMetadata:
    metadata = store.get(job_id)
    job_dir = store.job_dir(job_id)
    metadata.files.renders.pop(lang, None)
    store.save(metadata)

    output_path = job_dir / "renders" / f"final_{lang}.mp4"
    if output_path.exists() and output_path.is_file():
        output_path.unlink()
    clear_stale_edit_output(store, job_id, lang)
    clear_stale_separated_output(store, job_id, lang)
    return store.get(job_id)


def clear_stale_edit_output(store: JobStore, job_id: str, lang: str) -> JobMetadata:
    metadata = store.get(job_id)
    job_dir = store.job_dir(job_id)
    metadata.files.edited_videos.pop(lang, None)
    set_active_edit_source(metadata, lang, None)
    store.save(metadata)
    output_path = job_dir / "edited" / lang / "final.mp4"
    if output_path.exists() and output_path.is_file():
        output_path.unlink()
    clear_stale_separated_output(store, job_id, lang)
    return store.get(job_id)


def clear_stale_separated_output(store: JobStore, job_id: str, lang: str) -> JobMetadata:
    metadata = store.get(job_id)
    job_dir = store.job_dir(job_id)
    metadata.files.separated_videos.pop(lang, None)
    metadata.files.separated_audios.pop(lang, None)
    store.save(metadata)
    _remove_separated_files(
        job_dir / "separated" / lang / "video.mp4",
        job_dir / "separated" / lang / "audio.m4a",
    )
    for output_path in (
        job_dir / "separated" / f"final_{lang}.silent.mp4",
        job_dir / "separated" / f"final_{lang}.audio.m4a",
    ):
        if output_path.exists() and output_path.is_file():
            output_path.unlink()
    separated_dir = job_dir / "separated" / lang
    if separated_dir.exists() and separated_dir.is_dir():
        shutil.rmtree(separated_dir)
    return store.get(job_id)


def _remove_separated_files(silent_video_path: Path, audio_path: Path) -> None:
    for output_path in (silent_video_path, audio_path):
        if output_path.exists() and output_path.is_file():
            output_path.unlink()
    for parent in {silent_video_path.parent, audio_path.parent}:
        if parent.exists() and parent.is_dir() and not any(parent.iterdir()):
            parent.rmdir()


def _transform_edit_settings(
    source_path: Path,
    output_path: Path,
    start_seconds: float | None,
    end_seconds: float | None,
    speed: float,
    allow_cpu_fallback: bool = False,
) -> dict[str, str]:
    encoder = trim_and_speed_video(source_path, output_path, start_seconds, end_seconds, speed, allow_cpu_fallback)
    return {"encoder": encoder}


def load_transcript(path: Path) -> Transcript:
    return Transcript.model_validate(json.loads(path.read_text(encoding="utf-8")))


def _translation_used_models(
    translation_provider: GroqTranslationProvider,
    lang: str,
    selected_model: str,
) -> list[str]:
    used_models_for = getattr(translation_provider, "used_models_for", None)
    if callable(used_models_for):
        used_models = used_models_for(lang)
        if used_models:
            return used_models
    return [selected_model]
