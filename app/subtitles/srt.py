import re

from app.models import Transcript

TARGET_CUE_CHARS = 76
FAST_CUE_CHARS = 56
VERY_FAST_CUE_CHARS = 44
VERY_FAST_MAX_CUE_CHARS = 48
MAX_CUE_DURATION_SECONDS = 5.0
TARGET_DISPLAY_CUE_SECONDS = 2.4
MIN_CUE_DURATION_SECONDS = 0.8
CUE_GAP_SECONDS = 0.04
PUNCTUATION_RE = re.compile(r"(?<=[.!?;:])\s+")


def format_srt_timestamp(seconds: float) -> str:
    milliseconds_total = max(0, int(round(seconds * 1000)))
    hours, remainder = divmod(milliseconds_total, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, milliseconds = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{milliseconds:03d}"


def transcript_to_srt(transcript: Transcript) -> str:
    entries: list[str] = []
    index = 1
    segments = sorted(transcript.segments, key=lambda item: (item.start, item.end))
    for offset, segment in enumerate(segments):
        text = segment.text.strip()
        if not text:
            continue
        next_start = _next_non_empty_start(segments, offset + 1)
        for cue_start, cue_end, cue_text in _split_segment_into_cues(segment.start, segment.end, text, next_start):
            entries.append(
                "\n".join(
                    [
                        str(index),
                        f"{format_srt_timestamp(cue_start)} --> {format_srt_timestamp(cue_end)}",
                        cue_text,
                    ]
                )
            )
            index += 1
    return "\n\n".join(entries) + ("\n" if entries else "")


def _next_non_empty_start(segments, start_index: int) -> float | None:
    for segment in segments[start_index:]:
        if segment.text.strip():
            return segment.start
    return None


def _split_segment_into_cues(
    start: float,
    end: float,
    text: str,
    next_start: float | None,
) -> list[tuple[float, float, str]]:
    latest_end = max(start, end)
    if next_start is not None:
        latest_end = min(latest_end, max(start, next_start - CUE_GAP_SECONDS))

    cue_texts = _split_text_into_cue_texts(text, latest_end - start)
    if not cue_texts:
        return []

    available_duration = max(0.0, latest_end - start)
    desired_duration = min(available_duration, MAX_CUE_DURATION_SECONDS * len(cue_texts))
    if available_duration > 0:
        minimum_duration = min(available_duration, MIN_CUE_DURATION_SECONDS * len(cue_texts))
        desired_duration = max(desired_duration, minimum_duration)

    if desired_duration <= 0:
        return [(start, max(start, end), cue_texts[0])]

    weights = [max(1, len(cue_text.replace("\n", " "))) for cue_text in cue_texts]
    total_weight = sum(weights)
    cues: list[tuple[float, float, str]] = []
    cursor = start
    for index, cue_text in enumerate(cue_texts):
        remaining_cues = len(cue_texts) - index
        if index == len(cue_texts) - 1:
            cue_end = start + desired_duration
        else:
            proportional = desired_duration * weights[index] / total_weight
            min_remaining = max(0.0, (remaining_cues - 1) * MIN_CUE_DURATION_SECONDS)
            duration = min(MAX_CUE_DURATION_SECONDS, max(MIN_CUE_DURATION_SECONDS, proportional))
            duration = min(duration, max(0.0, start + desired_duration - cursor - min_remaining))
            cue_end = cursor + duration
        cue_end = min(cue_end, latest_end)
        if cue_end <= cursor:
            cue_end = min(latest_end, cursor + 0.001)
        cues.append((cursor, cue_end, cue_text))
        cursor = min(latest_end, cue_end + CUE_GAP_SECONDS)
    return cues


def _split_text_into_cue_texts(text: str, duration_seconds: float | None = None) -> list[str]:
    target_chars = _target_cue_chars(text, duration_seconds)
    sentences = _sentence_chunks(text)
    cues: list[str] = []
    current = ""
    for sentence in sentences:
        for piece in _split_oversized_text(sentence, target_chars):
            if not current:
                current = piece
            elif len(current) + 1 + len(piece) <= target_chars:
                current = f"{current} {piece}"
            else:
                cues.append(_format_cue_text(current))
                current = piece
    if current:
        cues.append(_format_cue_text(current))
    return _quality_checked_cue_texts(
        _split_long_display_cues(cues, duration_seconds),
        target_chars,
    )


def _target_cue_chars(text: str, duration_seconds: float | None) -> int:
    if duration_seconds is None or duration_seconds <= 0:
        return TARGET_CUE_CHARS

    normalized_text = " ".join(text.strip().split())
    chars_per_second = len(normalized_text) / duration_seconds
    if chars_per_second <= 18:
        return TARGET_CUE_CHARS
    if chars_per_second <= 26:
        return FAST_CUE_CHARS
    return VERY_FAST_CUE_CHARS


def _quality_checked_cue_texts(cue_texts: list[str], target_chars: int) -> list[str]:
    checked: list[str] = []
    for cue_text in cue_texts:
        normalized = " ".join(cue_text.strip().split())
        if not normalized:
            continue
        limit = VERY_FAST_MAX_CUE_CHARS if target_chars == VERY_FAST_CUE_CHARS else target_chars
        if "\n" in cue_text or len(normalized) > limit:
            checked.extend(_format_cue_text(piece) for piece in _split_oversized_text(normalized, target_chars))
        else:
            checked.append(normalized)
    return checked


def _split_long_display_cues(cue_texts: list[str], duration_seconds: float | None) -> list[str]:
    if duration_seconds is None or duration_seconds <= TARGET_DISPLAY_CUE_SECONDS:
        return cue_texts

    target_count = max(1, int((duration_seconds + TARGET_DISPLAY_CUE_SECONDS - 0.001) // TARGET_DISPLAY_CUE_SECONDS))
    if target_count <= len(cue_texts):
        return cue_texts

    words = " ".join(cue_texts).split()
    if len(words) < 5:
        return cue_texts
    return _split_words_evenly(words, min(target_count, len(words)))


def _split_words_evenly(words: list[str], piece_count: int) -> list[str]:
    pieces: list[str] = []
    total = len(words)
    cursor = 0
    for index in range(piece_count):
        remaining_words = total - cursor
        remaining_pieces = piece_count - index
        take = max(1, round(remaining_words / remaining_pieces))
        pieces.append(" ".join(words[cursor : cursor + take]))
        cursor += take
    return pieces


def _sentence_chunks(text: str) -> list[str]:
    chunks: list[str] = []
    for raw_line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        normalized = " ".join(raw_line.strip().split())
        if not normalized:
            continue
        chunks.extend(part.strip() for part in PUNCTUATION_RE.split(normalized) if part.strip())
    return chunks


def _split_oversized_text(text: str, max_chars: int) -> list[str]:
    if len(text) <= max_chars:
        return [text]

    words = text.split()
    if len(words) <= 1:
        return [text[index : index + max_chars] for index in range(0, len(text), max_chars)]

    chunks: list[str] = []
    current = ""
    for word in words:
        if len(word) > max_chars:
            if current:
                chunks.append(current)
                current = ""
            chunks.extend(word[index : index + max_chars] for index in range(0, len(word), max_chars))
        elif not current:
            current = word
        elif len(current) + 1 + len(word) <= max_chars:
            current = f"{current} {word}"
        else:
            chunks.append(current)
            current = word
    if current:
        chunks.append(current)
    return chunks


def _format_cue_text(text: str) -> str:
    text = " ".join(text.strip().split())
    return text
