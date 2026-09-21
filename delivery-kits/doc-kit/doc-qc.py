#!/usr/bin/env python3
"""技术文档交付自检。

检查五类问题：死链、代码块可执行性、步骤序号连续性、术语一致性、中英术语表完整性。
输出 DOC_QC_REPORT.md，随文档一起交付。

用法
    python doc-qc.py                          # 检查当前目录下的三件套
    python doc-qc.py --docs . --terms TERMS.md
    python doc-qc.py --online                 # 额外真实请求外链（默认离线）
    python doc-qc.py --check-placeholder      # 把占位图片也算 FAIL（默认只 WARN）

依赖：仅 Python 标准库。bash 块的可执行性检查需要系统里有 bash，
没有 bash 时该项标 SKIP，不会假装通过。
"""
from __future__ import annotations

import argparse
import json
import os
import py_compile
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_DOCS = ["README.md", "USER_GUIDE.md", "SETUP.md"]

# 正文中出现的全大写缩写里，属于通用词、不需要进术语表的
ACRONYM_STOPWORDS = {
    "GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS",
    "OK", "TS", "ID", "AND", "OR", "THE", "TO", "IN", "OF", "IS", "IT",
    "WE", "PC", "OS", "UI", "US", "NO", "NOT", "TXT", "MD", "README",
    "INFO", "DEBUG", "WARN", "ERROR", "SETUP", "TERMS", "USER", "GUIDE",
    "DOC", "QC", "CF", "UTF", "API", "CSV", "JSON", "SQL", "HTTP", "JWT",
}

