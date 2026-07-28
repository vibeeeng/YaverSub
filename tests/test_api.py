import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from app.api.routes import get_settings, get_store
from app.config import Settings
from app.jobs.recovery import INTERRUPTED_JOB_MESSAGE, recover_active_jobs_after_restart
from app.jobs.store import JobStore
from app.main import app
from app.models import JobStatus, Transcript, TranscriptSegment


def test_health_endpoint():
    client = TestClient(app)
    response = client.get("/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert isinstance(payload["groq_configured"], bool)
    assert isinstance(payload["ffmpeg_ready"], bool)
    assert set(payload["dependencies"]) == {"ffmpeg", "ffprobe"}
    assert isinstance(payload["dependencies"]["ffmpeg"], bool)
    assert isinstance(payload["dependencies"]["ffprobe"], bool)
    assert set(payload["render_encoders"]) == {"available", "preferred"}
    assert isinstance(payload["render_encoders"]["available"], list)
    assert isinstance(payload["render_encoders"]["preferred"], str)
    assert set(payload["edit_transform_encoders"]) == {"available", "preferred", "gpu_available"}
    assert isinstance(payload["edit_transform_encoders"]["available"], list)
    assert isinstance(payload["edit_transform_encoders"]["preferred"], str)
    assert isinstance(payload["edit_transform_encoders"]["gpu_available"], bool)


@pytest.mark.parametrize(
    ("api_key", "expected"),
    [
        (None, False),
        ("", False),
        ("   ", False),
        ("gsk_test_secret", True),
    ],
)
def test_health_reports_groq_configuration_without_exposing_key(tmp_path: Path, api_key: str | None, expected: bool):
    app.dependency_overrides[get_settings] = lambda: Settings(groq_api_key=api_key, jobs_dir=tmp_path)
    try:
        response = TestClient(app).get("/health")
    finally:
        app.dependency_overrides.pop(get_settings, None)

    assert response.status_code == 200
    payload = response.json()
    assert payload["groq_configured"] is expected
    assert "gsk_test_secret" not in response.text


def test_translation_models_endpoint():
    client = TestClient(app)

    response = client.get("/translation-models")

    assert response.status_code == 200
    payload = response.json()
    assert payload["default_model"] == "qwen/qwen3-32b"
    assert "qwen/qwen3-32b" in payload["models"]
    assert payload["fallback_order"] == [
        "qwen/qwen3-32b",
        "openai/gpt-oss-20b",
        "openai/gpt-oss-120b",
        "llama-3.1-8b-instant",
        "llama-3.3-70b-versatile",
    ]
    assert payload["limits"]["qwen/qwen3-32b"]["requests_per_minute"] == 60


def test_root_serves_web_ui():
    client = TestClient(app)

    response = client.get("/")

    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "YaverSub" in response.text
    assert "Checking ffmpeg" in response.text
    assert "Subtitle Editor" in response.text
    assert 'id="saveEditor"' in response.text
    assert 'id="projectName"' in response.text
    assert 'id="sourceLanguageButton"' in response.text
    assert 'id="targetLanguagesButton"' in response.text
    assert 'id="translationModel"' in response.text
    assert 'id="sourceLang"' not in response.text
    assert 'id="targetLanguages"' not in response.text
    assert "No source language selected." in response.text
    assert "Saved projects" in response.text


def test_root_contains_montage_contract():
    response = TestClient(app).get("/")

    assert response.status_code == 200
    assert 'value="montage"' in response.text
    assert 'id="montageFiles"' in response.text
    assert 'id="montageTimeline"' in response.text
    assert 'name="montageProfile"' in response.text
    assert 'data-action="move-up"' in response.text
    assert 'data-action="move-down"' in response.text
    assert 'data.append("files", asset.file)' in response.text
    assert 'requestJson("/jobs/montage"' in response.text
    assert "/montage/retry" in response.text
    assert "uploading: false" in response.text
    assert "if (state.uploading) return;" in response.text
    assert "state.uploading = true;" in response.text
    assert "state.uploading = false;" in response.text
    assert (
        'state.uploading || (state.inputMode === "montage"'
        in response.text
    )
    assert '$("montageProfile").disabled = state.uploading;' in response.text


def test_web_ui_render_links_include_cache_buster():
    source = Path("app/static/index.html").read_text(encoding="utf-8")

    assert "function renderDownloadHref(metadata, lang, kind = \"render\")" in source
    assert 'params.set("v"' in source
    assert "renderDownloadHref(metadata, lang)" in source


def test_web_ui_video_edit_uses_preview_and_trim_range():
    source = Path("app/static/index.html").read_text(encoding="utf-8")

    assert "function parseHashRoute(hash = window.location.hash)" in source
    assert 'window.addEventListener("hashchange", applyCurrentRoute)' in source
    assert 'setEditHash(state.jobId, lang)' in source
    assert 'id="editOnlyView"' in source
    assert 'id="videoEditEntryPanel"' in source
    assert "function renderVideoEditEntryPanel(metadata)" in source
    assert "function videoEditLanguages(metadata)" in source
    assert "Edit video" in source
    assert "Ready to render" in source
    assert "Edited video available" in source
    assert "Edit in progress" in source
    assert "const editButton = rendered" not in source
    assert 'id="editPreviewVideo"' in source
    assert "width: min(100%, 760px)" in source
    assert "max-width: 920px" in source
    assert 'id="toggleTrimEdit"' in source
    assert 'id="toggleSpeedEdit"' in source
    assert "Trim / speed" not in source
    assert 'id="editTrimControls" class="edit-transform-controls" hidden' in source
    assert 'id="editSpeedControls" class="edit-transform-controls" hidden' in source
    assert 'id="editTrimStart" type="range"' in source
    assert 'id="editTrimEnd" type="range"' in source
    assert "/edit/${encodeURIComponent(lang)}/preview" in source
    assert "function editVideoVersion(metadata, lang)" in source
    assert "metadata.extra.edit_settings" in source
    assert "editPreviewHref(metadata, state.videoEditLang)" in source
    assert "function shouldContinuePolling(metadata)" in source
    assert "isEditProgressRunning(metadata)" in source
    assert "/replace-audio" in source
    assert "/concat" in source
    assert "Import" in source
    assert "function importConcatEditVideos" in source
    assert 'addEventListener("change", (event) => importConcatEditVideos' in source
    assert "function concatEditVideos()" in source
    assert "/imports" in source
    assert "function selectImportedClip(id)" in source
    assert "activeImportId(state.metadata, state.videoEditLang)" in source
    assert "files.forEach((file) => body.append(\"files\", file))" in source
    assert "moveImportedClip" in source
    assert "removeImportedClip" in source
    assert "dragstart" in source
    assert "Import a video before applying." in source
    assert "/transform" in source
    assert "/separate/${encodeURIComponent(lang)}" in source
    assert "window.confirm(confirmMessage)" in source
    assert "const trimActive = start > 0.05" in source
    assert "function applyTrimEditVideo()" in source
    assert "body: JSON.stringify({ start_seconds: start, end_seconds: end, speed: 1 })" in source
    assert "function applySpeedEditVideo()" in source
    assert "body: JSON.stringify({ start_seconds: null, end_seconds: null, speed })" in source
    assert "No trim is applied when the whole video is selected." in source
    assert "1x speed is already the current speed." in source
    assert 'id="editStartSeconds"' not in source
    assert 'id="editEndSeconds"' not in source


def test_desktop_render_links_include_cache_buster():
    source = Path("desktop/renderer/src/main.jsx").read_text(encoding="utf-8")

    assert "function renderDownloadVersion(job, lang)" in source
    assert 'url.searchParams.set("v", version)' in source
    assert '["render", "edited_video", "separated_video", "separated_audio"].includes(kind)' in source


def test_desktop_video_edit_uses_preview_and_hidden_file_inputs():
    source = Path("desktop/renderer/src/main.jsx").read_text(encoding="utf-8")
    styles = Path("desktop/renderer/src/styles.css").read_text(encoding="utf-8")

    assert "function parseHashRoute(hash = window.location.hash)" in source
    assert 'return { view: "edit", jobId, lang }' in source
    assert "setEditHash(activeJob.job_id, lang)" in source
    assert "setJobHash(activeJob?.job_id || route.jobId)" in source
    assert 'if (route.view === "edit")' in source
    assert "buildEditPreviewUrl(apiBaseUrl, activeJob.job_id, lang" in source
    assert "function editVideoVersion(job, lang)" in source
    assert "job?.extra?.edit_settings?.[lang]" in source
    assert "key={`${lang}:${editVideoVersion(activeJob, lang)}`}" in source
    assert "function shouldContinuePolling(job)" in source
    assert "isEditProgressRunning(job)" in source
    assert 'className="editPreviewVideo"' in source
    assert "width: min(100%, 760px)" in styles
    assert "max-width: 920px" in styles
    assert 'aria-label="Trim start"' in source
    assert 'aria-label="Trim end"' in source
    assert "chooseEditAudio" in source
    assert "editAudioInputRef.current?.click()" in source
    assert "replaceEditAudio(lang, event.target.files?.[0])" in source
    assert "Import" in source
    assert "function importConcatEditVideos" in source
    assert "onChange={(event) => importConcatEditVideos(Array.from(event.target.files || []))}" in source
    assert "async function concatEditVideos(lang)" in source
    assert "/imports" in source
    assert "async function selectImportedClip(lang, clip)" in source
    assert "activeImportId(activeJob, lang)" in source
    assert "files.forEach((file) => body.append(\"files\", file))" in source
    assert "moveImportedClip" in source
    assert "reorderImportedClip" in source
    assert "setImportedEditClips((current) => current.filter" in source
    assert "Import a video before applying." in source
    assert "window.confirm(confirmMessage)" in source
    assert 'editTransformMode === "trim"' in source
    assert 'editTransformMode === "speed"' in source
    assert "setEditTransformMode((current) => (current === \"trim\" ? null : \"trim\"))" in source
    assert "setEditTransformMode((current) => (current === \"speed\" ? null : \"speed\"))" in source
    assert "const trimActive = start > 0.05" in source
    assert "body: JSON.stringify({ start_seconds: start, end_seconds: end, speed: 1, allow_cpu_fallback: allowCpuFallback })" in source
    assert "body: JSON.stringify({ start_seconds: null, end_seconds: null, speed, allow_cpu_fallback: allowCpuFallback })" in source
    edit_start = source.index("function renderEditView")
    edit_end = source.index('if (route.view === "edit")', edit_start)
    edit_view = source[edit_start:edit_end]
    assert 'type="number"' not in edit_view
    assert "panelPreview" not in edit_view


def test_ui_separate_outputs_are_labeled_separately():
    web_source = Path("app/static/index.html").read_text(encoding="utf-8")
    desktop_source = Path("desktop/renderer/src/main.jsx").read_text(encoding="utf-8")

    assert "separated_video" in web_source
    assert "separated_audio" in web_source
    assert "silent video MP4" in web_source
    assert "separated audio M4A" in web_source
    assert "silent video MP4" in desktop_source
    assert "separated audio M4A" in desktop_source
    assert "/separate/${encodeURIComponent(lang)}" in web_source
    assert "/separate/${lang}" in desktop_source


def test_loopback_cors_allows_electron_dev_renderer():
    client = TestClient(app)

    response = client.options(
        "/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_loopback_cors_allows_delete_preflight():
    client = TestClient(app)

    response = client.options(
        "/jobs/job_123",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "DELETE",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "DELETE" in response.headers["access-control-allow-methods"]


def test_upload_rejects_unsupported_extension(tmp_path):
    settings = Settings(jobs_dir=tmp_path)
    store = JobStore(tmp_path)
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.post(
        "/jobs",
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )

    app.dependency_overrides.clear()
    assert response.status_code == 400


def test_upload_accepts_project_name(monkeypatch, tmp_path):
    settings = Settings(jobs_dir=tmp_path)
    store = JobStore(tmp_path)
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_store] = lambda: store
    monkeypatch.setattr("app.api.routes.SubtitlePipeline.run", lambda self, job_id: None)
    client = TestClient(app)

    response = client.post(
        "/jobs",
        data={"project_name": "Benim Video", "target_languages": "en"},
        files={"file": ("clip.mp4", b"fake video", "video/mp4")},
    )

    app.dependency_overrides.clear()
    assert response.status_code == 200
    payload = response.json()
    assert payload["project_name"] == "Benim Video"
    assert payload["project_slug"] == "benim-video"
    assert (tmp_path / "benim-video" / "metadata.json").exists()


def test_upload_records_valid_translation_model(monkeypatch, tmp_path):
    settings = Settings(jobs_dir=tmp_path)
    store = JobStore(tmp_path)
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_store] = lambda: store
    monkeypatch.setattr("app.api.routes.SubtitlePipeline.run", lambda self, job_id: None)
    client = TestClient(app)

    response = client.post(
        "/jobs",
        data={"target_languages": "en", "translation_model": "qwen/qwen3-32b"},
        files={"file": ("clip.mp4", b"fake video", "video/mp4")},
    )

    app.dependency_overrides.clear()
    assert response.status_code == 200
    assert response.json()["translation_model"] == "qwen/qwen3-32b"


def test_upload_records_translation_disabled(monkeypatch, tmp_path):
    settings = Settings(jobs_dir=tmp_path)
    store = JobStore(tmp_path)
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_store] = lambda: store
    monkeypatch.setattr("app.api.routes.SubtitlePipeline.run", lambda self, job_id: None)
    client = TestClient(app)

    response = client.post(
        "/jobs",
        data={"target_languages": "en", "translation_enabled": "false"},
        files={"file": ("clip.mp4", b"fake video", "video/mp4")},
    )

    app.dependency_overrides.clear()
    assert response.status_code == 200
    assert response.json()["translation_enabled"] is False
    assert response.json()["target_languages"] == ["en"]


