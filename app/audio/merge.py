from collections.abc import Iterable
from difflib import SequenceMatcher

from app.models import Chunk, TranscriptSegment

# Word-level refinement padding sabitleri.
# Segment sınırları word timestamp'lerine göre düzeltilirken
# konuşma öncesi/sonrasına eklenen küçük dolgu süreleri.
START_PADDING_SECONDS = 0.15  # ilk kelimenin start'ından önce
END_PADDING_SECONDS = 0.4  # son kelimenin end'inden sonra

# Segment süresi kırpma sabitleri (word data olmadığında fallback).
MAX_SECONDS_PER_WORD = 0.55
MAX_PADDING_SECONDS = 1.5
MIN_SEGMENT_DURATION = 1.0
TRIM_THRESHOLD_SECONDS = 2.0


def _normalize_text(text: str) -> str:
    return " ".join(text.casefold().strip().split())


def _is_duplicate(previous: TranscriptSegment, current: TranscriptSegment) -> bool:
    previous_text = _normalize_text(previous.text)
    current_text = _normalize_text(current.text)
    if not previous_text or not current_text:
        return False
    similarity = SequenceMatcher(None, previous_text, current_text).ratio()
    overlaps = current.start <= previous.end + 1.0
    close_start = abs(current.start - previous.start) <= 3.5
    return similarity >= 0.9 and (overlaps or close_start)


def _estimate_max_duration(text: str) -> float:
    """Kelime sayısından tahmini maksimum segment süresini hesaplar (fallback)."""
    word_count = len(text.split())
    estimated_speech = word_count * MAX_SECONDS_PER_WORD
    return max(estimated_speech + MAX_PADDING_SECONDS, MIN_SEGMENT_DURATION)


def trim_long_segments(segments: list[TranscriptSegment]) -> list[TranscriptSegment]:
    """Tahmini konuşma süresinden belirgin şekilde uzun segment'lerin end
    timestamp'ini kırpar.  Word data yoksa fallback olarak kullanılır."""
    trimmed: list[TranscriptSegment] = []
    for segment in segments:
        actual_duration = segment.end - segment.start
        max_duration = _estimate_max_duration(segment.text)
        excess = actual_duration - max_duration
        if excess > TRIM_THRESHOLD_SECONDS:
            new_end = round(segment.start + max_duration, 3)
            trimmed.append(
                TranscriptSegment(
                    id=segment.id,
                    start=segment.start,
                    end=new_end,
                    text=segment.text,
                )
            )
        else:
            trimmed.append(segment)
    return trimmed


def offset_words(raw_words: Iterable[dict], chunk: Chunk) -> list[dict]:
    """Raw word timestamp'lerine chunk offset'ini uygular."""
    words: list[dict] = []
    for raw in raw_words:
        word_text = str(raw.get("word", "")).strip()
        if not word_text:
            continue
        start = max(0.0, float(raw.get("start", 0.0)) + chunk.offset_seconds)
        end = max(start, float(raw.get("end", start)) + chunk.offset_seconds)
        words.append({"word": word_text, "start": round(start, 3), "end": round(end, 3)})
    return words


def refine_segment_boundaries(
    segments: list[TranscriptSegment],
    words: list[dict],
) -> list[TranscriptSegment]:
    """Word-level timestamp'lerle segment start/end sınırlarını gerçek konuşma
    zamanlarına göre düzeltir.  Her segment için zaman aralığına düşen
    kelimeleri bulur ve ilk/son kelimenin timestamp'lerine göre segment
    sınırlarını daraltır."""
    if not words:
        return trim_long_segments(segments)

    refined: list[TranscriptSegment] = []
    for segment in segments:
        # Bu segment'in orijinal zaman aralığına düşen kelimeleri bul.
        # Küçük tolerans: segment sınırları ile word sınırları tam örtüşmeyebilir.
        seg_words = [
            w
            for w in words
            if w["start"] >= segment.start - 0.5 and w["end"] <= segment.end + 0.5
        ]
        if seg_words:
            new_start = round(max(0.0, seg_words[0]["start"] - START_PADDING_SECONDS), 3)
            new_end = round(seg_words[-1]["end"] + END_PADDING_SECONDS, 3)
            # Daraltma yalnızca orijinal sınırları küçültüyorsa uygula.
            # Segment'i orijinalinden uzatmamalıyız.
            refined.append(
                TranscriptSegment(
                    id=segment.id,
                    start=max(new_start, 0.0),
                    end=min(new_end, segment.end),
                    text=segment.text,
                )
            )
        else:
            # Word data varken eşleşen kelime bulunamadıysa bu segment
            # büyük olasılıkla Whisper halüsinasyonudur (sessizlikte
            # üretilmiş sahte metin).  Segment atlanır.
            continue
    return refined


def offset_segments(raw_segments: Iterable[dict], chunk: Chunk) -> list[TranscriptSegment]:
    segments: list[TranscriptSegment] = []
    for raw in raw_segments:
        text = str(raw.get("text", "")).strip()
        if not text:
            continue
        start = max(0.0, float(raw.get("start", 0.0)) + chunk.offset_seconds)
        end = max(start, float(raw.get("end", start)) + chunk.offset_seconds)
        segments.append(TranscriptSegment(id=0, start=round(start, 3), end=round(end, 3), text=text))
    return segments


def merge_chunk_segments(
    chunks: list[list[TranscriptSegment]],
    all_words: list[dict] | None = None,
) -> list[TranscriptSegment]:
    ordered = sorted((segment for chunk in chunks for segment in chunk), key=lambda item: (item.start, item.end))
    deduped: list[TranscriptSegment] = []
    for segment in ordered:
        if deduped and _is_duplicate(deduped[-1], segment):
            if len(segment.text) > len(deduped[-1].text):
                deduped[-1] = segment
            continue
        deduped.append(segment)

    if all_words:
        refined = refine_segment_boundaries(deduped, all_words)
    else:
        refined = trim_long_segments(deduped)

    return [
        TranscriptSegment(id=index, start=segment.start, end=segment.end, text=segment.text)
        for index, segment in enumerate(refined, start=1)
    ]
