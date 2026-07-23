import re
from pathlib import Path

from app.models import SubtitleRenderStyle
from app.subtitles.editing import parse_srt_timestamp


# Landscape (16:9) için varsayılan sanal çözünürlük.
_DEFAULT_PLAY_RES_X = 1920
_DEFAULT_PLAY_RES_Y = 1080
SRT_BLOCK_RE = re.compile(
    r"(?:^|\n)\s*(?:\d+\s*\n)?"
    r"(?P<start>\d{2,}:[0-5]\d:[0-5]\d,\d{3})\s*-->\s*"
    r"(?P<end>\d{2,}:[0-5]\d:[0-5]\d,\d{3})\s*\n"
    r"(?P<text>.*?)(?=\n\s*\n|\Z)",
    re.DOTALL,
)


def _resolve_play_res(
    video_width: int | None,
    video_height: int | None,
) -> tuple[int, int]:
    """Video boyutlarına göre ASS PlayRes değerlerini belirler.

    Dikey (portrait) videolarda PlayRes, videonun aspect ratio'suna göre
    ayarlanır.  Bu sayede ffmpeg/libass font boyutunu doğru ölçekler
    ve alt yazı ekran dışına taşmaz.
    """
    if video_width is None or video_height is None or video_width <= 0 or video_height <= 0:
        return _DEFAULT_PLAY_RES_X, _DEFAULT_PLAY_RES_Y

    aspect = video_width / video_height
    if aspect >= 1.0:
        # Landscape veya kare -> standart 1920x1080
        return _DEFAULT_PLAY_RES_X, _DEFAULT_PLAY_RES_Y

    # Portrait video: PlayRes'i videonun aspect ratio'suna orantıla.
    # Yükseklik referans alınır, genişlik orantılanır.
    play_res_y = _DEFAULT_PLAY_RES_Y
    play_res_x = round(play_res_y * aspect)
    # Çift sayıya yuvarla (ffmpeg uyumluluğu)
    play_res_x = play_res_x + (play_res_x % 2)
    return play_res_x, play_res_y


def _scale_font_size(
    font_size: int,
    play_res_x: int,
) -> int:
    """Portrait videolarda font boyutunu ekran genişliğine orantıla.

    Font boyutu, yatay video için kalibre edilmiştir (1920px genişlik).
    Daha dar portrait videolarda font'u küçültmek gerekir, aksi halde
    kelimeler sarılsa bile satır başına çok az kelime sığar.
    """
    if play_res_x >= _DEFAULT_PLAY_RES_X:
        return font_size
    ratio = play_res_x / _DEFAULT_PLAY_RES_X
    # Doğrusal küçültme yerine yumuşak ölçekleme — çok küçülmesin.
    # ratio=0.56 (9:16) -> scale_factor ≈ 0.72
    scale_factor = 0.4 + 0.6 * ratio
    return max(18, round(font_size * scale_factor))


def srt_to_ass(
    srt_text: str,
    style: SubtitleRenderStyle,
    video_width: int | None = None,
    video_height: int | None = None,
) -> str:
    play_res_x, play_res_y = _resolve_play_res(video_width, video_height)
    effective_font_size = _scale_font_size(style.font_size, play_res_x)
    events = []
    position = _ass_position(style.position_x, style.position_y, play_res_x, play_res_y)
    for match in SRT_BLOCK_RE.finditer(srt_text.replace("\r\n", "\n").replace("\r", "\n")):
        text = _escape_ass_text(match.group("text").strip())
        if not text:
            continue
        events.append(
            ",".join(
                [
                    "Dialogue: 0",
                    _format_ass_timestamp(parse_srt_timestamp(match.group("start"))),
                    _format_ass_timestamp(parse_srt_timestamp(match.group("end"))),
                    "Default",
                    "",
                    "0",
                    "0",
                    "0",
                    "",
                    f"{{\\an5\\q2\\pos({position[0]},{position[1]})}}{text}",
                ]
            )
        )
    return "\n".join([_ass_header(style, play_res_x, play_res_y, effective_font_size), *events, ""])


def write_ass_from_srt(
    srt_path: Path,
    output_path: Path,
    style: SubtitleRenderStyle,
    video_width: int | None = None,
    video_height: int | None = None,
) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        srt_to_ass(srt_path.read_text(encoding="utf-8"), style, video_width, video_height),
        encoding="utf-8",
    )


def _ass_header(
    style: SubtitleRenderStyle,
    play_res_x: int = _DEFAULT_PLAY_RES_X,
    play_res_y: int = _DEFAULT_PLAY_RES_Y,
    effective_font_size: int | None = None,
) -> str:
    font_size = effective_font_size if effective_font_size is not None else style.font_size
    outline_provided = "outline" in style.model_fields_set
    if style.box_enabled:
        border_style = "3"
        outline = str(style.outline) if outline_provided else "12"
        shadow = "0"
        outline_colour = _ass_color(style.box_color, opacity=style.box_opacity)
        back_colour = _ass_color(style.box_color, opacity=style.box_opacity)
    else:
        border_style = "1"
        outline = str(style.outline) if outline_provided else "4"
        shadow = "2"
        outline_colour = _ass_color(style.outline_color)
        back_colour = _ass_color(style.box_color, opacity=100)
    return "\n".join(
        [
            "[Script Info]",
            "ScriptType: v4.00+",
            f"PlayResX: {play_res_x}",
            f"PlayResY: {play_res_y}",
            "WrapStyle: 2",
            "ScaledBorderAndShadow: yes",
            "",
            "[V4+ Styles]",
            (
                "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
                "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
                "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding"
            ),
            (
                "Style: Default,Arial,"
                f"{font_size},{_ass_color(style.text_color)},{_ass_color(style.text_color)},"
                f"{outline_colour},{back_colour},"
                f"-1,0,0,0,100,100,0,0,{border_style},{outline},{shadow},5,0,0,0,1"
            ),
            "",
            "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        ]
    )


def _ass_position(
    position_x: int,
    position_y: int,
    play_res_x: int = _DEFAULT_PLAY_RES_X,
    play_res_y: int = _DEFAULT_PLAY_RES_Y,
) -> tuple[int, int]:
    x = round(play_res_x * position_x / 100)
    y = round(play_res_y * position_y / 100)
    return max(0, min(play_res_x, x)), max(0, min(play_res_y, y))


def _ass_color(hex_color: str, opacity: int = 100) -> str:
    """Hex rengi ASS &HAABBGGRR formatına çevirir. opacity: 0-100."""
    alpha = round((100 - opacity) * 2.55)
    alpha_hex = f"{max(0, min(255, alpha)):02X}"
    red = hex_color[1:3]
    green = hex_color[3:5]
    blue = hex_color[5:7]
    return f"&H{alpha_hex}{blue}{green}{red}".upper()


def _format_ass_timestamp(seconds: float) -> str:
    centiseconds_total = max(0, int(round(seconds * 100)))
    hours, remainder = divmod(centiseconds_total, 360_000)
    minutes, remainder = divmod(remainder, 6_000)
    secs, centiseconds = divmod(remainder, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{centiseconds:02d}"


def _escape_ass_text(text: str) -> str:
    single_line = " ".join(text.split())
    return single_line.replace("\\", "\\\\").replace("{", "(").replace("}", ")")
