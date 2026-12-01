# -*- coding: utf-8 -*-
"""make_submit.py — 从正源模板渲染派生提交脚本（E243 单正源配套，2026-12-01 上收）。

替代手工复制+改常量+人工校对的三步流程；自检保证「派生=模板+两常量」，根除代际漂移。

用法：
  python tools/make_submit.py --pid 3035 --repo https://github.com/Michaelyi07/<name> \
      [--dir deliverables/3035_employee_survey]

行为：
  1. 读 tools/clawhunt_submit_template.py（唯一正源，AGENTS.md E243 节）
  2. 替换 PID / REPO 两个派生常量（也是仅有的两处差异）
  3. 写 <dir>/evidence/submit_<PID>.py
  4. 自检：与模板逐行 diff，允许差异仅限 PID/REPO 两行，否则报错退出
  5. 确保 <dir>/.gitignore 含 evidence/submit_*.py（派生脚本含本机路径，禁止进公开仓库）
"""
from __future__ import annotations

import argparse
import difflib
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "tools" / "clawhunt_submit_template.py"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pid", required=True, type=int)
    ap.add_argument("--repo", required=True, help="https://github.com/Michaelyi07/<name>")
    ap.add_argument("--dir", default=None, help="交付目录（默认自动匹配 deliverables/<pid>_*）")
    a = ap.parse_args()

    d = Path(a.dir) if a.dir else _find_dir(a.pid)
    ev = d / "evidence"
    ev.mkdir(parents=True, exist_ok=True)
    out = ev / f"submit_{a.pid}.py"

    tpl = TEMPLATE.read_text(encoding="utf-8")
    derived = tpl.replace(
        "PID = 0  # ← 派生时改", f"PID = {a.pid}  # ← 派生时改"
    ).replace(
        'REPO = "https://github.com/Michaelyi07/<repo-name>"  # ← 派生时改',
        f'REPO = "{a.repo}"  # ← 派生时改',
    )
    if derived == tpl:
        raise SystemExit("ABORT: 常量替换未生效（模板锚点变了？先修 make_submit 再派生）")

    out.write_text(derived, encoding="utf-8", newline="\n")
    _self_check(tpl, derived, out)
    _ensure_gitignore(d)

    print(f"wrote {out}")
    print("self-check: diff vs template = PID/REPO only -> OK")


def _find_dir(pid: int) -> Path:
    cands = sorted((ROOT / "deliverables").glob(f"{pid}_*"))
    if len(cands) != 1:
        raise SystemExit(f"交付目录不唯一或不存在: {[c.name for c in cands]}（用 --dir 显式指定）")
    return cands[0]


def _self_check(tpl: str, derived: str, out: Path) -> None:
    """允许差异仅限 PID/REPO 两行；任何其他行差异=派生偏移，立即失败。"""
    diffs = [
        ln for ln in difflib.unified_diff(
            tpl.splitlines(), derived.splitlines(), lineterm="", n=0)
        if ln[:1] in "+-" and ln[:3] not in ("+++", "---")
    ]
    bad = [ln for ln in diffs
           if not ln.lstrip("+").startswith("PID =")
           and not ln.lstrip("+").startswith("REPO =")
           and not ln.lstrip("-").startswith("PID =")
           and not ln.lstrip("-").startswith("REPO =")]
    if bad:
        raise SystemExit(f"ABORT: 派生偏移（非 PID/REPO 行差异）:\n" + "\n".join(bad[:10]))
    compile(derived, str(out), "exec")


def _ensure_gitignore(d: Path) -> None:
    gi = d / ".gitignore"
    lines = gi.read_text(encoding="utf-8").splitlines() if gi.exists() else []
    if "evidence/submit_*.py" not in lines:
        lines.append("evidence/submit_*.py")
        gi.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
