# yt-dlp Video Downloader Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a desktop-only YaverSub workspace that installs and updates a verified stable yt-dlp executable, previews public media URLs, downloads four safe presets with progress/cancellation/resume, and imports completed MP4 files into the existing job pipeline.

**Architecture:** Electron owns the managed yt-dlp executable, settings, update consent, and OS shell actions. A separate FastAPI downloader domain owns validation, persistence, command construction, process lifecycle, and MP4-to-job import. A focused React workspace consumes narrow preload methods and loopback API endpoints without adding the feature to the vanilla web UI.

**Tech Stack:** Python 3.11+, FastAPI, Pydantic 2, pytest, Electron 33, Node 22+, React 18, Vite 6, Node built-in test runner, yt-dlp stable standalone assets, FFmpeg/FFprobe.

## Global Constraints

- Preserve all existing FastAPI, vanilla web, Electron, Groq, FFmpeg, job, endpoint, model, file-format, render, and platform behavior.
- The first version is Electron + React desktop only; do not modify `app/static/index.html`.
- Accept public `http`/`https` URLs only; no cookies, browser profiles, authentication, playlists, batch downloads, custom CLI arguments, or custom output templates.
- Expose exactly four presets: `best_mp4`, `mp4_1080`, `mp4_720`, and `m4a`.
- Default downloads directory is `Documents/YaverSub/downloads`; it remains user-configurable.
- Allow one active download at a time; a second start returns HTTP 409.
- Do not force keyframes for time ranges; disclose that cuts may align to nearby keyframes.
- `YaverSub projesi oluştur` is available only for completed MP4 records. M4A import returns HTTP 409.
- Stable yt-dlp install/update requires explicit user confirmation and verified official SHA-256 checksums. Never silently update or replace a verified executable after a failed update.
- No real yt-dlp, YouTube, GitHub, Groq, or media network test without separate explicit approval.
- Keep tool binaries, downloaded media, `.part` files, history, logs, and test artifacts out of Git.
- Do not stage or commit automatically. At each task boundary show full status and scoped diff; stage/commit only after the user explicitly approves that exact diff. Push requires separate approval.
- Commit identity, if a commit is explicitly approved, must be `vibeeeng <305990704+vibeeeng@users.noreply.github.com>`.

---

## File responsibility map

### Python files to create

- `app/downloader/__init__.py` — package marker and public exports only.
- `app/downloader/models.py` — downloader enums and Pydantic request/response/persistence models.
- `app/downloader/validation.py` — public URL, time-range, and safe-output-path validation.
- `app/downloader/commands.py` — closed preset-to-yt-dlp argument mapping and structured output parsers.
- `app/downloader/store.py` — atomic per-record persistence, list/get/save, active-record lookup, and restart recovery.
- `app/downloader/service.py` — preview execution, background download process registry, progress updates, cancellation, retry, and error classification.
- `app/api/downloader_routes.py` — downloader HTTP endpoints and completed-MP4 job import.

### Python files to modify

- `app/config.py` — downloader path settings and directory creation.
- `app/main.py` — include downloader router and recover stale download records.
- `tests/test_downloader_models.py` — model, URL, range, path, and command tests.
- `tests/test_downloader_store.py` — persistence and recovery tests.
- `tests/test_downloader_service.py` — fake-process preview/download/cancel/retry tests.
- `tests/test_downloader_api.py` — endpoint and MP4 import tests.
- `tests/test_desktop_renderer_source.py` — focused source assertions for desktop integration.

### Electron files to create

- `desktop/main/ytdlp-tool-manager.js` — official release resolution, 24-hour cache, asset selection, checksum verification, atomic replacement, and status.
- `desktop/main/ytdlp-tool-manager.test.js` — Node unit tests with fake fetch/filesystem boundaries.
- `desktop/main/downloader-integration.test.js` — source-level assertions for backend environment, narrow IPC/preload methods, and Vite proxy wiring.

### Electron files to modify

- `desktop/main/main.js` — construct the tool manager, pass backend environment, add narrow IPC handlers, and safely open completed downloads by ID.
- `desktop/preload/preload.js` — expose only typed downloader operations.
- `vite.main.config.mjs` — include the new CommonJS module in the Electron main bundle.
- `vite.renderer.config.mjs` — proxy `/downloads` during desktop development.

### React files to create

- `desktop/renderer/src/downloader.jsx` — isolated downloader workspace, sidebar, preview, progress/history, install/update prompts, and MP4 import form.

### React and documentation files to modify

- `desktop/renderer/src/main.jsx` — add the `Projeler / İndirici` mode switch and mount the downloader workspace.
- `desktop/renderer/src/styles.css` — downloader layout and responsive states using existing colors/tokens.
- `README.md` — user-facing setup, output location, presets, limitations, update policy, and API summary.
- `docs/feature.md` — approved downloader behavior.
- `docs/tech.md` — architecture, security boundary, persistence, command execution, and update lifecycle.
- `THIRD_PARTY_NOTICES.md` — yt-dlp license/distribution notice and binary review requirement.
- `.gitignore` and `.npmignore` — managed tools/download state patterns if the existing rules do not already cover every generated path.

---

### Task 1: Downloader contracts, validation, and preset commands

**Files:**
- Create: `app/downloader/__init__.py`
- Create: `app/downloader/models.py`
- Create: `app/downloader/validation.py`
- Create: `app/downloader/commands.py`
- Create: `tests/test_downloader_models.py`

**Interfaces:**
- Produces: `DownloadStatus`, `DownloadPreset`, internal `DownloadRecord`, safe `DownloadRecordView`, `DownloadPreviewRequest`, `DownloadCreateRequest`, `DownloadProjectRequest`.
- Produces: `validate_public_url(url: str, resolver=socket.getaddrinfo) -> str`.
- Produces: `validate_download_range(start: float | None, end: float | None, duration: float | None) -> tuple[float | None, float | None]`.
- Produces: `ensure_output_path(downloads_dir: Path, candidate: Path) -> Path`.
- Produces: `build_preview_args(binary: Path, url: str) -> list[str]`.
- Produces: `build_download_args(binary: Path, record: DownloadRecord, downloads_dir: Path, ffmpeg_dir: Path | None) -> list[str]`.
- Produces: `parse_preview_json(line: str) -> DownloadPreview`.
- Produces: `parse_progress_line(line: str) -> tuple[str, dict[str, object]] | None`.

- [ ] **Step 1: Write failing model and validation tests**

