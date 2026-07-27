from pathlib import Path

import pytest
from pydantic import ValidationError

from app.config import Settings
from app.jobs.store import JobStore
from app.montage.models import (
    MontageManifest,
    MontageOutputProfile,
    profile_dimensions,
)
from app.models import JobFiles, JobStatus


def test_manifest_keeps_explicit_clip_order_and_repeated_asset(valid_montage_payload):
    manifest = MontageManifest.model_validate(valid_montage_payload)

    assert [clip.id for clip in manifest.clips] == ["clip-1", "clip-2", "clip-3"]
    assert manifest.total_duration_ms == 2300


@pytest.mark.parametrize(
    ("profile", "expected"),
    [
        (MontageOutputProfile.LANDSCAPE_1080P30, (1920, 1080, 30)),
        (MontageOutputProfile.PORTRAIT_1080P30, (1080, 1920, 30)),
        (MontageOutputProfile.SQUARE_1080P30, (1080, 1080, 30)),
    ],
)
def test_profile_dimensions_are_closed(profile, expected):
    assert profile_dimensions(profile) == expected


def test_manifest_rejects_unknown_asset_reference(valid_montage_payload):
    valid_montage_payload["clips"][0]["asset_id"] = "missing"

    with pytest.raises(ValidationError, match="unknown asset"):
        MontageManifest.model_validate(valid_montage_payload)


def test_manifest_rejects_duplicate_ids_and_too_short_clip(valid_montage_payload):
    valid_montage_payload["clips"][1]["id"] = "clip-1"
    valid_montage_payload["clips"][2]["out_ms"] = (
        valid_montage_payload["clips"][2]["in_ms"] + 99
    )

    with pytest.raises(ValidationError):
        MontageManifest.model_validate(valid_montage_payload)


def test_manifest_enforces_asset_clip_and_duration_limits(valid_montage_payload):
    valid_montage_payload["clips"] = [
        {"id": f"c-{index}", "asset_id": "asset-a", "in_ms": 0, "out_ms": 100}
        for index in range(31)
    ]
    with pytest.raises(ValidationError, match="30"):
        MontageManifest.model_validate(valid_montage_payload)

    valid_montage_payload["clips"] = [
        {"id": "too-long", "asset_id": "asset-a", "in_ms": 0, "out_ms": 7_200_001}
    ]
    with pytest.raises(ValidationError, match="7200000"):
        MontageManifest.model_validate(valid_montage_payload)


def test_job_and_settings_expose_montage_primitives(tmp_path: Path):
    settings = Settings(jobs_dir=tmp_path)
    store = JobStore(tmp_path)
    metadata = store.create(source_lang="tr", target_languages=[])

    assert JobStatus.MONTAGE_RENDERING.value == "montage_rendering"
    assert (
        JobFiles(montage_manifest="montage/timeline.json").montage_manifest
        == "montage/timeline.json"
    )
    assert (store.job_dir(metadata.job_id) / "montage").is_dir()
    assert settings.max_montage_total_upload_mb == 10_000
    assert settings.max_montage_total_upload_bytes == 10_000 * 1024 * 1024
    assert settings.min_free_disk_mb == 1024
    assert settings.min_free_disk_bytes == 1024 * 1024 * 1024
