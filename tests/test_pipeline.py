import json
from pathlib import Path

import pytest

from app.config import Settings
from app.jobs.pipeline import SubtitlePipeline
from app.jobs.store import JobStore
from app.models import ChunkManifest, JobStatus, RenderPreset, SubtitleRenderStyle, Transcript, TranscriptSegment


class MockSpeechProvider:
    def transcribe_chunk(self, audio_path: Path, language: str | None = None) -> dict:
        return {
            "language": language or "tr",
            "segments": [
                {"start": 0.0, "end": 1.0, "text": f"chunk {audio_path.stem}"},
            ],
            "words": [
                {"word": "chunk", "start": 0.1, "end": 0.5},
                {"word": audio_path.stem, "start": 0.5, "end": 0.9},
            ],
        }


class MockTranslationProvider:
    def __init__(self):
        self.calls = []
        self.used = {}

    def translate(self, source: Transcript, target_lang: str, translation_model: str | None = None) -> Transcript:
        self.calls.append(target_lang)
        self.used[target_lang] = [translation_model]
        return Transcript(
            job_id=source.job_id,
            source_lang=source.source_lang,
            target_lang=target_lang,
            duration=source.duration,
            segments=[
                TranscriptSegment(id=item.id, start=item.start, end=item.end, text=f"{target_lang}: {item.text}")
                for item in source.segments
            ],
        )

    def used_models_for(self, target_lang: str) -> list[str]:
        return self.used.get(target_lang, [])


class CheckpointAwareTranslationProvider:
    def __init__(self, store: JobStore, job_id: str):
        self.store = store
        self.job_id = job_id
        self.missing_ids = []
        self.progress_detail = None

    def translate_with_checkpoints(
        self,
        source: Transcript,
        target_lang: str,
        checkpoint_path: Path,
        translation_model: str | None = None,
        progress_callback=None,
    ) -> Transcript:
        partial = json.loads(checkpoint_path.read_text(encoding="utf-8"))
        existing = {segment["id"]: segment["text"] for segment in partial["segments"]}
        self.missing_ids = [segment.id for segment in source.segments if segment.id not in existing]
        if progress_callback:
            progress_callback(1, 1, translation_model, "resume detail")
            self.progress_detail = self.store.get(self.job_id).extra["progress"]["stages"]["translation"]["detail"]
        return Transcript(
            job_id=source.job_id,
            source_lang=source.source_lang,
            target_lang=target_lang,
            duration=source.duration,
            segments=[
                TranscriptSegment(
                    id=segment.id,
                    start=segment.start,
                    end=segment.end,
                    text=existing.get(segment.id, f"{target_lang}: {segment.text}"),
                )
                for segment in source.segments
            ],
        )

    def used_models_for(self, target_lang: str) -> list[str]:
        return ["qwen/qwen3-32b"]


def prepare_uploaded_job(tmp_path, source_lang="tr", target_languages=None):
    settings = Settings(jobs_dir=tmp_path, chunk_duration_seconds=240, chunk_overlap_seconds=3)
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=source_lang, target_languages=target_languages or [])
    job_dir = store.job_dir(metadata.job_id)
    video_path = job_dir / "input" / "original_video.mp4"
    video_path.write_bytes(b"fake video")
    metadata.files.video = "input/original_video.mp4"
    store.save(metadata)
    return settings, store, metadata, job_dir


def test_pipeline_writes_source_translation_and_srt(monkeypatch, tmp_path):
    settings, store, metadata, job_dir = prepare_uploaded_job(tmp_path, target_languages=["en"])

    def fake_extract_audio(input_path: Path, output_path: Path, progress_callback=None) -> None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"fake wav")
        if progress_callback:
            progress_callback(100)

    def fake_split(self, audio_path: Path, job_dir: Path, progress_callback=None):
        from app.models import Chunk, ChunkManifest

        chunks_dir = job_dir / "chunks"
        chunks_dir.mkdir(parents=True, exist_ok=True)
        chunk_path = chunks_dir / "chunk_000.wav"
        chunk_path.write_bytes(b"fake chunk")
        manifest = ChunkManifest(
            chunk_duration_seconds=240,
            overlap_seconds=3,
            total_duration_seconds=1,
            chunks=[Chunk(index=0, path="chunks/chunk_000.wav", offset_seconds=0, duration_seconds=1)],
        )
        (chunks_dir / "manifest.json").write_text(manifest.model_dump_json(), encoding="utf-8")
        if progress_callback:
            progress_callback(1, 1)
        return manifest

    monkeypatch.setattr("app.jobs.pipeline.extract_audio", fake_extract_audio)
    monkeypatch.setattr("app.jobs.pipeline.AudioSplitter.split", fake_split)

    pipeline = SubtitlePipeline(
        store,
        settings,
        speech_provider=MockSpeechProvider(),
        translation_provider=MockTranslationProvider(),
    )
    pipeline.run(metadata.job_id)

    done = store.get(metadata.job_id)
    assert done.status == "subtitle_generated"
    assert (job_dir / "transcripts" / "source.json").exists()
    assert (job_dir / "translations" / "en.json").exists()
    assert (job_dir / "subtitles" / "source.srt").read_text(encoding="utf-8").startswith("1\n")
    assert "en" in done.files.subtitles
    assert done.extra["progress"]["stages"]["subtitle"]["percent"] == 100
    assert done.extra["progress"]["stages"]["translation"]["state"] == "completed"