def test_upload_rejects_unknown_translation_model(tmp_path):
    settings = Settings(jobs_dir=tmp_path)
    store = JobStore(tmp_path)
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.post(
        "/jobs",
        data={"translation_model": "unknown-model"},
        files={"file": ("clip.mp4", b"fake video", "video/mp4")},
    )

    app.dependency_overrides.clear()
    assert response.status_code == 400
    assert response.json()["detail"] == "Unknown translation model"


def test_list_jobs_endpoint_returns_saved_projects(tmp_path):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=[], project_name="Liste Projesi")
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.get("/jobs")

    app.dependency_overrides.clear()
    assert response.status_code == 200
    assert response.json()[0]["job_id"] == metadata.job_id
    assert response.json()[0]["project_name"] == "Liste Projesi"


def test_delete_finished_job_removes_project_folder_and_list_entry(tmp_path):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=[], project_name="Silinecek Proje")
    store.update_status(metadata.job_id, JobStatus.FAILED)
    job_dir = store.job_dir(metadata.job_id)
    (job_dir / "subtitles" / "source.srt").write_text("subtitle", encoding="utf-8")
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.delete(f"/jobs/{metadata.job_id}")
    list_response = client.get("/jobs")
    get_response = client.get(f"/jobs/{metadata.job_id}")

    app.dependency_overrides.clear()
    assert response.status_code == 204
    assert not job_dir.exists()
    assert list_response.status_code == 200
    assert list_response.json() == []
    assert get_response.status_code == 404


def test_delete_unknown_or_invalid_job_returns_404(tmp_path):
    store = JobStore(tmp_path)
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    unknown = client.delete("/jobs/job_missing")
    invalid = client.delete("/jobs/bad-id")

    app.dependency_overrides.clear()
    assert unknown.status_code == 404
    assert invalid.status_code == 404


