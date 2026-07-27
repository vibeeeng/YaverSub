# YaverSub yt-dlp Video Downloader Design

Date: 2026-07-24

## Summary

YaverSub Desktop will gain a dedicated video downloader workspace backed by
yt-dlp. A user pastes a public media URL, previews metadata without downloading
the media, selects a supported output preset and an optional time range, and
starts a background download. Completed files can be opened, shown in their
folder, or imported into the existing YaverSub transcription and translation
pipeline.

The first version is limited to the Electron + React desktop surface. The
existing FastAPI-served vanilla web UI remains unchanged.

## Goals

- Provide a first-class UI for the user's common yt-dlp workflows.
- Fetch a thumbnail, title, duration, source site, and basic availability
  information before downloading.
- Support best-quality MP4, MP4 up to 1080p, MP4 up to 720p, M4A audio, and an
  optional start/end time range.
- Show download percentage, speed, ETA, post-processing state, cancellation,
  completion, and readable failures.
- Keep downloads under `Documents/YaverSub/downloads` by default and allow the
  user to choose another folder.
- Allow a completed download to become a normal YaverSub project without
  exposing an arbitrary local path to the renderer.
- Install and update an app-managed stable yt-dlp executable only after user
  confirmation.

## Non-goals

- Playing the remote video stream inside YaverSub.
- Playlists or batch downloads.
- Browser cookies, authenticated sessions, private videos, paid content, or
  account-based downloads.
- Arbitrary yt-dlp command input, custom format expressions, output templates,
  or output paths.
- Nightly or master yt-dlp update channels.
- Multiple concurrent downloads.
- Adding the downloader to the vanilla web UI.

## Approved user experience

### Navigation and layout

The desktop sidebar receives a top-level `Projeler / İndirici` switch. The
downloader uses a separate workspace instead of sharing the project dashboard.
The sidebar shows the configured download directory and recent download
records. The main area shows URL input, yt-dlp status, preview content, download
controls, and the active task.

This preserves the existing project workflow while giving long-running
downloads enough space for progress and history.

### Workspace states

1. **Empty:** URL input, yt-dlp installation/version status, download directory,
   recent history, and manual update check are visible.
2. **Preview:** The workspace shows the remote thumbnail, title, source site,
   duration, output preset, and optional range controls.
3. **Downloading:** The workspace shows percentage, bytes when known, speed,
   ETA, current download/post-processing phase, and a cancel action.
4. **Completed:** The workspace offers `Dosyayı aç` and `Klasörde göster`.
   Downloads created with an MP4 preset also offer
   `YaverSub projesi oluştur`; M4A output does not because the existing job
   pipeline accepts video input.
5. **Failed, cancelled, or interrupted:** The record remains in history with a
   readable explanation and a retry action when retry is safe.

### Output presets

The UI exposes only these application-owned presets:

- Best available MP4.
- Best available MP4 with height at or below 1080p.
- Best available MP4 with height at or below 720p.
- M4A audio.
- Optional `start` and `end` time values applied to any preset.

Format selectors prefer MP4 video and M4A audio and fall back only through
predefined selectors maintained by YaverSub. Video and audio streams are merged
to MP4 through FFmpeg where required. Audio mode uses yt-dlp's FFmpeg
post-processor to produce M4A.

Time-range downloads use yt-dlp's `--download-sections "*start-end"` behavior.
The first version does not force keyframes at cuts because that requires a slow
re-encode. The UI will state that cut boundaries may align to nearby keyframes
and therefore may not be frame-exact.

### Import into YaverSub

For downloads created with an MP4 preset, `YaverSub projesi oluştur` opens
project settings for source language, target languages, translation
enabled/disabled, and translation model. On confirmation, the backend copies
the completed video into a new job's normal input layout and starts the existing
pipeline. The downloaded source remains in the downloads directory. M4A
downloads do not expose this action.

## Architecture

### Electron tool manager

Electron owns platform integration and the managed executable:

- Resolve an app-writable tool directory under Electron `userData`.
- Install the correct official stable yt-dlp asset for the current supported
  desktop platform and architecture.