def test_pipeline_skips_translation_when_disabled(monkeypatch, tmp_path):
    settings, store, metadata, job_dir = prepare_uploaded_job(tmp_path, target_languages=["en"])
    metadata.translation_enabled = False
    store.save(metadata)

    def fake_extract_audio(input_path: Path, output_path: Path, progress_callback=None) -> None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"fake wav")
        if progress_callback:
            progress_callback(100)

    def fake_split(self, audio_path: Path, job_dir: Path, progress_callback=None):
        from app.models import Chunk, ChunkManifest

        chunks_dir = job_dir / "chunks"
        chunks_dir.mkdir(parents=True, exist_ok=True)
        chunk_path = chunks_dir / "chunk_000.wav"
        chunk_path.write_bytes(b"fake chunk")
        manifest = ChunkManifest(
            chunk_duration_seconds=240,
            overlap_seconds=3,
            total_duration_seconds=1,
            chunks=[Chunk(index=0, path="chunks/chunk_000.wav", offset_seconds=0, duration_seconds=1)],
        )
        (chunks_dir / "manifest.json").write_text(manifest.model_dump_json(), encoding="utf-8")
        if progress_callback:
            progress_callback(1, 1)
        return manifest

    translation_provider = MockTranslationProvider()
    monkeypatch.setattr("app.jobs.pipeline.extract_audio", fake_extract_audio)
    monkeypatch.setattr("app.jobs.pipeline.AudioSplitter.split", fake_split)

    SubtitlePipeline(
        store,
        settings,
        speech_provider=MockSpeechProvider(),
        translation_provider=translation_provider,
    ).run(metadata.job_id)

    done = store.get(metadata.job_id)
    assert done.status == "subtitle_generated"
    assert done.target_languages == ["en"]
    assert translation_provider.calls == []
    assert (job_dir / "transcripts" / "source.json").exists()
    assert (job_dir / "subtitles" / "source.srt").exists()
    assert not (job_dir / "translations" / "en.json").exists()
    assert "en" not in done.files.subtitles
    assert done.extra["progress"]["stages"]["translation"]["detail"] == "Translation disabled"


def test_pipeline_translates_target_languages_one_after_another(monkeypatch, tmp_path):
    settings, store, metadata, job_dir = prepare_uploaded_job(tmp_path, target_languages=["en", "de", "es"])

    def fake_extract_audio(input_path: Path, output_path: Path, progress_callback=None) -> None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"fake wav")

    def fake_split(self, audio_path: Path, job_dir: Path, progress_callback=None):
        from app.models import Chunk, ChunkManifest

        chunks_dir = job_dir / "chunks"
        chunks_dir.mkdir(parents=True, exist_ok=True)
        chunk_path = chunks_dir / "chunk_000.wav"
        chunk_path.write_bytes(b"fake chunk")
        manifest = ChunkManifest(
            chunk_duration_seconds=240,
            overlap_seconds=3,
            total_duration_seconds=1,
            chunks=[Chunk(index=0, path="chunks/chunk_000.wav", offset_seconds=0, duration_seconds=1)],
        )
        (chunks_dir / "manifest.json").write_text(manifest.model_dump_json(), encoding="utf-8")
        return manifest

    monkeypatch.setattr("app.jobs.pipeline.extract_audio", fake_extract_audio)
    monkeypatch.setattr("app.jobs.pipeline.AudioSplitter.split", fake_split)
    translation_provider = MockTranslationProvider()

    pipeline = SubtitlePipeline(
        store,
        settings,
        speech_provider=MockSpeechProvider(),
        translation_provider=translation_provider,
    )
    pipeline.run(metadata.job_id)

    done = store.get(metadata.job_id)
    assert translation_provider.calls == ["en", "de", "es"]
    assert sorted(done.files.translations) == ["de", "en", "es"]
    assert (job_dir / "translations" / "en.json").exists()
    assert (job_dir / "translations" / "de.json").exists()
    assert (job_dir / "translations" / "es.json").exists()


def test_pipeline_passes_selected_translation_model_and_records_usage(monkeypatch, tmp_path):
    settings, store, metadata, job_dir = prepare_uploaded_job(tmp_path, target_languages=["en"])
    metadata.translation_model = "qwen/qwen3-32b"
    store.save(metadata)

    def fake_extract_audio(input_path: Path, output_path: Path, progress_callback=None) -> None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"fake wav")

    def fake_split(self, audio_path: Path, job_dir: Path, progress_callback=None):
        from app.models import Chunk, ChunkManifest

        chunks_dir = job_dir / "chunks"
        chunks_dir.mkdir(parents=True, exist_ok=True)
        chunk_path = chunks_dir / "chunk_000.wav"
        chunk_path.write_bytes(b"fake chunk")
        return ChunkManifest(
            chunk_duration_seconds=240,
            overlap_seconds=3,
            total_duration_seconds=1,
            chunks=[Chunk(index=0, path="chunks/chunk_000.wav", offset_seconds=0, duration_seconds=1)],
        )

    monkeypatch.setattr("app.jobs.pipeline.extract_audio", fake_extract_audio)
    monkeypatch.setattr("app.jobs.pipeline.AudioSplitter.split", fake_split)
    translation_provider = MockTranslationProvider()

    SubtitlePipeline(
        store,
        settings,
        speech_provider=MockSpeechProvider(),
        translation_provider=translation_provider,
    ).run(metadata.job_id)

    done = store.get(metadata.job_id)
    assert translation_provider.used["en"] == ["qwen/qwen3-32b"]
    assert done.extra["translation_model_usage"]["en"] == ["qwen/qwen3-32b"]