def test_delete_active_job_returns_409_and_keeps_folder(tmp_path):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=[], project_name="Aktif Proje")
    job_dir = store.job_dir(metadata.job_id)
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.delete(f"/jobs/{metadata.job_id}")

    app.dependency_overrides.clear()
    assert response.status_code == 409
    assert job_dir.exists()


def test_resume_failed_job_queues_pipeline(monkeypatch, tmp_path):
    settings = Settings(jobs_dir=tmp_path)
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=[])
    job_dir = store.job_dir(metadata.job_id)
    video_path = job_dir / "input" / "original_video.mp4"
    video_path.write_bytes(b"fake")
    metadata.files.video = "input/original_video.mp4"
    metadata.status = JobStatus.FAILED
    metadata.error = "network timeout"
    store.save(metadata)
    captured = {}

    def fake_run(self, job_id):
        captured["job_id"] = job_id

    monkeypatch.setattr("app.api.routes.SubtitlePipeline.run", fake_run)
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.post(f"/jobs/{metadata.job_id}/resume")

    app.dependency_overrides.clear()
    assert response.status_code == 200
    assert captured == {"job_id": metadata.job_id}
    assert store.get(metadata.job_id).error is None


def test_get_stale_active_job_marks_interrupted(tmp_path):
    settings = Settings(jobs_dir=tmp_path, job_stale_seconds=1)
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=[])
    metadata.status = JobStatus.TRANSCRIBING
    metadata.updated_at = "2000-01-01T00:00:00Z"
    store.metadata_path(metadata.job_id).write_text(metadata.model_dump_json(indent=2), encoding="utf-8")
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.get(f"/jobs/{metadata.job_id}")

    app.dependency_overrides.clear()
    assert response.status_code == 200
    assert response.json()["status"] == "interrupted"
    assert response.json()["error"] == INTERRUPTED_JOB_MESSAGE


def test_startup_recovery_marks_active_jobs_interrupted_and_keeps_terminal_jobs(tmp_path):
    store = JobStore(tmp_path)
    active = store.create(source_lang=None, target_languages=[], project_name="Aktif")
    store.update_progress(active.job_id, "translation", 37, detail="waiting for rate limit")
    active = store.get(active.job_id)
    active.status = JobStatus.TRANSLATING
    store.save(active)

    subtitle_done = store.create(source_lang=None, target_languages=[], project_name="Bitti")
    subtitle_done.status = JobStatus.SUBTITLE_GENERATED
    store.save(subtitle_done)
    rendered = store.create(source_lang=None, target_languages=[], project_name="Render Bitti")
    rendered.status = JobStatus.RENDERED
    store.save(rendered)
    failed = store.create(source_lang=None, target_languages=[], project_name="Failed")
    failed.status = JobStatus.FAILED
    store.save(failed)
    interrupted = store.create(source_lang=None, target_languages=[], project_name="Interrupted")
    interrupted.status = JobStatus.INTERRUPTED
    store.save(interrupted)

    recovered = recover_active_jobs_after_restart(store)

    updated_active = store.get(active.job_id)
    progress = updated_active.extra["progress"]["stages"]["translation"]
    assert [item.job_id for item in recovered] == [active.job_id]
    assert updated_active.status == JobStatus.INTERRUPTED
    assert updated_active.error == INTERRUPTED_JOB_MESSAGE
    assert progress["state"] == "failed"
    assert progress["detail"] == INTERRUPTED_JOB_MESSAGE
    assert store.get(subtitle_done.job_id).status == JobStatus.SUBTITLE_GENERATED
    assert store.get(rendered.job_id).status == JobStatus.RENDERED
    assert store.get(failed.job_id).status == JobStatus.FAILED
    assert store.get(interrupted.job_id).status == JobStatus.INTERRUPTED


def test_restart_interrupts_montage_progress_without_pipeline_progress(
    tmp_path: Path,
):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang="tr", target_languages=[])
    metadata.status = JobStatus.MONTAGE_RENDERING
    metadata.extra["montage_progress"] = {
        "state": "running",
        "percent": 42,
        "detail": "Rendering",
        "attempt": 1,
        "encoder": "libx264",
    }
    store.save(metadata)

    [recovered] = recover_active_jobs_after_restart(store)

    assert recovered.status == JobStatus.INTERRUPTED
    assert recovered.extra["montage_progress"]["state"] == "interrupted"
    assert recovered.extra["montage_progress"]["percent"] == 42
    assert recovered.extra.get("progress") is None
    assert recovered.files.video is None


def test_job_store_delete_blocks_resolved_path_outside_jobs_dir(monkeypatch, tmp_path):
    store = JobStore(tmp_path / "jobs")
    metadata = store.create(source_lang=None, target_languages=[])
    store.update_status(metadata.job_id, JobStatus.FAILED)
    outside = tmp_path / "outside"
    outside.mkdir()
    outside_metadata = outside / "metadata.json"
    outside_metadata.write_text(store.get(metadata.job_id).model_dump_json(indent=2), encoding="utf-8")
    monkeypatch.setattr(store, "_find_metadata_path", lambda job_id: outside_metadata)

    with pytest.raises(FileNotFoundError):
        store.delete(metadata.job_id)

    assert outside.exists()


def test_download_returns_409_when_output_is_not_ready(tmp_path):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=["en"])
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.get(f"/jobs/{metadata.job_id}/download/source_srt")

    app.dependency_overrides.clear()
    assert response.status_code == 409


def test_download_returns_404_when_finished_output_is_missing(tmp_path):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=["en"])
    store.update_status(metadata.job_id, JobStatus.SUBTITLE_GENERATED)
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.get(f"/jobs/{metadata.job_id}/download/source_srt")

    app.dependency_overrides.clear()
    assert response.status_code == 404


def test_download_rejects_invalid_kind_and_missing_lang(tmp_path):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=["en"])
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    invalid = client.get(f"/jobs/{metadata.job_id}/download/nope")
    missing_lang = client.get(f"/jobs/{metadata.job_id}/download/subtitle")

    app.dependency_overrides.clear()
    assert invalid.status_code == 400
    assert missing_lang.status_code == 400


def test_render_download_disables_cache(tmp_path):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=[])
    job_dir = store.job_dir(metadata.job_id)
    render_path = job_dir / "renders" / "final_source.mp4"
    render_path.write_bytes(b"rendered")
    metadata.status = JobStatus.RENDERED
    metadata.files.renders["source"] = "renders/final_source.mp4"
    store.save(metadata)
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.get(f"/jobs/{metadata.job_id}/download/render?lang=source")

    app.dependency_overrides.clear()
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.content == b"rendered"


def test_edited_video_download_disables_cache(tmp_path):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=[])
    job_dir = store.job_dir(metadata.job_id)
    edited_path = job_dir / "edited" / "source" / "final.mp4"
    edited_path.parent.mkdir(parents=True, exist_ok=True)
    edited_path.write_bytes(b"edited")
    metadata.status = JobStatus.RENDERED
    metadata.files.edited_videos["source"] = "edited/source/final.mp4"
    store.save(metadata)
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.get(f"/jobs/{metadata.job_id}/download/edited_video?lang=source")

    app.dependency_overrides.clear()
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.content == b"edited"


def test_edit_preview_prefers_edited_video_and_disables_cache(tmp_path):
    settings = Settings(jobs_dir=tmp_path)
    store = JobStore(tmp_path)
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)
    metadata = store.create(source_lang=None, target_languages=[])
    job_dir = store.job_dir(metadata.job_id)
    render_path = job_dir / "renders" / "final_source.mp4"
    edited_path = job_dir / "edited" / "source" / "final.mp4"
    render_path.parent.mkdir(parents=True, exist_ok=True)
    edited_path.parent.mkdir(parents=True, exist_ok=True)
    render_path.write_bytes(b"render")
    edited_path.write_bytes(b"edited")
    metadata.status = JobStatus.RENDERED
    metadata.files.renders["source"] = "renders/final_source.mp4"
    metadata.files.edited_videos["source"] = "edited/source/final.mp4"
    store.save(metadata)

    response = client.get(f"/jobs/{metadata.job_id}/edit/source/preview")

    app.dependency_overrides.clear()
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.content == b"edited"


