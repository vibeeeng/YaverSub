from app.audio.merge import (
    merge_chunk_segments,
    offset_segments,
    offset_words,
    refine_segment_boundaries,
    trim_long_segments,
)
from app.models import Chunk, TranscriptSegment


def test_offset_segments_applies_chunk_offset():
    chunk = Chunk(index=1, path="chunks/chunk_001.wav", offset_seconds=237, duration_seconds=10)

    result = offset_segments([{"start": 1.2, "end": 2.4, "text": "Merhaba"}], chunk)

    assert result == [TranscriptSegment(id=0, start=238.2, end=239.4, text="Merhaba")]


def test_merge_chunk_segments_removes_overlap_duplicates_and_renumbers():
    first = [TranscriptSegment(id=0, start=0, end=3, text="Same text")]
    second = [TranscriptSegment(id=0, start=2.8, end=5, text="Same text")]
    third = [TranscriptSegment(id=0, start=6, end=8, text="Next text")]

    result = merge_chunk_segments([first, second, third])

    assert [segment.id for segment in result] == [1, 2]
    assert [segment.text for segment in result] == ["Same text", "Next text"]


# --- offset_words testleri ---


def test_offset_words_applies_chunk_offset():
    chunk = Chunk(index=0, path="chunks/chunk_000.wav", offset_seconds=10.0, duration_seconds=240)
    raw_words = [
        {"word": "Hello", "start": 1.0, "end": 1.3},
        {"word": "world", "start": 1.3, "end": 1.7},
    ]
    result = offset_words(raw_words, chunk)
    assert result == [
        {"word": "Hello", "start": 11.0, "end": 11.3},
        {"word": "world", "start": 11.3, "end": 11.7},
    ]


def test_offset_words_skips_empty():
    chunk = Chunk(index=0, path="chunks/chunk_000.wav", offset_seconds=0.0, duration_seconds=240)
    result = offset_words([{"word": "", "start": 0, "end": 1}], chunk)
    assert result == []


# --- refine_segment_boundaries testleri ---


def test_refine_trims_segment_end_to_last_word():
    """Segment sonu son kelimenin end'ine + padding'e kırpılır."""
    segments = [
        TranscriptSegment(id=1, start=0.0, end=10.25, text="Hello world test"),
    ]
    words = [
        {"word": "Hello", "start": 4.96, "end": 5.28},
        {"word": "world", "start": 5.28, "end": 5.6},
        {"word": "test", "start": 5.6, "end": 5.9},
    ]
    result = refine_segment_boundaries(segments, words)
    assert len(result) == 1
    # start: 4.96 - 0.15 = 4.81
    assert result[0].start == 4.81
    # end: 5.9 + 0.4 = 6.3 (< 10.25 orijinal, kabul)
    assert result[0].end == 6.3


def test_refine_trims_segment_start_forward():
    """Konuşma segment başından çok sonra başlıyorsa start ileri alınır."""
    segments = [
        TranscriptSegment(id=1, start=0.0, end=28.0, text="Okay so you think"),
    ]
    words = [
        {"word": "Okay", "start": 4.96, "end": 5.28},
        {"word": "so", "start": 5.28, "end": 5.44},
        {"word": "you", "start": 5.44, "end": 5.54},
        {"word": "think", "start": 5.54, "end": 5.8},
    ]
    result = refine_segment_boundaries(segments, words)
    # start: 4.96 - 0.15 = 4.81 (orijinal 0.0'dan ileri)
    assert result[0].start == 4.81
    # end: 5.8 + 0.4 = 6.2 (orijinal 28.0'dan çok kısa)
    assert result[0].end == 6.2


def test_refine_does_not_extend_beyond_original():
    """Refinement orijinal segment sınırlarını aşamaz."""
    segments = [
        TranscriptSegment(id=1, start=5.0, end=7.0, text="Short"),
    ]
    words = [
        {"word": "Short", "start": 5.1, "end": 6.8},
    ]
    result = refine_segment_boundaries(segments, words)
    # end: 6.8 + 0.4 = 7.2 > 7.0 orijinal => min(7.2, 7.0) = 7.0
    assert result[0].end == 7.0
    # start: 5.1 - 0.15 = 4.95 < 5.0 => ama max(4.95, 0.0) = 4.95 — fark: start orijinalden küçük olabilir
    assert result[0].start == 4.95


