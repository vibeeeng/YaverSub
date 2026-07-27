import pytest


@pytest.fixture
def valid_montage_payload():
    return {
        "version": 1,
        "output_profile": "landscape_1080p30",
        "background": "#000000",
        "assets": [
            {"id": "asset-a", "file_index": 0, "original_name": "one.mp4"},
            {"id": "asset-b", "file_index": 1, "original_name": "two.mov"},
        ],
        "clips": [
            {"id": "clip-1", "asset_id": "asset-b", "in_ms": 200, "out_ms": 1200},
            {"id": "clip-2", "asset_id": "asset-a", "in_ms": 0, "out_ms": 500},
            {"id": "clip-3", "asset_id": "asset-b", "in_ms": 1400, "out_ms": 2200},
        ],
    }