```python
# tests/test_downloader_models.py
from pathlib import Path
import socket

import pytest
from pydantic import ValidationError

from app.downloader.commands import build_download_args, parse_progress_line
from app.downloader.models import (
    DownloadCreateRequest,
    DownloadPreset,
    DownloadRecord,
    DownloadRecordView,
    DownloadStatus,
)
from app.downloader.validation import ensure_output_path, validate_download_range, validate_public_url


def public_resolver(_host, _port, type=socket.SOCK_STREAM):
    return [(socket.AF_INET, type, 6, "", ("142.250.184.46", 443))]


def private_resolver(_host, _port, type=socket.SOCK_STREAM):
    return [(socket.AF_INET, type, 6, "", ("127.0.0.1", 443))]


def test_public_https_url_is_normalized():
    assert validate_public_url(" https://www.youtube.com/watch?v=abc ", public_resolver) == (
        "https://www.youtube.com/watch?v=abc"
    )


@pytest.mark.parametrize("url", ["file:///tmp/a", "data:text/plain,x", "http://localhost/a", "javascript:alert(1)"])
def test_unsafe_url_is_rejected(url):
    with pytest.raises(ValueError):
        validate_public_url(url, public_resolver)


def test_private_dns_result_is_rejected():
    with pytest.raises(ValueError, match="public"):
        validate_public_url("https://media.example/video", private_resolver)


def test_range_requires_order_and_known_duration_bound():
    assert validate_download_range(8, 24.5, 30) == (8.0, 24.5)
    with pytest.raises(ValueError):
        validate_download_range(25, 8, 30)
    with pytest.raises(ValueError):
        validate_download_range(8, 31, 30)


def test_output_path_must_stay_inside_downloads_dir(tmp_path):
    downloads = tmp_path / "downloads"
    downloads.mkdir()
    target = downloads / "video.mp4"
    target.write_bytes(b"x")
    assert ensure_output_path(downloads, target) == target.resolve()
    with pytest.raises(ValueError):
        ensure_output_path(downloads, tmp_path / "outside.mp4")


def test_create_request_uses_closed_preset_enum():
    request = DownloadCreateRequest(url="https://example.com/v", preset="mp4_1080")
    assert request.preset is DownloadPreset.MP4_1080
    with pytest.raises(ValidationError):
        DownloadCreateRequest(url="https://example.com/v", preset="raw_cli")


def test_1080_command_is_single_video_config_free_and_bounded(tmp_path):
    record = DownloadRecord(
        download_id="download_0123456789abcdef0123456789abcdef",
        url="https://example.com/v",
        title="Example",
        preset=DownloadPreset.MP4_1080,
        status=DownloadStatus.CREATED,
    )
    args = build_download_args(Path("yt-dlp"), record, tmp_path, None)
    assert "--no-config" in args
    assert "--no-playlist" in args
    assert "height<=1080" in args[args.index("-f") + 1]
    assert "--merge-output-format" in args
    assert "--cookies-from-browser" not in args


def test_progress_parser_accepts_only_tagged_json():
    parsed = parse_progress_line('YAVERSUB_PROGRESS:{"status":"downloading","downloaded_bytes":50,"total_bytes":100}')
    assert parsed == ("download", {"status": "downloading", "downloaded_bytes": 50, "total_bytes": 100})
    assert parse_progress_line("[download] 50%") is None


def test_public_record_view_hides_absolute_output_path():
    record = DownloadRecord(
        download_id="download_0123456789abcdef0123456789abcdef",
        url="https://example.com/v",
        title="Example",
        preset=DownloadPreset.BEST_MP4,
        status=DownloadStatus.COMPLETED,
        output_path="D:/downloads/Example.mp4",
    )
    payload = DownloadRecordView.from_record(record).model_dump()
    assert "output_path" not in payload
    assert payload["output_name"] == "Example.mp4"
```

- [ ] **Step 2: Run the focused tests and verify the imports fail**

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_downloader_models.py -q
```

Expected: collection fails with `ModuleNotFoundError: No module named 'app.downloader'`.

- [ ] **Step 3: Add complete downloader models**

```python
# app/downloader/models.py
from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, field_validator


class DownloadStatus(StrEnum):
    CREATED = "created"
    DOWNLOADING = "downloading"
    POSTPROCESSING = "postprocessing"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    INTERRUPTED = "interrupted"
    FAILED = "failed"


class DownloadPreset(StrEnum):
    BEST_MP4 = "best_mp4"
    MP4_1080 = "mp4_1080"
    MP4_720 = "mp4_720"
    M4A = "m4a"

    @property
    def is_video(self) -> bool:
        return self is not DownloadPreset.M4A


class DownloadProgress(BaseModel):
    phase: str = "queued"
    percent: float = Field(default=0, ge=0, le=100)
    downloaded_bytes: int | None = Field(default=None, ge=0)
    total_bytes: int | None = Field(default=None, ge=0)
    speed: float | None = Field(default=None, ge=0)
    eta: float | None = Field(default=None, ge=0)
    detail: str | None = None


class DownloadPreviewRequest(BaseModel):
    url: str = Field(min_length=1, max_length=4096)


class DownloadPreview(BaseModel):
    url: str
    extractor: str
    media_id: str
    title: str
    duration: float | None = Field(default=None, ge=0)
    thumbnail_url: str | None = None
    live_status: str | None = None


class DownloadCreateRequest(BaseModel):
    url: str = Field(min_length=1, max_length=4096)
    preset: DownloadPreset
    start_seconds: float | None = Field(default=None, ge=0)
    end_seconds: float | None = Field(default=None, ge=0)


class DownloadProjectRequest(BaseModel):
    project_name: str | None = Field(default=None, max_length=200)
    source_lang: str | None = Field(default=None, max_length=20)
    target_languages: list[str] = Field(default_factory=list)
    translation_enabled: bool = True
    translation_model: str | None = None


class DownloadRecord(BaseModel):
    download_id: str
    url: str
    title: str
    preset: DownloadPreset
    status: DownloadStatus
    extractor: str = ""
    media_id: str = ""
    duration: float | None = None
    thumbnail_url: str | None = None
    start_seconds: float | None = None
    end_seconds: float | None = None
    output_path: str | None = None
    error_code: str | None = None
    error_detail: str | None = None
    created_at: str = ""
    updated_at: str = ""
    progress: DownloadProgress = Field(default_factory=DownloadProgress)
    extra: dict[str, Any] = Field(default_factory=dict)

    @field_validator("download_id")
    @classmethod
    def validate_download_id(cls, value: str) -> str:
        if not value.startswith("download_") or len(value) != 41:
            raise ValueError("Invalid download ID")
        int(value[9:], 16)
        return value


class DownloadRecordView(BaseModel):
    download_id: str
    url: str
    title: str
    preset: DownloadPreset
    status: DownloadStatus
    extractor: str = ""
    media_id: str = ""
    duration: float | None = None
    thumbnail_url: str | None = None
    start_seconds: float | None = None
    end_seconds: float | None = None
    output_name: str | None = None
    error_code: str | None = None
    error_detail: str | None = None
    created_at: str = ""
    updated_at: str = ""
    progress: DownloadProgress = Field(default_factory=DownloadProgress)

    @classmethod
    def from_record(cls, record: DownloadRecord) -> "DownloadRecordView":
        data = record.model_dump(exclude={"output_path", "extra"})
        data["output_name"] = Path(record.output_path).name if record.output_path else None
        return cls.model_validate(data)