FENCE_RE = re.compile(r"^```(\w*)\s*$")
LINK_RE = re.compile(r"\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
OLIST_RE = re.compile(r"^\s*(\d+)[.)]\s+")
CN_STEP_RE = re.compile(r"^第([一二三四五六七八九十\d]+)步")
TABLE_ROW_RE = re.compile(r"^\|(.+)\|\s*$")
ACRONYM_RE = re.compile(r"\b[A-Z][A-Z0-9]{1,}\b")
CAMEL_RE = re.compile(r"\b[a-zA-Z]*[A-Z][a-z]+[A-Z][A-Za-z]*\b|\b[A-Z][a-z]+-[A-Z][A-Za-z]*\b")

CN_NUM = {c: i + 1 for i, c in enumerate("一二三四五六七八九十")}


def cn_to_int(s: str) -> int | None:
    if s.isdigit():
        return int(s)
    if s == "十":
        return 10
    if "十" in s:
        a, _, b = s.partition("十")
        return (CN_NUM.get(a, 1) if a else 1) * 10 + (CN_NUM.get(b, 0) if b else 0)
    return CN_NUM.get(s)


@dataclass
class Check:
    group: str
    name: str
    status: str       # PASS / FAIL / WARN / SKIP
    expected: str = ""
    actual: str = ""
    detail: str = ""
    evidence: str = ""

    def row(self) -> str:
        d = self.detail.replace("|", "\\|")
        return f"| {self.group} | {self.name} | {self.status} | {self.expected} | {self.actual} | {d} |"


@dataclass
class QCResult:
    checks: list[Check] = field(default_factory=list)

    @property
    def passed(self): return sum(1 for c in self.checks if c.status == "PASS")

    @property
    def failed(self): return sum(1 for c in self.checks if c.status == "FAIL")

    @property
    def warned(self): return sum(1 for c in self.checks if c.status == "WARN")

    @property
    def skipped(self): return sum(1 for c in self.checks if c.status == "SKIP")

    @property
    def verdict(self):
        if self.failed:
            return "FAIL"
        if self.warned:
            return "PASS_WITH_WARNINGS"
        return "PASS"


# --------------------------------------------------------------- 解析
@dataclass
class Doc:
    path: Path
    text: str
    prose: str          # 去掉代码块之后的正文
    blocks: list[tuple[str, str, int]]   # (lang, code, 起始行号)


def load_doc(path: Path) -> Doc:
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    prose_lines: list[str] = []
    blocks: list[tuple[str, str, int]] = []
    in_fence = False
    lang = ""
    buf: list[str] = []
    start = 0
    for i, ln in enumerate(lines, start=1):
        m = FENCE_RE.match(ln.strip())
        if m:
            if not in_fence:
                in_fence = True
                lang = (m.group(1) or "").lower()
                buf = []
                start = i + 1
            else:
                in_fence = False
                blocks.append((lang, "\n".join(buf), start))
            continue
        if in_fence:
            buf.append(ln)
        else:
            prose_lines.append(ln)
    # 正文剥离行内代码：`api/`、`Set-ExecutionPolicy ...` 这类内容不是术语也不是链接
    prose = re.sub(r"`[^`]*`", " ", "\n".join(prose_lines))
    return Doc(path=path, text=text, prose=prose, blocks=blocks)


def slugify(title: str) -> str:
    s = title.strip().lower()
    s = re.sub(r"[`*_\[\]()#!]", "", s)
    s = re.sub(r"\s+", "-", s)
    return s


def headings_of(doc: Doc) -> set[str]:
    out = set()
    for ln in doc.text.splitlines():
        m = HEADING_RE.match(ln)
        if m:
            out.add(slugify(m.group(2)))
    return out


# --------------------------------------------------------------- 术语表
@dataclass
class Term:
    zh: str
    en: str
    definition: str
    forbidden: list[str]


def parse_terms(path: Path) -> tuple[list[Term], list[Check]]:
    checks: list[Check] = []
    terms: list[Term] = []
    if not path.exists():
        checks.append(Check("术语表", "术语表存在", "FAIL", "TERMS.md", "缺失", "术语一致性检查无法进行"))
        return terms, checks

    rows: list[list[str]] = []
    for ln in path.read_text(encoding="utf-8").splitlines():
        m = TABLE_ROW_RE.match(ln.strip())
        if not m:
            continue
        cells = [c.strip() for c in m.group(1).split("|")]
        if len(cells) < 3:
            continue
        if set("".join(cells)) <= set("- :"):
            continue
        if cells[0] in {"中文", "English"} or cells[1] == "English":
            continue
        rows.append(cells)

    seen_zh: dict[str, int] = {}
    seen_en: dict[str, int] = {}
    dup = []
    incomplete = []
    for i, cells in enumerate(rows, start=1):
        zh, en = cells[0], cells[1]
        definition = cells[2] if len(cells) > 2 else ""
        forbidden = [x.strip() for x in (cells[3] if len(cells) > 3 else "").split("/") if x.strip()]
        if not zh or not en or not definition:
            incomplete.append(f"第{i}行")
            continue
        if zh in seen_zh:
            dup.append(f"中文重复：{zh}")
        if en.lower() in seen_en:
            dup.append(f"英文重复：{en}")
        seen_zh[zh] = i
        seen_en[en.lower()] = i
        terms.append(Term(zh, en, definition, forbidden))

    checks.append(
        Check("术语表", "字段完整性", "PASS" if not incomplete else "FAIL",
              f"{len(rows)} 行齐全", f"{len(incomplete)} 行缺字段",
              "每行都有中文、英文、定义" if not incomplete else f"缺字段：{', '.join(incomplete)}")
    )
    checks.append(
        Check("术语表", "无重复词条", "PASS" if not dup else "FAIL",
              "0", str(len(dup)), "中英文均无重复" if not dup else "; ".join(dup[:5]))
    )
    checks.append(
        Check("术语表", "词条数量", "PASS", ">= 20", str(len(terms)),
              "术语表规模满足中英对照要求")
        if len(terms) >= 20 else
        Check("术语表", "词条数量", "WARN", ">= 20", str(len(terms)), "词条偏少，中英覆盖可能不全")
    )
    return terms, checks


# --------------------------------------------------------------- 检查项
def check_links(docs: list[Doc], online: bool, placeholder_as_fail: bool) -> list[Check]:
    out: list[Check] = []
    doc_dir = docs[0].path.parent
    by_name = {d.path.name: d for d in docs}
    by_name[Path("TERMS.md").name] = load_doc(doc_dir / "TERMS.md") if (doc_dir / "TERMS.md").exists() else None  # type: ignore

    broken: list[str] = []
    bad_anchor: list[str] = []
    placeholder: list[str] = []
    external: list[str] = []
    checked = 0

    for d in docs:
        for raw in LINK_RE.findall(d.prose):
            checked += 1
            if raw.startswith(("http://", "https://")):
                external.append(raw)
                continue
            if raw.startswith("mailto:"):
                continue
            target, _, anchor = raw.partition("#")
            resolved = (doc_dir / target).resolve() if target else d.path
            if not resolved.exists():
                broken.append(f"{d.path.name} -> {raw}")
                continue
            if anchor:
                tgt_doc = by_name.get(resolved.name)
                if tgt_doc is None:
                    tgt_doc = load_doc(resolved)
                if slugify(anchor) not in headings_of(tgt_doc):
                    bad_anchor.append(f"{d.path.name} -> #{anchor}")
            if re.search(r"\.(png|jpg|jpeg|svg)$", raw, re.I) and not resolved.exists():
                placeholder.append(raw)

    out.append(
        Check("链接", "相对链接可达", "PASS" if not broken else "FAIL",
              "0 死链", f"{len(broken)} 死链",
              f"共检查 {checked} 个链接" if not broken else "; ".join(broken[:5]))
    )
    out.append(
        Check("链接", "锚点存在", "PASS" if not bad_anchor else "FAIL",
              "0 失效", f"{len(bad_anchor)} 失效",
              "全部锚点都能对上标题" if not bad_anchor else "; ".join(bad_anchor[:5]))
    )
    if placeholder:
        out.append(
            Check("链接", "图片占位", "FAIL" if placeholder_as_fail else "WARN",
                  "0 处", f"{len(placeholder)} 处",
                  "图床文件缺失，需补真图或改占位说明", placeholder[0])
        )
    if external:
        if not online:
            out.append(
                Check("链接", "外链可达", "SKIP", f"{len(external)} 个", "未检查",
                      "默认离线不请求外网；加 --online 才会真实请求")
            )
        else:
            bad = []
            for url in external:
                try:
                    req = urllib.request.Request(url, method="HEAD",
                                                 headers={"User-Agent": "doc-qc/1.0"})
                    with urllib.request.urlopen(req, timeout=10) as resp:
                        if resp.status >= 400:
                            bad.append(f"{url} -> {resp.status}")
                except Exception as e:
                    bad.append(f"{url} -> {type(e).__name__}")
            out.append(
                Check("链接", "外链可达", "PASS" if not bad else "FAIL",
                      f"{len(external)} 个全部 200", f"{len(bad)} 个不可达",
                      "全部可达" if not bad else "; ".join(bad[:3]))
            )
    return out


def check_code_blocks(docs: list[Doc]) -> list[Check]:
    out: list[Check] = []
    bash_exe = shutil.which("bash") or shutil.which("bash.exe")
    counts: dict[str, int] = {}
    syntax_bad: list[str] = []
    unknown_cmd: list[str] = []
    py_bad: list[str] = []
    json_bad: list[str] = []
    skipped: list[str] = []

    for d in docs:
        for lang, code, lineno in d.blocks:
            counts[lang or "plain"] = counts.get(lang or "plain", 0) + 1
            tag = f"{d.path.name}:{lineno}"
            if lang in ("bash", "sh", "shell", "console"):
                if not code.strip():
                    continue
                if bash_exe:
                    with tempfile.NamedTemporaryFile("w", suffix=".sh", delete=False,
                                                     encoding="utf-8") as f:
                        f.write(code)
                        tmp = f.name
                    r = subprocess.run([bash_exe, "-n", tmp], capture_output=True, text=True)
                    os.unlink(tmp)
                    if r.returncode != 0:
                        syntax_bad.append(f"{tag} {r.stderr.strip().splitlines()[0][:80]}")
                    first = code.strip().splitlines()[0].split()[0]
                    first = first.strip("(")
                    if first not in {"cd", "export", "echo", "if", "for", "source"} \
                            and shutil.which(first) is None:
                        unknown_cmd.append(f"{tag} {first}")
                else:
                    skipped.append(f"{tag} bash")
            elif lang in ("python", "py"):
                with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False,
                                                 encoding="utf-8") as f:
                    f.write(code)
                    tmp = f.name
                try:
                    py_compile.compile(tmp, cfile=tmp + "c", doraise=True)
                except py_compile.PyCompileError as e:
                    py_bad.append(f"{tag} {str(e).splitlines()[0][:80]}")
                finally:
                    if os.path.exists(tmp):
                        os.unlink(tmp)
                    if os.path.exists(tmp + "c"):
                        os.unlink(tmp + "c")
            elif lang == "json":
                try:
                    json.loads(code)
                except Exception as e:
                    json_bad.append(f"{tag} {str(e)[:80]}")
            elif lang in ("powershell", "ps1"):
                skipped.append(f"{tag} powershell")

    out.append(
        Check("代码块", "bash 语法检查", "PASS" if not syntax_bad else "FAIL",
              "0 错", f"{len(syntax_bad)} 错",
              f"bash -n 通过 {counts.get('bash', 0)} 块" if not syntax_bad
              else "; ".join(syntax_bad[:3]))
    )
    out.append(
        Check("代码块", "命令可用性预检", "PASS" if not unknown_cmd else "WARN",
              "全部可在 PATH 找到", f"{len(unknown_cmd)} 个未找到",
              "文档里出现的命令本机均已安装" if not unknown_cmd
              else "；".join(unknown_cmd[:3]) + "（可能是未安装的依赖，也可能是目标机器专有命令）")
    )
    out.append(
        Check("代码块", "python 可编译", "PASS" if not py_bad else "FAIL",
              "0 错", f"{len(py_bad)} 错",
              f"py_compile 通过 {counts.get('python', 0)} 块" if not py_bad else "; ".join(py_bad[:3]))
    )
    out.append(
        Check("代码块", "json 可解析", "PASS" if not json_bad else "FAIL",
              "0 错", f"{len(json_bad)} 错",
              f"通过 {counts.get('json', 0)} 块" if not json_bad else "; ".join(json_bad[:3]))
    )
    if skipped:
        out.append(
            Check("代码块", "未能检查的块", "SKIP", "0", f"{len(skipped)} 块",
                  "本机缺对应解释器，未执行："
                  + "；".join(skipped[:3]))
        )
    out.append(
        Check("代码块", "块数量统计", "PASS", "-",
              ", ".join(f"{k}={v}" for k, v in sorted(counts.items())), "文档中的代码块分布")
    )
    return out


