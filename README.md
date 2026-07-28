# YaverSub

[![License: GPL-3.0-only](https://img.shields.io/badge/License-GPL--3.0--only-blue.svg)](LICENSE)

YaverSub is a local-first application that transcribes video, translates text into different languages, lets you edit subtitles, and produces SRT files or subtitled MP4 output.

Your videos and project outputs remain on the local file system. Audio chunks may be sent to the Groq API during transcription, and text may be sent during translation. Audio extraction, subtitle generation, and video rendering run locally with ffmpeg.

![Video upload, workflow, outputs, preview, and subtitle editing areas in the YaverSub desktop app](docs/assets/yaversub-desktop.png)

_Clean desktop view; it contains no real user project, file path, or API key._

## What You Can Do

- Process `.mp4`, `.mov`, `.webm`, or `.mkv` videos from your computer.
- Create timestamped transcripts from long videos.
- Translate into multiple languages while preserving segment timing.
- Export JSON, TXT, and SRT files for Source and Target languages.
- Edit subtitle text and timing inside the application.
- Burn selected subtitles into a video and render an MP4.
- Download video or audio from a public link in the desktop app.
- Store projects and generated files locally.

## Workflow

```text
Upload or download a video
        ↓
Select Source and Target languages
        ↓
Create the Transcript and Translation
        ↓
Review and edit Subtitles
        ↓
Download SRT / TXT / JSON or render a subtitled MP4
```

You can use YaverSub in two ways:

| Interface | When should you use it? |
| --- | --- |
| **Desktop app** | Recommended for all features, the Video Downloader, and local folder management. |
| **Web interface** | Use the video upload and subtitle generation workflow without installing Electron. |

## Requirements

| Requirement | Why is it needed? |
| --- | --- |
| Git | Clone the repository from GitHub |
| Python 3.11+ | FastAPI backend and subtitle pipeline |
| ffmpeg and ffprobe | Audio extraction, MP4 concatenation, and rendering |
| Groq API key | Real transcription and translation |
| Node.js 22+ and npm 10+ | Desktop app only |

You do not need Node.js or npm if you only use the web interface. The desktop Video Downloader requires ffmpeg for MP4 merging and M4A conversion.

## Quick Setup

> YaverSub currently runs from source. The packaged desktop app does not yet bundle the Python runtime and Python dependencies.

First, confirm that the basic tools are available from your terminal:

```bash
git --version
python --version
ffmpeg -version
ffprobe -version
```

For the desktop app, also run:

```bash
node --version
npm --version
```

### 1. Clone the Repository

```bash
git clone https://github.com/vibeeeng/YaverSub.git
cd YaverSub
```

### 2. Prepare the Python Environment

```bash
python -m venv .venv
```

Windows PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
```

Linux:

```bash
. .venv/bin/activate
python -m pip install -e .
```

### 3. Configure the Groq API Key

Linux:

```bash
cp .env.example .env
```

Windows PowerShell:

```powershell
Copy-Item .env.example .env
```

Then fill in the following field in `.env`:

```txt
GROQ_API_KEY=your_groq_api_key
```

When using the desktop app, you can securely save the key from the **Groq API** section instead of using `.env`.

### 4A. Run the Web Interface

Start the backend:

```bash
yaversub-dev
```

Open this address in your browser:

```txt
http://127.0.0.1:8000/
```

This mode runs only the FastAPI backend and vanilla web interface.

### 4B. Run the Desktop App

Install the Node packages before the first run:

```bash
npm ci
```

Start the application:

```bash
npm start
```

`npm start` automatically starts the Electron window, Vite renderer server, and FastAPI backend. If Electron reports a sandbox error on Ubuntu, see [Troubleshooting](#troubleshooting).

The desktop backend resolves Python in this order:

```txt
YAVERSUB_PYTHON
.venv/Scripts/python.exe  # Windows
.venv/bin/python          # Linux
system python/python3
```

## Step-by-Step Usage

There are three ways to add video to YaverSub:

1. Select a video file from your computer.
2. Create a montage project from clips in multiple local videos.
3. Download an MP4 from a public link with the desktop **Downloader**.

All three paths lead to the same subtitle generation, editing, and export workflow.

### 1. Use a Video from Your Computer

1. Open the desktop app with `npm start` or the web interface with `yaversub-dev`.
2. Enter an optional Project name on the **Projects** tab.
3. Use the file picker to select an `.mp4`, `.mov`, `.webm`, or `.mkv` video.
4. Set the spoken language under **Source language**.
5. Select one or more **Target languages** if you want a Translation. Disable **Enable translation** if you only want Source-language Subtitles.
6. Select **Upload**.
7. Follow upload, audio extraction, chunking, Transcript, Translation, and SRT stages in the **Workflow** panel.
8. When processing completes, download the file you want from **Outputs**.

> Real transcription and translation require a valid Groq API key. Configure it in `.env` or save it securely from the desktop app's **Groq API** section.

### 2. Create a Montage Project

1. Open the **Montage** tab in the desktop app. The Montage editor opens in the wide workspace on the right.
2. Follow the `Add videos → Create clips → Arrange and submit` guide at the top.
3. Add 1-20 local videos and select the Source you want to Preview.
4. Set In/Out points with the large player or time fields, then select **Add clip**. You can add multiple clips from the same Source.
5. Use **Up** and **Down** on the Timeline to place clips in their final order.
6. Review Project, language, Translation, and output profile settings, then select **Create montage**.
7. Explanations appear when you hover over a help icon or focus it with the keyboard.
8. The Montage renders after its Sources are validated. Transcription and Translation start only after the validated Montage is published as `input/source.mp4`.

| Profile | Resolution | FPS |
| --- | ---: | ---: |
| `landscape_1080p30` | 1920×1080 | 30 |
| `portrait_1080p30` | 1080×1920 | 30 |
| `square_1080p30` | 1080×1080 | 30 |

The Source image keeps its aspect ratio, fits within the target canvas, and uses solid black for remaining space; no crop or blur is applied. The final MP4 is normalized to H.264 `yuv420p` video and AAC 48 kHz stereo audio. Clips without an audio stream receive silence of the same duration.

The first version supports hard cuts only and rejects HDR Sources. Limits are 30 clips, at least 100 ms per clip, and 2 hours of total output. `MAX_UPLOAD_MB` sets the upload limit for each Source, `MAX_MONTAGE_TOTAL_UPLOAD_MB` sets it for all Sources, and `MIN_FREE_DISK_MB` sets the free disk space to preserve.

If GPU rendering fails, the Montage retries once with CPU `libx264`. If rendering fails or the app closes, select **Resume** to use the Montage retry endpoint without uploading the Sources again.

### 3. Download Video from a Public Link

The Video Downloader is available only in the desktop app.

![Public link Preview, MP4 quality, and time-range options in the YaverSub Video Downloader](docs/assets/yaversub-downloader.png)

_The title and URL are synthetic documentation examples; no request was sent to an external service._

1. Open the **Downloader** tab in the desktop app.
2. If **yt-dlp installation required** appears, select **Install** and approve downloading the official stable release. If a working yt-dlp exists on the system `PATH`, the app uses it and skips this step.
3. Enter a public HTTP/HTTPS video URL that does not require authentication.
4. Select **Preview** to review the video title and duration.
5. Select an output format:

   - **Best quality - MP4:** Best available MP4 video and audio.
   - **Up to 1080p - MP4:** Limits resolution to 1080p.
   - **Up to 720p - MP4:** Limits resolution to 720p.
   - **Audio - M4A:** Downloads audio only.

6. To download only part of the video, enable **Download a specific range** and enter Start and End times. Use **Until the end of the video** to leave the End time open.
7. Select **Start download** and follow progress on screen.
8. On a completed MP4 record, select **Create a YaverSub project**.
9. Set Source and Target languages, create the Project, and continue through the normal Subtitles workflow.

Important limitations:

- The Downloader accepts individual public URLs only.
- Playlists, cookies, account sessions, usernames, and passwords are not supported.
- Cut points may move to the nearest keyframe; millisecond input does not guarantee frame accuracy.
- M4A records cannot be imported into a YaverSub video Project.
- An active download can be cancelled; interrupted or failed records can be retried.

Downloaded files are stored under `Documents/YaverSub/downloads` by default. You can change this folder from the app or open it in the system file manager.

### 4. Review Subtitles and Export Output

![SRT and MP4 outputs, render controls, and bilingual Subtitle Editor in a completed YaverSub Project](docs/assets/yaversub-subtitle-export.png)

_Synthetic example Project; it contains no real media, user text, or local file path._

1. Download JSON, TXT, or SRT files for Source and Target languages from **Outputs**.
2. Select the Target language in **Subtitle Editor**.
3. Edit the Start/End times or text of Source and Translation segments.
4. Select **Save** to keep your changes. The original Transcript is preserved; edits are written to separate files.
5. Review subtitle style, position, size, colors, and background in **Studio Preview**.
6. In **Export / Render**, select **Render** beside the language.
7. When rendering completes, use the relevant MP4 link under **Outputs**.

Runtime outputs are written under `jobs/` by default. In desktop mode, when `JOBS_DIR` is not set, the app may use `Documents/YaverSub/jobs` as the user output folder.

The desktop app first uses its managed yt-dlp copy, or a working yt-dlp executable on the system `PATH` if no managed copy exists. YaverSub does not modify the system copy. The managed copy is installed or updated from the official stable release source only with explicit user approval. Download history and URLs are treated as local, sensitive data.

## Configuration

The application is configured through `.env` and environment variables:

```txt
GROQ_API_KEY=your_groq_api_key_here
JOBS_DIR=./jobs
YAVERSUB_PYTHON=
YAVERSUB_YTDLP_PATH=
YAVERSUB_DOWNLOADS_DIR=
YAVERSUB_DOWNLOAD_STATE_DIR=
MAX_UPLOAD_MB=2000
MAX_MONTAGE_TOTAL_UPLOAD_MB=10000
MIN_FREE_DISK_MB=1024
CHUNK_DURATION_SECONDS=240
CHUNK_OVERLAP_SECONDS=3
GROQ_MAX_AUDIO_MB=25
GROQ_TRANSCRIPTION_MODEL=whisper-large-v3-turbo
GROQ_TRANSCRIPTION_TIMEOUT_SECONDS=180
GROQ_CHAT_MODEL=qwen/qwen3-32b
GROQ_TRANSLATION_TIMEOUT_SECONDS=120
GROQ_TRANSLATION_BATCH_SIZE=24
GROQ_TRANSLATION_MAX_BATCH_TOKENS=1200
GROQ_TRANSLATION_MAX_WORKERS=3
GROQ_RATE_LIMIT_MAX_WAIT_SECONDS=90
GROQ_RATE_LIMIT_MAX_BATCH_WAIT_SECONDS=120
JOB_STALE_SECONDS=900
```

Important notes:

- Do not commit `.env`.
- Keep `jobs/`, generated build outputs, and cache files out of Git.
- Real Groq operations require `GROQ_API_KEY`.
- For long videos, Translation processes batches for each Target language with controlled parallelism. `GROQ_TRANSLATION_BATCH_SIZE` sets the segment limit, `GROQ_TRANSLATION_MAX_BATCH_TOKENS` sets the estimated token limit, and `GROQ_TRANSLATION_MAX_WORKERS` sets the number of concurrent batches.
- Rendering requires ffmpeg on the system `PATH`.

## API Summary

Core endpoints:

```txt
GET  /health
GET  /
GET  /desktop
GET  /translation-models
GET  /jobs
POST /jobs
POST /jobs/montage
GET  /jobs/{job_id}
POST /jobs/{job_id}/resume
POST /jobs/{job_id}/montage/retry
DELETE /jobs/{job_id}
GET  /jobs/{job_id}/thumbnail
GET  /jobs/{job_id}/video
GET  /jobs/{job_id}/download/{kind}?lang={lang}
POST /jobs/{job_id}/subtitles/{lang}/upload
GET  /jobs/{job_id}/subtitles/{lang}/edit
PUT  /jobs/{job_id}/subtitles/{lang}/edit
GET  /jobs/{job_id}/edit/{lang}/preview
POST /jobs/{job_id}/render/{lang}
POST /jobs/{job_id}/separate/{lang}
POST /jobs/{job_id}/edit/{lang}/imports
POST /jobs/{job_id}/edit/{lang}/replace-audio
POST /jobs/{job_id}/edit/{lang}/concat
POST /jobs/{job_id}/edit/{lang}/transform
DELETE /jobs/{job_id}/edit/{lang}
POST /downloads/preview
POST /downloads
GET  /downloads
GET  /downloads/{download_id}
POST /downloads/{download_id}/cancel
POST /downloads/{download_id}/retry
POST /downloads/{download_id}/project
```

`POST /jobs` accepts `multipart/form-data`:

```txt
file: video file
project_name: optional project name
source_lang: source language code
target_languages: comma-separated target languages, for example "en,tr,es"
translation_model: optional Groq chat model id
```

In addition to common Project and language fields, `POST /jobs/montage` accepts repeated `files` video fields and a versioned `timeline` JSON manifest. `POST /jobs/{job_id}/montage/retry` requeues a failed or interrupted Montage with its saved manifest and Sources.

Download `kind` values:

```txt
source_json
source_txt
source_srt
translation
subtitle
render
edited_video
separated_video
separated_audio
```

`translation`, `subtitle`, `render`, `edited_video`, `separated_video`, and
`separated_audio` require the `lang` query parameter.

## Development

To install test tools:

```bash
python -m pip install -e ".[dev]"
```

To run focused tests or the complete test suite:

```bash
make test
```

Run pytest directly on Windows:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Check the desktop renderer build:

```bash
npm run desktop:build
```

Package the desktop app:

```bash
npm run desktop:package
```

Note: Packaging includes backend sources but does not yet bundle the Python runtime or Python dependencies. The packaged desktop app requires a suitable Python environment on the target machine, or a Python executable path supplied through `YAVERSUB_PYTHON`.

## Troubleshooting

`electron-forge: not found`

```bash
npm ci
```

`yaversub-dev: command not found`

```bash
.venv/bin/python -m pip install -e ".[dev]"
```

Windows:

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

`ffmpeg_ready: false`

- ffmpeg/ffprobe is not installed or is not on `PATH`.
- Linux: `sudo apt install ffmpeg`
- Windows: Add the ffmpeg binary folder to the `PATH` environment variable.

Ubuntu Electron sandbox error:

```bash
ELECTRON_DISABLE_SANDBOX=1 npm start
```

or permanent permissions:

```bash
sudo chown root:root node_modules/electron/dist/chrome-sandbox
sudo chmod 4755 node_modules/electron/dist/chrome-sandbox
```

## Public Release Notes

- Do not commit `.env`, API keys, generated outputs, or user videos.
- Tests must not make real Groq calls; provider behavior must be mocked.
- The Source Transcript is preserved; Subtitle edits are written to separate files.

## License

YaverSub source code is licensed under [`GPL-3.0-only`](LICENSE).

Project dependencies retain their own licenses.
See [Third-Party Notices](THIRD_PARTY_NOTICES.md) for yt-dlp and managed release artifacts.

## Project Policies

- [Security](SECURITY.md)
- [Contributing](CONTRIBUTING.md)
- [Code of Conduct](CODE_OF_CONDUCT.md)
- [Trademarks](TRADEMARKS.md)
- [Third-Party Notices](THIRD_PARTY_NOTICES.md)
