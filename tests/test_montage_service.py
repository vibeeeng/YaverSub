import io
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.config import Settings
from app.jobs.store import JobStore
from app.montage.models import MediaProbe, MontageManifest
from app.montage.service import (
    MontageService,
    MontageServiceError,
    run_render_process,
    validate_rendered_output,
)
from app.models import JobStatus


@pytest.fixture
def service_fixture(tmp_path, monkeypatch):
    settings = Settings(jobs_dir=tmp_path, min_free_disk_mb=0)
    store = JobStore(tmp_path)
    metadata = store.create(source_lang="tr", target_languages=[])
    job_dir = store.job_dir(metadata.job_id)
    asset_dir = job_dir / "input" / "montage_sources"
    asset_dir.mkdir(parents=True, exist_ok=True)
    asset_a = asset_dir / "asset_0001.mp4"
    asset_b = asset_dir / "asset_0002.mov"
    asset_a.write_bytes(b"a")
    asset_b.write_bytes(b"b")
    manifest = MontageManifest.model_validate(
        {
            "version": 1,
            "output_profile": "landscape_1080p30",
            "background": "#000000",
            "assets": [
                {"id": "asset-a", "file_index": 0, "original_name": "one.mp4"},
                {"id": "asset-b", "file_index": 1, "original_name": "two.mov"},
            ],
            "clips": [
                {"id": "clip-1", "asset_id": "asset-b", "in_ms": 0, "out_ms": 500},
                {
                    "id": "clip-2",
                    "asset_id": "asset-a",
                    "in_ms": 100,
                    "out_ms": 800,
                },
            ],
        }
    )
    manifest_path = job_dir / "montage" / "timeline.json"
    manifest_path.write_text(
        manifest.model_dump_json(indent=2), encoding="utf-8"
    )
    probe = MediaProbe(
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
    metadata.status = JobStatus.MONTAGE_RENDERING
    metadata.files.montage_manifest = "montage/timeline.json"
    metadata.extra["montage_assets"] = {
        "asset-a": "input/montage_sources/asset_0001.mp4",
        "asset-b": "input/montage_sources/asset_0002.mov",
    }
    metadata.extra["montage_probes"] = {
        "asset-a": probe.model_dump(mode="json"),
        "asset-b": probe.model_dump(mode="json"),
    }
    metadata.extra["montage_progress"] = {
        "state": "pending",
        "percent": 0,
        "detail": None,
        "attempt": 0,
        "encoder": None,
    }
    store.save(metadata)

    calls = SimpleNamespace(
        encoders=[],
        render_results=[],
        pipeline=[],
        asset_paths=[asset_a, asset_b],
        partial_missing_before_second_attempt=False,
    )

    def fake_render(args, total_duration_ms, progress_callback):
        part_path = Path(args[-1])
        encoder = args[args.index("-c:v") + 1]
        if calls.encoders:
            calls.partial_missing_before_second_attempt = not part_path.exists()
        calls.encoders.append(encoder)
        outcome = calls.render_results.pop(0) if calls.render_results else None
        if outcome is not None:
            part_path.write_bytes(b"partial")
            raise outcome
        part_path.write_bytes(b"valid")
        progress_callback(100)

    monkeypatch.setattr(
        "app.montage.service.iter_render_encoder_candidates",
        lambda ffmpeg: ["h264_nvenc", "libx264"],
    )
    monkeypatch.setattr(
        "app.montage.service.require_ffmpeg", lambda: "ffmpeg"
    )
    monkeypatch.setattr(
        "app.montage.service.run_render_process", fake_render
    )
    monkeypatch.setattr(
        "app.montage.service.validate_rendered_output",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(
        "app.montage.service.SubtitlePipeline.run",
        lambda self, job_id: calls.pipeline.append(job_id),
    )
    return MontageService(store, settings), store, metadata.job_id, calls


def test_run_publishes_valid_part_then_starts_pipeline(service_fixture):
    service, store, job_id, calls = service_fixture

    service.run(job_id)

    metadata = store.get(job_id)
    assert metadata.files.video == "input/source.mp4"
    assert metadata.extra["montage_progress"]["state"] == "completed"
    assert metadata.extra["montage_progress"]["percent"] == 100
    assert calls.pipeline == [job_id]
    assert not (
        store.job_dir(job_id) / "montage" / "source.part.mp4"
    ).exists()
    assert not (
        store.job_dir(job_id) / "montage" / "filter_complex.txt"
    ).exists()


def test_gpu_failure_removes_partial_and_retries_cpu_once(service_fixture):
    service, store, job_id, calls = service_fixture
    calls.render_results = [RuntimeError("gpu failed"), None]

    service.run(job_id)

    assert calls.encoders == ["h264_nvenc", "libx264"]
    assert calls.partial_missing_before_second_attempt is True
    assert store.get(job_id).extra["montage_progress"]["attempt"] == 2


def test_cpu_failure_keeps_sources_and_manifest_for_retry(service_fixture):
    service, store, job_id, calls = service_fixture
    calls.render_results = [RuntimeError("gpu"), RuntimeError("cpu")]

    service.run(job_id)

    metadata = store.get(job_id)
    assert metadata.status == JobStatus.FAILED
    assert metadata.extra["montage_progress"]["state"] == "failed"
    assert metadata.files.video is None
    assert (store.job_dir(job_id) / metadata.files.montage_manifest).exists()
    assert all(path.exists() for path in calls.asset_paths)
    assert calls.pipeline == []


def test_invalid_render_is_not_published(service_fixture, monkeypatch):
    service, store, job_id, calls = service_fixture
    monkeypatch.setattr(
        "app.montage.service.validate_rendered_output",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            RuntimeError("invalid output")
        ),
    )

    service.run(job_id)

    assert store.get(job_id).files.video is None
    assert not (store.job_dir(job_id) / "input" / "source.mp4").exists()
    assert calls.pipeline == []


def test_low_disk_fails_before_render(service_fixture, monkeypatch):
    service, store, job_id, calls = service_fixture
    service.settings.min_free_disk_mb = 1
    monkeypatch.setattr(
        "app.montage.service.shutil.disk_usage",
        lambda path: SimpleNamespace(free=0),
    )

    service.run(job_id)

    metadata = store.get(job_id)
    assert metadata.status == JobStatus.FAILED
    assert "disk" in (metadata.error or "").lower()
    assert calls.encoders == []


def test_failed_error_is_sanitized_and_bounded(service_fixture):
    service, store, job_id, calls = service_fixture
    private_path = str(store.job_dir(job_id).resolve())
    failure = RuntimeError(f"{private_path}\\secret.mp4 " + ("x" * 1000))
    calls.render_results = [failure, failure]

    service.run(job_id)

    metadata = store.get(job_id)
    assert private_path not in (metadata.error or "")
    assert len(metadata.error or "") <= 500
    assert len(metadata.extra["montage_progress"]["detail"] or "") <= 500


def test_failed_render_persists_bounded_internal_diagnostic_only_job_local(
    service_fixture,
):
    service, store, job_id, calls = service_fixture
    job_dir = store.job_dir(job_id)
    diagnostic = f"{job_dir.resolve()}\\private.mp4 " + ("x" * 70_000)
    failure = MontageServiceError(
        "FFmpeg render failed.", diagnostic=diagnostic
    )
    calls.render_results = [failure, failure]

    service.run(job_id)

    metadata = store.get(job_id)
    diagnostic_path = job_dir / "montage" / "render_error.log"
    assert diagnostic_path.is_file()
    assert len(diagnostic_path.read_text(encoding="utf-8")) <= 65_536
    assert "montage_error_log" not in metadata.extra
    assert str(job_dir.resolve()) not in (metadata.error or "")
    assert len(metadata.error or "") <= 500


def test_prepare_retry_reprobes_and_resets_failed_montage(
    service_fixture, monkeypatch
):
    service, store, job_id, calls = service_fixture
    metadata = store.get(job_id)
    metadata.status = JobStatus.FAILED
    metadata.error = "old"
    metadata.extra["montage_progress"]["state"] = "failed"
    store.save(metadata)
    reprobed = []
    probe = MediaProbe(
        duration_ms=3000,
        video_codec="h264",
        width=640,
        height=360,
    )
    monkeypatch.setattr(
        "app.montage.service.probe_media",
        lambda path: reprobed.append(path) or probe,
    )

    prepared = service.prepare_retry(job_id)

    assert prepared.status == JobStatus.MONTAGE_RENDERING
    assert prepared.error is None
    assert prepared.extra["montage_progress"]["state"] == "pending"
    assert len(reprobed) == 2


def test_prepare_retry_rejects_published_source(service_fixture):
    service, store, job_id, calls = service_fixture
    metadata = store.get(job_id)
    metadata.status = JobStatus.FAILED
    metadata.extra["montage_progress"]["state"] = "failed"
    metadata.files.video = "input/source.mp4"
    (store.job_dir(job_id) / "input" / "source.mp4").write_bytes(b"valid")
    store.save(metadata)

    with pytest.raises(MontageServiceError, match="retry"):
        service.prepare_retry(job_id)


def test_run_render_process_parses_media_time_progress(monkeypatch):
    class FakeProcess:
        def __init__(self):
            self.stdout = io.StringIO(
                "out_time=00:00:00.500000\n"
                "progress=continue\n"
                "out_time=00:00:01.000000\n"
                "progress=end\n"
            )
            self.stderr = io.StringIO("")
            self.returncode = 0

        def wait(self):
            return self.returncode

    process = FakeProcess()
    monkeypatch.setattr(
        "app.montage.service.subprocess.Popen",
        lambda *args, **kwargs: process,
    )
    updates = []

    run_render_process(["ffmpeg"], 1000, updates.append)

    assert 50 in updates
    assert updates[-1] == 100


def test_run_render_process_raises_bounded_stderr(monkeypatch):
    class FakeProcess:
        stdout = io.StringIO("")
        stderr = io.StringIO("private error " + ("x" * 70_000))
        returncode = 1

        def wait(self):
            return self.returncode

    monkeypatch.setattr(
        "app.montage.service.subprocess.Popen",
        lambda *args, **kwargs: FakeProcess(),
    )

    with pytest.raises(MontageServiceError) as exc_info:
        run_render_process(["ffmpeg"], 1000, lambda percent: None)

    assert len(str(exc_info.value)) <= 65_536


def test_run_render_process_terminates_child_when_progress_callback_raises(
    monkeypatch,
):
    class FakeProcess:
        def __init__(self):
            self.stdout = io.StringIO(
                "out_time=00:00:00.500000\nprogress=continue\n"
            )
            self.stderr = io.StringIO("")
            self.returncode = None
            self.terminated = False

        def poll(self):
            return self.returncode

        def terminate(self):
            self.terminated = True
            self.returncode = -15

        def kill(self):
            self.returncode = -9

        def wait(self, timeout=None):
            return self.returncode

    process = FakeProcess()
    monkeypatch.setattr(
        "app.montage.service.subprocess.Popen",
        lambda *args, **kwargs: process,
    )

    with pytest.raises(RuntimeError, match="metadata write failed"):
        run_render_process(
            ["ffmpeg"],
            1000,
            lambda percent: (_ for _ in ()).throw(
                RuntimeError("metadata write failed")
            ),
        )

    assert process.terminated is True
    assert process.poll() is not None


def test_validate_rendered_output_accepts_exact_contract(
    tmp_path, valid_montage_payload, monkeypatch
):
    valid_montage_payload["clips"] = [
        {
            "id": "clip",
            "asset_id": "asset-a",
            "in_ms": 0,
            "out_ms": 1500,
        }
    ]
    manifest = MontageManifest.model_validate(valid_montage_payload)
    output = tmp_path / "source.part.mp4"
    output.write_bytes(b"video")
    monkeypatch.setattr(
        "app.montage.service.probe_media",
        lambda path: MediaProbe(
            duration_ms=1500,
            video_codec="h264",
            width=1920,
            height=1080,
            sample_aspect_ratio="1:1",
            avg_frame_rate="30/1",
            pixel_format="yuv420p",
            has_audio=True,
            audio_codec="aac",
            audio_sample_rate=48000,
            audio_channels=2,
            audio_channel_layout="stereo",
        ),
    )

    validate_rendered_output(output, manifest)


def test_validate_rendered_output_rejects_wrong_dimensions(
    tmp_path, valid_montage_payload, monkeypatch
):
    manifest = MontageManifest.model_validate(valid_montage_payload)
    output = tmp_path / "source.part.mp4"
    output.write_bytes(b"video")
    monkeypatch.setattr(
        "app.montage.service.probe_media",
        lambda path: MediaProbe(
            duration_ms=manifest.total_duration_ms,
            video_codec="h264",
            width=1280,
            height=720,
            sample_aspect_ratio="1:1",
            avg_frame_rate="30/1",
            pixel_format="yuv420p",
            has_audio=True,
            audio_codec="aac",
            audio_sample_rate=48000,
            audio_channels=2,
        ),
    )

    with pytest.raises(MontageServiceError, match="could not be verified"):
        validate_rendered_output(output, manifest)
