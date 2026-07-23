import json
from pathlib import Path

from app.audio.ffmpeg_utils import cut_audio_chunk, get_duration_ffprobe
from app.models import Chunk, ChunkManifest


class AudioSplitter:
    def __init__(self, chunk_duration_seconds: int = 240, overlap_seconds: int = 3):
        if chunk_duration_seconds <= 0:
            raise ValueError("chunk_duration_seconds must be positive")
        if overlap_seconds < 0 or overlap_seconds >= chunk_duration_seconds:
            raise ValueError("overlap_seconds must be non-negative and smaller than chunk duration")
        self.chunk_duration_seconds = chunk_duration_seconds
        self.overlap_seconds = overlap_seconds

    def build_manifest(self, audio_path: Path, chunks_dir: Path, duration_seconds: float | None = None) -> ChunkManifest:
        duration = duration_seconds if duration_seconds is not None else get_duration_ffprobe(audio_path)
        if duration <= 0:
            raise ValueError("Audio duration could not be determined")

        chunks: list[Chunk] = []
        step = self.chunk_duration_seconds - self.overlap_seconds
        start = 0.0
        index = 0

        while start < duration:
            chunk_duration = min(float(self.chunk_duration_seconds), duration - start)
            if chunk_duration < 0.01:
                break
            chunks.append(
                Chunk(
                    index=index,
                    path=f"chunks/chunk_{index:03d}.wav",
                    offset_seconds=round(start, 3),
                    duration_seconds=round(chunk_duration, 3),
                )
            )
            if start + chunk_duration >= duration:
                break
            start += step
            index += 1

        return ChunkManifest(
            chunk_duration_seconds=self.chunk_duration_seconds,
            overlap_seconds=self.overlap_seconds,
            total_duration_seconds=round(duration, 3),
            chunks=chunks,
        )

    def split(self, audio_path: Path, job_dir: Path, progress_callback=None) -> ChunkManifest:
        chunks_dir = job_dir / "chunks"
        chunks_dir.mkdir(parents=True, exist_ok=True)
        manifest = self.build_manifest(audio_path, chunks_dir)
        total_chunks = len(manifest.chunks) or 1
        for index, chunk in enumerate(manifest.chunks, start=1):
            output_path = job_dir / chunk.path
            cut_audio_chunk(audio_path, output_path, chunk.offset_seconds, chunk.duration_seconds)
            if progress_callback is not None:
                progress_callback(index, total_chunks)

        manifest_path = chunks_dir / "manifest.json"
        manifest_path.write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
        return manifest


def load_manifest(path: Path) -> ChunkManifest:
    return ChunkManifest.model_validate(json.loads(path.read_text(encoding="utf-8")))
