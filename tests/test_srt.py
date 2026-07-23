from app.models import Transcript, TranscriptSegment
from app.subtitles.srt import format_srt_timestamp, transcript_to_srt


def test_format_srt_timestamp_rounds_milliseconds():
    assert format_srt_timestamp(3661.2345) == "01:01:01,234"


def test_transcript_to_srt_skips_empty_segments():
    transcript = Transcript(
        job_id="job_test",
        segments=[
            TranscriptSegment(id=1, start=0, end=1.5, text="Hello"),
            TranscriptSegment(id=2, start=2, end=3, text="  "),
        ],
    )

    assert transcript_to_srt(transcript) == "1\n00:00:00,000 --> 00:00:01,500\nHello\n"


def _srt_blocks(srt_text: str) -> list[list[str]]:
    return [block.splitlines() for block in srt_text.strip().split("\n\n")]


def _cue_text(block: list[str]) -> str:
    return " ".join(block[2:])


def _all_cues_are_single_line(blocks: list[list[str]]) -> bool:
    return all(len(block[2:]) == 1 for block in blocks)


def test_transcript_to_srt_splits_long_segments_into_short_single_line_cues():
    transcript = Transcript(
        job_id="job_test",
        segments=[
            TranscriptSegment(
                id=1,
                start=0,
                end=12,
                text=(
                    "This is a deliberately long subtitle sentence that should be split into "
                    "readable chunks instead of becoming a four line render."
                ),
            )
        ],
    )

    blocks = _srt_blocks(transcript_to_srt(transcript))

    assert len(blocks) == 5
    assert _all_cues_are_single_line(blocks)
    assert all(len(line) <= 82 for block in blocks for line in block[2:])
    assert all(len(_cue_text(block)) <= 76 for block in blocks)


def test_transcript_to_srt_uses_short_cues_for_very_fast_speech():
    transcript = Transcript(
        job_id="job_test",
        segments=[
            TranscriptSegment(
                id=1,
                start=0,
                end=4,
                text=(
                    "This fast section contains enough translated words to overflow a normal subtitle block, "
                    "so it should become several timed cues instead of one dense multi line subtitle."
                ),
            )
        ],
    )

    blocks = _srt_blocks(transcript_to_srt(transcript))

    assert 4 <= len(blocks) <= 5
    assert _all_cues_are_single_line(blocks)
    assert all(len(line) <= 82 for block in blocks for line in block[2:])
    assert all(len(_cue_text(block)) <= 48 for block in blocks)


def test_transcript_to_srt_uses_medium_cues_for_fast_speech():
    transcript = Transcript(
        job_id="job_test",
        segments=[
            TranscriptSegment(
                id=1,
                start=0,
                end=4,
                text=(
                    "Alpha bravo charlie delta echo foxtrot golf hotel india juliet "
                    "kilo lima mike november oscar papa."
                ),
            )
        ],
    )

    blocks = _srt_blocks(transcript_to_srt(transcript))

    assert len(blocks) == 2
    assert _all_cues_are_single_line(blocks)
    assert all(len(_cue_text(block)) <= 56 for block in blocks)


def test_transcript_to_srt_caps_long_silent_duration_for_short_text():
    transcript = Transcript(
        job_id="job_test",
        segments=[TranscriptSegment(id=1, start=10, end=30, text="Short line")],
    )

    assert "00:00:10,000 --> 00:00:15,000" in transcript_to_srt(transcript)


def test_transcript_to_srt_splits_long_display_time_even_when_text_is_not_dense():
    transcript = Transcript(
        job_id="job_test",
        segments=[
            TranscriptSegment(
                id=1,
                start=3.9,
                end=8.9,
                text="Insha Allah it is coming out, it is probably a test",
            )
        ],
    )

    blocks = _srt_blocks(transcript_to_srt(transcript))

    assert len(blocks) == 3
    assert _all_cues_are_single_line(blocks)
    assert blocks[0][1] == "00:00:03,900 --> 00:00:05,635"
    assert blocks[-1][1].endswith("00:00:08,900")


def test_transcript_to_srt_leaves_gap_before_near_next_segment():
    transcript = Transcript(
        job_id="job_test",
        segments=[
            TranscriptSegment(id=1, start=0, end=4, text="First subtitle line"),
            TranscriptSegment(id=2, start=2, end=3, text="Second subtitle line"),
        ],
    )

    blocks = _srt_blocks(transcript_to_srt(transcript))

    assert blocks[0][1] == "00:00:00,000 --> 00:00:01,960"
    assert blocks[1][1] == "00:00:02,000 --> 00:00:03,000"


def test_transcript_to_srt_splits_single_very_long_word_safely():
    transcript = Transcript(
        job_id="job_test",
        segments=[TranscriptSegment(id=1, start=0, end=3, text="a" * 95)],
    )

    blocks = _srt_blocks(transcript_to_srt(transcript))

    assert len(blocks) == 3
    assert _all_cues_are_single_line(blocks)
    assert [len(_cue_text(block)) for block in blocks] == [44, 44, 7]


def test_transcript_to_srt_flattens_source_line_breaks():
    transcript = Transcript(
        job_id="job_test",
        segments=[TranscriptSegment(id=1, start=0, end=2, text="First line\nSecond line")],
    )

    blocks = _srt_blocks(transcript_to_srt(transcript))

    assert blocks[0][2:] == ["First line Second line"]
