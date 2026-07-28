import io
import json

import pytest

from app.downloader.commands import build_download_args
from app.downloader.models import (
    DownloadCreateRequest,
    DownloadPreview,
    DownloadProgress,
    DownloadStatus,
)
from app.downloader.service import (
    ActiveDownloadError,
    DownloaderService,
    _PROCESSES,
    classify_ytdlp_error,
    stop_active_downloads,
)
from app.downloader.store import DownloadStore


class FakeProcess:
    _next_pid = 1000

    def __init__(self, stdout_lines=None, returncode=0):
        self.stdout = io.StringIO(
            "\n".join(stdout_lines or []) + ("\n" if stdout_lines else "")
        )
        self.returncode = returncode
        self.pid = FakeProcess._next_pid
        FakeProcess._next_pid += 1
        self.terminated = False

    def communicate(self, timeout=None):
        return self.stdout.read(), None

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        return self.returncode

    def terminate(self):
        self.terminated = True


class ServiceHarness:
    def __init__(self, tmp_path, monkeypatch):
        self.store = DownloadStore(tmp_path / "state", tmp_path / "downloads")
        self.downloads_dir = self.store.downloads_dir
        self.commands = []
        self.processes = []

        def popen_factory(args, **kwargs):
            self.commands.append((args, kwargs))
            return self.processes.pop(0)

        monkeypatch.setattr(
            "app.downloader.service.validate_public_url",
            lambda url: url.strip(),
        )
        self.service = DownloaderService(
            self.store,
            tmp_path / "yt-dlp",
            popen_factory=popen_factory,
        )

    def queue_process(self, stdout_lines=None, returncode=0):
        process = FakeProcess(stdout_lines, returncode)
        self.processes.append(process)
        return process

    def create_record(self, preset="mp4_1080"):
        return self.store.create(
            DownloadPreview(
                url="https://example.com/video",
                extractor="example",
                media_id="abc",
                title="Example",
                duration=30,
            ),
            DownloadCreateRequest(
                url="https://example.com/video",
                preset=preset,
            ),
        )


@pytest.fixture
def service_harness(tmp_path, monkeypatch):
    _PROCESSES.clear()
    harness = ServiceHarness(tmp_path, monkeypatch)
    yield harness
    _PROCESSES.clear()


def test_preview_uses_machine_json_and_returns_sanitized_model(service_harness):
    service_harness.queue_process(
        [
            json.dumps(
                {
                    "id": "abc",
                    "title": "Example",
                    "duration": 30,
                    "thumbnail": "https://images.example/thumb.jpg",
                    "extractor": "example",
                    "webpage_url": "https://example.com/video",
                    "live_status": "not_live",
                    "formats": [{"url": "https://secret-cdn.example/media"}],
                }
            )
        ]
    )
    preview = service_harness.service.preview("https://example.com/video")
    assert preview.title == "Example"
    assert "--skip-download" in service_harness.commands[0][0]
    assert not hasattr(preview, "formats")


def test_preview_validates_thumbnail_as_a_public_url(
    service_harness,
    monkeypatch,
):
    validated = []
    monkeypatch.setattr(
        "app.downloader.service.validate_public_url",
        lambda url: validated.append(url) or url,
    )
    service_harness.queue_process(
        [
            json.dumps(
                {
                    "id": "abc",
                    "title": "Example",
                    "duration": 30,
                    "thumbnail": "https://images.example/thumb.jpg",
                    "extractor": "example",
                    "webpage_url": "https://example.com/video",
                    "live_status": "not_live",
                }
            )
        ]
    )

    service_harness.service.preview("https://example.com/video")

    assert "https://images.example/thumb.jpg" in validated


def test_preview_failure_is_classified_without_raw_stderr(service_harness):
    service_harness.queue_process(
        ["ERROR: requested format is not available"],
        returncode=1,
    )
    with pytest.raises(ValueError, match="The selected download format"):
        service_harness.service.preview("https://example.com/video")


