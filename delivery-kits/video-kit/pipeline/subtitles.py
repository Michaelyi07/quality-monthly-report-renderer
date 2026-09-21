"""字幕生成：时间线 -> 中英双语 ASS（烧录用）+ 独立 SRT（交付用）。

ASS 由分镜脚本直接推导，字幕时间轴和画面切点同源，改脚本即可重跑，
不需要在剪辑软件里手动对轴。
"""
from __future__ import annotations

import html
from pathlib import Path


def srt_ts(seconds: float) -> str:
    if seconds < 0:
        seconds = 0.0
    ms = int(round(seconds * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def ass_ts(seconds: float) -> str:
    if seconds < 0:
        seconds = 0.0
    cs = int(round(seconds * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h:d}:{m:02d}:{s:02d}.{cs:02d}"


def write_srt(cues: list[tuple[float, float, str]], path: str | Path) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for i, (start, end, text) in enumerate(cues, start=1):
        lines.append(str(i))
        lines.append(f"{srt_ts(start)} --> {srt_ts(end)}")
        lines.append(text.replace("\\N", "\n"))
        lines.append("")
    p.write_text("\n".join(lines), encoding="utf-8")
    return p


ASS_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Zh,{font_zh},{size_zh},&H00FFFFFF,&H000000FF,&H00101010,&H80000000,0,0,0,0,100,100,0,0,1,{outline},{shadow},2,{margin_l},{margin_l},{margin_v},1
Style: En,{font_en},{size_en},&H00FFFFFF,&H000000FF,&H00101010,&H80000000,0,0,0,0,100,100,0,0,1,{outline},{shadow},2,{margin_l},{margin_l},{margin_v_en},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def _esc(text: str) -> str:
    """ASS 里需要转义的字符；\\N 是换行，先保护起来。"""
    text = text.replace("\\N", "\n")
    text = html.escape(text, quote=False)
    text = text.replace("\n", "\\N")
    text = text.replace("{", "\\{").replace("}", "\\}")
    return text


def write_bilingual_ass(
    cues: list[tuple[float, float, str, str]],
    path: str | Path,
    width: int = 1920,
    height: int = 1080,
    font_zh: str = "Microsoft YaHei",
    font_en: str = "Arial",
    size_zh: int | None = None,
    size_en: int | None = None,
    outline: int = 3,
    shadow: int = 1,
) -> Path:
    """cues: [(start, end, zh, en), ...] 双语同时烧录（中文在上，英文在下）。

    字号默认按画面短边取比例，这样 9:16 和 1:1 的字幕不会显得过小，
    换算之后竖屏里一行也能放下和横屏差不多的字数。
    """
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    short = min(width, height)
    if size_zh is None:
        size_zh = max(int(short * 0.058), 18)
    if size_en is None:
        size_en = max(int(short * 0.041), 14)
    margin_v = int(height * 0.075)
    margin_v_en = int(margin_v * 0.38)   # 英文行更贴底，中文行在上
    margin_l = int(width * 0.055)
    out = [
        ASS_HEADER.format(
            w=width,
            h=height,
            font_zh=font_zh,
            font_en=font_en,
            size_zh=size_zh,
            size_en=size_en,
            outline=max(int(short * 0.0028), 2),
            shadow=shadow,
            margin_l=margin_l,
            margin_v=margin_v,
            margin_v_en=margin_v_en,
        )
    ]
    for start, end, zh, en in cues:
        if zh:
            out.append(
                f"Dialogue: 0,{ass_ts(start)},{ass_ts(end)},Zh,,0,0,0,,{_esc(zh)}"
            )
        if en:
            out.append(
                f"Dialogue: 0,{ass_ts(start)},{ass_ts(end)},En,,0,0,0,,{_esc(en)}"
            )
    out.append("")
    p.write_text("\n".join(out), encoding="utf-8")
    return p


def cues_from_storyboard(shots: list[dict]) -> list[tuple[float, float, str, str]]:
    """把分镜的绝对时间轴换算成字幕 cue。

    shots 里每个镜头带 start / duration（秒）与 caption_zh / caption_en。
    """
    cues = []
    cursor = 0.0
    for shot in shots:
        start = float(shot.get("start", cursor))
        dur = float(shot.get("duration", 0))
        end = start + dur
        cues.append((start, end, shot.get("caption_zh", ""), shot.get("caption_en", "")))
        cursor = end
    return cues