def test_edit_import_endpoint_saves_file_and_sets_active_source(tmp_path):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=[])
    metadata.status = JobStatus.RENDERED
    store.save(metadata)
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.post(
        f"/jobs/{metadata.job_id}/edit/source/imports",
        files={"file": ("clip.mp4", b"imported", "video/mp4")},
    )

    app.dependency_overrides.clear()
    assert response.status_code == 200
    done = store.get(metadata.job_id)
    imports = done.extra["edit_imports"]["source"]
    assert imports[0]["name"] == "clip.mp4"
    assert imports[0]["size"] == len(b"imported")
    assert imports[0]["path"].startswith("edited/source/inputs/imports/import_")
    assert done.extra["active_edit_source"]["source"] == {"kind": "import", "id": imports[0]["id"]}
    assert (store.job_dir(metadata.job_id) / imports[0]["path"]).read_bytes() == b"imported"


def test_edit_preview_prefers_active_import_over_edited_and_render(tmp_path):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=[])
    job_dir = store.job_dir(metadata.job_id)
    render_path = job_dir / "renders" / "final_source.mp4"
    edited_path = job_dir / "edited" / "source" / "final.mp4"
    import_path = job_dir / "edited" / "source" / "inputs" / "imports" / "import_0001.mp4"
    render_path.parent.mkdir(parents=True, exist_ok=True)
    edited_path.parent.mkdir(parents=True, exist_ok=True)
    import_path.parent.mkdir(parents=True, exist_ok=True)
    render_path.write_bytes(b"render")
    edited_path.write_bytes(b"edited")
    import_path.write_bytes(b"import")
    metadata.status = JobStatus.RENDERED
    metadata.files.renders["source"] = "renders/final_source.mp4"
    metadata.files.edited_videos["source"] = "edited/source/final.mp4"
    metadata.extra["edit_imports"] = {
        "source": [{"id": "imp1", "name": "clip.mp4", "path": "edited/source/inputs/imports/import_0001.mp4", "size": 6}]
    }
    metadata.extra["active_edit_source"] = {"source": {"kind": "import", "id": "imp1"}}
    store.save(metadata)
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.get(f"/jobs/{metadata.job_id}/edit/source/preview")

    app.dependency_overrides.clear()
    assert response.status_code == 200
    assert response.content == b"import"


def test_edit_import_endpoint_can_select_existing_import(tmp_path):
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
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.post(
        f"/jobs/{metadata.job_id}/edit/source/imports",
        data={"import_id": "second"},
    )

    app.dependency_overrides.clear()
    assert response.status_code == 200
    assert store.get(metadata.job_id).extra["active_edit_source"]["source"] == {"kind": "import", "id": "second"}


def test_edit_preview_returns_404_without_render(tmp_path):
    settings = Settings(jobs_dir=tmp_path)
    store = JobStore(tmp_path)
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)
    metadata = store.create(source_lang=None, target_languages=[])

    response = client.get(f"/jobs/{metadata.job_id}/edit/source/preview")

    app.dependency_overrides.clear()
    assert response.status_code == 404


def test_separated_downloads_disable_cache(tmp_path):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=[])
    job_dir = store.job_dir(metadata.job_id)
    silent_path = job_dir / "separated" / "source" / "video.mp4"
    audio_path = job_dir / "separated" / "source" / "audio.m4a"
    silent_path.parent.mkdir(parents=True, exist_ok=True)
    silent_path.write_bytes(b"silent")
    audio_path.write_bytes(b"audio")
    metadata.status = JobStatus.RENDERED
    metadata.files.separated_videos["source"] = "separated/source/video.mp4"
    metadata.files.separated_audios["source"] = "separated/source/audio.m4a"
    store.save(metadata)
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    silent = client.get(f"/jobs/{metadata.job_id}/download/separated_video?lang=source")
    audio = client.get(f"/jobs/{metadata.job_id}/download/separated_audio?lang=source")

    app.dependency_overrides.clear()
    assert silent.status_code == 200
    assert silent.headers["cache-control"] == "no-store"
    assert silent.content == b"silent"
    assert audio.status_code == 200
    assert audio.headers["cache-control"] == "no-store"
    assert audio.content == b"audio"


def test_job_store_updates_metadata_and_writes_atomically(tmp_path):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang="tr", target_languages=["en"])

    updated = store.update_status(metadata.job_id, JobStatus.FAILED, "provider failed")

    metadata_path = store.metadata_path(metadata.job_id)
    assert updated.status == JobStatus.FAILED
    assert store.get(metadata.job_id).error == "provider failed"
    assert metadata_path.exists()
    assert not metadata_path.with_suffix(".json.tmp").exists()


def test_job_store_concurrent_saves_keep_metadata_valid(tmp_path):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang="tr", target_languages=["en"])

    def save_error(index: int) -> None:
        item = store.get(metadata.job_id)
        item.status = JobStatus.FAILED
        item.error = f"provider failed {index}"
        store.save(item)

    with ThreadPoolExecutor(max_workers=8) as executor:
        list(executor.map(save_error, range(40)))

    metadata_path = store.metadata_path(metadata.job_id)
    payload = json.loads(metadata_path.read_text(encoding="utf-8"))
    assert payload["job_id"] == metadata.job_id
    assert payload["status"] == JobStatus.FAILED
    assert store.get(metadata.job_id).error.startswith("provider failed ")
    assert not list(metadata_path.parent.glob("metadata.json.*.tmp"))


def test_job_store_uses_slugged_project_folders(tmp_path):
    store = JobStore(tmp_path)

    metadata = store.create(source_lang="tr", target_languages=["en"], project_name="Benim Video")

    assert metadata.project_name == "Benim Video"
    assert metadata.project_slug == "benim-video"
    assert metadata.storage_dir == "benim-video"
    assert store.job_dir(metadata.job_id) == tmp_path / "benim-video"
    assert store.metadata_path(metadata.job_id) == tmp_path / "benim-video" / "metadata.json"


def test_duplicate_project_names_get_incremented_slugs(tmp_path):
    store = JobStore(tmp_path)

    first = store.create(source_lang=None, target_languages=[], project_name="Benim Video")
    second = store.create(source_lang=None, target_languages=[], project_name="Benim Video")

    assert first.project_slug == "benim-video"
    assert second.project_slug == "benim-video-2"
    assert (tmp_path / "benim-video-2" / "metadata.json").exists()


def test_old_job_id_layout_remains_readable(tmp_path):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang="tr", target_languages=["en"])
    old_dir = tmp_path / metadata.job_id
    old_dir.mkdir()
    old_payload = metadata.model_dump(exclude={"project_name", "project_slug", "storage_dir", "translation_model"})
    (old_dir / "metadata.json").write_text(json.dumps(old_payload, indent=2, default=str), encoding="utf-8")
    # Evict the path cache so _find_metadata_path rescans and finds the old layout.
    store._path_cache.pop(metadata.job_id, None)

    loaded = store.get(metadata.job_id)

    assert loaded.job_id == metadata.job_id
    assert loaded.translation_model == "qwen/qwen3-32b"
    assert store.job_dir(metadata.job_id) == old_dir


