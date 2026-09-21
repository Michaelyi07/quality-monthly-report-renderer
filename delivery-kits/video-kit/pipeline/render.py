"""时间线渲染：把分镜脚本（JSON）编译成一组可复现的 ffmpeg 命令并逐条执行。

设计原则
  1. 所有中间产物落在 workdir，命令全部记录到 build_commands.txt，换台机器照抄即可重跑。
  2. 每一步都返回真实执行状态，失败就地停下并如实上报，不做静默兜底。
  3. 每个输出比例独立走"取景 -> 烧字幕 -> 配乐"三步。字幕必须等画面裁到目标比例
     之后再烧，否则横屏字号放进竖屏会被切掉两边。
  4. 竖屏与方版由 1920x1080 画面中心裁切取得，放大有画质损失，见 README 的"已知限制"。
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from ffmpeg_adapter import FFmpegAdapter, CmdResult
import subtitles as sub


RATIO_SPECS: dict[str, tuple[int, int]] = {
    "16:9": (1920, 1080),
    "9:16": (1080, 1920),
    "1:1": (1080, 1080),
}

# 由 16:9 母版导出其它比例时的画面处理链
RATIO_FILTERS: dict[str, str] = {
    "16:9": "setsar=1",
    "9:16": "crop=607:1080,scale=1080:1920:flags=lanczos,setsar=1",
    "1:1": "crop=1080:1080,setsar=1",
}

RATIO_TOLERANCE = 0.01


@dataclass
class Step:
    name: str
    status: str          # PASS / FAIL / SKIP
    detail: str = ""
    command: str = ""


@dataclass
class BuildResult:
    project: str
    workdir: Path
    outdir: Path
    master: Path | None = None
    exports: dict[str, Path] = field(default_factory=dict)
    editable_files: list[Path] = field(default_factory=list)
    steps: list[Step] = field(default_factory=list)

    @property
    def all_passed(self) -> bool:
        return all(s.status != "FAIL" for s in self.steps)

    def failed(self) -> list[Step]:
        return [s for s in self.steps if s.status == "FAIL"]


def sec_to_tc(seconds: float, fps: float) -> str:
    total = int(round(seconds * fps))
    f = total % int(round(fps))
    s = (total // int(round(fps))) % 60
    m = (total // (int(round(fps)) * 60)) % 60
    h = total // (int(round(fps)) * 3600)
    return f"{h:02d}:{m:02d}:{s:02d}:{f:02d}"


def write_edl(storyboard: dict, path: str | Path, base_fps: float = 30.0) -> Path:
    """导出 CMX3600 EDL，方便甲方回到 Premiere / 达芬奇继续改。"""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        f"TITLE: {storyboard.get('project', 'untitled')}",
        "FCM: NON-DROP FRAME",
        "",
    ]
    rec_in = 0.0
    for i, shot in enumerate(storyboard.get("shots", []), start=1):
        dur = float(shot.get("duration", 0))
        src_in = float(shot.get("in", 0))
        src_out = src_in + dur
        rec_out = rec_in + dur
        lines.append(
            f"{i:03d}  AX       V     C        "
            f"{sec_to_tc(src_in, base_fps)} {sec_to_tc(src_out, base_fps)} "
            f"{sec_to_tc(rec_in, base_fps)} {sec_to_tc(rec_out, base_fps)}"
        )
        lines.append(f"* FROM CLIP NAME: {shot.get('material', '')}")
        lines.append("")
        rec_in = rec_out
    lines.append("")
    p.write_text("\n".join(lines), encoding="utf-8")
    return p


class Renderer:
    def __init__(
        self,
        adapter: FFmpegAdapter,
        workdir: str | Path,
        outdir: str | Path,
        dryrun_script: str | Path | None = None,
    ):
        self.ad = adapter
        self.workdir = Path(workdir)
        self.outdir = Path(outdir)
        self.workdir.mkdir(parents=True, exist_ok=True)
        self.outdir.mkdir(parents=True, exist_ok=True)
        self.log_dir = self.workdir / "logs"
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.commands: list[str] = []
        self.dryrun_script = Path(dryrun_script) if dryrun_script else self.workdir / "build_commands.txt"
        self.dryrun_script.write_text("", encoding="utf-8")

    # ---------- 底层 ----------
    def _run(self, args: list[str], step_name: str) -> CmdResult:
        self.commands.append(" ".join(f'"{a}"' for a in args))
        with open(self.dryrun_script, "a", encoding="utf-8") as f:
            f.write(" ".join(f'"{a}"' for a in args) + "\n")
        log = self.log_dir / f"{len(self.commands):02d}_{step_name}.log"
        return self.ad.run(args, cwd=self.workdir, log_file=log)

    def _step(self, result: CmdResult, name: str, ok_detail: str) -> Step:
        if result.skipped:
            return Step(name, "SKIP", "ffmpeg 不可用，命令已记录未执行", " ".join(result.args))
        if result.returncode == 0:
            return Step(name, "PASS", ok_detail, " ".join(result.args))
        return Step(name, "FAIL", result.tail(6), " ".join(result.args))

    # ---------- 各阶段 ----------
    def normalize_shot(self, src: Path, dst: Path, src_in: float, dur: float,
                       w: int, h: int, fps: float) -> CmdResult:
        vf = (
            f"scale={w}:{h}:force_original_aspect_ratio=increase,"
            f"crop={w}:{h},setsar=1,fps={fps}"
        )
        return self._run(
            [
                self.ad.ffmpeg_exe(), "-y", "-hide_banner",
                "-i", str(src),
                "-ss", f"{src_in:.3f}", "-t", f"{dur:.3f}",
                "-an",
                "-vf", vf,
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
                "-pix_fmt", "yuv420p",
                dst.name,
            ],
            f"normalize_{dst.stem}",
        )

    def concat_clips(self, clips: list[Path], dst: Path) -> CmdResult:
        list_file = self.workdir / "concat_list.txt"
        list_file.write_text(
            "\n".join(f"file '{c.name}'" for c in clips) + "\n", encoding="utf-8"
        )
        return self._run(
            [
                self.ad.ffmpeg_exe(), "-y", "-hide_banner",
                "-f", "concat", "-safe", "0", "-i", "concat_list.txt",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
                "-pix_fmt", "yuv420p",
                dst.name,
            ],
            "concat",
        )

    def grade(self, src: Path, dst: Path, grade: dict) -> CmdResult:
        g = grade or {}
        if not g:
            return self._run(
                [self.ad.ffmpeg_exe(), "-y", "-hide_banner",
                 "-i", src.name, "-c", "copy", dst.name],
                "grade",
            )
        vf = (
            "eq=contrast={contrast}:brightness={brightness}:saturation={saturation}:gamma={gamma}".format(
                contrast=g.get("contrast", 1.0),
                brightness=g.get("brightness", 0.0),
                saturation=g.get("saturation", 1.0),
                gamma=g.get("gamma", 1.0),
            )
        )
        return self._run(
            [
                self.ad.ffmpeg_exe(), "-y", "-hide_banner",
                "-i", src.name,
                "-vf", vf,
                "-an",
                "-c:v", "libx264", "-preset", "medium", "-crf", "18",
                "-pix_fmt", "yuv420p",
                dst.name,
            ],
            "grade",
        )

    def burn_subtitles(self, src: Path, dst: Path, ass_name: str,
                       ratio_filter: str) -> CmdResult:
        """先按目标比例取画面，再烧对应分辨率的字幕。

        字幕必须在裁切之后烧，否则横屏字号放到竖屏会被切掉两边。
        """
        return self._run(
            [
                self.ad.ffmpeg_exe(), "-y", "-hide_banner",
                "-i", src.name,
                "-vf", f"{ratio_filter},subtitles={ass_name}",
                "-an",
                "-c:v", "libx264", "-preset", "medium", "-crf", "18",
                "-pix_fmt", "yuv420p",
                dst.name,
            ],
            f"burn_{ass_name.split('.')[0]}",
        )

    def mux_audio(self, video: Path, music: Optional[Path], dst: Path,
                  duration: float, gain_db: float, loudnorm: dict) -> CmdResult:
        ln = loudnorm or {"I": -16, "TP": -1.5, "LRA": 11}
        ln_filter = f"loudnorm=I={ln.get('I', -16)}:TP={ln.get('TP', -1.5)}:LRA={ln.get('LRA', 11)}"
        gain = 10 ** (float(gain_db) / 20.0)

        if music and Path(music).exists():
            inputs = ["-i", video.name, "-stream_loop", "-1", "-i", str(music)]
            bed = (
                f"[1:a]atrim=0:{duration:.3f},asetpts=N/SR/TB,"
                f"volume={gain:.4f},afade=t=in:st=0:d=1.0,"
                f"afade=t=out:st={max(duration - 2.0, 0):.3f}:d=2.0,"
                f"{ln_filter},aresample=48000[a]"
            )
        else:
            inputs = ["-i", video.name, "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
            bed = (
                f"[1:a]atrim=0:{duration:.3f},asetpts=N/SR/TB,"
                f"volume=0.0001,{ln_filter},aresample=48000[a]"
            )

        return self._run(
            [
                self.ad.ffmpeg_exe(), "-y", "-hide_banner",
                *inputs,
                "-filter_complex", bed,
                "-map", "0:v:0", "-map", "[a]",
                "-t", f"{duration:.3f}",
                "-c:v", "libx264", "-preset", "medium", "-crf", "18",
                "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
                "-movflags", "+faststart",
                str(dst),
            ],
            "mux_audio",
        )

    def export_ratio(self, master: Path, ratio: str, dst: Path) -> CmdResult:
        vf = RATIO_FILTERS.get(ratio)
        if vf is None:
            raise ValueError(f"未支持的画面比例：{ratio}")
        return self._run(
            [
                self.ad.ffmpeg_exe(), "-y", "-hide_banner",
                "-i", str(master),
                "-vf", vf,
                "-c:v", "libx264", "-preset", "medium", "-crf", "18",
                "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k",
                "-movflags", "+faststart",
                str(dst),
            ],
            f"export_{ratio.replace(':', 'x')}",
        )


def build(
    storyboard: dict,
    materials: dict[str, Path],
    adapter: FFmpegAdapter,
    outdir: str | Path,
    workdir: str | Path | None = None,
) -> BuildResult:
    """主装配流程。materials: {material_id -> 本地路径}。"""
    project = storyboard.get("project", "untitled")
    outdir = Path(outdir)
    workdir = Path(workdir) if workdir else outdir / "_build"
    r = Renderer(adapter, workdir, outdir)
    res = BuildResult(project=project, workdir=workdir, outdir=outdir)

    base = storyboard.get("base", {})
    W = int(base.get("width", 1920))
    H = int(base.get("height", 1080))
    fps = float(base.get("fps", 30))
    ratios = storyboard.get("target", {}).get("ratios", ["16:9"])

    shots = storyboard.get("shots", [])
    if not shots:
        res.steps.append(Step("storyboard", "FAIL", "分镜为空，无法装配"))
        return res

    # 0. 时间线自检
    total = sum(float(s.get("duration", 0)) for s in shots)
    declared = float(storyboard.get("target", {}).get("duration_sec", 0))
    tol = float(storyboard.get("target", {}).get("duration_tolerance_sec", 0.5))
    if declared and abs(total - declared) > tol:
        res.steps.append(
            Step("timeline", "FAIL",
                 f"分镜总时长 {total:.3f}s 与目标 {declared:.3f}s 偏差超过 {tol}s")
        )
        return res
    res.steps.append(
        Step("timeline", "PASS",
             f"{len(shots)} 个镜头，总时长 {total:.3f}s（目标 {declared or total:.3f}s，容差 ±{tol}s）")
    )

    # 1. 素材存在性
    missing = [s.get("material") for s in shots if s.get("material") not in materials]
    if missing:
        res.steps.append(Step("materials", "FAIL", f"分镜引用了未登记素材：{missing}"))
        return res
    res.steps.append(Step("materials", "PASS", f"{len(materials)} 个素材已登记并定位"))

    # 2. 字幕文件（纯 Python，不依赖 ffmpeg；ASS 按输出比例分别生成）
    cues = sub.cues_from_storyboard(shots)
    srt_zh = r.outdir / f"{project}_captions_zh.srt"
    srt_en = r.outdir / f"{project}_captions_en.srt"
    sub.write_srt([(a, b, c) for a, b, c, _ in cues], srt_zh)
    sub.write_srt([(a, b, d) for a, b, _, d in cues], srt_en)
    res.editable_files += [srt_zh, srt_en]
    res.steps.append(Step("subtitles", "PASS", f"{len(cues)} 条双语 cue，中英 SRT 已生成，ASS 按比例分别生成"))

    # 3. 逐镜头归一化
    clips: list[Path] = []
    for i, shot in enumerate(shots, start=1):
        src = Path(materials[shot["material"]])
        dst = r.workdir / f"shot_{i:02d}.mp4"
        cr = r.normalize_shot(src, dst, float(shot.get("in", 0)), float(shot["duration"]), W, H, fps)
        res.steps.append(r._step(cr, f"normalize_shot_{i:02d}", f"{shot['id']} -> {dst.name}"))
        if not cr.ok:
            return res
        clips.append(dst)

    # 4. 拼接
    concat_out = r.workdir / "concat.mp4"
    cr = r.concat_clips(clips, concat_out)
    res.steps.append(r._step(cr, "concat", f"{len(clips)} 段 -> concat.mp4"))
    if not cr.ok:
        return res

    # 5. 调色（此时不烧字幕，字幕必须等画面裁到目标比例之后）
    graded = r.workdir / "graded.mp4"
    cr = r.grade(concat_out, graded, storyboard.get("grade", {}))
    res.steps.append(r._step(cr, "grade", "eq 基础调色"))
    if not cr.ok:
        return res

    # 6. 每个比例：裁切取景 -> 烧该比例字幕 -> 配乐 + 响度归一
    audio = storyboard.get("audio", {})
    music = Path(audio["music"]) if audio.get("music") else None
    for ratio in ratios:
        w, h = RATIO_SPECS.get(ratio, (W, H))
        ass_r = r.workdir / f"subs_{ratio.replace(':', 'x')}.ass"
        sub.write_bilingual_ass(cues, ass_r, width=w, height=h)
        res.editable_files.append(ass_r)

        burned = r.workdir / f"burned_{ratio.replace(':', 'x')}.mp4"
        cr = r.burn_subtitles(graded, burned, ass_r.name, RATIO_FILTERS[ratio])
        res.steps.append(r._step(cr, f"burn_{ratio}", f"{w}x{h} 取景并烧双语字幕"))
        if not cr.ok:
            return res

        dst = r.outdir / f"{project}_{ratio.replace(':', 'x')}.mp4"
        cr = r.mux_audio(
            burned, music, dst,
            total, float(audio.get("music_gain_db", -18)), audio.get("loudnorm", {}),
        )
        res.steps.append(r._step(
            cr, f"mux_{ratio}",
            f"配乐 {'有' if music else '无（静音轨）'} + EBU R128 loudnorm -> {dst.name}",
        ))
        if not cr.ok:
            return res
        res.exports[ratio] = dst
        if ratio == "16:9":
            res.master = dst

    # 8. 工程文件 / 可复现物
    edl = r.outdir / f"{project}_timeline.edl"
    write_edl(storyboard, edl, fps)
    used = r.outdir / f"{project}_storyboard.used.json"
    used.write_text(json.dumps(storyboard, ensure_ascii=False, indent=2), encoding="utf-8")
    res.editable_files += [edl, used, r.dryrun_script, r.workdir / "concat_list.txt"]
    res.steps.append(
        Step("editable_files", "PASS", "EDL / 分镜 JSON / 各比例 ASS / 命令清单已随片交付")
    )
    return res
