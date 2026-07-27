from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from app.api.downloader_routes import (
    get_download_store,
    get_downloader_service,
)
from app.api.routes import get_settings, get_store
from app.config import Settings
from app.downloader.models import (
    DownloadCreateRequest,
    DownloadPreview,
    DownloadStatus,
)
from app.downloader.service import ActiveDownloadError
from app.downloader.store import DownloadStore
from app.jobs.store import JobStore
from app.main import app


def sample_preview(url="https://example.com/video"):
    return DownloadPreview(
        url=url,
        extractor="example",
        media_id="abc",
        title="Example",
        duration=30,
        thumbnail_url="https://images.example/thumb.jpg",
    )


class FakeDownloaderService:
    def __init__(self, store):
        self.store = store
        self.create_error = None
        self.run_ids = []

    def preview(self, url):
        return sample_preview(url)

    def create_download(self, request):
        if self.create_error:
            raise self.create_error
        return self.store.create(sample_preview(request.url), request)

    def run(self, download_id):
        self.run_ids.append(download_id)

    def cancel(self, download_id):
        record = self.store.get(download_id)
        record.status = DownloadStatus.CANCELLED
        self.store.save(record)
        return record

    def retry(self, download_id):
        record = self.store.get(download_id)
        record.status = DownloadStatus.CREATED
        self.store.save(record)
        return record


@pytest.fixture
def api_harness(tmp_path, monkeypatch):
    settings = Settings(
        jobs_dir=tmp_path / "jobs",
        ytdlp_path=tmp_path / "tools" / "yt-dlp",
        downloads_dir=tmp_path / "downloads",
        download_state_dir=tmp_path / "download-state",
    )
    download_store = DownloadStore(
        settings.download_state_dir,
        settings.downloads_dir,
    )
    job_store = JobStore(settings.jobs_dir)
    fake_service = FakeDownloaderService(download_store)
    pipeline_jobs = []
    monkeypatch.setattr(
        "app.api.downloader_routes.SubtitlePipeline.run",
        lambda _pipeline, job_id: pipeline_jobs.append(job_id),
    )
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_store] = lambda: job_store
    app.dependency_overrides[get_download_store] = lambda: download_store
    app.dependency_overrides[get_downloader_service] = lambda: fake_service
    try:
        yield {
            "client": TestClient(app),
            "settings": settings,
            "download_store": download_store,
            "job_store": job_store,
            "service": fake_service,
            "pipeline_jobs": pipeline_jobs,
        }
    finally:
        app.dependency_overrides.clear()


def completed_record(harness, preset):
    store = harness["download_store"]
    record = store.create(
        sample_preview(),
        DownloadCreateRequest(
            url="https://example.com/video",
            preset=preset,
        ),
    )
    suffix = ".m4a" if preset == "m4a" else ".mp4"
    output = harness["settings"].downloads_dir / f"Example [abc]{suffix}"
    output.write_bytes(b"synthetic test data")
    record.status = DownloadStatus.COMPLETED
    record.output_path = str(output)
    store.save(record)
    return record, output


def test_preview_returns_sanitized_metadata(api_harness):
    response = api_harness["client"].post(
        "/downloads/preview",
        json={"url": "https://example.com/video"},
    )
    assert response.status_code == 200
    assert response.json()["title"] == "Example"
    assert "formats" not in response.json()


def test_create_download_returns_safe_record_and_schedules_run(api_harness):
    response = api_harness["client"].post(
        "/downloads",
        json={
            "url": "https://example.com/video",
            "preset": "mp4_1080",
        },
    )
    assert response.status_code == 202
    assert "output_path" not in response.json()
    assert api_harness["service"].run_ids == [response.json()["download_id"]]


def test_second_download_returns_409(api_harness):
    api_harness["service"].create_error = ActiveDownloadError("active")
    response = api_harness["client"].post(
        "/downloads",
        json={
            "url": "https://example.com/video",
            "preset": "mp4_1080",
        },
    )
    assert response.status_code == 409


def test_history_get_cancel_and_retry_use_safe_views(api_harness):
    store = api_harness["download_store"]
    record = store.create(
        sample_preview(),
        DownloadCreateRequest(
            url="https://example.com/video",
            preset="mp4_720",
        ),
    )
    record.status = DownloadStatus.DOWNLOADING
    store.save(record)

    listed = api_harness["client"].get("/downloads")
    fetched = api_harness["client"].get(f"/downloads/{record.download_id}")
    cancelled = api_harness["client"].post(
        f"/downloads/{record.download_id}/cancel"
    )
    retried = api_harness["client"].post(
        f"/downloads/{record.download_id}/retry"
    )

    assert listed.status_code == fetched.status_code == 200
    assert listed.json()[0]["download_id"] == record.download_id
    assert "output_path" not in fetched.json()
    assert cancelled.json()["status"] == "cancelled"
    assert retried.status_code == 202
    assert retried.json()["status"] == "created"


def test_missing_download_returns_404(api_harness):
    response = api_harness["client"].get(
        "/downloads/download_0123456789abcdef0123456789abcdef"
    )
    assert response.status_code == 404


def test_m4a_cannot_create_project(api_harness):
    record, _ = completed_record(api_harness, "m4a")
    response = api_harness["client"].post(
        f"/downloads/{record.download_id}/project",
        json={"source_lang": "tr", "target_languages": ["en"]},
    )
    assert response.status_code == 409


def test_completed_mp4_is_copied_into_normal_job_and_pipeline_is_scheduled(
    api_harness,
):
    record, source = completed_record(api_harness, "best_mp4")
    response = api_harness["client"].post(
        f"/downloads/{record.download_id}/project",
        json={
            "project_name": "Imported video",
            "source_lang": "tr",
            "target_languages": ["en"],
            "translation_enabled": False,
        },
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["project_name"] == "Imported video"
    assert payload["files"]["video"].startswith("input/original_video.")
    copied = (
        api_harness["job_store"].job_dir(payload["job_id"])
        / payload["files"]["video"]
    )
    assert copied.read_bytes() == source.read_bytes()
    assert source.exists()
    assert api_harness["pipeline_jobs"] == [payload["job_id"]]


def test_project_import_rejects_unknown_translation_model(api_harness):
    record, _ = completed_record(api_harness, "best_mp4")
    response = api_harness["client"].post(
        f"/downloads/{record.download_id}/project",
        json={"translation_model": "unknown/model"},
    )
    assert response.status_code == 400