def test_pipeline_resume_uses_translation_partial_and_refreshes_progress(tmp_path):
    settings, store, metadata, job_dir = prepare_uploaded_job(tmp_path, source_lang="en", target_languages=["tr"])
    audio_path = job_dir / "audio" / "audio.wav"
    audio_path.parent.mkdir(parents=True, exist_ok=True)
    audio_path.write_bytes(b"fake wav")
    manifest_path = job_dir / "chunks" / "manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        ChunkManifest(
            chunk_duration_seconds=240,
            overlap_seconds=3,
            total_duration_seconds=3,
            chunks=[],
        ).model_dump_json(),
        encoding="utf-8",
    )
    source = Transcript(
        job_id=metadata.job_id,
        source_lang="en",
        duration=3,
        segments=[
            TranscriptSegment(id=1, start=0, end=1, text="one"),
            TranscriptSegment(id=2, start=1, end=2, text="two"),
            TranscriptSegment(id=3, start=2, end=3, text="three"),
        ],
    )
    source_json = job_dir / "transcripts" / "source.json"
    source_json.parent.mkdir(parents=True, exist_ok=True)
    source_json.write_text(source.model_dump_json(indent=2), encoding="utf-8")
    partial_path = job_dir / "translations" / "tr.partial.json"
    partial_path.parent.mkdir(parents=True, exist_ok=True)
    partial_path.write_text(
        json.dumps(
            {
                "job_id": metadata.job_id,
                "source_lang": "en",
                "target_lang": "tr",
                "duration": 3,
                "provider": "groq",
                "segments": [
                    {"id": 1, "start": 0, "end": 1, "text": "tr: one"},
                    {"id": 2, "start": 1, "end": 2, "text": "tr: two"},
                ],
            }
        ),
        encoding="utf-8",
    )
    store.update_progress(
        metadata.job_id,
        "translation",
        1,
        detail="tr batch 1/103 waiting for rate limit 90s",
    )
    metadata = store.get(metadata.job_id)
    metadata.status = JobStatus.FAILED
    metadata.error = "previous rate limit"
    store.save(metadata)
    translation_provider = CheckpointAwareTranslationProvider(store, metadata.job_id)

    SubtitlePipeline(store, settings, translation_provider=translation_provider).run(metadata.job_id)

    done = store.get(metadata.job_id)
    assert done.status == JobStatus.SUBTITLE_GENERATED
    assert translation_provider.missing_ids == [3]
    assert translation_provider.progress_detail == "tr batch 1/1 resume detail"
    assert "waiting for rate limit" not in json.dumps(done.extra.get("progress", {}), ensure_ascii=False)
    assert (job_dir / "translations" / "tr.json").exists()


def test_pipeline_marks_job_failed_when_groq_transcription_fails(monkeypatch, tmp_path):
    settings, store, metadata, job_dir = prepare_uploaded_job(tmp_path)

    def fake_extract_audio(input_path: Path, output_path: Path, progress_callback=None) -> None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"fake wav")

    def fake_split(self, audio_path: Path, job_dir: Path, progress_callback=None):
        from app.models import Chunk, ChunkManifest

        chunks_dir = job_dir / "chunks"
        chunks_dir.mkdir(parents=True, exist_ok=True)
        chunk_path = chunks_dir / "chunk_000.wav"
        chunk_path.write_bytes(b"fake chunk")
        return ChunkManifest(
            chunk_duration_seconds=240,
            overlap_seconds=3,
            total_duration_seconds=1,
            chunks=[Chunk(index=0, path="chunks/chunk_000.wav", offset_seconds=0, duration_seconds=1)],
        )

    class FailingSpeechProvider:
        def transcribe_chunk(self, audio_path: Path, language: str | None = None) -> dict:
            raise RuntimeError("groq unavailable")

    monkeypatch.setattr("app.jobs.pipeline.extract_audio", fake_extract_audio)
    monkeypatch.setattr("app.jobs.pipeline.AudioSplitter.split", fake_split)

    pipeline = SubtitlePipeline(store, settings, speech_provider=FailingSpeechProvider())

    with pytest.raises(RuntimeError, match="groq unavailable"):
        pipeline.run(metadata.job_id)

    failed = store.get(metadata.job_id)
    assert failed.status == JobStatus.FAILED
    assert failed.error == "groq unavailable"
    assert failed.extra["progress"]["stages"]["transcription"]["state"] == "failed"