- Persist the selected downloads directory in the existing desktop settings.
- Check for stable updates, download official checksum metadata, verify SHA-256,
  and replace the executable atomically.
- Expose narrow preload APIs for status, install, update, directory selection,
  opening a completed file, and showing it in its folder.
- Pass `YAVERSUB_YTDLP_PATH`, `YAVERSUB_DOWNLOADS_DIR`, and
  `YAVERSUB_DOWNLOAD_STATE_DIR` to the FastAPI child process.

The renderer never receives a general-purpose process execution API or an
arbitrary filesystem API.

### FastAPI downloader domain

A separate downloader module owns:

- URL and range validation.
- Metadata extraction.
- Preset-to-argument mapping.
- Process lifecycle, structured progress parsing, cancellation, and
  interruption recovery.
- Persistent download records and history.
- Safe import of a completed record into the existing job pipeline.

The downloader does not become part of the transcription pipeline. The two
domains meet only at the explicit completed-download import operation.

### React workspace

The React renderer owns presentation state and calls only typed Electron bridge
methods or loopback FastAPI endpoints. It polls the active download using the
same general approach as existing YaverSub jobs. Downloader UI should be split
into focused components instead of extending the already large desktop
renderer component with all downloader behavior inline.

### Persistence

Media files and yt-dlp `.part` files live in the selected downloads directory.
Download records live in the separate app state directory so the output folder
is not cluttered with YaverSub metadata. A record includes:

- Stable download ID and lifecycle status.
- Sanitized source URL, extractor/site, media ID, title, duration, and thumbnail
  URL.
- Selected preset and optional range.
- Progress summary and timestamps.
- Final filename/path or a bounded error summary.

These records and URLs are local sensitive data. They are not uploaded, printed
in normal logs, or included in public fixtures.

## yt-dlp lifecycle

### First use

If the managed executable is absent, the downloader workspace explains that
yt-dlp is required and offers `Kur`. No executable is downloaded before the
user confirms. Installation uses only official yt-dlp GitHub release assets and
official checksum data.

If the current platform or architecture lacks a supported official asset, the
feature reports that limitation without changing the existing YaverSub
platform coverage or silently using an unverified binary.

### Update checks

- Opening the downloader workspace triggers a cached stable-release check at
  most once every 24 hours.
- `Güncellemeleri denetle` bypasses the cache.
- An extraction error that plausibly indicates an outdated extractor can offer
  an immediate recheck.
- A newer version produces an old-to-new confirmation prompt.
- Declining an update keeps the current executable usable.
- Offline or GitHub failures do not block an otherwise usable installed
  version.
- Missing or mismatched checksums abort installation/update.
- The first version never silently updates and never switches release channels.

### Process execution

yt-dlp is started without a shell and receives an argument array. Every
operation includes application-controlled equivalents of:

- No user/system config loading.
- Single-video mode.
- Machine-readable JSON for preview.
- Structured newline progress for downloads.
- A fixed downloads directory and bounded, Windows-safe title/ID output
  template.
- An explicit FFmpeg location when YaverSub has resolved one.

Direct media URLs, headers, cookies, and the full unfiltered metadata payload
are not persisted or logged.

## API design

The FastAPI surface adds:

- `POST /downloads/preview` — validate a URL and return sanitized preview
  metadata without downloading.
- `POST /downloads` — create the single active download from a preview URL,
  preset, and optional time range.
- `GET /downloads` — list local download records.
- `GET /downloads/{download_id}` — return one record and progress.
- `POST /downloads/{download_id}/cancel` — stop the active process tree and mark
  the record cancelled.
- `POST /downloads/{download_id}/retry` — retry or resume a safe failed,
  cancelled, or interrupted record.
- `POST /downloads/{download_id}/project` — validate a completed MP4 record and
  create a normal YaverSub job using submitted project/language/translation
  settings. M4A records return `409 Conflict`.

One active download is allowed in the first version. A second start request
returns `409 Conflict` with the active record. Preview requests may still run
while a download is active.

The Electron bridge adds narrow operations for tool status/install/update and
download directory/file shell integration. Tool installation and update are not
exposed as general FastAPI endpoints.

## Validation and security