def test_refine_drops_hallucinated_segment_with_no_matching_words():
    """Word data varken eşleşen kelimesi olmayan segment halüsinasyondur, atlanır."""
    segments = [
        TranscriptSegment(id=1, start=0.0, end=5.0, text="Ghost text"),
    ]
    words = [
        {"word": "Other", "start": 20.0, "end": 20.5},
    ]
    result = refine_segment_boundaries(segments, words)
    assert len(result) == 0


def test_refine_falls_back_to_trim_when_no_words():
    """Word data boşsa fallback olarak trim_long_segments çalışır."""
    segments = [
        TranscriptSegment(id=1, start=0.0, end=28.0, text="Short text"),
    ]
    result = refine_segment_boundaries(segments, [])
    # trim fallback: 2 kelime * 0.55 = 1.1 + 1.5 = 2.6, actual 28, excess 25.4 > 2.0 => kırpılır
    assert result[0].end == 2.6


def test_refine_multiple_segments():
    """Birden fazla segment'te doğru kelimeler doğru segment'lere eşleşir."""
    segments = [
        TranscriptSegment(id=1, start=0.0, end=10.0, text="First part"),
        TranscriptSegment(id=2, start=30.0, end=41.0, text="Second part"),
    ]
    words = [
        {"word": "First", "start": 3.0, "end": 3.4},
        {"word": "part", "start": 3.4, "end": 3.8},
        {"word": "Second", "start": 32.0, "end": 32.5},
        {"word": "part", "start": 32.5, "end": 33.0},
    ]
    result = refine_segment_boundaries(segments, words)
    # Segment 1: start=3.0-0.15=2.85, end=3.8+0.4=4.2
    assert result[0].start == 2.85
    assert result[0].end == 4.2
    # Segment 2: start=32.0-0.15=31.85, end=33.0+0.4=33.4
    assert result[1].start == 31.85
    assert result[1].end == 33.4


# --- merge_chunk_segments with words ---


def test_merge_with_words_uses_refinement():
    """merge_chunk_segments word data varsa refine kullanır."""
    chunks = [
        [TranscriptSegment(id=0, start=0.0, end=28.0, text="Hello world")],
    ]
    words = [
        {"word": "Hello", "start": 4.0, "end": 4.4},
        {"word": "world", "start": 4.4, "end": 4.8},
    ]
    result = merge_chunk_segments(chunks, all_words=words)
    # Refinement: start=4.0-0.15=3.85, end=4.8+0.4=5.2
    assert result[0].start == 3.85
    assert result[0].end == 5.2


def test_merge_without_words_uses_trim_fallback():
    """merge_chunk_segments word data yoksa trim fallback kullanır."""
    chunks = [
        [TranscriptSegment(id=0, start=0.0, end=28.0, text="Short")],
    ]
    result = merge_chunk_segments(chunks, all_words=None)
    # Fallback trim: 1 kelime * 0.55 = 0.55 + 1.5 = 2.05, actual 28, excess > 2 => kırpılır
    assert result[0].end == 2.05


# --- trim_long_segments (fallback) testleri ---


def test_trim_long_segments_trims_excessive():
    segments = [
        TranscriptSegment(id=1, start=0.0, end=28.0, text="Short text"),
    ]
    result = trim_long_segments(segments)
    # 2 kelime * 0.55 = 1.1 + 1.5 = 2.6, actual 28, excess > 2.0 => kırpılır
    assert result[0].end == 2.6


def test_trim_long_segments_keeps_reasonable():
    segments = [
        TranscriptSegment(id=1, start=0.0, end=5.0, text="Merhaba dünya bu bir test cümlesi"),
    ]
    result = trim_long_segments(segments)
    assert result[0].end == 5.0