def test_pipeline_reuses_transcription_chunk_checkpoints(monkeypatch, tmp_path):
    settings, store, metadata, job_dir = prepare_uploaded_job(tmp_path)
    checkpoint_dir = job_dir / "chunks" / "transcripts"
    checkpoint_dir.mkdir(parents=True, exist_ok=True)
    (checkpoint_dir / "chunk_000.json").write_text(
        '{"language":"tr","segments":[{"start":0.0,"end":1.0,"text":"cached"}],"words":[]}',
        encoding="utf-8",
    )

    def fake_extract_audio(input_path: Path, output_path: Path, progress_callback=None) -> None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"fake wav")

    def fake_split(self, audio_path: Path, job_dir: Path, progress_callback=None):
        from app.models import Chunk, ChunkManifest

        chunks_dir = job_dir / "chunks"
        chunks_dir.mkdir(parents=True, exist_ok=True)
        (chunks_dir / "chunk_000.wav").write_bytes(b"cached chunk")
        (chunks_dir / "chunk_001.wav").write_bytes(b"new chunk")
        return ChunkManifest(
            chunk_duration_seconds=240,
            overlap_seconds=3,
            total_duration_seconds=2,
            chunks=[
                Chunk(index=0, path="chunks/chunk_000.wav", offset_seconds=0, duration_seconds=1),
                Chunk(index=1, path="chunks/chunk_001.wav", offset_seconds=1, duration_seconds=1),
            ],
        )

    class CountingSpeechProvider:
        def __init__(self):
            self.calls = []

        def transcribe_chunk(self, audio_path: Path, language: str | None = None, progress_callback=None) -> dict:
            self.calls.append(audio_path.name)
            return {
                "language": "tr",
                "segments": [{"start": 0.0, "end": 1.0, "text": "new"}],
                "words": [],
            }

    monkeypatch.setattr("app.jobs.pipeline.extract_audio", fake_extract_audio)
    monkeypatch.setattr("app.jobs.pipeline.AudioSplitter.split", fake_split)
    speech_provider = CountingSpeechProvider()

    SubtitlePipeline(store, settings, speech_provider=speech_provider).run(metadata.job_id)

    done = store.get(metadata.job_id)
    assert done.status == JobStatus.SUBTITLE_GENERATED
    assert speech_provider.calls == ["chunk_001.wav"]
    assert (checkpoint_dir / "chunk_001.json").exists()
    source_text = (job_dir / "transcripts" / "source.txt").read_text(encoding="utf-8")
    assert "cached" in source_text
    assert "new" in source_text


def test_render_success_records_render_output(monkeypatch, tmp_path):
    settings, store, metadata, job_dir = prepare_uploaded_job(tmp_path)
    subtitle_path = job_dir / "subtitles" / "source.srt"
    subtitle_path.write_text("1\n00:00:00,000 --> 00:00:01,000\nMerhaba\n", encoding="utf-8")
    metadata.status = JobStatus.SUBTITLE_GENERATED
    metadata.files.source_subtitle = "subtitles/source.srt"
    store.save(metadata)

    def fake_burn(
        video_path: Path,
        subtitle_path: Path,
        output_path: Path,
        render_preset=RenderPreset.SOURCE,
        progress_callback=None,
    ) -> str:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"rendered")
        if progress_callback:
            progress_callback(100)
        return "libx264"

    monkeypatch.setattr("app.jobs.pipeline.burn_in_subtitles", fake_burn)

    output = SubtitlePipeline(store, settings).render(metadata.job_id, "source")

    done = store.get(metadata.job_id)
    assert output == job_dir / "renders" / "final_source.mp4"
    assert done.status == JobStatus.RENDERED
    assert done.files.renders["source"] == "renders/final_source.mp4"
    assert done.extra["render_settings"]["source"]["preset"] == "source"
    assert done.extra["render_settings"]["source"]["encoder"] == "libx264"
    assert done.extra["render_settings"]["source"]["style"]["font_size"] == 36
    assert done.extra["render_settings"]["source"]["style"]["box_enabled"] is False
    assert done.extra["progress"]["stages"]["render"]["percent"] == 100
    assert done.extra["progress"]["stages"]["render"]["state"] == "completed"


def test_render_clears_stale_output_before_new_render(monkeypatch, tmp_path):
    settings, store, metadata, job_dir = prepare_uploaded_job(tmp_path)
    subtitle_path = job_dir / "subtitles" / "source.srt"
    subtitle_path.write_text("1\n00:00:00,000 --> 00:00:01,000\nMerhaba\n", encoding="utf-8")
    stale_path = job_dir / "renders" / "final_source.mp4"
    stale_silent_path = job_dir / "separated" / "source" / "video.mp4"
    stale_audio_path = job_dir / "separated" / "source" / "audio.m4a"
    stale_flat_silent_path = job_dir / "separated" / "final_source.silent.mp4"
    stale_flat_audio_path = job_dir / "separated" / "final_source.audio.m4a"
    stale_path.write_bytes(b"old audio render")
    stale_silent_path.parent.mkdir(parents=True, exist_ok=True)
    stale_silent_path.write_bytes(b"old silent render")
    stale_audio_path.write_bytes(b"old audio")
    stale_flat_silent_path.write_bytes(b"old flat silent render")
    stale_flat_audio_path.write_bytes(b"old flat audio")
    metadata.status = JobStatus.RENDERED
    metadata.files.source_subtitle = "subtitles/source.srt"
    metadata.files.renders["source"] = "renders/final_source.mp4"
    metadata.files.separated_videos["source"] = "separated/source/video.mp4"
    metadata.files.separated_audios["source"] = "separated/source/audio.m4a"
    store.save(metadata)

    def fake_burn(
        video_path: Path,
        subtitle_path: Path,
        output_path: Path,
        render_preset=RenderPreset.SOURCE,
        progress_callback=None,
    ) -> str:
        during_render = store.get(metadata.job_id)
        assert "source" not in during_render.files.renders
        assert not output_path.exists()
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"new silent render")
        return "libx264"

    monkeypatch.setattr("app.jobs.pipeline.burn_in_subtitles", fake_burn)

    SubtitlePipeline(store, settings).render(metadata.job_id, "source")

    done = store.get(metadata.job_id)
    assert stale_path.read_bytes() == b"new silent render"
    assert done.files.renders["source"] == "renders/final_source.mp4"
    assert "source" not in done.files.separated_videos
    assert "source" not in done.files.separated_audios
    assert not stale_silent_path.exists()
    assert not stale_audio_path.exists()
    assert not stale_flat_silent_path.exists()
    assert not stale_flat_audio_path.exists()


