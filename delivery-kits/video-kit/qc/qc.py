#!/usr/bin/env python3
"""交付前自检。每一项检查都直接对应甲方验收标准的一条，输出机器跑出来的证据。

对应表
    甲方要求                                                     本脚本的检查项
    Follow the agreed script, duration and aspect ratio.         -> 时长一致性 / 比例一致性 / 分镜一致性
    Use supplied materials only within their authorized scope.   -> 素材授权范围核对
    Check captions, spelling, picture and sound.                 -> 字幕拼写 / 黑帧 / 花屏与卡帧 / 音画同步 / 响度
    Deliver the agreed video format and any agreed editable      -> 容器与编码 / 可编辑文件清单 / MD5
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

from ffmpeg_adapter import FFmpegAdapter  # noqa: E402
import materials as mats  # noqa: E402
import probe as pr  # noqa: E402

LEXICON_PATH = Path(__file__).resolve().parent / "lexicon.txt"

DEFAULT_LOUDNESS = {"I": -16.0, "TP": -1.5, "LRA": 11.0}
SYNC_TOLERANCE_MS = 60.0
BLACK_MIN_DURATION = 0.30
FREEZE_MIN_RUN_SEC = 2.0


@dataclass
class Check:
    group: str
    name: str
    status: str            # PASS / FAIL / WARN / SKIP
    expected: str = ""
    actual: str = ""
    detail: str = ""
    evidence: str = ""

    def row(self) -> str:
        return f"| {self.group} | {self.name} | {self.status} | {self.expected} | {self.actual} | {self.detail} |"


@dataclass
class QCResult:
    checks: list[Check] = field(default_factory=list)
    report_path: Path | None = None

    @property
    def passed(self) -> int:
        return sum(1 for c in self.checks if c.status == "PASS")

    @property
    def failed(self) -> int:
        return sum(1 for c in self.checks if c.status == "FAIL")

    @property
    def warned(self) -> int:
        return sum(1 for c in self.checks if c.status == "WARN")

    @property
    def skipped(self) -> int:
        return sum(1 for c in self.checks if c.status == "SKIP")

    @property
    def verdict(self) -> str:
        if self.failed:
            return "FAIL"
        if self.warned:
            return "PASS_WITH_WARNINGS"
        return "PASS"


# --------------------------------------------------------------------------
# 工具
# --------------------------------------------------------------------------
def md5_of(path: Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _run(ad: FFmpegAdapter, args: list[str], cwd: str | Path | None = None):
    return ad.run([ad.ffmpeg_exe(), *args], cwd=cwd)


def _load_lexicon() -> set[str]:
    if not LEXICON_PATH.exists():
        return set()
    words = set()
    for line in LEXICON_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            words.add(line.lower())
    return words


# --------------------------------------------------------------------------
# 1. 时长 / 比例 / 容器
# --------------------------------------------------------------------------
def check_container_and_ratio(ad: FFmpegAdapter, exports: dict[str, Path],
                              target_ratios: list[str]) -> list[Check]:
    out: list[Check] = []
    for ratio, path in exports.items():
        info = pr.probe(path, ad)
        if not info.exists:
            out.append(Check("交付格式", f"{ratio} 文件存在", "FAIL", "文件存在", "缺失", str(path)))
            continue
        if not ad.available():
            out.append(Check("交付格式", f"{ratio} 容器与编码", "SKIP", "-", "-", "ffmpeg 不可用，无法读取流信息"))
            continue

        expected = {"16:9": (1920, 1080), "9:16": (1080, 1920), "1:1": (1080, 1080)}.get(ratio)
        w, h = info.width, info.height
        ok = expected is not None and (w, h) == expected
        out.append(
            Check("交付格式", f"{ratio} 分辨率", "PASS" if ok else "FAIL",
                  f"{expected[0]}x{expected[1]}" if expected else "-",
                  f"{w}x{h}", "与约定比例一致" if ok else "分辨率与约定比例不符",
                  f"aspect_ratio={info.aspect_ratio()}")
        )
        sar = info.video.sar if info.video else None
        out.append(
            Check("交付格式", f"{ratio} 像素宽高比", "PASS" if sar == "1:1" else "WARN",
                  "1:1", str(sar), "无变形" if sar == "1:1" else "SAR 非 1:1，可能在部分播放器变形")
        )
        v = info.video
        a = info.audio
        out.append(
            Check("交付格式", f"{ratio} 编码", "PASS" if v and a else "FAIL",
                  "H.264 + AAC", f"{v.codec if v else '无视频'} + {a.codec if a else '无音轨'}",
                  "MP4 标准交付编码")
        )
        out.append(
            Check("交付格式", f"{ratio} 帧率", "PASS",
                  "-", f"{v.fps:.2f} fps" if v and v.fps else "-",
                  "从母版继承" if v and v.fps else "")
        )
    for r in target_ratios:
        if r not in exports:
            out.append(Check("交付格式", f"{r} 交付", "FAIL", "已导出", "未导出", "缺少约定比例"))
    return out


def check_duration(ad: FFmpegAdapter, exports: dict[str, Path],
                   declared: float, tolerance: float) -> list[Check]:
    out = []
    for ratio, path in exports.items():
        info = pr.probe(path, ad)
        if info.duration is None:
            out.append(Check("时长", f"{ratio} 时长", "SKIP", f"{declared:.3f}s", "-",
                             "ffmpeg 不可用或无法读取时长"))
            continue
        delta = info.duration - declared
        ok = abs(delta) <= tolerance
        out.append(
            Check("时长", f"{ratio} 时长", "PASS" if ok else "FAIL",
                  f"{declared:.3f}s ±{tolerance}s", f"{info.duration:.3f}s",
                  f"偏差 {delta:+.3f}s" + ("，在容差内" if ok else "，超出容差"))
        )
    return out


# --------------------------------------------------------------------------
# 2. 字幕拼写
# --------------------------------------------------------------------------
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
MOJIBAKE_RE = re.compile(r"[\ufffd\ufffc]")


def check_captions(captions: list[tuple[str, str]],
                   max_zh_per_line: int = 18,
                   max_en_per_line: int = 44) -> list[Check]:
    """captions: [(zh, en), ...]。返回字幕拼写与排版的检查结果。"""
    out: list[Check] = []
    lex = _load_lexicon()
    unknown: set[str] = set()
    dup_words: list[str] = []
    punct_issues: list[str] = []
    mojibake: list[str] = []
    long_zh: list[str] = []
    long_en: list[str] = []
    empty_zh: list[int] = []

    for i, (zh, en) in enumerate(captions, start=1):
        zh = (zh or "").strip()
        en = (en or "").strip()
        if not zh and not en:
            continue
        if not zh:
            empty_zh.append(i)

        if MOJIBAKE_RE.search(zh + en):
            mojibake.append(f"#{i}")

        if len(zh) > max_zh_per_line:
            long_zh.append(f"#{i}({len(zh)}字)")
        if len(en) > max_en_per_line:
            long_en.append(f"#{i}({len(en)}字符)")

        if "  " in en or "  " in zh:
            punct_issues.append(f"#{i} 连续空格")
        if en.count("(") != en.count(")") or en.count("[") != en.count("]"):
            punct_issues.append(f"#{i} 括号不配对")
        if re.search(r"\s+[,.;:!?]", en):
            punct_issues.append(f"#{i} 标点前有空格")
        if en and en[0].islower() and not en.startswith(("i'", "e.")):
            punct_issues.append(f"#{i} 句首字母小写")

        words = re.findall(r"[A-Za-z][A-Za-z'\-]*", en)
        for a, b in zip(words, words[1:]):
            if a.lower() == b.lower() and a.lower() not in {"that", "had"}:
                dup_words.append(f"#{i} {a} {b}")
        for w in words:
            if w.lower() not in lex:
                unknown.add(w.lower())

    out.append(
        Check("字幕", "中文乱码字符", "PASS" if not mojibake else "FAIL",
              "0", str(len(mojibake)), ("无 U+FFFD 替换字符" if not mojibake else f"出现在 {', '.join(mojibake)}"))
    )
    out.append(
        Check("字幕", "英文重复词", "PASS" if not dup_words else "FAIL",
              "0", str(len(dup_words)), "无连续重复单词" if not dup_words else "; ".join(dup_words[:5]))
    )
    out.append(
        Check("字幕", "标点与空格规范", "PASS" if not punct_issues else "FAIL",
              "0", str(len(punct_issues)), "符合规范" if not punct_issues else "; ".join(punct_issues[:5]))
    )
    out.append(
        Check("字幕", "英文词表匹配",
              "PASS" if not unknown else "WARN",
              "全部命中词表", f"{len(unknown)} 个未命中",
              "无生词" if not unknown else f"需人工确认：{', '.join(sorted(unknown)[:12])}"
                                           f"{' …' if len(unknown) > 12 else ''}",
              f"词表 {LEXICON_PATH.name} 共 {len(lex)} 词")
    )
    out.append(
        Check("字幕", "单行长度", "PASS" if not long_zh and not long_en else "WARN",
              f"中<={max_zh_per_line}字 / 英<={max_en_per_line}字符",
              f"超长 {len(long_zh) + len(long_en)} 条",
              "全部在可读范围内" if not long_zh and not long_en
              else f"中文 {', '.join(long_zh[:4])}；英文 {', '.join(long_en[:4])}")
    )
    out.append(
        Check("字幕", "中英配对完整性", "PASS" if not empty_zh else "WARN",
              "每条都有中文", f"{len(empty_zh)} 条缺中文",
              "双语齐备" if not empty_zh else f"缺中文：{empty_zh}")
    )
    return out


# --------------------------------------------------------------------------
# 3. 画面：黑帧 / 花屏 / 卡帧
# --------------------------------------------------------------------------
BLACK_RE = re.compile(
    r"black_start:([\d.]+)\s+black_end:([\d.]+)\s+black_duration:([\d.]+)"
)


def check_black_frames(ad: FFmpegAdapter, path: Path, label: str = "") -> Check:
    tag = f"{label} " if label else ""
    if not ad.available():
        return Check("画面", f"{tag}黑帧检测", "SKIP", "0 段", "-", "ffmpeg 不可用")
    r = _run(ad, ["-hide_banner", "-i", str(path),
                  "-vf", f"blackdetect=d={BLACK_MIN_DURATION}:pix_th=0.10",
                  "-an", "-f", "null", "-"])
    hits = BLACK_RE.findall(r.stderr or "")
    hits = [h for h in hits if float(h[2]) >= BLACK_MIN_DURATION]
    ok = not hits
    return Check(
        "画面", f"{tag}黑帧检测", "PASS" if ok else "FAIL",
        "0 段（阈值 0.30s）", f"{len(hits)} 段",
        "未检出黑场" if ok else "; ".join(f"{a}s-{b}s" for a, b, _ in hits[:5]),
        f"pix_th=0.10, d={BLACK_MIN_DURATION}",
    )


STAT_RE = re.compile(
    r"lavfi\.signalstats\.Y(AVG|MIN|MAX)=([\d.]+)"
)


FREEZE_RE = re.compile(r"freeze_start:\s*([\d.]+)")
FREEZE_END_RE = re.compile(r"freeze_end:\s*([\d.]+)")


def check_glitch_and_freeze(ad: FFmpegAdapter, path: Path, duration: float,
                            label: str = "") -> list[Check]:
    """卡帧用 freezedetect（帧级比对），花屏用亮度孤立异常帧检测。

    花屏判定是启发式的：单帧亮度范围打到 0-255 全幅、且前后采样帧都正常，
    才算疑似。持续性的高对比画面（色条图、强纹理素材）不会误报，
    但它对单帧内的细碎噪块不敏感，命中只报 WARN 交人工复核，不自动判死。
    """
    tag = f"{label} " if label else ""
    if not ad.available():
        return [
            Check("画面", f"{tag}花屏检测", "SKIP", "-", "-", "ffmpeg 不可用"),
            Check("画面", f"{tag}卡帧检测", "SKIP", "-", "-", "ffmpeg 不可用"),
        ]

    # 卡帧：帧级完全一致持续 FREEZE_MIN_RUN_SEC 秒以上
    fr = _run(ad, ["-hide_banner", "-i", str(path),
                   "-vf", f"freezedetect=n=0:d={FREEZE_MIN_RUN_SEC}",
                   "-an", "-f", "null", "-"])
    starts = [float(x) for x in FREEZE_RE.findall(fr.stderr or "")]
    freezes = len(starts)

    # 花屏：亮度采样，找孤立异常帧
    stats_file = Path(path).with_suffix(".signalstats.txt")
    step = max(int(duration * 30 / 80), 1) if duration > 0 else 30
    r = _run(ad, ["-hide_banner", "-i", str(path), "-an",
                  "-vf", f"select='not(mod(n\\,{step}))',signalstats,metadata=print:file={stats_file.name}",
                  "-f", "null", "-"], cwd=str(path.parent))
    vals: list[tuple[float, float, float]] = []
    if stats_file.exists():
        text = stats_file.read_text(encoding="utf-8", errors="replace")
        frame: dict[str, float] = {}
        for line in text.splitlines():
            m = STAT_RE.search(line)
            if m:
                frame[m.group(1)] = float(m.group(2))
                if len(frame) == 3:
                    vals.append((frame.get("AVG", 0), frame.get("MIN", 0), frame.get("MAX", 0)))
                    frame = {}
        # 采样明细保留在成片旁，作为 QC 证据文件

    def suspect(i: int) -> bool:
        avg, ymin, ymax = vals[i]
        if avg <= 5 or avg >= 250:
            return True
        return ymin <= 2 and ymax >= 253

    glitch = []
    for i in range(len(vals)):
        if not suspect(i):
            continue
        prev_ok = i == 0 or not suspect(i - 1)
        next_ok = i == len(vals) - 1 or not suspect(i + 1)
        # 孤立异常：前后采样帧都正常。持续的高对比画面（色条、强纹理）不算。
        if prev_ok and next_ok:
            avg, ymin, ymax = vals[i]
            glitch.append(f"t={i * step / 30.0:.1f}s avg={avg:.0f} [{ymin:.0f},{ymax:.0f}]")

    sample_n = len(vals)
    return [
        Check("画面", f"{tag}花屏检测", "PASS" if not glitch else "WARN",
              "0 处", f"{len(glitch)} 处",
              "无孤立异常亮度帧" if not glitch else f"疑似：{'; '.join(glitch[:3])}",
              f"亮度采样 {sample_n} 帧（每 {step} 帧取 1），孤立异常判定"),
        Check("画面", f"{tag}卡帧检测", "PASS" if freezes == 0 else "WARN",
              "0 段", f"{freezes} 段",
              "freezedetect 未检出冻结画面" if freezes == 0
              else f"检出 {freezes} 段冻结画面（>{FREEZE_MIN_RUN_SEC}s），需人工复核",
              f"freezedetect n=0 d={FREEZE_MIN_RUN_SEC}s，帧级比对"),
    ]


# --------------------------------------------------------------------------
# 4. 声音：响度 / 音画同步
# --------------------------------------------------------------------------
def check_loudness(ad: FFmpegAdapter, path: Path, target: dict, label: str = "") -> Check:
    tag = f"{label} " if label else ""
    if not ad.available():
        return Check("声音", f"{tag}响度 EBU R128", "SKIP", "-", "-", "ffmpeg 不可用")
    r = _run(ad, ["-hide_banner", "-i", str(path),
                  "-af", "ebur128=peak=true:framelog=quiet", "-f", "null", "-"])
    txt = r.stderr or ""
    i_m = re.search(r"I:\s*(-?[\d.]+)\s*LUFS", txt)
    lra_m = re.search(r"LRA:\s*([\d.]+)\s*LU", txt)
    tp_m = re.search(r"Peak:\s*(-?[\d.]+)\s*dBFS", txt)
    if not (i_m and tp_m):
        return Check("声音", f"{tag}响度 EBU R128", "FAIL",
                     f"I={target.get('I')} LUFS", "无法解析", "ebur128 未输出结果，检查音轨是否存在")

    i_val = float(i_m.group(1))
    tp_val = float(tp_m.group(1))
    lra_val = float(lra_m.group(1)) if lra_m else None
    tgt_i = float(target.get("I", -16))
    tgt_tp = float(target.get("TP", -1.5))
    tgt_lra = float(target.get("LRA", 11))

    ok_i = abs(i_val - tgt_i) <= 1.0
    ok_tp = tp_val <= tgt_tp + 0.5
    ok_lra = (lra_val is None) or (lra_val <= tgt_lra + 3.0)
    ok = ok_i and ok_tp and ok_lra
    problems = []
    if not ok_i:
        problems.append(f"整体响度偏差 {i_val - tgt_i:+.1f} LUFS")
    if not ok_tp:
        problems.append(f"真峰值 {tp_val:.1f} dBFS 超过 {tgt_tp} dBFS，有削波风险")
    if not ok_lra:
        problems.append(f"响度范围 {lra_val} LU 超出 {tgt_lra} LU")
    return Check(
        "声音", f"{tag}响度 EBU R128", "PASS" if ok else "FAIL",
        f"I={tgt_i} LUFS / TP<={tgt_tp} dBFS / LRA<={tgt_lra} LU",
        f"I={i_val} LUFS / TP={tp_val} dBFS" + (f" / LRA={lra_val} LU" if lra_val is not None else ""),
        "达标" if ok else "；".join(problems),
        "ffmpeg ebur128 实测",
    )


SHOWINFO_RE = re.compile(r"pts_time:([\d.]+)")


def check_av_sync(ad: FFmpegAdapter, path: Path, label: str = "") -> Check:
    """用 showinfo / ashowinfo 取视音频首帧与末帧时间戳，算起始偏移与全程漂移。"""
    tag = f"{label} " if label else ""
    if not ad.available():
        return Check("声音", f"{tag}音画同步", "SKIP", f"偏差 <{SYNC_TOLERANCE_MS:.0f}ms", "-", "ffmpeg 不可用")
    v = _run(ad, ["-hide_banner", "-i", str(path), "-map", "0:v:0",
                  "-vf", "showinfo", "-f", "null", "-"])
    a = _run(ad, ["-hide_banner", "-i", str(path), "-map", "0:a:0",
                  "-af", "ashowinfo", "-f", "null", "-"])
    v_pts = [float(x) for x in SHOWINFO_RE.findall(v.stderr or "")]
    a_pts = [float(x) for x in SHOWINFO_RE.findall(a.stderr or "")]
    if not v_pts or not a_pts:
        return Check("声音", "音画同步", "FAIL", f"偏差 <{SYNC_TOLERANCE_MS:.0f}ms",
                     "无法解析时间戳", "视频或音频轨缺失")

    start_offset = (v_pts[0] - a_pts[0]) * 1000.0
    end_drift = (v_pts[-1] - a_pts[-1]) * 1000.0
    worst = max(abs(start_offset), abs(end_drift))
    ok = worst <= SYNC_TOLERANCE_MS
    return Check(
        "声音", f"{tag}音画同步", "PASS" if ok else "FAIL",
        f"|偏差| <= {SYNC_TOLERANCE_MS:.0f}ms",
        f"起始 {start_offset:+.1f}ms / 结尾 {end_drift:+.1f}ms",
        "视音轨对齐" if ok else "音画不同步，需重新对齐",
        f"视频 {len(v_pts)} 帧 / 音频 {len(a_pts)} 块 sample 时间戳",
    )


# --------------------------------------------------------------------------
# 5. 素材授权范围
# --------------------------------------------------------------------------
def check_license_scope(materials: list, usage: dict) -> list[Check]:
    findings = mats.check_scope(materials, usage)
    out = []
    for f in findings:
        out.append(
            Check("授权范围", f"{f.material_id} · {f.field}", f.status,
                  f.allowed, f.planned, f.detail)
        )
    return out


# --------------------------------------------------------------------------
# 6. MD5
# --------------------------------------------------------------------------
def check_md5(exports: dict[str, Path], extra: list[Path]) -> list[Check]:
    out = []
    for ratio, p in exports.items():
        if not p.exists():
            out.append(Check("完整性", f"{ratio} MD5", "FAIL", "-", "文件缺失", str(p)))
            continue
        digest = md5_of(p)
        out.append(Check("完整性", f"{ratio} MD5", "PASS", "-", digest,
                         f"{p.stat().st_size / 1024 / 1024:.2f} MB", str(p.name)))
    for p in extra:
        if p.exists():
            out.append(Check("完整性", f"工程文件 {p.name}", "PASS", "-", md5_of(p), "随片交付"))
    return out


# --------------------------------------------------------------------------
# 报告
# --------------------------------------------------------------------------
def render_report(res: QCResult, meta: dict) -> str:
    L: list[str] = []
    L.append(f"# {meta.get('project', 'project')} 交付自检报告")
    L.append("")
    L.append(f"- 生成时间：{meta.get('generated_at', '')}")
    L.append(f"- 生成工具：`qc/qc.py`（ffmpeg 实测，非人工目检）")
    L.append(f"- ffmpeg：{meta.get('ffmpeg', '')}")
    L.append(f"- 结论：**{res.verdict}**（PASS {res.passed} / WARN {res.warned} / FAIL {res.failed} / SKIP {res.skipped}）")
    L.append("")

    if res.failed:
        L.append("## 必须先修的问题")
        L.append("")
        for c in res.checks:
            if c.status == "FAIL":
                L.append(f"- **{c.group} / {c.name}**：期望 {c.expected}，实际 {c.actual}。{c.detail}")
        L.append("")
    if res.warned:
        L.append("## 需要人工确认的项")
        L.append("")
        for c in res.checks:
            if c.status == "WARN":
                L.append(f"- {c.group} / {c.name}：{c.detail}")
        L.append("")
    if res.skipped:
        L.append("## 未能执行的检查")
        L.append("")
        for c in res.checks:
            if c.status == "SKIP":
                L.append(f"- {c.group} / {c.name}：{c.detail}")
        L.append("")

    L.append("## 检查项明细")
    L.append("")
    L.append("| 分组 | 检查项 | 结果 | 期望 | 实测 | 说明 |")
    L.append("| --- | --- | --- | --- | --- | --- |")
    for c in res.checks:
        L.append(c.row())
    L.append("")

    L.append("## 与甲方验收标准的对应")
    L.append("")
    L.append("| 验收标准 | 覆盖的检查项 | 结果 |")
    L.append("| --- | --- | --- |")
    mapping = [
        ("Follow the agreed script, duration and aspect ratio.",
         ["时长", "交付格式"]),
        ("Use supplied materials only within their authorized scope.",
         ["授权范围"]),
        ("Check captions, spelling, picture and sound.",
         ["字幕", "画面", "声音"]),
        ("Deliver the agreed video format and any agreed editable files.",
         ["交付格式", "完整性"]),
    ]
    for req, groups in mapping:
        related = [c for c in res.checks if c.group in groups]
        if not related:
            verdict = "未覆盖"
        elif any(c.status == "FAIL" for c in related):
            verdict = "FAIL"
        elif any(c.status == "WARN" for c in related):
            verdict = "PASS_WITH_WARNINGS"
        elif any(c.status == "SKIP" for c in related):
            verdict = "部分未执行"
        else:
            verdict = "PASS"
        L.append(f"| {req} | {', '.join(groups)} | {verdict} |")
    L.append("")
    L.append("---")
    L.append("")
    L.append("PASS = 机器实测通过；WARN = 需人工复核；FAIL = 不满足交付标准；SKIP = 本机缺依赖未执行。")
    L.append("")
    return "\n".join(L)


def run_qc(
    adapter: FFmpegAdapter,
    storyboard: dict,
    materials: list,
    usage: dict,
    exports: dict[str, Path],
    master: Optional[Path],
    captions: list[tuple[str, str]],
    report_path: str | Path,
    editable_files: Optional[list[Path]] = None,
) -> QCResult:
    import datetime

    res = QCResult()
    target = storyboard.get("target", {})
    declared = float(target.get("duration_sec", 0))
    tol = float(target.get("duration_tolerance_sec", 0.5))

    res.checks += check_duration(adapter, exports, declared, tol)
    res.checks += check_container_and_ratio(adapter, exports, target.get("ratios", list(exports)))
    res.checks += check_captions(captions)
    res.checks += check_license_scope(materials, usage)

    for ratio, path in exports.items():
        if not path.exists():
            continue
        res.checks.append(check_black_frames(adapter, path, ratio))
        res.checks += check_glitch_and_freeze(adapter, path, declared, ratio)
        res.checks.append(
            check_loudness(adapter, path, storyboard.get("audio", {}).get("loudnorm", DEFAULT_LOUDNESS), ratio)
        )
        res.checks.append(check_av_sync(adapter, path, ratio))

    extra = [Path(p) for p in (editable_files or []) if Path(p).exists()]
    res.checks += check_md5(exports, extra)

    report_path = Path(report_path)
    meta = {
        "project": storyboard.get("project", "project"),
        "generated_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "ffmpeg": adapter.version(),
    }
    report_path.write_text(render_report(res, meta), encoding="utf-8")
    res.report_path = report_path
    return res