```

Create `app/downloader/__init__.py` with explicit exports:

```python
from app.downloader.models import DownloadPreset, DownloadRecord, DownloadStatus

__all__ = ["DownloadPreset", "DownloadRecord", "DownloadStatus"]
```

- [ ] **Step 4: Add URL/range/path validation**

```python
# app/downloader/validation.py
import ipaddress
import socket
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit


def validate_public_url(url: str, resolver=socket.getaddrinfo) -> str:
    value = url.strip()
    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Only public HTTP(S) URLs are supported")
    hostname = parsed.hostname.rstrip(".").lower()
    if hostname == "localhost" or hostname.endswith(".localhost"):
        raise ValueError("Only public HTTP(S) URLs are supported")
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        addresses = resolver(hostname, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ValueError("URL host could not be resolved") from exc
    for address in addresses:
        ip = ipaddress.ip_address(address[4][0])
        if not ip.is_global:
            raise ValueError("Only public network targets are supported")
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path or "/", parsed.query, ""))


def validate_download_range(
    start: float | None,
    end: float | None,
    duration: float | None,
) -> tuple[float | None, float | None]:
    if start is None and end is None:
        return None, None
    if start is None or end is None:
        raise ValueError("Both start and end times are required")
    start_value, end_value = float(start), float(end)
    if start_value < 0 or end_value <= start_value:
        raise ValueError("Download range must satisfy 0 <= start < end")
    if duration is not None and end_value > duration + 0.001:
        raise ValueError("Download range exceeds media duration")
    return start_value, end_value


def ensure_output_path(downloads_dir: Path, candidate: Path) -> Path:
    root = downloads_dir.resolve()
    resolved = candidate.resolve()
    if not resolved.is_relative_to(root) or not resolved.exists() or not resolved.is_file():
        raise ValueError("Download output is outside the configured directory")
    return resolved
```

- [ ] **Step 5: Add closed command mapping and structured parsers**

Implement `app/downloader/commands.py` with these exact selectors:

```python
import json
from pathlib import Path

from app.downloader.models import DownloadPreset, DownloadPreview, DownloadRecord

FORMAT_SELECTORS = {
    DownloadPreset.BEST_MP4: (
        "bv[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/"
        "bv+ba/b"
    ),
    DownloadPreset.MP4_1080: (
        "bv[height<=1080][ext=mp4]+ba[ext=m4a]/"
        "b[height<=1080][ext=mp4]/"
        "bv[height<=1080]+ba/b[height<=1080]"
    ),
    DownloadPreset.MP4_720: (
        "bv[height<=720][ext=mp4]+ba[ext=m4a]/"
        "b[height<=720][ext=mp4]/"
        "bv[height<=720]+ba/b[height<=720]"
    ),
    DownloadPreset.M4A: "m4a/bestaudio/best",
}


def build_preview_args(binary: Path, url: str) -> list[str]:
    return [
        str(binary),
        "--no-config",
        "--no-playlist",
        "--skip-download",
        "--no-warnings",
        "--print",
        "%(.{id,title,duration,thumbnail,extractor,webpage_url,live_status})j",
        url,
    ]


def build_download_args(
    binary: Path,
    record: DownloadRecord,
    downloads_dir: Path,
    ffmpeg_dir: Path | None,
) -> list[str]:
    args = [
        str(binary),
        "--no-config",
        "--no-playlist",
        "--newline",
        "--windows-filenames",
        "--progress-template",
        'download:YAVERSUB_PROGRESS:%(progress)j',
        "--progress-template",
        'postprocess:YAVERSUB_POSTPROCESS:%(progress)j',
        "--print",
        'after_move:YAVERSUB_FILE:%(filepath)j',
        "-P",
        str(downloads_dir),
        "-o",
        "%(title).180B [%(id)s].%(ext)s",
        "-f",
        FORMAT_SELECTORS[record.preset],
    ]
    if ffmpeg_dir is not None:
        args.extend(["--ffmpeg-location", str(ffmpeg_dir)])
    if record.preset is DownloadPreset.M4A:
        args.extend(["-x", "--audio-format", "m4a"])
    else:
        args.extend(["--merge-output-format", "mp4"])
    if record.start_seconds is not None and record.end_seconds is not None:
        args.extend(["--download-sections", f"*{record.start_seconds}-{record.end_seconds}"])
    return [*args, record.url]


def parse_preview_json(line: str) -> DownloadPreview:
    payload = json.loads(line)
    return DownloadPreview(
        url=str(payload["webpage_url"]),
        extractor=str(payload["extractor"]),
        media_id=str(payload["id"]),
        title=str(payload["title"]),
        duration=payload.get("duration"),
        thumbnail_url=payload.get("thumbnail"),
        live_status=payload.get("live_status"),
    )


def parse_progress_line(line: str) -> tuple[str, dict[str, object]] | None:
    prefixes = {
        "YAVERSUB_PROGRESS:": "download",
        "YAVERSUB_POSTPROCESS:": "postprocess",
    }
    for prefix, phase in prefixes.items():
        if line.startswith(prefix):
            payload = json.loads(line[len(prefix):])
            return phase, payload
    return None


def parse_output_path(line: str) -> str | None:
    prefix = "YAVERSUB_FILE:"
    return json.loads(line[len(prefix):]) if line.startswith(prefix) else None
```

- [ ] **Step 6: Run the focused tests**

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_downloader_models.py -q
```

Expected: all tests pass.

- [ ] **Step 7: Review the task diff and stop for explicit stage/commit approval**

Run:

```powershell
git status --short
git diff -- app/downloader tests/test_downloader_models.py
git diff --check
```

Expected: only Task 1 files plus the already-approved spec/plan are present; no whitespace errors. Do not stage or commit until the user approves this scoped diff.

---

### Task 2: Atomic download store and restart recovery

**Files:**
- Create: `app/downloader/store.py`
- Create: `tests/test_downloader_store.py`

**Interfaces:**
- Consumes: `DownloadRecord`, `DownloadStatus`.
- Produces: `DownloadStore(state_dir: Path, downloads_dir: Path)`.
- Produces: `create(preview: DownloadPreview, request: DownloadCreateRequest) -> DownloadRecord`.
- Produces: `get(download_id: str) -> DownloadRecord`, `list() -> list[DownloadRecord]`, `save(record: DownloadRecord) -> None`.
- Produces: `active() -> DownloadRecord | None`, `resolve_output(record: DownloadRecord) -> Path`.
- Produces: `recover_interrupted_downloads(store: DownloadStore) -> int`.