def test_separate_records_outputs(monkeypatch, tmp_path):
    settings, store, metadata, job_dir = prepare_uploaded_job(tmp_path)
    render_path = job_dir / "renders" / "final_source.mp4"
    render_path.write_bytes(b"rendered")
    metadata.status = JobStatus.RENDERED
    metadata.files.renders["source"] = "renders/final_source.mp4"
    store.save(metadata)
    used = {}

    def fake_separate(render_path: Path, silent_video_path: Path, audio_path: Path) -> None:
        used["render_path"] = render_path
        silent_video_path.parent.mkdir(parents=True, exist_ok=True)
        silent_video_path.write_bytes(b"silent")
        audio_path.write_bytes(b"audio")

    monkeypatch.setattr("app.jobs.pipeline.separate_rendered_media", fake_separate)

    silent_path, audio_path = SubtitlePipeline(store, settings).separate(metadata.job_id, "source")

    done = store.get(metadata.job_id)
    assert used["render_path"] == render_path
    assert silent_path == job_dir / "separated" / "source" / "video.mp4"
    assert audio_path == job_dir / "separated" / "source" / "audio.m4a"
    assert done.files.separated_videos["source"] == "separated/source/video.mp4"
    assert done.files.separated_audios["source"] == "separated/source/audio.m4a"
    assert done.extra["progress"]["stages"]["separate"]["state"] == "completed"


def test_separate_uses_active_import_source(monkeypatch, tmp_path):
    settings = Settings(jobs_dir=tmp_path)
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=[])
    job_dir = store.job_dir(metadata.job_id)
    import_path = job_dir / "edited" / "source" / "inputs" / "imports" / "import_0001.mp4"
    import_path.parent.mkdir(parents=True, exist_ok=True)
    import_path.write_bytes(b"import")
    metadata.extra["edit_imports"] = {
        "source": [{"id": "imp1", "name": "clip.mp4", "path": "edited/source/inputs/imports/import_0001.mp4", "size": 6}]
    }
    metadata.extra["active_edit_source"] = {"source": {"kind": "import", "id": "imp1"}}
    store.save(metadata)
    used = {}

    def fake_separate(render_path: Path, silent_video_path: Path, audio_path: Path) -> None:
        used["render_path"] = render_path
        silent_video_path.parent.mkdir(parents=True, exist_ok=True)
        silent_video_path.write_bytes(b"silent")
        audio_path.write_bytes(b"audio")

    monkeypatch.setattr("app.jobs.pipeline.separate_rendered_media", fake_separate)

    SubtitlePipeline(store, settings).separate(metadata.job_id, "source")

    assert used["render_path"] == import_path


def test_separate_failure_preserves_render(monkeypatch, tmp_path):
    settings, store, metadata, job_dir = prepare_uploaded_job(tmp_path)
    render_path = job_dir / "renders" / "final_source.mp4"
    render_path.write_bytes(b"rendered")
    metadata.status = JobStatus.RENDERED
    metadata.files.renders["source"] = "renders/final_source.mp4"
    store.save(metadata)

    partial_outputs = {}

    def fake_separate(render_path: Path, silent_video_path: Path, audio_path: Path) -> None:
        partial_outputs["silent_video_path"] = silent_video_path
        partial_outputs["audio_path"] = audio_path
        silent_video_path.parent.mkdir(parents=True, exist_ok=True)
        silent_video_path.write_bytes(b"partial")
        raise RuntimeError("no audio")

    monkeypatch.setattr("app.jobs.pipeline.separate_rendered_media", fake_separate)

    with pytest.raises(RuntimeError, match="no audio"):
        SubtitlePipeline(store, settings).separate(metadata.job_id, "source")

    done = store.get(metadata.job_id)
    assert done.files.renders["source"] == "renders/final_source.mp4"
    assert "source" not in done.files.separated_videos
    assert "source" not in done.files.separated_audios
    assert done.error == "no audio"
    assert done.extra["progress"]["stages"]["separate"]["state"] == "failed"
    assert not partial_outputs["silent_video_path"].exists()
    assert not partial_outputs["audio_path"].exists()


def test_replace_audio_records_edited_output_and_clears_separated(monkeypatch, tmp_path):
    settings, store, metadata, job_dir = prepare_uploaded_job(tmp_path)
    render_path = job_dir / "renders" / "final_source.mp4"
    audio_path = job_dir / "edited" / "source" / "inputs" / "audio.mp3"
    render_path.write_bytes(b"rendered")
    audio_path.parent.mkdir(parents=True, exist_ok=True)
    audio_path.write_bytes(b"audio")
    stale_silent_path = job_dir / "separated" / "source" / "video.mp4"
    stale_audio_path = job_dir / "separated" / "source" / "audio.m4a"
    stale_silent_path.parent.mkdir(parents=True, exist_ok=True)
    stale_silent_path.write_bytes(b"silent")
    stale_audio_path.write_bytes(b"audio")
    metadata.status = JobStatus.RENDERED
    metadata.files.renders["source"] = "renders/final_source.mp4"
    metadata.files.separated_videos["source"] = "separated/source/video.mp4"
    metadata.files.separated_audios["source"] = "separated/source/audio.m4a"
    store.save(metadata)
    used = {}

    def fake_replace(video_path: Path, audio_path_arg: Path, output_path: Path) -> None:
        used["video_path"] = video_path
        used["audio_path"] = audio_path_arg
        output_path.write_bytes(b"edited")

    monkeypatch.setattr("app.jobs.pipeline.replace_video_audio", fake_replace)

    output = SubtitlePipeline(store, settings).replace_audio(metadata.job_id, "source", audio_path)

    done = store.get(metadata.job_id)
    assert output == job_dir / "edited" / "source" / "final.mp4"
    assert used == {"video_path": render_path, "audio_path": audio_path}
    assert done.files.edited_videos["source"] == "edited/source/final.mp4"
    assert done.extra["edit_settings"]["source"]["operation"] == "replace_audio"
    assert "source" not in done.files.separated_videos
    assert "source" not in done.files.separated_audios
    assert not stale_silent_path.exists()
    assert not stale_audio_path.exists()


