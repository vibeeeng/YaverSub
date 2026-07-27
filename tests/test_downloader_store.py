from app.downloader.models import (
    DownloadCreateRequest,
    DownloadPreview,
    DownloadStatus,
)
from app.downloader.store import DownloadStore, recover_interrupted_downloads


def preview():
    return DownloadPreview(
        url="https://example.com/video",
        extractor="example",
        media_id="abc",
        title="Example",
        duration=30,
    )


def test_store_round_trip_and_active_lookup(tmp_path):
    store = DownloadStore(tmp_path / "state", tmp_path / "downloads")
    record = store.create(
        preview(),
        DownloadCreateRequest(url=preview().url, preset="mp4_1080"),
    )
    record.status = DownloadStatus.DOWNLOADING
    store.save(record)
    assert store.get(record.download_id).title == "Example"
    assert store.active().download_id == record.download_id


def test_store_preserves_open_ended_range(tmp_path):
    store = DownloadStore(tmp_path / "state", tmp_path / "downloads")
    record = store.create(
        preview(),
        DownloadCreateRequest(
            url=preview().url,
            preset="mp4_720",
            start_seconds=5.125,
            end_at_media_end=True,
        ),
    )

    loaded = store.get(record.download_id)

    assert loaded.start_seconds == 5.125
    assert loaded.end_seconds is None
    assert loaded.end_at_media_end is True


def test_recovery_interrupts_only_active_records(tmp_path):
    store = DownloadStore(tmp_path / "state", tmp_path / "downloads")
    record = store.create(
        preview(),
        DownloadCreateRequest(url=preview().url, preset="best_mp4"),
    )
    record.status = DownloadStatus.POSTPROCESSING
    store.save(record)
    assert recover_interrupted_downloads(store) == 1
    assert store.get(record.download_id).status is DownloadStatus.INTERRUPTED