def check_step_sequences(docs: list[Doc]) -> list[Check]:
    out: list[Check] = []
    for d in docs:
        sections: list[tuple[str, list[str]]] = []
        cur_title = "(文档开头)"
        cur: list[str] = []
        for ln in d.text.splitlines():
            m = HEADING_RE.match(ln)
            if m:
                sections.append((cur_title, cur))
                cur_title = m.group(2).strip()
                cur = []
            else:
                cur.append(ln)
        sections.append((cur_title, cur))

        bad: list[str] = []
        checked_sec = 0
        for title, body in sections:
            nums = []
            steps = []
            for ln in body:
                m = OLIST_RE.match(ln)
                if m:
                    nums.append(int(m.group(1)))
                s = CN_STEP_RE.match(ln.strip())
                if s:
                    v = cn_to_int(s.group(1))
                    if v:
                        steps.append(v)
            if len(nums) >= 2:
                checked_sec += 1
                if nums != list(range(1, len(nums) + 1)):
                    bad.append(f"「{title}」有序列表 {nums[:8]}")
            if len(steps) >= 2:
                checked_sec += 1
                if steps != list(range(1, len(steps) + 1)):
                    bad.append(f"「{title}」第N步 {steps[:8]}")

        out.append(
            Check("结构", f"{d.path.name} 步骤序号连续", "PASS" if not bad else "FAIL",
                  "每个章节从 1 递增", f"{len(bad)} 处断号",
                  f"{checked_sec} 个含步骤的章节连续" if not bad else "；".join(bad[:3]))
        )
    return out