def test_transform_uses_active_edited_video_when_present(monkeypatch, tmp_path):
    settings, store, metadata, job_dir = prepare_uploaded_job(tmp_path)
    render_path = job_dir / "renders" / "final_source.mp4"
    edited_path = job_dir / "edited" / "source" / "final.mp4"
    render_path.write_bytes(b"rendered")
    edited_path.parent.mkdir(parents=True, exist_ok=True)
    edited_path.write_bytes(b"previous edit")
    metadata.status = JobStatus.RENDERED
    metadata.files.renders["source"] = "renders/final_source.mp4"
    metadata.files.edited_videos["source"] = "edited/source/final.mp4"
    store.save(metadata)
    used = {}

    def fake_transform(video_path: Path, output_path: Path, start_seconds, end_seconds, speed, allow_cpu_fallback=False) -> str:
        used["video_path"] = video_path
        used["params"] = (start_seconds, end_seconds, speed, allow_cpu_fallback)
        output_path.write_bytes(b"new edit")
        return "h264_nvenc"

    monkeypatch.setattr("app.jobs.pipeline.trim_and_speed_video", fake_transform)

    SubtitlePipeline(store, settings).transform(metadata.job_id, "source", 1, 5, 2)

    done = store.get(metadata.job_id)
    assert used["video_path"] == edited_path
    assert used["params"] == (1, 5, 2, False)
    assert edited_path.read_bytes() == b"new edit"
    assert done.extra["edit_settings"]["source"]["operation"] == "transform"
    assert done.extra["edit_settings"]["source"]["encoder"] == "h264_nvenc"


def test_transform_uses_active_import_and_then_switches_to_edited(monkeypatch, tmp_path):
    settings = Settings(jobs_dir=tmp_path)
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=[])
    job_dir = store.job_dir(metadata.job_id)
    render_path = job_dir / "renders" / "final_source.mp4"
    import_path = job_dir / "edited" / "source" / "inputs" / "imports" / "import_0001.mp4"
    render_path.parent.mkdir(parents=True, exist_ok=True)
    import_path.parent.mkdir(parents=True, exist_ok=True)
    render_path.write_bytes(b"render")
    import_path.write_bytes(b"import")
    metadata.files.renders["source"] = "renders/final_source.mp4"
    metadata.extra["edit_imports"] = {
        "source": [{"id": "imp1", "name": "clip.mp4", "path": "edited/source/inputs/imports/import_0001.mp4", "size": 6}]
    }
    metadata.extra["active_edit_source"] = {"source": {"kind": "import", "id": "imp1"}}
    store.save(metadata)
    used = {}

    def fake_transform(video_path: Path, output_path: Path, start_seconds, end_seconds, speed, allow_cpu_fallback=False) -> str:
        used["video_path"] = video_path
        output_path.write_bytes(b"edited")
        return "h264_nvenc"

    monkeypatch.setattr("app.jobs.pipeline.trim_and_speed_video", fake_transform)

    SubtitlePipeline(store, settings).transform(metadata.job_id, "source", None, None, 2)

    done = store.get(metadata.job_id)
    assert used["video_path"] == import_path
    assert done.files.edited_videos["source"] == "edited/source/final.mp4"
    assert done.extra["active_edit_source"]["source"] == {"kind": "edited"}


def test_transform_records_cpu_fallback_encoder(monkeypatch, tmp_path):
    settings, store, metadata, job_dir = prepare_uploaded_job(tmp_path)
    render_path = job_dir / "renders" / "final_source.mp4"
    render_path.write_bytes(b"rendered")
    metadata.status = JobStatus.RENDERED
    metadata.files.renders["source"] = "renders/final_source.mp4"
    store.save(metadata)
    used = {}

    def fake_transform(video_path: Path, output_path: Path, start_seconds, end_seconds, speed, allow_cpu_fallback=False) -> str:
        used["allow_cpu_fallback"] = allow_cpu_fallback
        output_path.write_bytes(b"new edit")
        return "libx264"

    monkeypatch.setattr("app.jobs.pipeline.trim_and_speed_video", fake_transform)

    SubtitlePipeline(store, settings).transform(metadata.job_id, "source", None, None, 1.5, allow_cpu_fallback=True)

    done = store.get(metadata.job_id)
    assert used["allow_cpu_fallback"] is True
    assert done.extra["edit_settings"]["source"]["operation"] == "transform"
    assert done.extra["edit_settings"]["source"]["encoder"] == "libx264"


