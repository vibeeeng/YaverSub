import re
from pathlib import Path

from app.models import (
    JobMetadata,
    SubtitleEditDocument,
    SubtitleEditRequest,
    SubtitleEditSegment,
    Transcript,
    TranscriptSegment,
    relative_to_job,
)
from app.subtitles.srt import format_srt_timestamp, transcript_to_srt


SRT_TIMESTAMP_RE = re.compile(r"^(\d{2,}):([0-5]\d):([0-5]\d),(\d{3})$")
SRT_TIMING_RE = re.compile(
    r"^(?P<start>\d{2,}:[0-5]\d:[0-5]\d,\d{3})\s+-->\s+(?P<end>\d{2,}:[0-5]\d:[0-5]\d,\d{3})"
)


def normalize_subtitle_text(value: str) -> str:
    return " ".join(value.replace("\r\n", "\n").replace("\r", "\n").strip().split())


def parse_srt_timestamp(value: str) -> float:
    match = SRT_TIMESTAMP_RE.match(value)
    if match is None:
        raise ValueError(f"Invalid SRT timestamp: {value}")
    hours, minutes, seconds, milliseconds = (int(item) for item in match.groups())
    return hours * 3600 + minutes * 60 + seconds + milliseconds / 1000


def transcript_to_edit_document(transcript: Transcript, lang: str, edited: bool) -> SubtitleEditDocument:
    return SubtitleEditDocument(
        job_id=transcript.job_id,
        lang=lang,
        source_lang=transcript.source_lang,
        target_lang=transcript.target_lang,
        edited=edited,
        segments=[
            SubtitleEditSegment(
                id=segment.id,
                start=format_srt_timestamp(segment.start),
                end=format_srt_timestamp(segment.end),
                text=segment.text,
            )
            for segment in transcript.segments
        ],
    )


def srt_to_edit_document(
    srt_text: str,
    *,
    job_id: str,
    lang: str,
    source_lang: str | None,
    target_lang: str | None,
    edited: bool,
) -> SubtitleEditDocument:
    return SubtitleEditDocument(
        job_id=job_id,
        lang=lang,
        source_lang=source_lang,
        target_lang=target_lang,
        edited=edited,
        segments=parse_srt_cues(srt_text),
    )


def parse_srt_cues(srt_text: str) -> list[SubtitleEditSegment]:
    normalized = srt_text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized:
        return []

    cues: list[SubtitleEditSegment] = []
    blocks = re.split(r"\n{2,}", normalized)
    for fallback_id, block in enumerate(blocks, start=1):
        lines = [line.rstrip() for line in block.split("\n")]
        if len(lines) < 2:
            raise ValueError("Invalid SRT block.")

        cue_id = fallback_id
        timing_index = 0
        first_line = lines[0].strip()
        if first_line.isdigit():
            cue_id = int(first_line)
            timing_index = 1

        if timing_index >= len(lines):
            raise ValueError("Invalid SRT block.")
        match = SRT_TIMING_RE.match(lines[timing_index].strip())
        if match is None:
            raise ValueError("Invalid SRT timing line.")

        text_lines = lines[timing_index + 1 :]
        start = match.group("start")
        end = match.group("end")
        if parse_srt_timestamp(end) <= parse_srt_timestamp(start):
            raise ValueError("SRT cue end must be greater than start.")
        cues.append(SubtitleEditSegment(id=cue_id, start=start, end=end, text=normalize_subtitle_text("\n".join(text_lines))))
    return cues


def edit_request_to_srt(payload: SubtitleEditRequest) -> str:
    entries: list[str] = []
    for index, segment in enumerate(payload.segments, start=1):
        start = parse_srt_timestamp(segment.start)
        end = parse_srt_timestamp(segment.end)
        if start < 0:
            raise ValueError("Segment start must be greater than or equal to 0.")
        if end <= start:
            raise ValueError("Segment end must be greater than start.")
        text = normalize_subtitle_text(segment.text)
        entries.append(
            "\n".join(
                [
                    str(index),
                    f"{format_srt_timestamp(start)} --> {format_srt_timestamp(end)}",
                    text,
                ]
            )
        )
    return "\n\n".join(entries) + ("\n" if entries else "")