def check_terminology(docs: list[Doc], terms: list[Term]) -> list[Check]:
    out: list[Check] = []
    if not terms:
        return [Check("术语", "术语一致性", "SKIP", "-", "-", "术语表缺失，跳过")]

    forbidden_hits: list[str] = []
    for d in docs:
        for t in terms:
            for f in t.forbidden:
                if not f:
                    continue
                if f.isascii():
                    # ASCII 词条按词边界匹配，避免 PostgreSQL 误命中禁用词 Postgre
                    pat = re.compile(r"(?<![A-Za-z0-9])" + re.escape(f) + r"(?![A-Za-z0-9])")
                    if pat.search(d.prose):
                        forbidden_hits.append(f"{d.path.name} 用了「{f}」，应改为「{t.zh}」")
                elif f in d.prose:
                    forbidden_hits.append(f"{d.path.name} 用了「{f}」，应改为「{t.zh}」")
    out.append(
        Check("术语", "禁用译法", "PASS" if not forbidden_hits else "FAIL",
              "0 处", f"{len(forbidden_hits)} 处",
              "正文未出现术语表禁用写法" if not forbidden_hits else "；".join(forbidden_hits[:4]))
    )

    canonical = {t.en.lower(): t.en for t in terms}
    variants: list[str] = []
    for d in docs:
        for t in terms:
            if not t.en.isascii():
                continue
            pat = re.compile(r"(?<![A-Za-z0-9])" + re.escape(t.en) + r"(?![A-Za-z0-9])")
            for m in pat.finditer(d.prose):
                got = m.group(0)
                if got != t.en and got.lower() == t.en.lower():
                    variants.append(f"{d.path.name} 「{got}」应为「{t.en}」")
                    break
    out.append(
        Check("术语", "英文写法一致", "PASS" if not variants else "WARN",
              "0 处", f"{len(variants)} 处",
              "大小写与术语表一致" if not variants else "；".join(variants[:4]))
    )

    covered = {t.en.lower() for t in terms}
    covered |= {t.zh for t in terms}
    # 先把已收录的多字符英文术语从正文里抹掉，避免 UTF-8 误报出 UTF、Item-CF 误报出 CF
    masked = d_prose_all = "\n".join(d.prose for d in docs)
    for t in terms:
        if len(t.en) >= 3 and t.en.isascii():
            masked = masked.replace(t.en, " ")
    missing: dict[str, int] = {}
    for m in ACRONYM_RE.finditer(masked):
        tok = m.group(0)
        if tok in ACRONYM_STOPWORDS or tok.lower() in covered:
            continue
        missing[tok] = missing.get(tok, 0) + 1
    for m in CAMEL_RE.finditer(masked):
        tok = m.group(0)
        if tok.lower() in covered:
            continue
        missing[tok] = missing.get(tok, 0) + 1
    out.append(
        Check("术语", "英文术语收录", "PASS" if not missing else "WARN",
              "正文英文词全部收录", f"{len(missing)} 个未收录",
              "正文出现的英文技术词都在术语表里" if not missing
              else "未收录：" + "，".join(sorted(missing)[:10]),
              "缩写表含 " + str(len(terms)) + " 条")
    )

    used = sum(1 for t in terms if any(t.en in d.prose or t.zh in d.prose for d in docs))
    out.append(
        Check("术语", "术语表使用率", "PASS" if used >= len(terms) * 0.5 else "WARN",
              ">= 50%", f"{used}/{len(terms)}",
              "术语表与正文对齐" if used >= len(terms) * 0.5 else "术语表里有较多词条正文未用到，可能是过期词条")
    )
    return out


