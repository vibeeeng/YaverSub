from functools import lru_cache
from os import getenv
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel, Field


load_dotenv()


class Settings(BaseModel):
    groq_api_key: str | None = Field(default_factory=lambda: getenv("GROQ_API_KEY"))
    jobs_dir: Path = Field(default_factory=lambda: Path(getenv("JOBS_DIR", "./jobs")))
    ytdlp_path: Path = Field(
        default_factory=lambda: Path(getenv("YAVERSUB_YTDLP_PATH", "yt-dlp"))
    )
    downloads_dir: Path = Field(
        default_factory=lambda: Path(
            getenv("YAVERSUB_DOWNLOADS_DIR", "./downloads")
        )
    )
    download_state_dir: Path = Field(
        default_factory=lambda: Path(
            getenv("YAVERSUB_DOWNLOAD_STATE_DIR", "./downloads-state")
        )
    )
    chunk_duration_seconds: int = Field(default_factory=lambda: int(getenv("CHUNK_DURATION_SECONDS", "240")))
    chunk_overlap_seconds: int = Field(default_factory=lambda: int(getenv("CHUNK_OVERLAP_SECONDS", "3")))
    max_upload_mb: int = Field(default_factory=lambda: int(getenv("MAX_UPLOAD_MB", "2000")))
    max_montage_total_upload_mb: int = Field(
        default_factory=lambda: int(
            getenv("MAX_MONTAGE_TOTAL_UPLOAD_MB", "10000")
        )
    )
    min_free_disk_mb: int = Field(
        default_factory=lambda: int(getenv("MIN_FREE_DISK_MB", "1024"))
    )
    groq_max_audio_mb: int = Field(default_factory=lambda: int(getenv("GROQ_MAX_AUDIO_MB", "25")))
    groq_transcription_model: str = Field(default_factory=lambda: getenv("GROQ_TRANSCRIPTION_MODEL", "whisper-large-v3-turbo"))
    groq_chat_model: str = Field(default_factory=lambda: getenv("GROQ_CHAT_MODEL", "qwen/qwen3-32b"))
    groq_transcription_timeout_seconds: float = Field(
        default_factory=lambda: float(getenv("GROQ_TRANSCRIPTION_TIMEOUT_SECONDS", "180"))
    )
    groq_translation_timeout_seconds: float = Field(
        default_factory=lambda: float(getenv("GROQ_TRANSLATION_TIMEOUT_SECONDS", "120"))
    )
    groq_translation_batch_size: int = Field(default_factory=lambda: int(getenv("GROQ_TRANSLATION_BATCH_SIZE", "24")))
    groq_translation_max_batch_tokens: int = Field(
        default_factory=lambda: int(getenv("GROQ_TRANSLATION_MAX_BATCH_TOKENS", "1200"))
    )
    groq_translation_max_workers: int = Field(default_factory=lambda: int(getenv("GROQ_TRANSLATION_MAX_WORKERS", "3")))
    groq_rate_limit_max_wait_seconds: float = Field(
        default_factory=lambda: float(getenv("GROQ_RATE_LIMIT_MAX_WAIT_SECONDS", "90"))
    )
    groq_rate_limit_max_batch_wait_seconds: float = Field(
        default_factory=lambda: float(getenv("GROQ_RATE_LIMIT_MAX_BATCH_WAIT_SECONDS", "120"))
    )
    job_stale_seconds: int = Field(default_factory=lambda: int(getenv("JOB_STALE_SECONDS", "900")))

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def max_montage_total_upload_bytes(self) -> int:
        return self.max_montage_total_upload_mb * 1024 * 1024

    @property
    def min_free_disk_bytes(self) -> int:
        return self.min_free_disk_mb * 1024 * 1024

    @property
    def groq_max_audio_bytes(self) -> int:
        return self.groq_max_audio_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.jobs_dir.mkdir(parents=True, exist_ok=True)
    settings.downloads_dir.mkdir(parents=True, exist_ok=True)
    settings.download_state_dir.mkdir(parents=True, exist_ok=True)
    return settings
