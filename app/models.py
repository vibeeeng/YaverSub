from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, field_validator

from app.translation_models import DEFAULT_TRANSLATION_MODEL


class JobStatus(StrEnum):
    CREATED = "created"
    MONTAGE_RENDERING = "montage_rendering"
    AUDIO_EXTRACTING = "audio_extracting"
    AUDIO_EXTRACTED = "audio_extracted"
    CHUNKING = "chunking"
    CHUNKED = "chunked"
    TRANSCRIBING = "transcribing"
    TRANSCRIBED = "transcribed"
    TRANSLATING = "translating"
    TRANSLATED = "translated"
    SUBTITLE_GENERATING = "subtitle_generating"
    SUBTITLE_GENERATED = "subtitle_generated"
    RENDERING = "rendering"
    RENDERED = "rendered"
    INTERRUPTED = "interrupted"
    FAILED = "failed"


class RenderPreset(StrEnum):
    SOURCE = "source"
    FULLHD_1080P_60 = "fullhd_1080p_60"
    FULLHD_1080P_30 = "fullhd_1080p_30"
    HD_720P_60 = "hd_720p_60"
    HD_720P_30 = "hd_720p_30"
    SD_480P_30 = "sd_480p_30"
    CPU_QUALITY = "cpu_quality"


class SubtitleStylePreset(StrEnum):
    CLASSIC_WHITE = "classic_white"
    BLACK_BOX = "black_box"
    YELLOW_POP = "yellow_pop"
    SOCIAL_LARGE = "social_large"
    COLOR_BAND = "color_band"


class SubtitleRenderStyle(BaseModel):
    style_preset: SubtitleStylePreset = SubtitleStylePreset.CLASSIC_WHITE
    position_x: int = Field(default=50, ge=0, le=100)
    position_y: int = Field(default=86, ge=0, le=100)
    font_size: int = Field(default=36, ge=18, le=96)
    text_color: str = "#ffffff"
    outline_color: str = "#000000"
    outline: int = Field(default=12, ge=0, le=30)
    box_color: str = "#1d4ed8"
    box_enabled: bool = False
    box_opacity: int = Field(default=60, ge=0, le=100)

    @field_validator("text_color", "outline_color", "box_color")
    @classmethod
    def validate_hex_color(cls, value: str) -> str:
        text = value.strip()
        if len(text) != 7 or not text.startswith("#"):
            raise ValueError("Color must be a #RRGGBB value.")
        hex_part = text[1:]
        if not all(c in "0123456789abcdefABCDEF" for c in hex_part):
            raise ValueError("Color must be a #RRGGBB value.")
        return text.lower()


class RenderRequest(BaseModel):
    preset: RenderPreset = RenderPreset.SOURCE
    style: SubtitleRenderStyle | None = None


class EditTransformRequest(BaseModel):
    start_seconds: float | None = Field(default=None, ge=0)
    end_seconds: float | None = Field(default=None, ge=0)
    speed: float = Field(default=1.0, ge=0.25, le=4.0)
    allow_cpu_fallback: bool = False

    @field_validator("end_seconds")
    @classmethod
    def validate_end_seconds(cls, value: float | None, info) -> float | None:
        start_seconds = info.data.get("start_seconds")
        if value is not None and start_seconds is not None and value <= start_seconds:
            raise ValueError("end_seconds must be greater than start_seconds.")
        return value


class TranscriptSegment(BaseModel):
    id: int
    start: float
    end: float
    text: str


class Transcript(BaseModel):
    job_id: str
    source_lang: str | None = None
    target_lang: str | None = None
    duration: float | None = None
    provider: str = "groq"
    segments: list[TranscriptSegment]


class JobFiles(BaseModel):
    video: str | None = None
    montage_manifest: str | None = None
    audio: str | None = None
    source_transcript: str | None = None
    source_text: str | None = None
    source_subtitle: str | None = None
    edited_source_transcript: str | None = None
    edited_source_subtitle: str | None = None
    subtitles: dict[str, str] = Field(default_factory=dict)
    translations: dict[str, str] = Field(default_factory=dict)
    edited_subtitles: dict[str, str] = Field(default_factory=dict)
    edited_translations: dict[str, str] = Field(default_factory=dict)
    renders: dict[str, str] = Field(default_factory=dict)
    edited_videos: dict[str, str] = Field(default_factory=dict)
    separated_videos: dict[str, str] = Field(default_factory=dict)
    separated_audios: dict[str, str] = Field(default_factory=dict)


class JobMetadata(BaseModel):
    job_id: str
    project_name: str | None = None
    project_slug: str | None = None
    storage_dir: str | None = None
    status: JobStatus
    source_lang: str | None = None
    target_languages: list[str] = Field(default_factory=list)
    translation_enabled: bool = True
    translation_model: str = DEFAULT_TRANSLATION_MODEL
    created_at: str
    updated_at: str
    error: str | None = None
    files: JobFiles = Field(default_factory=JobFiles)
    extra: dict[str, Any] = Field(default_factory=dict)


class SubtitleEditSegment(BaseModel):
    id: int
    start: str
    end: str
    text: str


class SubtitleEditDocument(BaseModel):
    job_id: str
    lang: str
    source_lang: str | None = None
    target_lang: str | None = None
    edited: bool = False
    segments: list[SubtitleEditSegment]


class SubtitleEditRequest(BaseModel):
    segments: list[SubtitleEditSegment]


class Chunk(BaseModel):
    index: int
    path: str
    offset_seconds: float
    duration_seconds: float


class ChunkManifest(BaseModel):
    chunk_duration_seconds: int
    overlap_seconds: int
    total_duration_seconds: float
    chunks: list[Chunk]


def relative_to_job(path: Path, job_dir: Path) -> str:
    return path.relative_to(job_dir).as_posix()