def test_job_store_list_sorts_by_updated_at_desc(tmp_path):
    store = JobStore(tmp_path)
    older = store.create(source_lang=None, target_languages=[], project_name="Older")
    newer = store.create(source_lang=None, target_languages=[], project_name="Newer")
    older.updated_at = "2026-05-04T00:00:00Z"
    newer.updated_at = "2026-05-05T00:00:00Z"
    store.metadata_path(older.job_id).write_text(older.model_dump_json(indent=2), encoding="utf-8")
    store.metadata_path(newer.job_id).write_text(newer.model_dump_json(indent=2), encoding="utf-8")

    jobs = store.list()

    assert [item.job_id for item in jobs] == [newer.job_id, older.job_id]


def test_resolve_output_blocks_path_traversal(tmp_path):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=[])
    (tmp_path / "outside.txt").write_text("outside", encoding="utf-8")

    with pytest.raises(FileNotFoundError):
        store.resolve_output(metadata.job_id, "../outside.txt")


def test_render_endpoint_accepts_empty_body_with_source_preset(monkeypatch, tmp_path):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=[])
    job_dir = store.job_dir(metadata.job_id)
    write_ready_subtitles(store, metadata, job_dir)
    (job_dir / "input").mkdir(exist_ok=True)
    (job_dir / "input" / "original_video.mp4").write_bytes(b"fake")
    metadata = store.get(metadata.job_id)
    metadata.files.video = "input/original_video.mp4"
    store.save(metadata)
    captured = {}

    def fake_render(self, job_id, lang, preset, style=None):
        captured["job_id"] = job_id
        captured["lang"] = lang
        captured["preset"] = preset.value
        captured["style"] = style

    monkeypatch.setattr("app.api.routes.SubtitlePipeline.render", fake_render)
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.post(f"/jobs/{metadata.job_id}/render/source")

    app.dependency_overrides.clear()
    assert response.status_code == 200
    assert captured == {"job_id": metadata.job_id, "lang": "source", "preset": "source", "style": None}


@pytest.mark.parametrize("preset", ["cpu_quality", "hd_720p_30", "fullhd_1080p_30"])
def test_render_endpoint_accepts_supported_presets(monkeypatch, tmp_path, preset):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=[])
    job_dir = store.job_dir(metadata.job_id)
    write_ready_subtitles(store, metadata, job_dir)
    (job_dir / "input").mkdir(exist_ok=True)
    (job_dir / "input" / "original_video.mp4").write_bytes(b"fake")
    metadata = store.get(metadata.job_id)
    metadata.files.video = "input/original_video.mp4"
    store.save(metadata)
    captured = {}

    def fake_render(self, job_id, lang, preset, style=None):
        captured["preset"] = preset.value

    monkeypatch.setattr("app.api.routes.SubtitlePipeline.render", fake_render)
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.post(f"/jobs/{metadata.job_id}/render/source", json={"preset": preset})

    app.dependency_overrides.clear()
    assert response.status_code == 200
    assert captured == {"preset": preset}


def test_render_endpoint_ignores_audio_toggle(monkeypatch, tmp_path):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=[])
    job_dir = store.job_dir(metadata.job_id)
    write_ready_subtitles(store, metadata, job_dir)
    (job_dir / "input").mkdir(exist_ok=True)
    (job_dir / "input" / "original_video.mp4").write_bytes(b"fake")
    metadata = store.get(metadata.job_id)
    metadata.files.video = "input/original_video.mp4"
    store.save(metadata)
    captured = {}

    def fake_render(self, job_id, lang, preset, style=None):
        captured["preset"] = preset.value

    monkeypatch.setattr("app.api.routes.SubtitlePipeline.render", fake_render)
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.post(f"/jobs/{metadata.job_id}/render/source", json={"include_audio": False})

    app.dependency_overrides.clear()
    assert response.status_code == 200
    assert captured == {"preset": "source"}


def test_render_endpoint_clears_stale_render_before_queueing(monkeypatch, tmp_path):
    settings = Settings(jobs_dir=tmp_path)
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=[])
    job_dir = store.job_dir(metadata.job_id)
    (job_dir / "input" / "original_video.mp4").write_bytes(b"video")
    (job_dir / "subtitles" / "source.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nMerhaba\n", encoding="utf-8")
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
    metadata.files.video = "input/original_video.mp4"
    metadata.files.source_subtitle = "subtitles/source.srt"
    metadata.files.renders["source"] = "renders/final_source.mp4"
    metadata.files.separated_videos["source"] = "separated/source/video.mp4"
    metadata.files.separated_audios["source"] = "separated/source/audio.m4a"
    store.save(metadata)
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_store] = lambda: store
    monkeypatch.setattr("app.api.routes.SubtitlePipeline.render", lambda *args, **kwargs: None)
    client = TestClient(app)

    response = client.post(f"/jobs/{metadata.job_id}/render/source", json={"include_audio": False})

    app.dependency_overrides.clear()
    assert response.status_code == 200
    assert "source" not in response.json()["files"]["renders"]
    assert "source" not in store.get(metadata.job_id).files.renders
    assert "source" not in store.get(metadata.job_id).files.separated_videos
    assert "source" not in store.get(metadata.job_id).files.separated_audios
    assert not stale_path.exists()
    assert not stale_silent_path.exists()
    assert not stale_audio_path.exists()
    assert not stale_flat_silent_path.exists()
    assert not stale_flat_audio_path.exists()


def test_render_endpoint_rejects_second_render_while_running(tmp_path):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=[])
    job_dir = store.job_dir(metadata.job_id)
    write_ready_subtitles(store, metadata, job_dir)
    (job_dir / "input").mkdir(exist_ok=True)
    (job_dir / "input" / "original_video.mp4").write_bytes(b"fake")
    metadata = store.get(metadata.job_id)
    metadata.files.video = "input/original_video.mp4"
    store.save(metadata)
    store.update_progress(metadata.job_id, "render", 25, detail="25%")
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.post(f"/jobs/{metadata.job_id}/render/source")

    app.dependency_overrides.clear()
    assert response.status_code == 409
    assert response.json()["detail"] == "Render is still running"


def test_separate_endpoint_requires_render(tmp_path):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=[])
    metadata.status = JobStatus.SUBTITLE_GENERATED
    store.save(metadata)
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.post(f"/jobs/{metadata.job_id}/separate/source")

    app.dependency_overrides.clear()
    assert response.status_code == 404


def test_separate_endpoint_returns_409_while_rendering(tmp_path):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=[])
    metadata.status = JobStatus.RENDERING
    store.save(metadata)
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.post(f"/jobs/{metadata.job_id}/separate/source")

    app.dependency_overrides.clear()
    assert response.status_code == 409


def test_separate_endpoint_queues_separation(monkeypatch, tmp_path):
    settings = Settings(jobs_dir=tmp_path)
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=[])
    job_dir = store.job_dir(metadata.job_id)
    render_path = job_dir / "renders" / "final_source.mp4"
    render_path.write_bytes(b"rendered")
    metadata.status = JobStatus.RENDERED
    metadata.files.renders["source"] = "renders/final_source.mp4"
    store.save(metadata)
    captured = {}

    def fake_separate(self, job_id, lang):
        captured["job_id"] = job_id
        captured["lang"] = lang

    monkeypatch.setattr("app.api.routes.SubtitlePipeline.separate", fake_separate)
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.post(f"/jobs/{metadata.job_id}/separate/source")

    app.dependency_overrides.clear()
    assert response.status_code == 200
    assert captured == {"job_id": metadata.job_id, "lang": "source"}


