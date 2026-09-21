"""ffmpeg 调用适配层。

ffmpeg 在本套件里被当作"可注入的外部依赖"，而不是硬编码的前提。
所有对 ffmpeg / ffprobe 的调用都必须经过本模块：

    LocalFFmpegAdapter  -> 机器上真的有 ffmpeg，正常执行
    NullFFmpegAdapter   -> 机器上没有 ffmpeg，命令只记录不执行

这样即使目标机器没有装 ffmpeg，素材检查、时间线校验、授权范围核对、
QC 编排与报告生成等纯 Python 环节依然能跑通，并把"因缺 ffmpeg 而跳过"
的步骤如实写进报告，而不是伪造结果。

ffmpeg 可执行文件查找顺序：
    1. 显式传入的路径
    2. 环境变量 FFMPEG_BIN / FFPROBE_BIN
    3. imageio-ffmpeg 自带的静态二进制
    4. PATH 里的 ffmpeg / ffprobe
"""
from __future__ import annotations

import os
import shutil
import subprocess
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Sequence


class FFmpegUnavailable(RuntimeError):
    """当调用方要求必须执行、但适配器为空实现时抛出。"""


@dataclass
class CmdResult:
    args: list[str] = field(default_factory=list)
    returncode: int = 0
    stdout: str = ""
    stderr: str = ""
    executed: bool = True
    log_file: str | None = None

    @property
    def ok(self) -> bool:
        return self.executed and self.returncode == 0

    @property
    def skipped(self) -> bool:
        return not self.executed

    def tail(self, n: int = 20) -> str:
        lines = [ln for ln in (self.stderr or "").splitlines() if ln.strip()]
        return "\n".join(lines[-n:])


class FFmpegAdapter(ABC):
    """ffmpeg / ffprobe 调用接口。"""

    kind = "abstract"

    @abstractmethod
    def available(self) -> bool:
        ...

    @abstractmethod
    def version(self) -> str:
        ...

    @abstractmethod
    def run(
        self,
        args: Sequence[str],
        cwd: str | os.PathLike | None = None,
        log_file: str | os.PathLike | None = None,
    ) -> CmdResult:
        ...

    @abstractmethod
    def describe(self) -> dict:
        ...

    def ffmpeg_exe(self) -> str | None:
        return self.describe().get("ffmpeg")

    def ffprobe_exe(self) -> str | None:
        return self.describe().get("ffprobe")

    def run_ff(
        self,
        args: Sequence[str],
        cwd: str | os.PathLike | None = None,
        log_file: str | os.PathLike | None = None,
    ) -> CmdResult:
        """以 ffmpeg 为主命令执行。"""
        return self.run([self.ffmpeg_exe() or "ffmpeg", *args], cwd=cwd, log_file=log_file)


class LocalFFmpegAdapter(FFmpegAdapter):
    kind = "local"

    def __init__(self, ffmpeg_exe: str, ffprobe_exe: str | None = None):
        self._ffmpeg = str(ffmpeg_exe)
        self._ffprobe = str(ffprobe_exe) if ffprobe_exe else None

    def available(self) -> bool:
        return bool(self._ffmpeg) and Path(self._ffmpeg).exists()

    def version(self) -> str:
        r = self.run([self._ffmpeg, "-hide_banner", "-version"])
        if not r.executed or r.returncode != 0:
            return "unknown"
        return (r.stdout or "").splitlines()[0].strip()

    def run(self, args, cwd=None, log_file=None) -> CmdResult:
        args = [str(a) for a in args]
        proc = subprocess.run(
            args,
            cwd=str(cwd) if cwd else None,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        result = CmdResult(
            args=args,
            returncode=proc.returncode,
            stdout=proc.stdout or "",
            stderr=proc.stderr or "",
            executed=True,
        )
        if log_file:
            p = Path(log_file)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(
                "$ " + " ".join(args) + "\n\n" + (proc.stdout or "") + (proc.stderr or ""),
                encoding="utf-8",
            )
            result.log_file = str(p)
        return result

    def describe(self) -> dict:
        d = {"kind": self.kind, "ffmpeg": self._ffmpeg, "ffprobe": self._ffprobe}
        d["ffprobe_available"] = bool(self._ffprobe and Path(self._ffprobe).exists())
        return d


class NullFFmpegAdapter(FFmpegAdapter):
    """空实现：不执行任何命令，只把命令追加到 dry-run 脚本里。

    用于没有 ffmpeg 的机器。它让编排层保持完整可跑，并留下可复现的命令清单，
    装好 ffmpeg 之后照着脚本重跑一次即可。
    """

    kind = "null"

    def __init__(self, dryrun_script: str | os.PathLike | None = None):
        self.dryrun_script = Path(dryrun_script) if dryrun_script else None
        self.recorded: list[list[str]] = []
        if self.dryrun_script:
            self.dryrun_script.parent.mkdir(parents=True, exist_ok=True)
            self.dryrun_script.write_text("", encoding="utf-8")

    def available(self) -> bool:
        return False

    def version(self) -> str:
        return "unavailable (NullFFmpegAdapter)"

    def run(self, args, cwd=None, log_file=None) -> CmdResult:
        args = [str(a) for a in args]
        self.recorded.append(args)
        if self.dryrun_script:
            with open(self.dryrun_script, "a", encoding="utf-8") as f:
                cwd_part = f"cd /d {cwd}\n" if cwd else ""
                f.write(cwd_part + " ".join(f'"{a}"' for a in args) + "\n")
        return CmdResult(
            args=args,
            returncode=127,
            stderr="FFmpegUnavailable: 本机未找到 ffmpeg，命令未执行（仅记录）。",
            executed=False,
        )

    def describe(self) -> dict:
        return {
            "kind": self.kind,
            "ffmpeg": None,
            "ffprobe": None,
            "ffprobe_available": False,
            "recorded_commands": len(self.recorded),
            "dryrun_script": str(self.dryrun_script) if self.dryrun_script else None,
        }


def _from_imageio() -> str | None:
    try:
        import imageio_ffmpeg  # type: ignore

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        return exe if exe and Path(exe).exists() else None
    except Exception:
        return None


def resolve_ffmpeg(explicit: str | None = None) -> FFmpegAdapter:
    """按约定顺序查找 ffmpeg，返回可用适配器（找不到就返回空实现）。"""
    candidates = [
        explicit,
        os.environ.get("FFMPEG_BIN"),
        _from_imageio(),
        shutil.which("ffmpeg"),
        shutil.which("ffmpeg.exe"),
    ]
    ffmpeg_exe = next((c for c in candidates if c and Path(str(c)).exists()), None)

    probe_candidates = [
        os.environ.get("FFPROBE_BIN"),
        shutil.which("ffprobe"),
        shutil.which("ffprobe.exe"),
    ]
    ffprobe_exe = next((c for c in probe_candidates if c and Path(str(c)).exists()), None)

    if ffmpeg_exe:
        return LocalFFmpegAdapter(ffmpeg_exe, ffprobe_exe)
    return NullFFmpegAdapter()


def require_ffmpeg(adapter: FFmpegAdapter) -> LocalFFmpegAdapter:
    """在必须真正出片的地方调用：没有 ffmpeg 就直接报错，不静默降级。"""
    if not adapter.available():
        raise FFmpegUnavailable(
            "本机未找到 ffmpeg。请设置 FFMPEG_BIN 指向 ffmpeg.exe，"
            "或 pip install imageio-ffmpeg 后重试。"
        )
    return adapter  # type: ignore[return-value]
