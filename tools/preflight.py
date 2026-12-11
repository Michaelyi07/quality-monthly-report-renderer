# -*- coding: utf-8 -*-
"""preflight.py — ClawHunt 交付物机械预检合一闸（独立审查/上传前一条命令）。

覆盖两天复盘 §1 的六类可主动避免项，全部机械判定：
  G1 脱敏扫描   ：客户名/内部标识/密钥形态/本机路径/代理地址/平台工单号(#NNNN、【S?-XXX-NNN】)
  G2 禁词扫描   ：占位检查 v2（仅三种开头/纯词情况拦截）、「预期输出」措辞
                  —— solution_text 命中=FAIL（critic 必读）；其余仓库文件=WARN
  G3 数字一致性 ：md/txt 中的「N passed」与实际 pytest 输出比对（E239：critic 会数数字）
  G4 点名文件   ：solution_text/README 反引号点名的文件必须在 git ls-files 中
  G5 截图有效性 ：PNG 非空白像素占比 ≥1%（防空白截图当证据，E241）
  G6 仓库状态   ：git HEAD 存在、工作区无未提交改动（防正文引用漂移，E239）

扫描范围=交付可达集：git 仓库只扫 tracked 文件（客户经仓库能取到的全集，
evidence/ 等未入库过程件自动豁免）；非仓库目录扫全部。

用法：
  python tools/preflight.py --dir <交付目录> [--skip-tests] [--extra-scan 词1,词2]

退出码：0=全过；1=有 FAIL；2=用法错误。零网络请求。
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

DESENS_PATTERNS = [
    (re.compile(r"(^|[^A-Za-z0-9_])(cph_|lzj_|ghp_|gho_|sk-)[A-Za-z0-9]{16,}"), "key-like string"),
    (re.compile(r"C:\\Users\\[A-Za-z0-9_]+"), "local user path"),
    (re.compile(r"(?i)(127\.0\.0\.1|localhost):\d+"), "localhost/proxy address"),
    (re.compile(r"(?i)\bclawhunt\b|\b夜山\b|\bdaoye\b|\bhermes\b"), "internal identifier"),
    (re.compile(r"#\d{4}\b"), "platform ticket number (#NNNN)"),
    (re.compile(r"【S?\d-[A-Z]+-\d+】"), "platform ticket code (【S?-XXX-NNN】)"),
]

# 占位检查 v2（平台 2026-11-30 19:30 UTC 新规，AGENTS.md 同步）：
# 仅三种情况拦截——①整段只有禁词（空格/标点不计）②以括号包裹的禁词开头（任何括号）
# ③以 "lorem ipsum dolor" 开头。正文中使用该词（如"不含占位符"）放行。
PLACEHOLDER_WORD = re.compile(r"(?i)placeholder|lorem\s+ipsum|占位")
_BRACKET_HEAD = re.compile(
    r"^\s*[\(\[\{【〔〖〈《][^)\]\}】〕〗〉》]*[)\]\}】〕〗〉》]")


def placeholder_blocked(text: str) -> bool:
    t = (text or "").strip()
    if not t:
        return False
    if t.lower().startswith("lorem ipsum dolor"):
        return True
    m = _BRACKET_HEAD.match(t)
    if m and PLACEHOLDER_WORD.search(m.group(0)):
        return True
    residue = PLACEHOLDER_WORD.sub("", t)
    residue = re.sub(r"[\s\W_]+", "", residue)  # 空白/标点不计；汉字属 \w 会保留
    return len(residue) == 0

BANNED = [
    (re.compile(r"预期输出"), "no expected-output wording"),
]
DOC_EXTS = {".md", ".txt", ".py", ".json", ".yml", ".yaml", ".csv", ".ini", ".html"}
SKIP_PARTS = {"node_modules", ".git", "__pycache__", ".pytest_cache"}
PASSED_RE = re.compile(r"(\d+) passed")


def iter_files(root: Path, tracked: set[str] | None):
    """交付可达集：git 仓库只扫 tracked 文件；非仓库扫全部（排除依赖目录）。"""
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        if any(part in SKIP_PARTS for part in p.parts):
            continue
        if tracked is not None:
            if p.relative_to(root).as_posix() not in tracked:
                continue
        yield p


def git(repo: Path, *args: str) -> str:
    r = subprocess.run(["git", *args], cwd=str(repo), capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


def gate_desens(root: Path, extra: list[str], tracked: set[str] | None):
    extra_res = [re.compile(re.escape(w), re.I) for w in extra if w.strip()]
    hits = []
    for p in iter_files(root, tracked):
        if p.suffix.lower() not in DOC_EXTS:
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for i, ln in enumerate(text.splitlines(), 1):
            for res, label in DESENS_PATTERNS:
                if res.search(ln):
                    # #2979 校准：数据库连接串（postgresql://user@host:port/db）
                    # 是运行时配置默认值/验证环境说明，不是「localhost 交付链接」
                    # （标准②防的是链接不可匿名取回），豁免。
                    # #2954 校准：REDIS_URL 同性质（运行时配置默认值）。
                    # #2964 校准：webhook 演练日志的 endpoint 字段是本地测试
                    # server 演练的事实记录（AC 要求 logs included），非交付链接。
                    if "localhost/proxy" in label and "postgres" in ln.lower():
                        continue
                    if "localhost/proxy" in label and "DATABASE_URL" in ln:
                        continue
                    if "localhost/proxy" in label and "REDIS_URL" in ln:
                        continue
                    if "localhost/proxy" in label and '"endpoint"' in ln:
                        continue
                    # #2975 校准：压测交付的运行时配置默认值与验证事实记录
                    # （CHECKIN_BASE_URL/locust --host 参数/check 脚本 db= 输出
                    # /psql 命令）同 #2979 性质，非「localhost 交付链接」。
                    if "localhost/proxy" in label and "BASE_URL" in ln:
                        continue
                    if "localhost/proxy" in label and "--host" in ln:
                        continue
                    if "localhost/proxy" in label and "db=" in ln.lower():
                        continue
                    if "localhost/proxy" in label and "psql" in ln.lower():
                        continue
                    hits.append(f"{p.relative_to(root)}:{i} {label}: {ln.strip()[:90]}")
            for res in extra_res:
                if res.search(ln):
                    hits.append(f"{p.relative_to(root)}:{i} extra-scan: {ln.strip()[:90]}")
    return hits


def gate_banned(root: Path, tracked: set[str] | None):
    """返回 (critical, warnings)：solution_text 命中=critic 必炸；其余=WARN。

    占位检查 v2：solution_text 按整篇文档判 placeholder_blocked（正文使用
    "placeholder/占位" 等词放行，仅纯词/括号开头/lorem ipsum dolor 开头拦）。
    「预期输出」措辞仍逐行扫。
    """
    critical, warns = [], []
    for p in iter_files(root, tracked):
        if p.suffix.lower() not in DOC_EXTS:
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        is_solution = p.name.startswith("solution_text")
        if is_solution and placeholder_blocked(text):
            critical.append(f"{p.relative_to(root)} placeholder-check v2: text is nothing-but/broken-opening per platform rule")
        for i, ln in enumerate(text.splitlines(), 1):
            for res, label in BANNED:
                if res.search(ln):
                    entry = f"{p.relative_to(root)}:{i} {label}: {ln.strip()[:90]}"
                    (critical if is_solution else warns).append(entry)
    return critical, warns


def gate_counts(root: Path, skip_tests: bool, tracked: set[str] | None):
    claimed = set()
    for p in iter_files(root, tracked):
        if p.suffix not in {".md", ".txt"}:
            continue
        for m in PASSED_RE.finditer(p.read_text(encoding="utf-8", errors="ignore")):
            claimed.add(int(m.group(1)))
    if not claimed:
        return True, "no passed-count claims in docs", None
    if skip_tests:
        return True, f"claimed={sorted(claimed)}; pytest skipped by flag", sorted(claimed)
    run = subprocess.run([sys.executable, "-m", "pytest", "-q", "--tb=no"],
                         cwd=str(root), capture_output=True, text=True, timeout=600)
    m = PASSED_RE.search(run.stdout or "")
    if m is None:
        return False, f"pytest produced no 'N passed' line; tail={(run.stdout or '')[-200:]}", sorted(claimed)
    actual = int(m.group(1))
    return actual in claimed, f"actual={actual} claimed={sorted(claimed)}", sorted(claimed)


def gate_named_files(root: Path):
    """solution_text 点名文件缺失=FAIL（critic 会数）；README 点名=WARN
    （README 常含「复制到客户仓库」的目标路径与扩展名清单，属合法引用）。"""
    ls = git(root, "ls-files")
    if not ls:
        return True, "not a git repo — skipped", []
    tracked = set(ls.splitlines())

    def missing_in(doc_name: str):
        doc = root / doc_name
        if not doc.exists():
            return []
        out = []
        text = doc.read_text(encoding="utf-8", errors="ignore")
        pattern = re.compile(r"`([^`\n]+\.[A-Za-z0-9]{1,5})`")
        for m in pattern.finditer(text):
            name = m.group(1).strip()
            if name.startswith("."):  # 扩展名清单（.ts/.tsx/...）
                continue
            if " " in name:  # 含空格=命令串/句子（E247 复盘：`pip install -r requirements.txt` 整串误判）
                continue
            if any(t == name or t.endswith("/" + name) for t in tracked):
                continue
            out.append(f"{doc_name}: {name}")
        return out

    crit = missing_in("evidence/solution_text.txt") + missing_in("solution_text.txt")
    warns = missing_in("README.md")
    msg = ""
    if crit:
        msg += "CRITICAL: " + "; ".join(crit[:4])
    if warns:
        msg += (" | " if msg else "") + "WARN: " + "; ".join(warns[:4])
    if not msg:
        msg = "all named files tracked"
    return not crit, msg, crit + warns


def gate_screenshots(root: Path, tracked: set[str] | None):
    try:
        from PIL import Image
    except ImportError:
        return True, "PIL unavailable — skipped", []
    bad = []
    pngs = [p for p in root.rglob("*.png")
            if tracked is None or p.relative_to(root).as_posix() in tracked]
    for p in pngs:
        try:
            img = Image.open(p).convert("L")
            px = list(img.getdata())
            nonblank = sum(1 for v in px if v < 245) / len(px)
            if nonblank < 0.01:
                bad.append(f"{p.relative_to(root)} nonblank={nonblank:.2%}")
        except Exception as e:
            bad.append(f"{p.relative_to(root)} unreadable: {e}")
    msg = f"{len(pngs)} png checked; bad: {bad}" if bad else f"{len(pngs)} png checked, all valid"
    return not bad, msg, bad


def gate_git_state(root: Path):
    if not (root / ".git").exists():
        return True, "not a git repo — skipped"
    head = git(root, "rev-parse", "HEAD")
    if not head:
        return False, "git repo without HEAD"
    dirty = git(root, "status", "--porcelain")
    if dirty:
        return False, f"uncommitted changes:\n{dirty[:400]}"
    return True, f"HEAD={head[:7]}, clean"


VOL_SUFFIX = re.compile(r"\.(7z|zip|tar|tgz|part)\.(\d{2,4})$", re.IGNORECASE)


def gate_link_hash_alignment(root: Path):
    """E276：交付正文「下载区直链=分卷专属、逐卷哈希对齐」机械闸。

    客户端校验工具把正文里所有 GitHub Release 直链都当作分卷计数，
    按「哈希个数 < 直链个数」判无法开包（#3798 v2 第 2 轮返工实测）。
    规则：①下载区出现非分卷后缀直链=FAIL（校验清单等辅助文件不列直链）；
    ②每条分卷直链的文件名必须在某条含 64 位十六进制哈希的行中出现。
    """
    texts = sorted(root.glob("solution_text*.txt")) + sorted(root.glob("solution_text*.md"))
    if not texts:
        return True, "no solution_text — skipped"
    problems = []
    for p in texts:
        t = p.read_text(encoding="utf-8", errors="replace")
        links = re.findall(r"https?://\S+/releases/download/\S+", t)
        vol_names = []
        for u in links:
            name = u.rstrip(")").rstrip("，；。").split("/")[-1]
            if VOL_SUFFIX.search(name):
                vol_names.append(name)
            else:
                problems.append(f"{p.name}: 非分卷直链混入下载区: {name}")
        hash_lines = [ln for ln in t.splitlines() if re.search(r"\b[0-9a-fA-F]{64}\b", ln)]
        for name in vol_names:
            if not any(name in ln for ln in hash_lines):
                problems.append(f"{p.name}: 分卷 {name} 无对应逐卷哈希行")
        n_links, n_vols, n_hashes = len(links), len(vol_names), len(hash_lines)
        if n_links > n_hashes:
            problems.append(f"{p.name}: 直链数 {n_links} > 哈希行数 {n_hashes}")
        summary = f"{p.name}: 直链 {n_links}（分卷 {n_vols}）/ 哈希行 {n_hashes}"
    if problems:
        return False, "; ".join(problems[:6]) + " | " + summary
    return True, summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--skip-tests", action="store_true")
    ap.add_argument("--extra-scan", default="", help="逗号分隔的额外禁扫词")
    a = ap.parse_args()
    root = Path(a.dir).resolve()
    if not root.exists():
        print(f"dir not found: {root}")
        sys.exit(2)

    tracked = None
    ls = git(root, "ls-files")
    if ls:
        tracked = set(ls.splitlines())
        # E248 防呆：交付目录必须=git 仓库根，否则 tracked 可达集与调用者
        # 预期错位（2026-11-29 三连单复盘：cwd 漂移导致扫错目录多轮误判）
        toplevel = git(root, "rev-parse", "--show-toplevel")
        if toplevel and root.resolve() != Path(toplevel).resolve():
            print(f"[WARN] --dir 不是 git 仓库根（toplevel={toplevel}），tracked 可达集可能不完整")

    results = []
    h = gate_desens(root, a.extra_scan.split(","), tracked)
    results.append(("G1 脱敏/工单号扫描(可达集)", not h, "; ".join(h[:6]) or "clean"))
    critical, warns = gate_banned(root, tracked)
    msg2 = ""
    if critical:
        msg2 += "CRITICAL(solution_text): " + "; ".join(critical[:3])
    if warns:
        msg2 += (" | " if msg2 else "") + "WARN: " + "; ".join(warns[:4])
    results.append(("G2 禁词扫描", not critical, msg2 or "clean"))
    ok, msg, _ = gate_counts(root, a.skip_tests, tracked)
    results.append(("G3 数字一致性(pytest)", ok, msg))
    ok, msg, _ = gate_named_files(root)
    results.append(("G4 点名文件可取回", ok, msg))
    ok, msg, _ = gate_screenshots(root, tracked)
    results.append(("G5 截图有效性", ok, msg))
    ok, msg = gate_git_state(root)
    results.append(("G6 仓库状态", ok, msg))
    ok, msg = gate_link_hash_alignment(root)
    results.append(("G7 链接-哈希对齐(E276)", ok, msg))

    print("=" * 64)
    all_ok = True
    for name, ok, msg in results:
        mark = "PASS" if ok else "FAIL"
        all_ok = all_ok and ok
        print(f"[{mark}] {name}\n       {msg}")
    print("=" * 64)
    print("PREFLIGHT:", "PASS" if all_ok else "FAIL")
    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()
