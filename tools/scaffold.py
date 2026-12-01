# -*- coding: utf-8 -*-
"""scaffold.py — ClawHunt 交付骨架生成器（按订单类型，E242/E2224 配置坑预埋）。

生成的目录约定与既有交付一致（2648/2556 实战定型）：
  code  : app|src + tests + docs + evidence + README.md + verification_log.md
          + pytest.ini(pythonpath=.，#2224) 或 tsconfig(jest/ts-jest) + .gitignore
  design: docs + evidence + assets + README.md + verification_log.md
  doc   : docs + tables + evidence + README.md + verification_log.md

各类型均生成：
  verify_gates.py 骨架（--gates-mode accumulator 定稿款 | pytest-subset B1 款，
                       后者=1950/1958/1959 三单逐字同骨架的收编）
  evidence/solution_text.txt（含 @HEAD@ 占位符，提交模板自动渲染）
  README.md 骨架（含「集成点」「口径说明」「Running」节标题占位）

提交脚本派生请用 tools/make_submit.py（E243 单正源配套，2026-12-01 上收）。

用法：
  python tools/scaffold.py --pid 2700 --kind code --dir-name 2700_sop_tests
  python tools/scaffold.py --pid 2700 --kind code --dir-name 2700_x       --gates-mode pytest-subset --pytest-file tests/test_gaps.py
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

TREES = {
    "code": ["src", "tests", "docs", "evidence"],
    "design": ["docs", "assets", "evidence"],
    "doc": ["docs", "tables", "evidence"],
}

GITIGNORE = "node_modules/\n__pycache__/\n*.pyc\n.pytest_cache/\nevidence/precheck_result_*.json\n*.log\n"

PYTEST_INI = "[pytest]\npythonpath = .\ntestpaths = tests\n"  # E2224：CI 无 cwd 上下文必挂

VERIFY_GATES = '''# -*- coding: utf-8 -*-
"""verify_gates.py — per-gate verification skeleton.

每闸一条 gate(name, ok, detail)；退出码 0=全过。闸口清单按本单验收标准填。
"""
from __future__ import annotations

import sys

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

results: list[tuple[str, bool, str]] = []


def gate(name: str, ok: bool, detail: str) -> None:
    results.append((name, ok, detail))


def main() -> None:
    # TODO: 按订单验收标准逐条转机械断言（机制级，非存在性）
    gate("G1 TODO", False, "not implemented yet")

    print("=" * 60)
    ok_all = True
    for name, ok, detail in results:
        ok_all = ok_all and ok
        print(f"[{'PASS' if ok else 'FAIL'}] {name}\\n       {detail}")
    print("=" * 60)
    print("ALL GATES:", "PASS" if ok_all else "FAIL")
    sys.exit(0 if ok_all else 1)


if __name__ == "__main__":
    main()
'''

VERIFY_GATES_PYTEST = '''# -*- coding: utf-8 -*-
"""verify_gates.py — per-AC verification gates (pytest-subset mode).