- Accept only `http` and `https` source URLs.
- Reject loopback, private, link-local, unspecified, and local-hostname targets
  before invoking yt-dlp.
- Reject file, data, JavaScript, and other URL schemes.
- Force single-video behavior for playlist-shaped URLs.
- Disable config loading and never request browser cookies.
- Validate preset identifiers against a closed enum.
- Parse start/end values into seconds, require non-negative values and
  `start < end`, and require the range to fit known media duration.
- Keep output directories and templates application-owned.
- Resolve and verify completed paths remain inside the configured downloads
  directory before opening, importing, or returning them.
- Limit persisted and user-visible stderr text; never echo secrets or direct
  media URLs.
- Stop the entire child process tree on cancellation or application shutdown.
- Treat records left active after restart as interrupted while retaining `.part`
  files for an explicit retry/resume.

The feature does not attempt to bypass access controls. Users remain
responsible for downloading only content they are authorized to access.

## Error handling

The UI distinguishes at least:

- yt-dlp missing, installing, update available, updating, and checksum failure.
- Invalid or unsafe URL.
- Unsupported extractor/site.
- Removed or unavailable media.
- Authentication, age, membership, or region restriction.
- Requested format unavailable.
- Invalid time range.
- FFmpeg missing or merge/post-processing failure.
- Network interruption and retryable fragment failure.
- Disk full, permission error, or output path failure.
- Cancelled or interrupted download.
- Unknown bounded technical failure with an expandable detail.

Version-check failure is non-blocking when the installed executable is usable.
Installation/update failure never deletes the last verified working
executable.

## Testing

Default automated tests use no real media, external API, GitHub, or yt-dlp
network traffic.

### Python

- Unit tests for URL/range validation, private-network rejection, preset
  argument mapping, safe output paths, metadata sanitization, structured
  progress parsing, and error classification.
- Service tests with a fake executable/process for success, merge phases,
  cancellation, retry/resume, interruption recovery, and one-active-download
  enforcement.
- FastAPI tests for request validation, response models, `409` behavior,
  history, cancellation, retry, and completed-download project import.

### Electron

- Tests for tool directory resolution, platform asset selection, version
  comparison, 24-hour cache behavior, official release validation, checksum
  failure, atomic replacement, settings persistence, and narrow IPC handlers.
- Tests that an update failure preserves the previous executable.

### React

- Focused tests or source-level assertions for empty, install, preview,
  downloading, completed, cancelled, interrupted, and failure states.
- Interaction coverage for preset selection, optional ranges, update consent,
  cancellation, retry, directory actions, and project creation.

A real yt-dlp network smoke test requires separate user approval and must use a
public, non-sensitive URL. Build, package, and broad test commands likewise
remain opt-in under repository rules; implementation validation will prefer the
smallest relevant commands.

## Documentation and licensing

- Document yt-dlp and FFmpeg requirements, managed-install behavior, download
  location, supported presets, public-only limitation, and update controls.
- Add yt-dlp and any distributed executable notices to third-party licensing
  documentation.
- Before shipping a binary, review the exact yt-dlp asset's bundled
  `THIRD_PARTY_LICENSES` and the project's transitive SBOM.
- Keep downloaded media, history, `.part` files, and tool binaries out of Git.

## Acceptance criteria

- A fresh desktop user can install verified stable yt-dlp after explicit
  confirmation.
- A supported public URL produces a metadata-only preview.
- All four output presets generate application-owned arguments and save into
  the configured downloads directory.
- Optional ranges are validated and passed to yt-dlp without forced re-encode.
- One download at a time exposes reliable progress, cancellation, retry/resume,
  completion, and failure states.
- Completed files can be opened and shown in their folder; completed MP4
  downloads can also be copied into a normal YaverSub job.
- Update checks are cached, stable-only, non-blocking, checksum-verified, and
  never silently applied.
- The vanilla web UI and existing project/job behavior remain unchanged.
- Automated tests do not contact external services by default.

## References

- yt-dlp README: <https://github.com/yt-dlp/yt-dlp/blob/master/README.md>
- yt-dlp installation wiki:
  <https://github.com/yt-dlp/yt-dlp/wiki/Installation>