def test_separate_endpoint_accepts_active_import_source(monkeypatch, tmp_path):
    settings = Settings(jobs_dir=tmp_path)
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=[])
    job_dir = store.job_dir(metadata.job_id)
    import_path = job_dir / "edited" / "source" / "inputs" / "imports" / "import_0001.mp4"
    import_path.parent.mkdir(parents=True, exist_ok=True)
    import_path.write_bytes(b"import")
    metadata.status = JobStatus.RENDERED
    metadata.extra["edit_imports"] = {
        "source": [{"id": "imp1", "name": "clip.mp4", "path": "edited/source/inputs/imports/import_0001.mp4", "size": 6}]
    }
    metadata.extra["active_edit_source"] = {"source": {"kind": "import", "id": "imp1"}}
    store.save(metadata)
    captured = {}

    def fake_separate(self, job_id, lang):
        captured["job_id"] = job_id
        captured["lang"] = lang

    monkeypatch.setattr("app.api.routes.SubtitlePipeline.separate", fake_separate)
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.post(f"/jobs/{metadata.job_id}/separate/source")

    app.dependency_overrides.clear()
    assert response.status_code == 200
    assert captured == {"job_id": metadata.job_id, "lang": "source"}


def test_edit_transform_requires_render(tmp_path):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=[])
    metadata.status = JobStatus.SUBTITLE_GENERATED
    store.save(metadata)
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.post(f"/jobs/{metadata.job_id}/edit/source/transform", json={"speed": 1})

    app.dependency_overrides.clear()
    assert response.status_code == 404


def test_edit_transform_rejects_invalid_payload(tmp_path):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=[])
    job_dir = store.job_dir(metadata.job_id)
    render_path = job_dir / "renders" / "final_source.mp4"
    render_path.write_bytes(b"rendered")
    metadata.status = JobStatus.RENDERED
    metadata.files.renders["source"] = "renders/final_source.mp4"
    store.save(metadata)
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.post(f"/jobs/{metadata.job_id}/edit/source/transform", json={"start_seconds": 5, "end_seconds": 3, "speed": 1})

    app.dependency_overrides.clear()
    assert response.status_code == 400


def test_edit_transform_queues_and_records_metadata(monkeypatch, tmp_path):
    settings = Settings(jobs_dir=tmp_path)
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=[])
    job_dir = store.job_dir(metadata.job_id)
    render_path = job_dir / "renders" / "final_source.mp4"
    render_path.write_bytes(b"rendered")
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

    def fake_transform(self, job_id, lang, start_seconds, end_seconds, speed, allow_cpu_fallback=False):
        metadata = store.get(job_id)
        output = store.job_dir(job_id) / "edited" / lang / "final.mp4"
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(b"edited")
        metadata.files.edited_videos[lang] = "edited/source/final.mp4"
        metadata.files.separated_videos.pop(lang, None)
        metadata.files.separated_audios.pop(lang, None)
        metadata.extra.setdefault("edit_settings", {})[lang] = {
            "operation": "transform",
            "start_seconds": start_seconds,
            "end_seconds": end_seconds,
            "speed": speed,
            "allow_cpu_fallback": allow_cpu_fallback,
        }
        store.save(metadata)

    monkeypatch.setattr("app.api.routes.SubtitlePipeline.transform", fake_transform)
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.post(
        f"/jobs/{metadata.job_id}/edit/source/transform",
        json={"start_seconds": 1, "end_seconds": 3, "speed": 1.5, "allow_cpu_fallback": True},
    )

    app.dependency_overrides.clear()
    assert response.status_code == 200
    done = store.get(metadata.job_id)
    assert done.files.edited_videos["source"] == "edited/source/final.mp4"
    assert done.extra["edit_settings"]["source"]["speed"] == 1.5
    assert done.extra["edit_settings"]["source"]["allow_cpu_fallback"] is True
    assert "source" not in done.files.separated_videos
    assert "source" not in done.files.separated_audios


def test_concat_endpoint_applies_import_id_order(monkeypatch, tmp_path):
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
    captured = {}

    def fake_concat(self, job_id, lang, video_paths):
        captured["order"] = [item["id"] for item in store.get(job_id).extra["edit_imports"][lang]]

    monkeypatch.setattr("app.api.routes.SubtitlePipeline.concat", fake_concat)
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.post(
        f"/jobs/{metadata.job_id}/edit/source/concat",
        data={"import_ids": ["second", "first"]},
    )

    app.dependency_overrides.clear()
    assert response.status_code == 200
    assert captured["order"] == ["second", "first"]


def test_reset_edit_removes_active_edit(tmp_path):
    settings = Settings(jobs_dir=tmp_path)
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=[])
    job_dir = store.job_dir(metadata.job_id)
    (job_dir / "renders" / "final_source.mp4").write_bytes(b"rendered")
    edited_path = job_dir / "edited" / "source" / "final.mp4"
    edited_path.parent.mkdir(parents=True, exist_ok=True)
    edited_path.write_bytes(b"edited")
    metadata.status = JobStatus.RENDERED
    metadata.files.renders["source"] = "renders/final_source.mp4"
    metadata.files.edited_videos["source"] = "edited/source/final.mp4"
    metadata.extra["edit_settings"] = {"source": {"operation": "transform"}}
    metadata.extra["edit_imports"] = {
        "source": [{"id": "imp1", "name": "clip.mp4", "path": "edited/source/inputs/imports/import_0001.mp4", "size": 6}]
    }
    metadata.extra["active_edit_source"] = {"source": {"kind": "import", "id": "imp1"}}
    store.save(metadata)
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.delete(f"/jobs/{metadata.job_id}/edit/source")

    app.dependency_overrides.clear()
    assert response.status_code == 200
    done = store.get(metadata.job_id)
    assert "source" not in done.files.edited_videos
    assert "source" not in done.extra["edit_settings"]
    assert done.extra["edit_imports"]["source"][0]["id"] == "imp1"
    assert "source" not in done.extra["active_edit_source"]
    assert not edited_path.exists()


def test_render_endpoint_accepts_subtitle_style(monkeypatch, tmp_path):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=[])
    job_dir = store.job_dir(metadata.job_id)
    write_ready_subtitles(store, metadata, job_dir)
    (job_dir / "input").mkdir(exist_ok=True)
    (job_dir / "input" / "original_video.mp4").write_bytes(b"fake")
    metadata = store.get(metadata.job_id)
    metadata.files.video = "input/original_video.mp4"
    store.save(metadata)
    captured = {}

    def fake_render(self, job_id, lang, preset, style=None):
        captured["style"] = style.model_dump(mode="json") if style else None

    monkeypatch.setattr("app.api.routes.SubtitlePipeline.render", fake_render)
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.post(
        f"/jobs/{metadata.job_id}/render/source",
        json={
            "preset": "source",
            "style": {
                "style_preset": "yellow_pop",
                "position_x": 34,
                "position_y": 40,
                "font_size": 52,
                "text_color": "#FFD84D",
                "outline_color": "#111111",
                "box_color": "#000000",
                "box_enabled": False,
            },
        },
    )

    app.dependency_overrides.clear()
    assert response.status_code == 200
    assert captured["style"]["style_preset"] == "yellow_pop"
    assert captured["style"]["position_x"] == 34
    assert captured["style"]["text_color"] == "#ffd84d"


def test_render_endpoint_rejects_unknown_preset(tmp_path):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=[])
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.post(f"/jobs/{metadata.job_id}/render/source", json={"preset": "unknown"})

    app.dependency_overrides.clear()
    assert response.status_code == 400