- [ ] **Step 1: Write failing persistence and recovery tests**

```python
# tests/test_downloader_store.py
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
    record = store.create(preview(), DownloadCreateRequest(url=preview().url, preset="mp4_1080"))
    record.status = DownloadStatus.DOWNLOADING
    store.save(record)
    assert store.get(record.download_id).title == "Example"
    assert store.active().download_id == record.download_id


def test_recovery_interrupts_only_active_records(tmp_path):
    store = DownloadStore(tmp_path / "state", tmp_path / "downloads")
    record = store.create(preview(), DownloadCreateRequest(url=preview().url, preset="best_mp4"))
    record.status = DownloadStatus.POSTPROCESSING
    store.save(record)
    assert recover_interrupted_downloads(store) == 1
    assert store.get(record.download_id).status is DownloadStatus.INTERRUPTED
```

- [ ] **Step 2: Run the focused tests and verify they fail**

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_downloader_store.py -q
```

Expected: collection fails because `app.downloader.store` does not exist.

- [ ] **Step 3: Implement the atomic store**

Implement `app/downloader/store.py` with one JSON file per record, an
`RLock`, UUID-based IDs, UTC timestamps, atomic `.tmp` replacement, descending
updated-time listing, closed ID validation, and safe output resolution:

```python
import json
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path

from app.downloader.models import (
    DownloadCreateRequest,
    DownloadPreview,
    DownloadRecord,
    DownloadStatus,
)
from app.downloader.validation import ensure_output_path

ACTIVE_DOWNLOAD_STATUSES = {DownloadStatus.DOWNLOADING, DownloadStatus.POSTPROCESSING}


def utc_now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def validate_download_id(download_id: str) -> str:
    if not download_id.startswith("download_") or len(download_id) != 41:
        raise ValueError("Invalid download ID")
    int(download_id[9:], 16)
    return download_id


class DownloadStore:
    def __init__(self, state_dir: Path, downloads_dir: Path):
        self.state_dir = state_dir
        self.downloads_dir = downloads_dir
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.downloads_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()

    def path(self, download_id: str) -> Path:
        return self.state_dir / f"{validate_download_id(download_id)}.json"

    def create(self, preview: DownloadPreview, request: DownloadCreateRequest) -> DownloadRecord:
        now = utc_now()
        record = DownloadRecord(
            download_id=f"download_{uuid.uuid4().hex}",
            url=preview.url,
            title=preview.title,
            preset=request.preset,
            status=DownloadStatus.CREATED,
            extractor=preview.extractor,
            media_id=preview.media_id,
            duration=preview.duration,
            thumbnail_url=preview.thumbnail_url,
            start_seconds=request.start_seconds,
            end_seconds=request.end_seconds,
            created_at=now,
            updated_at=now,
        )
        self.save(record)
        return record

    def get(self, download_id: str) -> DownloadRecord:
        path = self.path(download_id)
        if not path.exists():
            raise FileNotFoundError(download_id)
        with self._lock:
            return DownloadRecord.model_validate_json(path.read_text(encoding="utf-8"))

    def list(self) -> list[DownloadRecord]:
        records = []
        for path in self.state_dir.glob("download_*.json"):
            try:
                records.append(DownloadRecord.model_validate_json(path.read_text(encoding="utf-8")))
            except (ValueError, OSError, json.JSONDecodeError):
                continue
        return sorted(records, key=lambda item: item.updated_at, reverse=True)

    def save(self, record: DownloadRecord) -> None:
        record.updated_at = utc_now()
        path = self.path(record.download_id)
        temporary = path.with_suffix(f".{uuid.uuid4().hex}.tmp")
        with self._lock:
            try:
                temporary.write_text(record.model_dump_json(indent=2), encoding="utf-8")
                temporary.replace(path)
            finally:
                if temporary.exists():
                    temporary.unlink()

    def active(self) -> DownloadRecord | None:
        return next((record for record in self.list() if record.status in ACTIVE_DOWNLOAD_STATUSES), None)

    def resolve_output(self, record: DownloadRecord) -> Path:
        if not record.output_path:
            raise FileNotFoundError(record.download_id)
        return ensure_output_path(self.downloads_dir, Path(record.output_path))


def recover_interrupted_downloads(store: DownloadStore) -> int:
    recovered = 0
    for record in store.list():
        if record.status in ACTIVE_DOWNLOAD_STATUSES:
            record.status = DownloadStatus.INTERRUPTED
            record.error_code = "app_restarted"
            record.error_detail = "Uygulama kapandığı için indirme kesildi."
            store.save(record)
            recovered += 1
    return recovered
```

- [ ] **Step 4: Run the store tests**

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_downloader_store.py -q
```

Expected: all tests pass.

- [ ] **Step 5: Review the task diff and stop for explicit stage/commit approval**

Run `git status --short`, `git diff -- app/downloader/store.py tests/test_downloader_store.py`, and `git diff --check`. Do not stage or commit without approval.

---

### Task 3: yt-dlp preview and process lifecycle service

**Files:**
- Create: `app/downloader/service.py`
- Create: `tests/test_downloader_service.py`

**Interfaces:**
- Consumes: command builders/parsers from Task 1 and `DownloadStore` from Task 2.
- Produces: `DownloaderService(store, ytdlp_path, ffmpeg_dir=None, popen_factory=subprocess.Popen)`.
- Produces: `preview(url: str) -> DownloadPreview`.
- Produces: `create_download(request: DownloadCreateRequest) -> DownloadRecord`.
- Produces: `run(download_id: str) -> None`.
- Produces: `cancel(download_id: str) -> DownloadRecord`.
- Produces: `retry(download_id: str) -> DownloadRecord`.
- Produces: `classify_ytdlp_error(text: str) -> tuple[str, str]`.

- [ ] **Step 1: Write fake-process service tests**

Create `tests/test_downloader_service.py` with a fake `Popen` that yields tagged
preview/progress/output lines, records its argument array, supports
`poll/terminate/wait`, and never launches a real program. Cover:

```python
def test_preview_uses_machine_json_and_returns_sanitized_model(service_harness):
    preview = service_harness.service.preview("https://example.com/video")
    assert preview.title == "Example"
    assert "--skip-download" in service_harness.commands[0]


def test_download_updates_progress_and_completes(service_harness, tmp_path):
    record = service_harness.create_record("mp4_1080")
    output = service_harness.downloads_dir / "Example [abc].mp4"
    output.write_bytes(b"video")
    service_harness.stdout_lines[:] = [
        'YAVERSUB_PROGRESS:{"status":"downloading","downloaded_bytes":50,"total_bytes":100,"speed":10,"eta":5}',
        f'YAVERSUB_FILE:{json.dumps(str(output))}',
    ]
    service_harness.service.run(record.download_id)
    completed = service_harness.store.get(record.download_id)
    assert completed.status is DownloadStatus.COMPLETED
    assert completed.progress.percent == 100


def test_second_active_download_is_rejected(service_harness):
    first = service_harness.create_record("best_mp4")
    first.status = DownloadStatus.DOWNLOADING
    service_harness.store.save(first)
    with pytest.raises(ActiveDownloadError):
        service_harness.service.create_download(
            DownloadCreateRequest(url="https://example.com/other", preset="mp4_720")
        )


def test_cancel_stops_registered_process_and_keeps_part_file(service_harness):
    record, process = service_harness.register_running_process()
    cancelled = service_harness.service.cancel(record.download_id)
    assert process.terminated is True
    assert cancelled.status is DownloadStatus.CANCELLED
```

