from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field, model_validator


MAX_MONTAGE_ASSETS = 20
MAX_MONTAGE_CLIPS = 30
MIN_CLIP_DURATION_MS = 100
MAX_MONTAGE_DURATION_MS = 7_200_000


class MontageOutputProfile(StrEnum):
    LANDSCAPE_1080P30 = "landscape_1080p30"
    PORTRAIT_1080P30 = "portrait_1080p30"
    SQUARE_1080P30 = "square_1080p30"


def profile_dimensions(profile: MontageOutputProfile) -> tuple[int, int, int]:
    return {
        MontageOutputProfile.LANDSCAPE_1080P30: (1920, 1080, 30),
        MontageOutputProfile.PORTRAIT_1080P30: (1080, 1920, 30),
        MontageOutputProfile.SQUARE_1080P30: (1080, 1080, 30),
    }[profile]


class MontageAsset(BaseModel):
    id: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")
    file_index: int = Field(ge=0)
    original_name: str = Field(min_length=1, max_length=255)


class MontageClip(BaseModel):
    id: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")
    asset_id: str = Field(
        min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_-]+$"
    )
    in_ms: int = Field(ge=0)
    out_ms: int = Field(gt=0)

    @model_validator(mode="after")
    def validate_range(self):
        if self.out_ms - self.in_ms < MIN_CLIP_DURATION_MS:
            raise ValueError(
                f"clip duration must be at least {MIN_CLIP_DURATION_MS} ms"
            )
        return self


class MontageManifest(BaseModel):
    version: int = Field(default=1)
    output_profile: MontageOutputProfile
    background: str = Field(default="#000000", pattern=r"^#000000$")
    assets: list[MontageAsset] = Field(
        min_length=1, max_length=MAX_MONTAGE_ASSETS
    )
    clips: list[MontageClip] = Field(min_length=1, max_length=MAX_MONTAGE_CLIPS)

    @property
    def total_duration_ms(self) -> int:
        return sum(clip.out_ms - clip.in_ms for clip in self.clips)

    @model_validator(mode="after")
    def validate_graph(self):
        if self.version != 1:
            raise ValueError("unsupported montage manifest version")
        asset_ids = [asset.id for asset in self.assets]
        clip_ids = [clip.id for clip in self.clips]
        if len(set(asset_ids)) != len(asset_ids):
            raise ValueError("duplicate asset id")
        if len(set(clip_ids)) != len(clip_ids):
            raise ValueError("duplicate clip id")
        if len({asset.file_index for asset in self.assets}) != len(self.assets):
            raise ValueError("duplicate asset file_index")
        known = set(asset_ids)
        if any(clip.asset_id not in known for clip in self.clips):
            raise ValueError("clip references unknown asset")
        if self.total_duration_ms > MAX_MONTAGE_DURATION_MS:
            raise ValueError(
                f"montage duration exceeds {MAX_MONTAGE_DURATION_MS} ms"
            )
        return self


class MediaProbe(BaseModel):
    duration_ms: int = Field(gt=0)
    container_name: str | None = None
    video_codec: str
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    rotation: int = 0
    sample_aspect_ratio: str | None = None
    r_frame_rate: str | None = None
    avg_frame_rate: str | None = None
    pixel_format: str | None = None
    bits_per_raw_sample: int | None = None
    video_start_time_ms: int | None = None
    has_audio: bool = False
    audio_codec: str | None = None
    audio_sample_rate: int | None = None
    audio_channels: int | None = None
    audio_channel_layout: str | None = None
    color_transfer: str | None = None
    color_primaries: str | None = None
    color_space: str | None = None

    @property
    def display_width(self) -> int:
        return self.height if self.rotation in {90, 270} else self.width

    @property
    def display_height(self) -> int:
        return self.width if self.rotation in {90, 270} else self.height


class MontageProgress(BaseModel):
    state: Literal["pending", "running", "completed", "failed", "interrupted"]
    percent: int = Field(ge=0, le=100)
    detail: str | None = None
    attempt: int = Field(default=0, ge=0, le=2)
    encoder: str | None = None
