import json
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from app.api.routes import get_settings, get_store
from app.config import Settings
from app.jobs.store import JobStore
from app.main import app
from app.models import JobStatus
from app.montage.models import MediaProbe, MontageManifest
from app.montage.probe import MontageValidationError


@pytest.fixture
def client(tmp_path):
    settings = Settings(jobs_dir=tmp_path, min_free_disk_mb=0)
    store = JobStore(tmp_path)
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_store] = lambda: store
    test_client = TestClient(app)
    test_client.settings = settings
    test_client.store = store
    try:
        yield test_client
    finally:
        app.dependency_overrides.pop(get_settings, None)
        app.dependency_overrides.pop(get_store, None)


def fake_probe(path):
    return MediaProbe(
        duration_ms=3000,
        video_codec="h264",
        width=640,
        height=360,
        has_audio=True,
        audio_codec="aac",
        audio_sample_rate=48000,
        audio_channels=2,
        audio_channel_layout="stereo",
    )


def montage_form():
    timeline = {
        "version": 1,
        "output_profile": "landscape_1080p30",
        "background": "#000000",
        "assets": [
            {"id": "a", "file_index": 0, "original_name": "one.mp4"},
            {"id": "b", "file_index": 1, "original_name": "two.mov"},
        ],
        "clips": [
            {"id": "c1", "asset_id": "b", "in_ms": 0, "out_ms": 500},
            {"id": "c2", "asset_id": "a", "in_ms": 100, "out_ms": 800},
        ],
    }
    return {
        "timeline": json.dumps(timeline),
        "project_name": "Montage test",
        "source_lang": "tr",
        "target_languages": "en,de",
        "translation_enabled": "true",
        "translation_model": "qwen/qwen3-32b",
    }


def montage_files():
    return [
        ("files", ("one.mp4", b"first", "video/mp4")),
        ("files", ("two.mov", b"second", "video/quicktime")),
    ]


def test_create_montage_copies_assets_once_and_queues_service(
    client, monkeypatch
):
    queued = []
    monkeypatch.setattr("app.api.montage_routes.probe_media", fake_probe)
    monkeypatch.setattr(
        "app.api.montage_routes.MontageService.run",
        lambda self, job_id: queued.append(job_id),
    )

    response = client.post(
        "/jobs/montage", data=montage_form(), files=montage_files()
    )

    assert response.status_code == 200
    metadata = response.json()
    assert metadata["files"]["video"] is None
    assert metadata["files"]["montage_manifest"] == "montage/timeline.json"
    assert metadata["extra"]["montage_progress"]["state"] == "pending"
    assert queued == [metadata["job_id"]]
    job_dir = client.store.job_dir(metadata["job_id"])
    copied = sorted((job_dir / "input" / "montage_sources").iterdir())
    assert [path.name for path in copied] == [
        "asset_0001.mp4",
        "asset_0002.mov",
    ]
    assert [path.read_bytes() for path in copied] == [b"first", b"second"]
    assert all(
        not Path(value).is_absolute()
        for value in metadata["extra"]["montage_assets"].values()
    )


def test_create_rejects_file_mapping_mismatch_without_queueing(client):
    data = montage_form()
    timeline = json.loads(data["timeline"])
    timeline["assets"][1]["file_index"] = 2
    data["timeline"] = json.dumps(timeline)

    response = client.post(
        "/jobs/montage", data=data, files=montage_files()
    )

    assert response.status_code == 400
    assert "file_index" in response.json()["detail"]
    assert client.store.list() == []


@pytest.mark.parametrize(
    "timeline",
    [
        "{",
        json.dumps(
            {
                **json.loads(montage_form()["timeline"]),
                "version": 2,
            }
        ),
    ],
)
def test_create_rejects_malformed_or_unsupported_manifest(client, timeline):
    data = montage_form()
    data["timeline"] = timeline

    response = client.post(
        "/jobs/montage", data=data, files=montage_files()
    )

    assert response.status_code == 400