- [ ] **Step 2: Run the focused tests and verify failure**

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_downloader_service.py -q
```

Expected: collection fails because `DownloaderService` is not defined.

- [ ] **Step 3: Implement preview, progress conversion, and bounded errors**

In `app/downloader/service.py`, implement:

```python
import os
import subprocess
import threading
from pathlib import Path

from app.downloader.commands import (
    build_download_args,
    build_preview_args,
    parse_output_path,
    parse_preview_json,
    parse_progress_line,
)
from app.downloader.models import (
    DownloadCreateRequest,
    DownloadProgress,
    DownloadStatus,
)
from app.downloader.store import DownloadStore
from app.downloader.validation import ensure_output_path, validate_download_range, validate_public_url

_PROCESSES: dict[str, subprocess.Popen] = {}
_PROCESS_LOCK = threading.RLock()


class ActiveDownloadError(RuntimeError):
    pass


def classify_ytdlp_error(text: str) -> tuple[str, str]:
    lower = text.lower()
    mappings = [
        (("sign in", "login", "authentication"), "authentication_required", "Bu içerik oturum açmayı gerektiriyor."),
        (("geo", "country", "region"), "region_restricted", "Bu içerik bulunduğunuz bölgede kullanılamıyor."),
        (("requested format",), "format_unavailable", "Seçilen indirme biçimi bu içerikte bulunamadı."),
        (("ffmpeg",), "ffmpeg_error", "FFmpeg birleştirme veya dönüştürme işlemi başarısız oldu."),
        (("no space", "disk full"), "disk_full", "İndirme klasöründe yeterli alan yok."),
        (("unsupported url",), "unsupported_url", "Bu bağlantı yt-dlp tarafından desteklenmiyor."),
    ]
    for needles, code, message in mappings:
        if any(needle in lower for needle in needles):
            return code, message
    return "download_failed", "İndirme tamamlanamadı."


def _progress_from_payload(phase: str, payload: dict[str, object]) -> DownloadProgress:
    downloaded = payload.get("downloaded_bytes")
    total = payload.get("total_bytes") or payload.get("total_bytes_estimate")
    percent = (float(downloaded) / float(total) * 100) if downloaded and total else 0
    return DownloadProgress(
        phase=phase,
        percent=max(0, min(100, percent)),
        downloaded_bytes=downloaded,
        total_bytes=total,
        speed=payload.get("speed"),
        eta=payload.get("eta"),
    )
```

`preview()` must use a 30-second timeout, `shell=False`, capture output, reject
non-zero exit codes through `classify_ytdlp_error`, parse only the final
non-empty JSON line, and return the sanitized `DownloadPreview`.

- [ ] **Step 4: Implement create/run/cancel/retry**

Use `creationflags=subprocess.CREATE_NEW_PROCESS_GROUP` on Windows and
`start_new_session=True` elsewhere. Merge stderr into stdout so both pipes
cannot deadlock, keep only the last 20 bounded non-tagged lines for error
classification, register the process under `_PROCESS_LOCK`, and always remove
it in `finally`.

`run()` must:

1. Mark the record `downloading`.
2. Parse tagged download and post-process progress.
3. Persist at most a practical throttled cadence by reusing the store save
   boundary or a one-second monotonic guard.
4. Resolve the tagged final path inside the configured downloads directory.
5. Mark success only after exit code 0 and a verified file.
6. Preserve `.part` files on cancellation/failure.
7. Mark unhandled exceptions with bounded text and no direct media URLs.

`cancel()` must terminate the full process tree:

```python
def _terminate_process_tree(process: subprocess.Popen) -> None:
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            capture_output=True,
            check=False,
            shell=False,
        )
    else:
        os.killpg(process.pid, 15)
```

`retry()` accepts only `failed`, `cancelled`, or `interrupted`, clears the
bounded error/progress state, and returns a `created` record so the API can add
`run()` as a background task.

- [ ] **Step 5: Run the service tests**

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_downloader_service.py -q
```

Expected: all fake-process tests pass and no network/process outside the fake harness is used.

- [ ] **Step 6: Review the task diff and stop for explicit stage/commit approval**

Run `git status --short`, the scoped diff for `service.py` and its test, and `git diff --check`. Do not stage or commit without approval.

---

### Task 4: FastAPI downloader routes and MP4 job import

**Files:**
- Create: `app/api/downloader_routes.py`
- Create: `tests/test_downloader_api.py`
- Modify: `app/config.py`
- Modify: `app/main.py`
- Modify: `app/api/routes.py` only if extracting a shared pipeline-start helper is required

**Interfaces:**
- Consumes: `DownloaderService`, `DownloadStore`, `JobStore`, `SubtitlePipeline`, translation model validation.
- Produces: the seven `/downloads` endpoints from the design, returning `DownloadRecordView` so internal absolute paths never reach the renderer.
- Produces settings fields: `ytdlp_path`, `downloads_dir`, `download_state_dir`.
- Produces dependency hooks `get_download_store()` and `get_downloader_service()` for test overrides.

- [ ] **Step 1: Write failing endpoint tests with dependency overrides**

Tests must provide temporary settings and a fake service; no real yt-dlp:

```python
def test_preview_returns_sanitized_metadata(client, fake_service):
    response = client.post("/downloads/preview", json={"url": "https://example.com/video"})
    assert response.status_code == 200
    assert response.json()["title"] == "Example"


def test_second_download_returns_409(client, fake_service):
    fake_service.create_error = ActiveDownloadError("active")
    response = client.post("/downloads", json={"url": "https://example.com/video", "preset": "mp4_1080"})
    assert response.status_code == 409


def test_m4a_cannot_create_project(client, completed_m4a):
    response = client.post(
        f"/downloads/{completed_m4a.download_id}/project",
        json={"source_lang": "tr", "target_languages": ["en"]},
    )
    assert response.status_code == 409


def test_completed_mp4_is_copied_into_normal_job_and_pipeline_is_scheduled(
    client, completed_mp4, fake_pipeline
):
    response = client.post(
        f"/downloads/{completed_mp4.download_id}/project",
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
```