def write_ready_subtitles(store, metadata, job_dir):
    source = Transcript(
        job_id=metadata.job_id,
        source_lang="tr",
        duration=2,
        segments=[
            TranscriptSegment(id=1, start=0, end=1, text="Merhaba"),
            TranscriptSegment(id=2, start=1, end=2, text="Dunya"),
        ],
    )
    target = Transcript(
        job_id=metadata.job_id,
        source_lang="tr",
        target_lang="en",
        duration=2,
        segments=[
            TranscriptSegment(id=1, start=0, end=1, text="Hello"),
            TranscriptSegment(id=2, start=1, end=2, text="World"),
        ],
    )
    source_json = job_dir / "transcripts" / "source.json"
    target_json = job_dir / "translations" / "en.json"
    source_srt = job_dir / "subtitles" / "source.srt"
    target_srt = job_dir / "subtitles" / "en.srt"
    source_json.write_text(source.model_dump_json(indent=2), encoding="utf-8")
    target_json.write_text(target.model_dump_json(indent=2), encoding="utf-8")
    source_srt.write_text(
        "1\n00:00:00,000 --> 00:00:01,000\nMerhaba\n\n"
        "2\n00:00:01,000 --> 00:00:02,000\nDunya\n",
        encoding="utf-8",
    )
    target_srt.write_text(
        "1\n00:00:00,000 --> 00:00:01,000\nHello from SRT\n\n"
        "2\n00:00:01,000 --> 00:00:02,000\nWorld from SRT\n",
        encoding="utf-8",
    )
    metadata.status = JobStatus.SUBTITLE_GENERATED
    metadata.source_lang = "tr"
    metadata.files.source_transcript = "transcripts/source.json"
    metadata.files.source_subtitle = "subtitles/source.srt"
    metadata.files.translations["en"] = "translations/en.json"
    metadata.files.subtitles["en"] = "subtitles/en.srt"
    store.save(metadata)


def test_get_source_subtitle_edit_returns_segments_when_ready(tmp_path):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=["en"])
    write_ready_subtitles(store, metadata, store.job_dir(metadata.job_id))
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.get(f"/jobs/{metadata.job_id}/subtitles/source/edit")

    app.dependency_overrides.clear()
    assert response.status_code == 200
    assert response.json()["segments"][0] == {
        "id": 1,
        "start": "00:00:00,000",
        "end": "00:00:01,000",
        "text": "Merhaba",
    }


def test_get_target_subtitle_edit_returns_segments_when_ready(tmp_path):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=["en"])
    write_ready_subtitles(store, metadata, store.job_dir(metadata.job_id))
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.get(f"/jobs/{metadata.job_id}/subtitles/en/edit")

    app.dependency_overrides.clear()
    assert response.status_code == 200
    assert response.json()["target_lang"] == "en"
    assert response.json()["segments"][1]["text"] == "World from SRT"


def test_get_subtitle_edit_prefers_edited_srt(tmp_path):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=["en"])
    job_dir = store.job_dir(metadata.job_id)
    write_ready_subtitles(store, metadata, job_dir)
    edited_srt = job_dir / "subtitles" / "en.edited.srt"
    edited_srt.write_text(
        "1\n00:00:00,200 --> 00:00:01,300\nEdited first cue\n\n"
        "2\n00:00:01,300 --> 00:00:02,000\nEdited second cue\n",
        encoding="utf-8",
    )
    metadata.files.edited_subtitles["en"] = "subtitles/en.edited.srt"
    store.save(metadata)
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.get(f"/jobs/{metadata.job_id}/subtitles/en/edit")

    app.dependency_overrides.clear()
    assert response.status_code == 200
    assert response.json()["edited"] is True
    assert response.json()["segments"][0] == {
        "id": 1,
        "start": "00:00:00,200",
        "end": "00:00:01,300",
        "text": "Edited first cue",
    }


def test_get_job_syncs_manual_target_srt_from_subtitles_dir(tmp_path):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=["tr"])
    job_dir = store.job_dir(metadata.job_id)
    (job_dir / "subtitles" / "tr.edited.srt").write_text(
        "1\n00:00:00,000 --> 00:00:01,000\nElle eklendi\n",
        encoding="utf-8",
    )
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.get(f"/jobs/{metadata.job_id}")
    editor = client.get(f"/jobs/{metadata.job_id}/subtitles/tr/edit")

    app.dependency_overrides.clear()
    assert response.status_code == 200
    assert response.json()["status"] == "subtitle_generated"
    assert response.json()["files"]["edited_subtitles"]["tr"] == "subtitles/tr.edited.srt"
    assert editor.status_code == 200
    assert editor.json()["edited"] is True
    assert editor.json()["segments"][0]["text"] == "Elle eklendi"


def test_get_jobs_syncs_manual_generated_srt_but_ignores_unknown_language(tmp_path):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=["tr"])
    job_dir = store.job_dir(metadata.job_id)
    (job_dir / "subtitles" / "tr.srt").write_text(
        "1\n00:00:00,000 --> 00:00:01,000\nTurkce\n",
        encoding="utf-8",
    )
    (job_dir / "subtitles" / "xx.edited.srt").write_text(
        "1\n00:00:00,000 --> 00:00:01,000\nUnknown\n",
        encoding="utf-8",
    )
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.get("/jobs")

    app.dependency_overrides.clear()
    assert response.status_code == 200
    files = response.json()[0]["files"]
    assert files["subtitles"] == {"tr": "subtitles/tr.srt"}
    assert files["edited_subtitles"] == {}


def test_get_job_ignores_invalid_manual_srt(tmp_path):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=["tr"])
    job_dir = store.job_dir(metadata.job_id)
    (job_dir / "subtitles" / "tr.edited.srt").write_text(
        "1\n00:00:01,000 --> 00:00:01,000\nBad timing\n",
        encoding="utf-8",
    )
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.get(f"/jobs/{metadata.job_id}")

    app.dependency_overrides.clear()
    assert response.status_code == 200
    assert response.json()["status"] == "created"
    assert response.json()["files"]["edited_subtitles"] == {}


def test_manual_edited_srt_takes_priority_and_clears_stale_render(tmp_path):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=["en"])
    job_dir = store.job_dir(metadata.job_id)
    write_ready_subtitles(store, metadata, job_dir)
    render_path = job_dir / "renders" / "final_en.mp4"
    render_path.write_bytes(b"old render")
    metadata = store.get(metadata.job_id)
    metadata.status = JobStatus.RENDERED
    metadata.files.renders["en"] = "renders/final_en.mp4"
    metadata.files.separated_videos["en"] = "separated/en/video.mp4"
    metadata.files.separated_audios["en"] = "separated/en/audio.m4a"
    store.save(metadata)
    (job_dir / "subtitles" / "en.edited.srt").write_text(
        "1\n00:00:00,000 --> 00:00:01,000\nManual edited\n",
        encoding="utf-8",
    )
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.get(f"/jobs/{metadata.job_id}")
    editor = client.get(f"/jobs/{metadata.job_id}/subtitles/en/edit")

    app.dependency_overrides.clear()
    assert response.status_code == 200
    assert response.json()["files"]["edited_subtitles"]["en"] == "subtitles/en.edited.srt"
    assert response.json()["files"]["renders"] == {}
    assert response.json()["files"]["separated_videos"] == {}
    assert response.json()["files"]["separated_audios"] == {}
    assert not render_path.exists()
    assert editor.json()["segments"][0]["text"] == "Manual edited"


def test_upload_target_srt_adopts_edited_subtitle(tmp_path):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang="tr", target_languages=["en"])
    job_dir = store.job_dir(metadata.job_id)
    source_srt = job_dir / "subtitles" / "source.srt"
    source_srt.write_text("1\n00:00:00,000 --> 00:00:01,000\nMerhaba\n", encoding="utf-8")
    metadata.status = JobStatus.SUBTITLE_GENERATED
    metadata.files.source_subtitle = "subtitles/source.srt"
    store.save(metadata)
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.post(
        f"/jobs/{metadata.job_id}/subtitles/en/upload",
        files={"file": ("translated.srt", b"1\n00:00:00,000 --> 00:00:01,000\nHello\n", "application/x-subrip")},
    )
    editor = client.get(f"/jobs/{metadata.job_id}/subtitles/en/edit")

    app.dependency_overrides.clear()
    assert response.status_code == 200
    assert response.json()["files"]["edited_subtitles"]["en"] == "subtitles/en.edited.srt"
    assert editor.status_code == 200
    assert editor.json()["segments"][0]["text"] == "Hello"