def test_download_updates_progress_and_completes(service_harness):
    record = service_harness.create_record("mp4_1080")
    output = service_harness.downloads_dir / "Example [abc].mp4"
    output.write_bytes(b"video")
    service_harness.queue_process(
        [
            'YAVERSUB_PROGRESS:{"status":"downloading","downloaded_bytes":50,'
            '"total_bytes":100,"speed":10,"eta":5}',
            f"YAVERSUB_FILE:{json.dumps(str(output))}",
        ]
    )
    service_harness.service.run(record.download_id)
    completed = service_harness.store.get(record.download_id)
    assert completed.status is DownloadStatus.COMPLETED
    assert completed.progress.percent == 100
    assert completed.output_path == str(output.resolve())


def test_postprocess_progress_changes_phase(service_harness):
    record = service_harness.create_record("best_mp4")
    output = service_harness.downloads_dir / "Example [abc].mp4"
    output.write_bytes(b"video")
    service_harness.queue_process(
        [
            'YAVERSUB_POSTPROCESS:{"status":"started"}',
            f"YAVERSUB_FILE:{json.dumps(str(output))}",
        ]
    )
    service_harness.service.run(record.download_id)
    completed = service_harness.store.get(record.download_id)
    assert completed.status is DownloadStatus.COMPLETED
    assert completed.progress.phase == "completed"


def test_open_ended_download_uses_infinite_section_end(service_harness):
    record = service_harness.create_record("mp4_720")
    record.start_seconds = 75.25
    record.end_seconds = None
    record.end_at_media_end = True

    args = build_download_args(
        service_harness.service.ytdlp_path,
        record,
        service_harness.downloads_dir,
        None,
    )

    section_index = args.index("--download-sections")
    assert args[section_index + 1] == "*75.25-inf"


def test_second_active_download_is_rejected(service_harness):
    first = service_harness.create_record("best_mp4")
    first.status = DownloadStatus.DOWNLOADING
    service_harness.store.save(first)
    with pytest.raises(ActiveDownloadError):
        service_harness.service.create_download(
            DownloadCreateRequest(
                url="https://example.com/other",
                preset="mp4_720",
            )
        )


def test_cancel_stops_registered_process_and_keeps_part_file(
    service_harness,
    monkeypatch,
):
    record = service_harness.create_record("best_mp4")
    record.status = DownloadStatus.DOWNLOADING
    service_harness.store.save(record)
    part_file = service_harness.downloads_dir / "Example [abc].mp4.part"
    part_file.write_bytes(b"partial")
    process = FakeProcess()
    _PROCESSES[record.download_id] = process
    monkeypatch.setattr(
        "app.downloader.service._terminate_process_tree",
        lambda child: child.terminate(),
    )

    cancelled = service_harness.service.cancel(record.download_id)

    assert process.terminated is True
    assert cancelled.status is DownloadStatus.CANCELLED
    assert part_file.exists()


def test_retry_resets_failed_record_without_removing_part_file(service_harness):
    record = service_harness.create_record("best_mp4")
    record.status = DownloadStatus.FAILED
    record.error_code = "network_error"
    record.error_detail = "The download could not be completed."
    record.progress = DownloadProgress(phase="download", percent=35)
    service_harness.store.save(record)
    part_file = service_harness.downloads_dir / "Example [abc].mp4.part"
    part_file.write_bytes(b"partial")

    retried = service_harness.service.retry(record.download_id)

    assert retried.status is DownloadStatus.CREATED
    assert retried.error_code is None
    assert retried.progress.phase == "queued"
    assert part_file.exists()


def test_shutdown_stops_processes_and_marks_records_interrupted(
    service_harness,
    monkeypatch,
):
    record = service_harness.create_record("best_mp4")
    record.status = DownloadStatus.DOWNLOADING
    service_harness.store.save(record)
    process = FakeProcess()
    _PROCESSES[record.download_id] = process
    monkeypatch.setattr(
        "app.downloader.service._terminate_process_tree",
        lambda child: child.terminate(),
    )

    stopped = stop_active_downloads(service_harness.store)

    assert stopped == 1
    assert process.terminated is True
    assert service_harness.store.get(record.download_id).status is (
        DownloadStatus.INTERRUPTED
    )


def test_error_classifier_maps_common_failures_to_bounded_messages():
    assert classify_ytdlp_error("ERROR: Sign in to confirm your age")[0] == (
        "authentication_required"
    )
    assert classify_ytdlp_error("some unknown internal detail") == (
        "download_failed",
        "The download could not be completed.",
    )