def test_concat_skips_active_import_from_persisted_imports(monkeypatch, tmp_path):
    settings = Settings(jobs_dir=tmp_path)
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=[])
    job_dir = store.job_dir(metadata.job_id)
    first = job_dir / "edited" / "source" / "inputs" / "imports" / "first.mp4"
    second = job_dir / "edited" / "source" / "inputs" / "imports" / "second.mp4"
    first.parent.mkdir(parents=True, exist_ok=True)
    first.write_bytes(b"first")
    second.write_bytes(b"second")
    metadata.extra["edit_imports"] = {
        "source": [
            {"id": "first", "name": "first.mp4", "path": "edited/source/inputs/imports/first.mp4", "size": 5},
            {"id": "second", "name": "second.mp4", "path": "edited/source/inputs/imports/second.mp4", "size": 6},
        ]
    }
    metadata.extra["active_edit_source"] = {"source": {"kind": "import", "id": "first"}}
    store.save(metadata)
    used = {}

    def fake_concat(video_paths: list[Path], output_path: Path) -> None:
        used["video_paths"] = video_paths
        output_path.write_bytes(b"concat")

    monkeypatch.setattr("app.jobs.pipeline.concat_videos", fake_concat)

    SubtitlePipeline(store, settings).concat(metadata.job_id, "source", [])

    assert used["video_paths"] == [first, second]


def test_render_preset_is_passed_to_ffmpeg_and_recorded(monkeypatch, tmp_path):
    settings, store, metadata, job_dir = prepare_uploaded_job(tmp_path)
    subtitle_path = job_dir / "subtitles" / "source.srt"
    subtitle_path.write_text("1\n00:00:00,000 --> 00:00:01,000\nMerhaba\n", encoding="utf-8")
    metadata.status = JobStatus.SUBTITLE_GENERATED
    metadata.files.source_subtitle = "subtitles/source.srt"
    store.save(metadata)
    used = {}

    def fake_burn(
        video_path: Path,
        subtitle_path: Path,
        output_path: Path,
        render_preset=RenderPreset.SOURCE,
        progress_callback=None,
    ) -> str:
        used["preset"] = render_preset
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"rendered")
        return "h264_nvenc"

    monkeypatch.setattr("app.jobs.pipeline.burn_in_subtitles", fake_burn)

    SubtitlePipeline(store, settings).render(metadata.job_id, "source", preset=RenderPreset.HD_720P_30)

    done = store.get(metadata.job_id)
    assert used["preset"] == RenderPreset.HD_720P_30
    assert done.extra["render_settings"]["source"]["preset"] == "hd_720p_30"
    assert done.extra["render_settings"]["source"]["encoder"] == "h264_nvenc"


def test_cpu_quality_render_preset_is_recorded(monkeypatch, tmp_path):
    settings, store, metadata, job_dir = prepare_uploaded_job(tmp_path)
    subtitle_path = job_dir / "subtitles" / "source.srt"
    subtitle_path.write_text("1\n00:00:00,000 --> 00:00:01,000\nMerhaba\n", encoding="utf-8")
    metadata.status = JobStatus.SUBTITLE_GENERATED
    metadata.files.source_subtitle = "subtitles/source.srt"
    store.save(metadata)
    used = {}

    def fake_burn(
        video_path: Path,
        subtitle_path: Path,
        output_path: Path,
        render_preset=RenderPreset.SOURCE,
        progress_callback=None,
    ) -> str:
        used["preset"] = render_preset
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"rendered")
        return "libx264"

    monkeypatch.setattr("app.jobs.pipeline.burn_in_subtitles", fake_burn)

    SubtitlePipeline(store, settings).render(metadata.job_id, "source", preset=RenderPreset.CPU_QUALITY)

    done = store.get(metadata.job_id)
    assert used["preset"] == RenderPreset.CPU_QUALITY
    assert done.extra["render_settings"]["source"]["preset"] == "cpu_quality"
    assert done.extra["render_settings"]["source"]["encoder"] == "libx264"


def test_render_style_writes_transient_ass_and_records_metadata(monkeypatch, tmp_path):
    settings, store, metadata, job_dir = prepare_uploaded_job(tmp_path)
    subtitle_path = job_dir / "subtitles" / "source.srt"
    subtitle_path.write_text("1\n00:00:00,000 --> 00:00:01,000\nMerhaba\n", encoding="utf-8")
    metadata.status = JobStatus.SUBTITLE_GENERATED
    metadata.files.source_subtitle = "subtitles/source.srt"
    store.save(metadata)
    used = {}

    def fake_burn(
        video_path: Path,
        subtitle_path: Path,
        output_path: Path,
        render_preset=RenderPreset.SOURCE,
        progress_callback=None,
    ) -> str:
        used["subtitle_path"] = subtitle_path
        used["subtitle_text"] = subtitle_path.read_text(encoding="utf-8")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"rendered")
        return "h264_nvenc"

    monkeypatch.setattr("app.jobs.pipeline.get_video_dimensions_ffprobe", lambda video_path: (1080, 1920))
    monkeypatch.setattr("app.jobs.pipeline.burn_in_subtitles", fake_burn)
    style = SubtitleRenderStyle(style_preset="yellow_pop", position_x=20, position_y=35, text_color="#ffd84d")

    SubtitlePipeline(store, settings).render(metadata.job_id, "source", style=style)

    done = store.get(metadata.job_id)
    assert used["subtitle_path"] == job_dir / "renders" / "final_source.render.ass"
    assert not used["subtitle_path"].exists()
    assert "PlayResX: 608" in used["subtitle_text"]
    assert "{\\an5\\q2\\pos(122,378)}Merhaba" in used["subtitle_text"]
    assert done.extra["render_settings"]["source"]["style"]["style_preset"] == "yellow_pop"
    assert done.extra["render_settings"]["source"]["style"]["text_color"] == "#ffd84d"


