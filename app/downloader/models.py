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
    end_at_media_end: bool = False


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
    end_at_media_end: bool = False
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
    end_at_media_end: bool = False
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