def test_upload_srt_rejects_unknown_language_or_bad_extension(tmp_path):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang="tr", target_languages=["en"])
    job_dir = store.job_dir(metadata.job_id)
    (job_dir / "subtitles" / "source.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nMerhaba\n", encoding="utf-8")
    metadata.status = JobStatus.SUBTITLE_GENERATED
    metadata.files.source_subtitle = "subtitles/source.srt"
    store.save(metadata)
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    unknown = client.post(
        f"/jobs/{metadata.job_id}/subtitles/de/upload",
        files={"file": ("translated.srt", b"1\n00:00:00,000 --> 00:00:01,000\nHallo\n", "application/x-subrip")},
    )
    bad_extension = client.post(
        f"/jobs/{metadata.job_id}/subtitles/en/upload",
        files={"file": ("translated.txt", b"1\n00:00:00,000 --> 00:00:01,000\nHello\n", "text/plain")},
    )

    app.dependency_overrides.clear()
    assert unknown.status_code == 404
    assert bad_extension.status_code == 400


def test_upload_srt_clears_stale_render(tmp_path):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang="tr", target_languages=["en"])
    job_dir = store.job_dir(metadata.job_id)
    write_ready_subtitles(store, metadata, job_dir)
    render_path = job_dir / "renders" / "final_en.mp4"
    render_path.write_bytes(b"old render")
    metadata = store.get(metadata.job_id)
    metadata.status = JobStatus.RENDERED
    metadata.files.renders["en"] = "renders/final_en.mp4"
    store.save(metadata)
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.post(
        f"/jobs/{metadata.job_id}/subtitles/en/upload",
        files={"file": ("translated.srt", b"1\n00:00:00,000 --> 00:00:01,000\nNew manual\n", "application/x-subrip")},
    )

    app.dependency_overrides.clear()
    assert response.status_code == 200
    assert response.json()["status"] == "subtitle_generated"
    assert response.json()["files"]["renders"] == {}
    assert not render_path.exists()


def test_existing_manual_srt_change_clears_stale_render(tmp_path):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=["en"])
    job_dir = store.job_dir(metadata.job_id)
    write_ready_subtitles(store, metadata, job_dir)
    edited_srt = job_dir / "subtitles" / "en.edited.srt"
    edited_srt.write_text(
        "1\n00:00:00,000 --> 00:00:01,000\nFirst version\n",
        encoding="utf-8",
    )
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)
    assert client.get(f"/jobs/{metadata.job_id}").status_code == 200

    render_path = job_dir / "renders" / "final_en.mp4"
    render_path.write_bytes(b"old render")
    metadata = store.get(metadata.job_id)
    metadata.status = JobStatus.RENDERED
    metadata.files.renders["en"] = "renders/final_en.mp4"
    store.save(metadata)
    edited_srt.write_text(
        "1\n00:00:00,000 --> 00:00:01,000\nSecond version\n",
        encoding="utf-8",
    )
    render_ns = render_path.stat().st_mtime_ns
    os.utime(edited_srt, ns=(render_ns + 1_000_000, render_ns + 1_000_000))

    response = client.get(f"/jobs/{metadata.job_id}")

    app.dependency_overrides.clear()
    assert response.status_code == 200
    assert response.json()["files"]["renders"] == {}
    assert not render_path.exists()


def test_put_subtitle_edit_writes_json_and_srt(tmp_path):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=["en"])
    job_dir = store.job_dir(metadata.job_id)
    write_ready_subtitles(store, metadata, job_dir)
    metadata.status = JobStatus.RENDERED
    metadata.files.renders["en"] = "renders/final_en.mp4"
    metadata.files.separated_videos["en"] = "separated/en/video.mp4"
    metadata.files.separated_audios["en"] = "separated/en/audio.m4a"
    store.save(metadata)
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.put(
        f"/jobs/{metadata.job_id}/subtitles/en/edit",
        json={
            "segments": [
                {"id": 1, "start": "00:00:00,100", "end": "00:00:01,200", "text": "Hello\nedited"},
                {"id": 2, "start": "00:00:01,200", "end": "00:00:02,000", "text": "World edited"},
            ]
        },
    )

    app.dependency_overrides.clear()
    done = store.get(metadata.job_id)
    assert response.status_code == 200
    assert done.files.edited_translations["en"] == "edits/en.json"
    assert done.files.edited_subtitles["en"] == "subtitles/en.edited.srt"
    assert done.status == JobStatus.SUBTITLE_GENERATED
    assert "en" not in done.files.renders
    assert "en" not in done.files.separated_videos
    assert "en" not in done.files.separated_audios
    edited_json = (job_dir / "edits" / "en.json").read_text(encoding="utf-8")
    edited_srt = (job_dir / "subtitles" / "en.edited.srt").read_text(encoding="utf-8")
    assert "Hello edited" in edited_json
    assert "Hello\nedited" not in edited_srt
    assert "00:00:00,100 --> 00:00:01,200\nHello edited" in edited_srt


@pytest.mark.parametrize(
    "segments",
    [
        [{"id": 1, "start": "00:00:00,000", "end": "00:00:01,000", "text": "Only one"}],
        [
            {"id": 1, "start": "00:00:00,000", "end": "00:00:01,000", "text": "A"},
            {"id": 1, "start": "00:00:01,000", "end": "00:00:02,000", "text": "B"},
        ],
        [
            {"id": 1, "start": "00:00:00,000", "end": "00:00:01,000", "text": "A"},
            {"id": 3, "start": "00:00:01,000", "end": "00:00:02,000", "text": "B"},
        ],
    ],
)
def test_put_subtitle_edit_rejects_missing_extra_or_duplicate_ids(tmp_path, segments):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=["en"])
    write_ready_subtitles(store, metadata, store.job_dir(metadata.job_id))
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.put(f"/jobs/{metadata.job_id}/subtitles/source/edit", json={"segments": segments})

    app.dependency_overrides.clear()
    assert response.status_code == 400


@pytest.mark.parametrize(
    "segment",
    [
        {"id": 1, "start": "bad", "end": "00:00:01,000", "text": "A"},
        {"id": 1, "start": "00:00:01,000", "end": "00:00:01,000", "text": "A"},
        {"id": 1, "start": "00:00:02,000", "end": "00:00:01,000", "text": "A"},
    ],
)
def test_put_subtitle_edit_rejects_invalid_times(tmp_path, segment):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=["en"])
    write_ready_subtitles(store, metadata, store.job_dir(metadata.job_id))
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.put(
        f"/jobs/{metadata.job_id}/subtitles/source/edit",
        json={"segments": [segment, {"id": 2, "start": "00:00:01,000", "end": "00:00:02,000", "text": "B"}]},
    )

    app.dependency_overrides.clear()
    assert response.status_code == 400


def test_subtitle_edit_returns_409_before_subtitle_generation(tmp_path):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=["en"])
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    response = client.get(f"/jobs/{metadata.job_id}/subtitles/source/edit")

    app.dependency_overrides.clear()
    assert response.status_code == 409


def test_download_prefers_edited_outputs_after_save(tmp_path):
    store = JobStore(tmp_path)
    metadata = store.create(source_lang=None, target_languages=["en"])
    job_dir = store.job_dir(metadata.job_id)
    write_ready_subtitles(store, metadata, job_dir)
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    client.put(
        f"/jobs/{metadata.job_id}/subtitles/source/edit",
        json={
            "segments": [
                {"id": 1, "start": "00:00:00,000", "end": "00:00:01,000", "text": "Edited source"},
                {"id": 2, "start": "00:00:01,000", "end": "00:00:02,000", "text": "Dunya"},
            ]
        },
    )
    srt = client.get(f"/jobs/{metadata.job_id}/download/source_srt")
    source_json = client.get(f"/jobs/{metadata.job_id}/download/source_json")

    app.dependency_overrides.clear()
    assert "Edited source" in srt.text
    assert "Edited source" in source_json.text