- [ ] **Step 2: Run the endpoint tests and verify 404/collection failures**

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_downloader_api.py -q
```

Expected: downloader route imports or endpoints fail.

- [ ] **Step 3: Add downloader settings**

Extend `Settings` in `app/config.py`:

```python
ytdlp_path: Path = Field(default_factory=lambda: Path(getenv("YAVERSUB_YTDLP_PATH", "yt-dlp")))
downloads_dir: Path = Field(default_factory=lambda: Path(getenv("YAVERSUB_DOWNLOADS_DIR", "./downloads")))
download_state_dir: Path = Field(
    default_factory=lambda: Path(getenv("YAVERSUB_DOWNLOAD_STATE_DIR", "./downloads-state"))
)
```

Update `get_settings()` to create `jobs_dir`, `downloads_dir`, and
`download_state_dir`, without requiring the yt-dlp executable to exist.

- [ ] **Step 4: Implement dependency hooks and endpoints**

In `app/api/downloader_routes.py`, create an `APIRouter`, test-overridable
dependencies, and these behaviors:

```python
@router.post("/downloads/preview", response_model=DownloadPreview)
def preview_download(request: DownloadPreviewRequest, service=Depends(get_downloader_service)):
    try:
        return service.preview(request.url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/downloads", response_model=DownloadRecordView, status_code=202)
def create_download(
    request: DownloadCreateRequest,
    background_tasks: BackgroundTasks,
    service: DownloaderService = Depends(get_downloader_service),
):
    try:
        record = service.create_download(request)
    except ActiveDownloadError:
        raise HTTPException(status_code=409, detail="Another download is active")
    background_tasks.add_task(service.run, record.download_id)
    return DownloadRecordView.from_record(record)
```

Implement list/get/cancel/retry with 404 mapping and convert every internal
record through `DownloadRecordView.from_record`. Retry schedules `run()` after
reset. Project import must:

- Require `completed` status and `preset.is_video`.
- Resolve the source through `DownloadStore.resolve_output`.
- Require an extension in existing `VIDEO_EXTENSIONS`.
- Validate the selected translation model with the existing catalog.
- Create a `JobStore` record, copy with `shutil.copy2` into
  `input/original_video{extension}`, set `metadata.files.video` through
  `relative_to_job`, save/update upload progress, and schedule
  `SubtitlePipeline(store, settings).run`.
- Never move or mutate the downloaded source.

- [ ] **Step 5: Register router and restart recovery**

In `app/main.py`:

```python
from app.api.downloader_routes import router as downloader_router
from app.downloader.store import DownloadStore, recover_interrupted_downloads

# Inside lifespan, after settings load:
recover_interrupted_downloads(
    DownloadStore(settings.download_state_dir, settings.downloads_dir)
)

# After existing router registration:
app.include_router(downloader_router)
```

- [ ] **Step 6: Run focused downloader and existing API tests**

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_downloader_models.py tests/test_downloader_store.py tests/test_downloader_service.py tests/test_downloader_api.py tests/test_api.py -q
```

Expected: all selected tests pass. This is local-only; fake downloader dependencies prevent network traffic.

- [ ] **Step 7: Review the task diff and stop for explicit stage/commit approval**

Show full status and the scoped Python/API diff. Do not stage or commit without approval.

---

### Task 5: Electron managed yt-dlp tool manager

**Files:**
- Create: `desktop/main/ytdlp-tool-manager.js`
- Create: `desktop/main/ytdlp-tool-manager.test.js`
- Modify: `vite.main.config.mjs`

**Interfaces:**
- Produces: `createYtDlpToolManager(options)`.
- Produces manager methods `getStatus()`, `checkForUpdate({ force })`, `install()`, and `update()`.
- Consumes injected `fetch`, filesystem, platform, architecture, clock, and tool directory for deterministic tests.

- [ ] **Step 1: Write failing Node tests**

Cover:

```javascript
test("selects only supported official assets", () => {
  assert.equal(assetName("win32", "x64"), "yt-dlp.exe");
  assert.equal(assetName("darwin", "arm64"), "yt-dlp_macos");
  assert.equal(assetName("linux", "x64"), "yt-dlp_linux");
  assert.throws(() => assetName("win32", "arm64"), /unsupported/i);
});

test("rejects checksum mismatch and preserves current binary", async () => {
  const harness = createHarness({ installed: "old-binary", releaseBytes: "new-binary", checksum: "00" });
  await assert.rejects(harness.manager.update(), /checksum/i);
  assert.equal(harness.readInstalled(), "old-binary");
});

test("caches update checks for 24 hours unless forced", async () => {
  const harness = createHarness({ installedVersion: "2026.07.04", latestVersion: "2026.08.01" });
  await harness.manager.checkForUpdate({ force: false });
  await harness.manager.checkForUpdate({ force: false });
  assert.equal(harness.fetchCalls(), 1);
  await harness.manager.checkForUpdate({ force: true });
  assert.equal(harness.fetchCalls(), 2);
});
```

- [ ] **Step 2: Run tests and verify module failure**

Run:

```powershell
node --test desktop/main/ytdlp-tool-manager.test.js
```

Expected: fail because the tool manager module does not exist.

- [ ] **Step 3: Implement official asset and checksum handling**

`desktop/main/ytdlp-tool-manager.js` must:

- Map only `win32/x64`, `darwin/x64`, `darwin/arm64`, `linux/x64`, and
  `linux/arm64` to official asset names.
- Query `https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest`.
- Require a stable date tag matching `/^\d{4}\.\d{2}\.\d{2}$/`.
- Find both the platform asset and `SHA2-256SUMS`.
- Parse the exact asset checksum line.
- Hash downloaded bytes with `crypto.createHash("sha256")`.
- Write `yt-dlp.new`, set executable mode on non-Windows, verify version by
  spawning `[candidate, "--version"]`, rename current to `.old`, rename `.new`
  into place, and restore `.old` if replacement fails.
- Remove `.old` only after the new executable reports the expected version.
- Store only `lastYtDlpCheckAt` and `latestYtDlpVersion` in existing settings;
  never persist release response bodies.

Expose status shaped as:

```javascript
{
  installed: true,
  version: "2026.07.04",
  latestVersion: "2026.08.01",
  updateAvailable: true,
  supported: true,
  busy: false,
  error: null
}
```

- [ ] **Step 4: Add the manager to the Vite main-process bundle**

Extend `vite.main.config.mjs` `commonjsOptions.include` with
`/desktop[\\/]main[\\/]ytdlp-tool-manager\.js$/`.

- [ ] **Step 5: Run manager tests**

Run:

```powershell
node --test desktop/main/ytdlp-tool-manager.test.js
```

Expected: all tests pass without GitHub access because fetch is injected.

- [ ] **Step 6: Review the task diff and stop for explicit stage/commit approval**

Show full status and the scoped Electron manager diff. Do not stage or commit without approval.

---

### Task 6: Electron IPC, backend environment, and safe shell actions

**Files:**
- Modify: `desktop/main/main.js`
- Modify: `desktop/preload/preload.js`
- Modify: `vite.renderer.config.mjs`
- Create: `desktop/main/downloader-integration.test.js`

**Interfaces:**
- Consumes: `createYtDlpToolManager`.
- Produces preload methods: `getYtDlpStatus`, `checkYtDlpUpdate`, `installYtDlp`, `updateYtDlp`, `selectDownloadsDir`, `openDownloadsDir`, `openDownloadedFile(downloadId)`, `showDownloadedFile(downloadId)`.
- Extends backend info with `downloadsDir`, `downloadsDirSource`, and stable yt-dlp path.

- [ ] **Step 1: Add failing source/bundle assertions**

Create `desktop/main/downloader-integration.test.js` using `node:test`,
`node:assert/strict`, and `fs.readFileSync`. Assert that preload contains only
the named narrow operations, main uses `shell: false`, backend environment
includes all three downloader variables, and no IPC accepts a raw executable
or arbitrary output path.

- [ ] **Step 2: Run focused Node tests and verify failure**

Run:

```powershell
node --test desktop/main/downloader-integration.test.js
```

Expected: source assertions fail before the main/preload/Vite wiring exists.

- [ ] **Step 3: Wire settings and backend environment**

In `desktop/main/main.js`:

- Add `defaultDownloadsDir()` as
  `path.join(app.getPath("documents"), "YaverSub", "downloads")`.
- Add `resolveDownloadsDir()` using `YAVERSUB_DOWNLOADS_DIR` override, then
  settings, then default.
- Create the manager under
  `path.join(app.getPath("userData"), "tools", "yt-dlp")`.
- Pass the stable managed executable path even before installation.
- Pass state path
  `path.join(app.getPath("userData"), "downloads")`.
- Restart FastAPI after the download directory changes, but not after install or
  update because the executable path remains stable.

- [ ] **Step 4: Add narrow IPC and preload methods**

Installation/update IPC handlers must return status and never accept URLs,
versions, channels, paths, or command arguments from the renderer.

Directory handlers follow the existing jobs-directory pattern. For file
actions, accept only a `downloadId`, validate the closed ID shape, read the
corresponding JSON record directly from the Electron-owned download state
directory, obtain its internal output path, resolve it under
`backendInfo.downloadsDir`, then call `shell.openPath` or
`shell.showItemInFolder`. Reject path escape and incomplete records. The
FastAPI response model never exposes the absolute output path.

Expose matching preload functions with `ipcRenderer.invoke`.

- [ ] **Step 5: Proxy downloader endpoints in desktop development**

Add:

```javascript
"/downloads": {
  target: backendTarget,
  changeOrigin: true
}
```

to `vite.renderer.config.mjs`.

- [ ] **Step 6: Run focused Node tests**

Run:

```powershell
node --test desktop/main/groq-key-store.test.js desktop/main/ytdlp-tool-manager.test.js desktop/main/downloader-integration.test.js
```

Expected: all selected unit/source tests pass. Record that renderer/main bundle
build validation was not run unless a build was explicitly approved.

- [ ] **Step 7: Review the task diff and stop for explicit stage/commit approval**

Show full status and scoped Electron/preload/Vite diff. Do not stage or commit without approval.

---

### Task 7: React downloader workspace

**Files:**
- Create: `desktop/renderer/src/downloader.jsx`
- Modify: `tests/test_desktop_renderer_source.py`

**Interfaces:**
- Produces: `DownloaderWorkspace({ apiBaseUrl, backendReady, languages, translationModels, onProjectCreated })`.
- Uses only the `/downloads` API and the narrow `window.yaversub` downloader methods.
- Produces UI states: missing/installing, empty, preview, downloading/post-processing, completed, cancelled/interrupted, failed, and MP4 project import.

- [ ] **Step 1: Add failing source-level UI assertions**

Add focused assertions:

```python
def test_desktop_downloader_workspace_has_approved_states_and_actions():
    source = Path("desktop/renderer/src/downloader.jsx").read_text(encoding="utf-8")
    assert "export function DownloaderWorkspace" in source
    assert "En iyi kalite · MP4" in source
    assert "En fazla 1080p · MP4" in source
    assert "En fazla 720p · MP4" in source
    assert "Ses · M4A" in source
    assert "Belirli aralığı indir" in source
    assert "Güncellemeleri denetle" in source
    assert "YaverSub projesi oluştur" in source
    assert "record.preset !== \"m4a\"" in source
    assert "window.yaversub.installYtDlp" in source
    assert "window.yaversub.updateYtDlp" in source
    assert "/downloads/preview" in source
    assert "/cancel" in source
    assert "/retry" in source
```

- [ ] **Step 2: Run the source test and verify missing file failure**

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_desktop_renderer_source.py -q
```

Expected: fail because `downloader.jsx` does not exist.

- [ ] **Step 3: Implement the focused workspace**

`desktop/renderer/src/downloader.jsx` must contain:

- A local JSON request helper with existing error-payload semantics.
- Tool status load on mount.
- Cached update check on mount, manual forced check, and native confirmation
  before install/update.
- Preview form and metadata card.
- Closed preset selector and optional range toggle with numeric/time validation.
- Start, poll every 1 second while active, cancel, retry, and history selection.
- A sidebar section for directory display/open/change and recent records.
- Completion actions through Electron IPC by download ID.
- An MP4-only project form that reuses language/model values passed by props and
  posts to `/downloads/{id}/project`.
- Cleanup of polling timers on unmount.
- No remote `<video>` element and no direct media URL use.

Keep the file organized into the exported
`DownloaderWorkspace({ apiBaseUrl, backendReady, languages,
translationModels, onProjectCreated })` and the internal
`DownloaderSidebar`, `ToolStatus`, `PreviewCard`, `DownloadProgressCard`, and
`ProjectImportForm` components. Each internal component receives only the
display data and callbacks it renders.

Do not add a state-management dependency.

- [ ] **Step 4: Run the focused source test**

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_desktop_renderer_source.py -q
```

Expected: all renderer source assertions pass.

- [ ] **Step 5: Review the task diff and stop for explicit stage/commit approval**

Show full status and scoped renderer component/test diff. Do not stage or commit without approval.

---

### Task 8: Desktop navigation integration and visual styling

**Files:**
- Modify: `desktop/renderer/src/main.jsx`
- Modify: `desktop/renderer/src/styles.css`
- Modify: `tests/test_desktop_renderer_source.py`

**Interfaces:**
- Consumes: `DownloaderWorkspace` from Task 7.
- Reuses the existing currently-unused `activeTab` state with exact values `project` and `downloader`.
- Preserves hash-routed edit workspace behavior.

- [ ] **Step 1: Add failing integration assertions**

Assert that `main.jsx` imports `DownloaderWorkspace`, renders labels
`Projeler`/`İndirici`, mounts downloader only when
`activeTab === "downloader"`, passes backend/language/model data, and does not
render downloader in `route.view === "edit"`.

Assert the stylesheet defines stable classes for `.modeSwitch`,
`.downloaderShell`, `.downloaderSidebar`, `.downloaderWorkspace`,
`.downloadPreviewCard`, `.downloadProgress`, and a narrow-screen rule.

- [ ] **Step 2: Run focused source tests and verify failure**

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_desktop_renderer_source.py -q
```

Expected: new integration assertions fail.

- [ ] **Step 3: Integrate the mode switch without changing project behavior**

Import `DownloaderWorkspace`. Place the two-button mode switch directly below
the brand block. When downloader is active, render the downloader component as
the app body and hide the project upload/sidebar/dashboard. When returning to
projects, preserve the active job and project form state. Edit hash routes
continue to return early before the mode switch content.

When `onProjectCreated(job)` fires, set the active job, refresh jobs, switch to
`project`, and navigate with `setJobHash(job.job_id)`.

- [ ] **Step 4: Add styles matching the approved mockup**

Use the existing green/cream/coral palette and typography. Maintain the current
minimum desktop size, readable focus states, reduced-motion compatibility, and
scroll behavior. Do not restyle unrelated project panels.

- [ ] **Step 5: Run focused renderer tests**

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_desktop_renderer_source.py -q
```

Expected: all renderer source assertions pass.

- [ ] **Step 6: Optional build only after explicit approval**

If the user explicitly approves a renderer build:

```powershell
npm run desktop:build
```

Expected: Vite exits 0 and updates generated `app/static/desktop` output. Treat
generated output according to current repository policy; do not stage it
without scoped approval.

- [ ] **Step 7: Review the task diff and stop for explicit stage/commit approval**

Show full status and scoped main/styles/test diff. Report whether the build was
not run or its actual result. Do not stage or commit without approval.

---

### Task 9: Documentation, license notices, ignore rules, and final focused verification

**Files:**
- Modify: `README.md`
- Modify: `docs/feature.md`
- Modify: `docs/tech.md`
- Modify: `THIRD_PARTY_NOTICES.md`
- Modify: `.gitignore`
- Modify: `.npmignore`
- Verify: all downloader implementation/test files from Tasks 1–8

**Interfaces:**
- Documents the exact shipped behavior and remaining distribution review.

- [ ] **Step 1: Add a failing documentation/source assertion**

Add assertions in a focused test that public docs mention:

- `Documents/YaverSub/downloads`.
- Four presets and optional range behavior.
- Public-only/no-cookie limitation.
- User-confirmed stable yt-dlp installation/update.
- yt-dlp license/third-party binary review.

- [ ] **Step 2: Run the focused assertion and verify failure**

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_desktop_renderer_source.py -q
```

Expected: documentation assertions fail before edits.

- [ ] **Step 3: Update user and technical documentation**

Document installation consent, status/update UI, output folder selection,
preview metadata, presets, keyframe-aligned range limitation, progress,
cancel/retry, MP4-only project import, M4A behavior, public-only scope, and
local-sensitive history.

Add the API endpoints and Electron/FastAPI responsibility split to technical
docs. Do not expose personal paths, sample private URLs, logs, or downloaded
titles.

- [ ] **Step 4: Update license and ignore coverage**

Add yt-dlp's Unlicense attribution and state that official standalone assets
contain their own `THIRD_PARTY_LICENSES`; published binaries require exact
artifact SBOM/license review.

Check existing ignore coverage with:

```powershell
git check-ignore -v downloads downloads-state tools
```

Add these narrow runtime patterns to `.gitignore`:

```gitignore
/downloads/
/downloads-state/
/tools/
*.part
*.ytdl
```

Add the same repository-relative directories and partial-download suffixes to
`.npmignore`. Do not add broader patterns that could hide source files.

- [ ] **Step 5: Run all focused local-only tests**

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_downloader_models.py tests/test_downloader_store.py tests/test_downloader_service.py tests/test_downloader_api.py tests/test_api.py tests/test_desktop_renderer_source.py -q
node --test desktop/main/groq-key-store.test.js desktop/main/ytdlp-tool-manager.test.js desktop/main/downloader-integration.test.js
```

Expected: all selected tests pass with no external traffic.

- [ ] **Step 6: Run static hygiene checks**

Run:

```powershell
git diff --check
git status --short --untracked-files=all
rg -n "TBD|TODO|FIXME|C:\\Users\\|gsk_|api[_-]?key\\s*[:=]|password\\s*[:=]|token\\s*[:=]" app desktop tests README.md docs THIRD_PARTY_NOTICES.md
```

Expected: no whitespace errors, no unintended runtime/generated files, and no
secret/PII values. Review matches such as documentation words rather than
blindly assuming every match is a leak.

- [ ] **Step 7: Optional approved real smoke tests**

Do not run by default. If the user separately approves a real network test, use
one public non-sensitive URL, preview metadata first, explain that the request
contacts the remote site, and choose the smallest possible download/range. Do
not use Groq or user media.

- [ ] **Step 8: Final scoped diff review and approval gate**

Before any stage/commit:

```powershell
git status --short --branch
git diff --stat
git diff
git diff --check
git check-ignore -v .superpowers downloads downloads-state tools jobs
git config user.name
git config user.email
```

Report:

- Exact files changed.
- Exact focused tests run and their results.
- Builds/packages/real network tests not run.
- Remaining platform, packaging, license, or external-service risks.
- Secret/PII scan result without echoing any discovered secret value.

Only after the user reviews this full scoped diff and explicitly approves
staging/commit may the executor run:

```powershell
git add -- .gitignore .npmignore README.md THIRD_PARTY_NOTICES.md `
  app/config.py app/main.py app/api/downloader_routes.py app/downloader `
  desktop/main/main.js desktop/main/downloader-integration.test.js `
  desktop/main/ytdlp-tool-manager.js desktop/main/ytdlp-tool-manager.test.js `
  desktop/preload/preload.js desktop/renderer/src/downloader.jsx `
  desktop/renderer/src/main.jsx desktop/renderer/src/styles.css `
  docs/feature.md docs/tech.md `
  docs/superpowers/specs/2026-07-24-yt-dlp-downloader-design.md `
  docs/superpowers/plans/2026-07-24-yt-dlp-downloader.md `
  tests/test_downloader_models.py tests/test_downloader_store.py `
  tests/test_downloader_service.py tests/test_downloader_api.py `
  tests/test_desktop_renderer_source.py vite.main.config.mjs vite.renderer.config.mjs
git commit -m "feat: add managed yt-dlp video downloader"
```

Push remains a separate explicit permission.