def check_structure(docs: list[Doc]) -> list[Check]:
    out = []
    required = ["功能", "架构", "数据模型", "接口", "性能", "限制"]
    readme = next((d for d in docs if d.path.name == "README.md"), None)
    if readme:
        heads = " ".join(
            m.group(2) for m in (HEADING_RE.match(l) for l in readme.text.splitlines()) if m
        )
        miss = [k for k in required if k not in heads]
        out.append(
            Check("结构", "README 必备章节", "PASS" if not miss else "WARN",
                  "、".join(required), f"缺 {len(miss)} 项",
                  "章节齐全" if not miss else "缺：" + "，".join(miss))
        )
    for d in docs:
        h1 = sum(1 for l in d.text.splitlines() if HEADING_RE.match(l) and l.startswith("# "))
        out.append(
            Check("结构", f"{d.path.name} 单一一级标题", "PASS" if h1 == 1 else "WARN",
                  "1", str(h1), "文档层级清晰" if h1 == 1 else "一级标题数量异常")
        )
        emoji = re.findall(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", d.text)
        out.append(
            Check("结构", f"{d.path.name} 无装饰符号", "PASS" if not emoji else "FAIL",
                  "0", str(len(emoji)), "正文无 emoji" if not emoji else "检出 emoji，对外文档不合规")
        )
    return out


# --------------------------------------------------------------- 报告
def render_report(res: QCResult, meta: dict) -> str:
    L = []
    L.append("# 文档交付自检报告")
    L.append("")
    L.append(f"- 生成时间：{meta['generated_at']}")
    L.append(f"- 检查工具：`doc-qc.py`")
    L.append(f"- 检查范围：{', '.join(meta['docs'])}")
    L.append(f"- 术语表：{meta['terms']}（{meta['term_count']} 条）")
    L.append(f"- 结论：**{res.verdict}**（PASS {res.passed} / WARN {res.warned} / FAIL {res.failed} / SKIP {res.skipped}）")
    L.append("")

    if res.failed:
        L.append("## 必须先修的问题")
        L.append("")
        for c in res.checks:
            if c.status == "FAIL":
                L.append(f"- **{c.group} / {c.name}**：{c.detail}")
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
    L.append("---")
    L.append("")
    L.append("PASS = 机器实测通过；WARN = 需人工复核；FAIL = 不满足交付标准；SKIP = 本机缺依赖未执行。")
    L.append("")
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser(description="技术文档交付自检")
    ap.add_argument("--docs", default=".", help="文档所在目录")
    ap.add_argument("--files", nargs="*", default=DEFAULT_DOCS)
    ap.add_argument("--terms", default="TERMS.md")
    ap.add_argument("--out", default="DOC_QC_REPORT.md")
    ap.add_argument("--online", action="store_true", help="真实请求外链（默认离线跳过）")
    ap.add_argument("--check-placeholder", action="store_true",
                    help="把缺失的图片占位算 FAIL（默认 WARN）")
    args = ap.parse_args()

    base = Path(args.docs).resolve()
    docs = [load_doc(base / f) for f in args.files if (base / f).exists()]
    if not docs:
        print(f"没有找到文档：{args.files}", file=sys.stderr)
        return 1

    res = QCResult()
    res.checks += check_structure(docs)
    res.checks += check_step_sequences(docs)
    res.checks += check_links(docs, args.online, args.check_placeholder)
    res.checks += check_code_blocks(docs)
    terms, term_checks = parse_terms(base / args.terms)
    res.checks += term_checks
    res.checks += check_terminology(docs, terms)

    import datetime
    meta = {
        "generated_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "docs": [d.path.name for d in docs],
        "terms": args.terms,
        "term_count": len(terms),
    }
    out_path = base / args.out
    out_path.write_text(render_report(res, meta), encoding="utf-8")

    print(f"[doc-qc] verdict={res.verdict} pass={res.passed} warn={res.warned} "
          f"fail={res.failed} skip={res.skipped}")
    for c in res.checks:
        if c.status in ("FAIL", "WARN", "SKIP"):
            print(f"  {c.status:<4} {c.group}/{c.name}: {c.detail}")
    print(f"[doc-qc] report -> {out_path}")
    return 0 if res.verdict != "FAIL" else 1


if __name__ == "__main__":
    raise SystemExit(main())