def test_create_rejects_unsupported_extension(client):
    response = client.post(
        "/jobs/montage",
        data=montage_form(),
        files=[
            ("files", ("one.txt", b"first", "text/plain")),
            ("files", ("two.mov", b"second", "video/quicktime")),
        ],
    )

    assert response.status_code == 400
    assert "extension" in response.json()["detail"]


def test_create_rejects_more_than_twenty_files(client):
    data = montage_form()
    timeline = json.loads(data["timeline"])
    timeline["assets"] = [
        {"id": f"a{index}", "file_index": index, "original_name": "x.mp4"}
        for index in range(21)
    ]
    timeline["clips"] = [
        {"id": "clip", "asset_id": "a0", "in_ms": 0, "out_ms": 100}
    ]
    data["timeline"] = json.dumps(timeline)
    files = [
        ("files", (f"{index}.mp4", b"x", "video/mp4"))
        for index in range(21)
    ]

    response = client.post("/jobs/montage", data=data, files=files)

    assert response.status_code == 400


@pytest.mark.parametrize(
    ("setting", "expected_detail"),
    [
        ("max_upload_mb", "MAX_UPLOAD_MB"),
        ("max_montage_total_upload_mb", "MAX_MONTAGE_TOTAL_UPLOAD_MB"),
    ],
)
def test_create_enforces_per_file_and_total_upload_limits(
    client, monkeypatch, setting, expected_detail
):
    setattr(client.settings, setting, 0)
    monkeypatch.setattr("app.api.montage_routes.probe_media", fake_probe)

    response = client.post(
        "/jobs/montage", data=montage_form(), files=montage_files()
    )

    assert response.status_code == 413
    assert expected_detail in response.json()["detail"]
    assert client.store.list()[0].status == JobStatus.FAILED


def test_create_returns_507_when_disk_guard_fails(client, monkeypatch):
    client.settings.min_free_disk_mb = 1
    monkeypatch.setattr(
        "app.api.montage_routes.shutil.disk_usage",
        lambda path: SimpleNamespace(free=0),
    )

    response = client.post(
        "/jobs/montage", data=montage_form(), files=montage_files()
    )

    assert response.status_code == 507
    assert client.store.list()[0].status == JobStatus.FAILED


@pytest.mark.parametrize("failure_kind", ["probe", "bounds"])
def test_create_probe_or_cut_bound_failure_marks_job_failed(
    client, monkeypatch, failure_kind
):
    if failure_kind == "probe":
        monkeypatch.setattr(
            "app.api.montage_routes.probe_media",
            lambda path: (_ for _ in ()).throw(
                MontageValidationError("HDR sources are not supported.")
            ),
        )
    else:
        monkeypatch.setattr(
            "app.api.montage_routes.probe_media",
            lambda path: MediaProbe(
                duration_ms=100,
                video_codec="h264",
                width=640,
                height=360,
            ),
        )

    response = client.post(
        "/jobs/montage", data=montage_form(), files=montage_files()
    )

    assert response.status_code == 400
    metadata = client.store.list()[0]
    assert metadata.status == JobStatus.FAILED
    assert metadata.extra["montage_progress"]["state"] == "failed"


def test_create_manifest_write_failure_marks_job_failed(
    client, monkeypatch
):
    original_write_text = Path.write_text

    def fail_timeline_write(path, *args, **kwargs):
        if path.name == "timeline.json":
            raise OSError("private disk failure")
        return original_write_text(path, *args, **kwargs)

    monkeypatch.setattr("app.api.montage_routes.probe_media", fake_probe)
    monkeypatch.setattr(Path, "write_text", fail_timeline_write)

    response = client.post(
        "/jobs/montage", data=montage_form(), files=montage_files()
    )

    assert response.status_code == 500
    metadata = client.store.list()[0]
    assert metadata.status == JobStatus.FAILED
    assert metadata.extra["montage_progress"]["state"] == "failed"
    assert "private" not in (metadata.error or "")