def test_render_without_style_uses_default_transient_ass(monkeypatch, tmp_path):
    settings, store, metadata, job_dir = prepare_uploaded_job(tmp_path)
    subtitle_path = job_dir / "subtitles" / "source.srt"
    subtitle_path.write_text("1\n00:00:00,000 --> 00:00:01,000\nMerhaba\n", encoding="utf-8")
    metadata.status = JobStatus.SUBTITLE_GENERATED
    metadata.files.source_subtitle = "subtitles/source.srt"
    store.save(metadata)
    used = {}

    def fake_burn(
        video_path: Path,
        subtitle_path: Path,
        output_path: Path,
        render_preset=RenderPreset.SOURCE,
        progress_callback=None,
    ) -> str:
        used["subtitle_path"] = subtitle_path
        used["subtitle_text"] = subtitle_path.read_text(encoding="utf-8")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"rendered")
        return "h264_nvenc"

    monkeypatch.setattr("app.jobs.pipeline.get_video_dimensions_ffprobe", lambda video_path: (1920, 1080))
    monkeypatch.setattr("app.jobs.pipeline.burn_in_subtitles", fake_burn)

    SubtitlePipeline(store, settings).render(metadata.job_id, "source")

    done = store.get(metadata.job_id)
    assert used["subtitle_path"] == job_dir / "renders" / "final_source.render.ass"
    assert "Style: Default,Arial,36" in used["subtitle_text"]
    assert ",-1,0,0,0,100,100,0,0,1,4,2,5," in used["subtitle_text"]
    assert done.extra["render_settings"]["source"]["style"]["style_preset"] == "classic_white"
    assert done.extra["render_settings"]["source"]["style"]["font_size"] == 36


def test_render_uses_edited_subtitle_when_present(monkeypatch, tmp_path):
    settings, store, metadata, job_dir = prepare_uploaded_job(tmp_path)
    source_srt = job_dir / "subtitles" / "source.srt"
    edited_srt = job_dir / "subtitles" / "source.edited.srt"
    source_srt.write_text("1\n00:00:00,000 --> 00:00:01,000\nOriginal\n", encoding="utf-8")
    edited_srt.write_text("1\n00:00:00,000 --> 00:00:01,000\nEdited\n", encoding="utf-8")
    metadata.status = JobStatus.SUBTITLE_GENERATED
    metadata.files.source_subtitle = "subtitles/source.srt"
    metadata.files.edited_source_subtitle = "subtitles/source.edited.srt"
    store.save(metadata)
    used_paths = {}

    def fake_burn(
        video_path: Path,
        subtitle_path: Path,
        output_path: Path,
        render_preset=RenderPreset.SOURCE,
        progress_callback=None,
    ) -> str:
        used_paths["subtitle"] = subtitle_path
        used_paths["text"] = subtitle_path.read_text(encoding="utf-8")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"rendered")
        return "libx264"

    monkeypatch.setattr("app.jobs.pipeline.burn_in_subtitles", fake_burn)

    SubtitlePipeline(store, settings).render(metadata.job_id, "source")

    assert used_paths["subtitle"] == job_dir / "renders" / "final_source.render.ass"
    assert not used_paths["subtitle"].exists()
    assert "Edited" in used_paths["text"]
    assert "Original" not in used_paths["text"]


def test_render_failure_preserves_transcript_srt_and_records_error(monkeypatch, tmp_path):
    settings, store, metadata, job_dir = prepare_uploaded_job(tmp_path)
    source_json = job_dir / "transcripts" / "source.json"
    source_srt = job_dir / "subtitles" / "source.srt"
    source_json.write_text('{"segments":[]}', encoding="utf-8")
    source_srt.write_text("1\n00:00:00,000 --> 00:00:01,000\nMerhaba\n", encoding="utf-8")
    metadata.status = JobStatus.SUBTITLE_GENERATED
    metadata.files.source_transcript = "transcripts/source.json"
    metadata.files.source_subtitle = "subtitles/source.srt"
    store.save(metadata)

    def failing_burn(
        video_path: Path,
        subtitle_path: Path,
        output_path: Path,
        render_preset=RenderPreset.SOURCE,
        progress_callback=None,
    ) -> None:
        raise RuntimeError("render failed")

    monkeypatch.setattr("app.jobs.pipeline.burn_in_subtitles", failing_burn)

    with pytest.raises(RuntimeError, match="render failed"):
        SubtitlePipeline(store, settings).render(metadata.job_id, "source")

    done = store.get(metadata.job_id)
    assert done.status == JobStatus.SUBTITLE_GENERATED
    assert done.error == "render failed"
    assert source_json.exists()
    assert source_srt.exists()
    assert done.extra["progress"]["stages"]["render"]["state"] == "failed"
    assert done.extra["progress"]["stages"]["render"]["detail"] == "render failed"


def test_job_store_progress_helper_updates_metadata_atomically(tmp_path):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang="tr", target_languages=["en"])

    store.update_progress(metadata.job_id, "audio", 42.4, detail="42%")

    updated = store.get(metadata.job_id)
    progress = updated.extra["progress"]
    assert progress["current_stage"] == "audio"
    assert progress["stages"]["upload"]["state"] == "completed"
    assert progress["stages"]["audio"]["percent"] == 42
    assert progress["stages"]["audio"]["detail"] == "42%"
