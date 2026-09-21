#!/usr/bin/env python3
"""CLI：一条命令跑完整条交付流水线（装配 + QC）。

用法
    python run_pipeline.py --storyboard ../examples/storyboard.demo.json \
                           --materials  ../examples/materials.demo.json \
                           --out        ../examples/output

可选
    --ffmpeg <path>   手动指定 ffmpeg.exe
    --skip-qc        只装配不自检
    --keep-workdir   保留中间产物（默认保留，便于排查）
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "qc"))

import ffmpeg_adapter as fa  # noqa: E402
import materials as mats  # noqa: E402
import render  # noqa: E402
import qc  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="短视频交付流水线")
    ap.add_argument("--storyboard", required=True)
    ap.add_argument("--materials", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--ffmpeg", default=None)
    ap.add_argument("--skip-qc", action="store_true")
    args = ap.parse_args()

    sb_path = Path(args.storyboard).resolve()
    mat_path = Path(args.materials).resolve()
    outdir = Path(args.out).resolve()
    outdir.mkdir(parents=True, exist_ok=True)

    storyboard = json.loads(sb_path.read_text(encoding="utf-8"))
    manifest = mats.load_manifest(mat_path)
    mat_map = {m.id: Path(m.path).resolve() for m in manifest}

    # 音乐路径按分镜文件所在目录解析
    music = (storyboard.get("audio") or {}).get("music")
    if music and not Path(music).is_absolute():
        resolved = (sb_path.parent / music).resolve()
        if resolved.exists():
            storyboard["audio"]["music"] = str(resolved)
        else:
            print(f"[warn] 音乐文件不存在，改用静音轨：{resolved}")
            storyboard["audio"]["music"] = None

    adapter = fa.resolve_ffmpeg(args.ffmpeg)
    desc = adapter.describe()
    print(f"[env] ffmpeg={desc.get('ffmpeg')} kind={desc.get('kind')} "
          f"ffprobe={desc.get('ffprobe_available')}")

    result = render.build(storyboard, mat_map, adapter, outdir)
    print(f"\n[build] project={result.project}")
    for s in result.steps:
        print(f"  {s.status:<4} {s.name}")
        if s.status != "PASS":
            print(f"       {s.detail}")

    if not result.exports:
        print("\n[build] 没有产出任何成片。", file=sys.stderr)
        return 1

    if args.skip_qc:
        return 0 if result.all_passed else 1

    usage = storyboard.get("usage", {})
    report = outdir / "QC_REPORT.md"
    res = qc.run_qc(
        adapter=adapter,
        storyboard=storyboard,
        materials=manifest,
        usage=usage,
        exports=result.exports,
        master=result.master,
        captions=[(c[2], c[3]) for c in __import__("subtitles").cues_from_storyboard(storyboard["shots"])],
        report_path=report,
        editable_files=result.editable_files,
    )
    print(f"\n[qc] verdict={res.verdict}  pass={res.passed} fail={res.failed} warn={res.warned}")
    print(f"[qc] report -> {report}")
    return 0 if res.verdict != "FAIL" else 1


if __name__ == "__main__":
    raise SystemExit(main())