def test_create_translation_model_validation_matches_single_job(client):
    data = montage_form()
    data["translation_model"] = "unknown/model"

    response = client.post(
        "/jobs/montage", data=data, files=montage_files()
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Unknown translation model"


def create_retryable_job(client):
    store = client.store
    metadata = store.create(
        source_lang="tr",
        target_languages=[],
        project_name="retryable",
    )
    job_dir = store.job_dir(metadata.job_id)
    manifest = MontageManifest.model_validate_json(
        montage_form()["timeline"]
    )
    manifest_path = job_dir / "montage" / "timeline.json"
    manifest_path.write_text(
        manifest.model_dump_json(indent=2), encoding="utf-8"
    )
    sources = job_dir / "input" / "montage_sources"
    sources.mkdir(parents=True, exist_ok=True)
    (sources / "asset_0001.mp4").write_bytes(b"one")
    (sources / "asset_0002.mov").write_bytes(b"two")
    metadata.status = JobStatus.FAILED
    metadata.files.montage_manifest = "montage/timeline.json"
    metadata.extra["montage_assets"] = {
        "a": "input/montage_sources/asset_0001.mp4",
        "b": "input/montage_sources/asset_0002.mov",
    }
    metadata.extra["montage_progress"] = {
        "state": "failed",
        "percent": 40,
        "detail": "failed",
        "attempt": 2,
        "encoder": "libx264",
    }
    store.save(metadata)
    return metadata


def test_retry_returns_404_for_unknown_job(client):
    response = client.post("/jobs/job_missing/montage/retry")

    assert response.status_code == 404


@pytest.mark.parametrize(
    "scenario",
    [
        "active",
        "completed",
        "missing_manifest",
        "missing_assets",
        "published_source",
    ],
)
def test_retry_rejects_invalid_or_conflicting_state(client, scenario):
    metadata = create_retryable_job(client)
    job_dir = client.store.job_dir(metadata.job_id)
    if scenario == "active":
        metadata.status = JobStatus.MONTAGE_RENDERING
        metadata.extra["montage_progress"]["state"] = "running"
    elif scenario == "completed":
        metadata.status = JobStatus.SUBTITLE_GENERATED
    elif scenario == "missing_manifest":
        metadata.files.montage_manifest = None
    elif scenario == "missing_assets":
        metadata.extra["montage_assets"]["a"] = (
            "input/montage_sources/missing.mp4"
        )
    elif scenario == "published_source":
        metadata.files.video = "input/source.mp4"
        (job_dir / "input" / "source.mp4").write_bytes(b"published")
    client.store.save(metadata)

    response = client.post(f"/jobs/{metadata.job_id}/montage/retry")

    assert response.status_code == 409


def test_retry_failed_montage_revalidates_and_queues_once(
    client, monkeypatch
):
    metadata = create_retryable_job(client)
    queued = []
    monkeypatch.setattr("app.montage.service.probe_media", fake_probe)
    monkeypatch.setattr(
        "app.api.montage_routes.MontageService.run",
        lambda self, job_id: queued.append(job_id),
    )

    response = client.post(f"/jobs/{metadata.job_id}/montage/retry")

    assert response.status_code == 200
    assert response.json()["status"] == "montage_rendering"
    assert response.json()["extra"]["montage_progress"]["state"] == "pending"
    assert queued == [metadata.job_id]


def test_retry_corrupt_asset_returns_conflict(client, monkeypatch):
    metadata = create_retryable_job(client)
    monkeypatch.setattr(
        "app.montage.service.probe_media",
        lambda path: (_ for _ in ()).throw(
            MontageValidationError("Video metadata could not be read.")
        ),
    )

    response = client.post(f"/jobs/{metadata.job_id}/montage/retry")

    assert response.status_code == 409