def edited_transcript_from_cue_request(base: Transcript, payload: SubtitleEditRequest) -> Transcript:
    edited_segments: list[TranscriptSegment] = []
    for index, segment in enumerate(payload.segments, start=1):
        start = parse_srt_timestamp(segment.start)
        end = parse_srt_timestamp(segment.end)
        if start < 0:
            raise ValueError("Segment start must be greater than or equal to 0.")
        if end <= start:
            raise ValueError("Segment end must be greater than start.")
        edited_segments.append(TranscriptSegment(id=index, start=start, end=end, text=normalize_subtitle_text(segment.text)))

    duration = base.duration
    if duration is None and edited_segments:
        duration = max(segment.end for segment in edited_segments)
    return Transcript(
        job_id=base.job_id,
        source_lang=base.source_lang,
        target_lang=base.target_lang,
        duration=duration,
        provider=base.provider,
        segments=edited_segments,
    )


def validate_cue_edit_request(active_cues: list[SubtitleEditSegment], payload: SubtitleEditRequest) -> None:
    expected_ids = [segment.id for segment in active_cues]
    received_ids = [segment.id for segment in payload.segments]
    if len(set(received_ids)) != len(received_ids):
        raise ValueError("Cue ids must be unique.")
    if received_ids != expected_ids:
        raise ValueError("Edited cues must preserve the active SRT cue ids and order.")


def edited_transcript_from_request(base: Transcript, payload: SubtitleEditRequest) -> Transcript:
    expected_ids = [segment.id for segment in base.segments]
    received_ids = [segment.id for segment in payload.segments]
    if len(set(received_ids)) != len(received_ids):
        raise ValueError("Segment ids must be unique.")
    if received_ids != expected_ids:
        raise ValueError("Edited segments must preserve the original segment ids and order.")

    edited_segments: list[TranscriptSegment] = []
    for segment in payload.segments:
        start = parse_srt_timestamp(segment.start)
        end = parse_srt_timestamp(segment.end)
        if start < 0:
            raise ValueError("Segment start must be greater than or equal to 0.")
        if end <= start:
            raise ValueError("Segment end must be greater than start.")
        edited_segments.append(TranscriptSegment(id=segment.id, start=start, end=end, text=normalize_subtitle_text(segment.text)))

    return Transcript(
        job_id=base.job_id,
        source_lang=base.source_lang,
        target_lang=base.target_lang,
        duration=base.duration,
        provider=base.provider,
        segments=edited_segments,
    )


def generated_transcript_path(metadata: JobMetadata, lang: str) -> str | None:
    if lang == "source":
        return metadata.files.source_transcript
    return metadata.files.translations.get(lang)


def active_transcript_path(metadata: JobMetadata, lang: str) -> tuple[str | None, bool]:
    if lang == "source":
        if metadata.files.edited_source_transcript:
            return metadata.files.edited_source_transcript, True
        return metadata.files.source_transcript, False
    if edited := metadata.files.edited_translations.get(lang):
        return edited, True
    return metadata.files.translations.get(lang), False


def active_subtitle_path(metadata: JobMetadata, lang: str) -> tuple[str | None, bool]:
    if lang == "source":
        if metadata.files.edited_source_subtitle:
            return metadata.files.edited_source_subtitle, True
        return metadata.files.source_subtitle, False
    if edited := metadata.files.edited_subtitles.get(lang):
        return edited, True
    return metadata.files.subtitles.get(lang), False


def write_edited_outputs(
    job_dir: Path,
    metadata: JobMetadata,
    lang: str,
    transcript: Transcript,
    srt_text: str | None = None,
) -> None:
    edits_dir = job_dir / "edits"
    subtitles_dir = job_dir / "subtitles"
    edits_dir.mkdir(parents=True, exist_ok=True)
    subtitles_dir.mkdir(parents=True, exist_ok=True)

    if lang == "source":
        json_path = edits_dir / "source.json"
        srt_path = subtitles_dir / "source.edited.srt"
        metadata.files.edited_source_transcript = relative_to_job(json_path, job_dir)
        metadata.files.edited_source_subtitle = relative_to_job(srt_path, job_dir)
        metadata.files.renders.pop("source", None)
        metadata.files.separated_videos.pop("source", None)
        metadata.files.separated_audios.pop("source", None)
    else:
        json_path = edits_dir / f"{lang}.json"
        srt_path = subtitles_dir / f"{lang}.edited.srt"
        metadata.files.edited_translations[lang] = relative_to_job(json_path, job_dir)
        metadata.files.edited_subtitles[lang] = relative_to_job(srt_path, job_dir)
        metadata.files.renders.pop(lang, None)
        metadata.files.separated_videos.pop(lang, None)
        metadata.files.separated_audios.pop(lang, None)

    json_path.write_text(transcript.model_dump_json(indent=2), encoding="utf-8")
    srt_path.write_text(srt_text if srt_text is not None else transcript_to_srt(transcript), encoding="utf-8")