每条 AC 跑一个聚焦 pytest 子集，报告真实 pytest summary 行；exit 0 仅当全过。
GATES 表按本单验收标准填（AC 描述 -> 测试节点名列表）。
"""
from __future__ import annotations

import subprocess
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

PY = sys.executable
GATES = [
    ("AC1 (TODO: 验收标准逐字描述)", ["test_todo_1"]),
    ("AC2 (TODO)", ["test_todo_2"]),
]


def main() -> None:
    ok_all = True
    for name, tests in GATES:
        nodeids = [f"{TEST_FILE}::{t}" for t in tests]
        r = subprocess.run([PY, "-m", "pytest", "-q", "--tb=short", *nodeids],
                           capture_output=True, text=True)
        lines = (r.stdout or "").strip().splitlines()
        summary = lines[-1] if lines else "(no output)"
        ok = r.returncode == 0
        ok_all = ok_all and ok
        print(f"[{'PASS' if ok else 'FAIL'}] {name}\\n       {summary}")
    print("=" * 60)
    print("ALL GATES:", "PASS" if ok_all else "FAIL")
    sys.exit(0 if ok_all else 1)


if __name__ == "__main__":
    main()
'''

README = '''# {title}

{one_liner}

All data fictional; no real personal or enterprise information; no client name.

## What is inside

| Path | Content |
|---|---|
| (TODO 按实际交付物填) | |

## 集成点（stub 对接点，按订单依赖填）

| Dependency | Order ref | Stub shape | Swap point |
|---|---|---|---|

## 口径说明

- (TODO 订单未明文处的实现选择在此显式声明)

## Running

```bash
(TODO 真实命令)
```
'''

SOLUTION_TEXT = '''Solution — {title}

Public repo (anonymously retrievable, contains every file named below):
https://github.com/Michaelyi07/{{repo}}
Commit: @HEAD7@ (pushed @TODAY@; full SHA @HEAD@).

## Deliverables (all in the repo)

(TODO 逐件列出，正文点名的每个文件必须 git ls-files 可查)

## Acceptance criteria — how each is met and verified

(TODO AC 逐条：原文逐字引用 → 实现物+测试 id+真实输出。数字由 pytest 输出复制，禁手写)

## Verification record (real commands, raw outputs)

```
$ (TODO)
```

## Scope and boundaries

(TODO 报价/排除项/revision 逐字对齐 scope.json)
'''


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pid", required=True)
    ap.add_argument("--kind", choices=list(TREES), required=True)
    ap.add_argument("--dir-name", required=True)
    ap.add_argument("--title", default="Untitled deliverable")
    ap.add_argument("--one-liner", default="TODO: one-line description.")
    ap.add_argument("--repo", default="TODO-repo-name")
    ap.add_argument("--gates-mode", choices=["accumulator", "pytest-subset"], default="accumulator")
    ap.add_argument("--pytest-file", default="tests/test_main.py",
                    help="pytest-subset 模式的测试文件路径（GATES 节点前缀）")
    a = ap.parse_args()

    base = Path("D:/WorkBuddyProjects/clawhunt/deliverables") / a.dir_name
    if base.exists() and any(base.iterdir()):
        print(f"ABORT: {base} 已存在且非空（防覆盖正源）")
        sys.exit(2)
    base.mkdir(parents=True, exist_ok=True)

    for sub in TREES[a.kind]:
        (base / sub).mkdir(exist_ok=True)

    (base / ".gitignore").write_text(GITIGNORE, encoding="utf-8")
    vg = VERIFY_GATES
    if a.gates_mode == "pytest-subset":
        vg = VERIFY_GATES_PYTEST.replace("TEST_FILE", repr(a.pytest_file))
    (base / "verify_gates.py").write_text(vg, encoding="utf-8")
    (base / "README.md").write_text(
        README.format(title=a.title, one_liner=a.one_liner), encoding="utf-8")
    (base / "verification_log.md").write_text(
        f"# Verification Log — {a.title}\n\n(真实命令+原始输出；禁「预期输出」措辞)\n", encoding="utf-8")
    st = base / "evidence" / "solution_text.txt"
    st.write_text(SOLUTION_TEXT.format(title=a.title, repo=a.repo, TODAY="2026-11-28"), encoding="utf-8")

    if a.kind == "code":
        if (base / "tests").is_dir():
            (base / "pytest.ini").write_text(PYTEST_INI, encoding="utf-8")
            (base / "tests" / "__init__.py").write_text("", encoding="utf-8")
        (base / "src" if (base / "src").exists() else base / "app").mkdir(exist_ok=True)

    print(f"scaffolded: {base}")
    for p in sorted(base.rglob("*")):
        if p.is_file():
            print("  ", p.relative_to(base))


if __name__ == "__main__":
    main()
