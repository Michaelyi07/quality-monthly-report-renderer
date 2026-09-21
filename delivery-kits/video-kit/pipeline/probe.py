"""媒体信息读取。

优先用 ffprobe；机器上只有 ffmpeg 时，退回解析 `ffmpeg -i` 的 stderr。
后者能拿到时长、分辨率、SAR/DAR、帧率、视频/音频编码与采样率，
足够 QC 里的时长与比例一致性检查使用。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Optional

from ffmpeg_adapter import FFmpegAdapter


@dataclass
class StreamInfo:
    index: int
    codec: str = ""
    kind: str = ""          # video / audio / unknown
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    sar: str | None = None
    dar: str | None = None
    sample_rate: int | None = None
    channels: str | None = None


@dataclass
class MediaInfo:
    path: str
    exists: bool = False
    duration: float | None = None
    bitrate_kbps: float | None = None
    format_name: str = ""
    streams: list[StreamInfo] = field(default_factory=list)
    raw: str = ""

    @property
    def video(self) -> StreamInfo | None:
        return next((s for s in self.streams if s.kind == "video"), None)

    @property
    def audio(self) -> StreamInfo | None:
        return next((s for s in self.streams if s.kind == "audio"), None)

    @property
    def width(self) -> int | None:
        return self.video.width if self.video else None

    @property
    def height(self) -> int | None:
        return self.video.height if self.video else None

    def aspect_ratio(self) -> str | None:
        if not self.width or not self.height:
            return None
        from math import gcd

        g = gcd(self.width, self.height)
        return f"{self.width // g}:{self.height // g}"

    def to_dict(self) -> dict:
        d = asdict(self)
        d.pop("raw", None)
        d["aspect_ratio"] = self.aspect_ratio()
        return d


_DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
_BITRATE_RE = re.compile(r"bitrate:\s*(\d+(?:\.\d+)?)\s*kb/s")
_INPUT_RE = re.compile(r"Input #\d+,\s*([^,]+),\s*from\s*'")
_STREAM_RE = re.compile(
    r"Stream #\d+:(\d+)(?:\[0x[0-9a-f]+\])?(?:\([^)]*\))?:\s*(\w+):\s*([^\r\n]*)"
)
_RES_RE = re.compile(r",\s*(\d{2,5})x(\d{2,5})")
_SAR_RE = re.compile(r"\[SAR\s*(\d+:\d+)\s*DAR\s*(\d+:\d+)\]")
_FPS_RE = re.compile(r"(\d+(?:\.\d+)?)\s*fps")
_HZ_RE = re.compile(r"(\d+)\s*Hz")
_CH_RE = re.compile(r"Hz,\s*(\w+),")


def _hms_to_sec(h: str, m: str, s: str) -> float:
    return int(h) * 3600 + int(m) * 60 + float(s)


def parse_ffmpeg_i_output(text: str) -> tuple[float | None, float | None, str, list[StreamInfo]]:
    duration = None
    d = _DURATION_RE.search(text)
    if d:
        duration = _hms_to_sec(*d.groups())

    bitrate = None
    b = _BITRATE_RE.search(text)
    if b:
        bitrate = float(b.group(1))

    fmt = ""
    f = _INPUT_RE.search(text)
    if f:
        fmt = f.group(1).strip()

    streams: list[StreamInfo] = []
    for m in _STREAM_RE.finditer(text):
        idx = int(m.group(1))
        kind_raw = m.group(2).lower()
        rest = m.group(3)
        kind = "video" if kind_raw == "video" else "audio" if kind_raw == "audio" else "unknown"
        codec = rest.split(",")[0].split("(")[0].strip()
        st = StreamInfo(index=idx, codec=codec, kind=kind)
        r = _RES_RE.search(rest)
        if r:
            st.width, st.height = int(r.group(1)), int(r.group(2))
        s = _SAR_RE.search(rest)
        if s:
            st.sar, st.dar = s.group(1), s.group(2)
        fps = _FPS_RE.search(rest)
        if fps:
            st.fps = float(fps.group(1))
        hz = _HZ_RE.search(rest)
        if hz:
            st.sample_rate = int(hz.group(1))
        ch = _CH_RE.search(rest)
        if ch:
            st.channels = ch.group(1)
        streams.append(st)

    return duration, bitrate, fmt, streams


def probe(path: str | Path, adapter: FFmpegAdapter) -> MediaInfo:
    p = Path(path)
    info = MediaInfo(path=str(p), exists=p.exists())
    if not p.exists():
        info.raw = "file not found"
        return info
    if not adapter.available():
        info.raw = "ffmpeg unavailable"
        return info

    ffprobe_exe = adapter.ffprobe_exe()
    if ffprobe_exe:
        r = adapter.run(
            [
                ffprobe_exe,
                "-v",
                "error",
                "-show_entries",
                "format=duration,bit_rate,format_name",
                "-show_entries",
                "stream=index,codec_name,codec_type,width,height,r_frame_rate,sample_rate,channels,sample_aspect_ratio,display_aspect_ratio",
                "-of",
                "default=noprint_wrappers=1",
                str(p),
            ]
        )
        if r.ok:
            info.raw = r.stdout
            dur = re.search(r"^duration=([\d.]+)$", r.stdout, re.M)
            if dur:
                info.duration = float(dur.group(1))
            br = re.search(r"^bit_rate=(\d+)$", r.stdout, re.M)
            if br:
                info.bitrate_kbps = int(br.group(1)) / 1000
            fm = re.search(r"^format_name=(\S+)$", r.stdout, re.M)
            if fm:
                info.format_name = fm.group(1)
            for block in r.stdout.split("[STREAM]"):
                idx = re.search(r"^index=(\d+)$", block, re.M)
                if not idx:
                    continue
                ctype = re.search(r"^codec_type=(\w+)$", block, re.M)
                codec = re.search(r"^codec_name=(\S+)$", block, re.M)
                st = StreamInfo(
                    index=int(idx.group(1)),
                    codec=codec.group(1) if codec else "",
                    kind=ctype.group(1) if ctype else "unknown",
                )
                w = re.search(r"^width=(\d+)$", block, re.M)
                h = re.search(r"^height=(\d+)$", block, re.M)
                if w and h:
                    st.width, st.height = int(w.group(1)), int(h.group(1))
                fps = re.search(r"^r_frame_rate=(\d+)/(\d+)$", block, re.M)
                if fps and int(fps.group(2)):
                    st.fps = int(fps.group(1)) / int(fps.group(2))
                sr = re.search(r"^sample_rate=(\d+)$", block, re.M)
                if sr:
                    st.sample_rate = int(sr.group(1))
                ch = re.search(r"^channels=(\d+)$", block, re.M)
                if ch:
                    st.channels = ch.group(1)
                sar = re.search(r"^sample_aspect_ratio=(\S+)$", block, re.M)
                if sar:
                    st.sar = sar.group(1)
                dar = re.search(r"^display_aspect_ratio=(\S+)$", block, re.M)
                if dar:
                    st.dar = dar.group(1)
                info.streams.append(st)
            return info

    # 没有 ffprobe：解析 ffmpeg -i 的 stderr
    r = adapter.run([adapter.ffmpeg_exe(), "-hide_banner", "-i", str(p)])
    info.raw = r.stderr or r.stdout
    duration, bitrate, fmt, streams = parse_ffmpeg_i_output(info.raw)
    info.duration = duration
    info.bitrate_kbps = bitrate
    info.format_name = fmt
    info.streams = streams
    return info
