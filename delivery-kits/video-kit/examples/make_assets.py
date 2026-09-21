#!/usr/bin/env python3
"""生成示例素材。

全部素材用 ffmpeg lavfi 测试源从零合成（渐变 / 测试图 / 正弦音），
不引用任何第三方图片、音乐或 AI 生成内容，因此不存在授权问题，
授权字段登记为"自制"，可以放心用于对外交付演示。
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
KIT = HERE.parent
sys.path.insert(0, str(KIT / "pipeline"))

import ffmpeg_adapter as fa  # noqa: E402
import materials as mats  # noqa: E402

ASSETS = HERE / "assets"
ASSETS.mkdir(parents=True, exist_ok=True)

CLIPS = [
    ("M1", "clip_gradient_blue.mp4",
     "gradients=s=1920x1080:c0=0x12324A:c1=0x0E7490:nb_colors=2:speed=0.035:r=30:d=8"),
    ("M2", "clip_testsrc.mp4",
     "testsrc=s=1920x1080:r=30:d=8"),
    ("M3", "clip_gradient_warm.mp4",
     "gradients=s=1920x1080:c0=0x3A1F14:c1=0xC4652A:nb_colors=2:speed=0.035:r=30:d=8"),
    ("M4", "clip_gradient_green.mp4",
     "gradients=s=1920x1080:c0=0x0F2A24:c1=0x2E8B6B:nb_colors=2:speed=0.035:r=30:d=8"),
]

MUSIC = ("M5", "music_bed.wav",
         "amix=inputs=3:normalize=0[s1][s2][s3]")  # 占位，实际用 filter_complex 拼


def main() -> int:
    ad = fa.resolve_ffmpeg()
    if not ad.available():
        print("ffmpeg 不可用，无法生成示例素材。", file=sys.stderr)
        return 1
    print(f"[assets] ffmpeg = {ad.version()}")

    entry = []
    for mid, name, lavfi in CLIPS:
        out = ASSETS / name
        r = ad.run([ad.ffmpeg_exe(), "-y", "-hide_banner", "-f", "lavfi", "-i", lavfi,
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                    "-pix_fmt", "yuv420p", "-t", "8", str(out)])
        print(f"  {'OK ' if r.ok else 'ERR'} {name}  ({out.stat().st_size/1024:.0f} KB)")
        if not r.ok:
            print(r.tail(8), file=sys.stderr)
            return 1
        entry.append((mid, out, "video"))

    # 音乐：三个正弦叠加成一个简单和声，音量压低，作为配乐演示
    music = ASSETS / "music_bed.wav"
    r = ad.run([
        ad.ffmpeg_exe(), "-y", "-hide_banner",
        "-f", "lavfi", "-i", "sine=frequency=220:sample_rate=48000:duration=32",
        "-f", "lavfi", "-i", "sine=frequency=277:sample_rate=48000:duration=32",
        "-f", "lavfi", "-i", "sine=frequency=330:sample_rate=48000:duration=32",
        "-filter_complex",
        "[0:a][1:a][2:a]amix=inputs=3:normalize=0,volume=0.35,tremolo=f=0.4:d=0.6[a]",
        "-map", "[a]", "-c:a", "pcm_s16le", str(music),
    ])
    print(f"  {'OK ' if r.ok else 'ERR'} {music.name}  ({music.stat().st_size/1024:.0f} KB)")
    if not r.ok:
        print(r.tail(8), file=sys.stderr)
        return 1
    entry.append(("M5", music, "audio"))

    manifest = {
        "materials": [
            {
                "id": mid,
                "path": f"assets/{p.name}",
                "kind": kind,
                "notes": "由 ffmpeg lavfi 测试源在本机从零合成，无第三方版权",
                "license": {
                    "source": "本方自制（ffmpeg lavfi 合成）",
                    "license_name": "自制素材，权利归本方",
                    "allowed_purposes": ["organic", "paid_ads", "internal"],
                    "allowed_platforms": ["douyin", "youtube", "wechat", "bilibili"],
                    "allowed_territories": ["CN", "WW"],
                    "allowed_ratios": ["16:9", "9:16", "1:1"],
                    "expiry": "2030-12-31",
                    "derivative_allowed": True,
                    "attribution_required": False,
                    "written_proof": "examples/make_assets.py 生成记录",
                },
            }
            for mid, p, kind in entry
        ]
    }
    mp = HERE / "materials.demo.json"
    mp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[assets] manifest -> {mp}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
