"""营销合规风险识别 —— #1339 mini-demo

对应补料第 3/4 项：违规词库 + 规则引擎（绝对化用语、夸大宣传、疗效暗示），
规则先行、模型辅助判别，规则库可持续维护。

这里只实现规则层（可离线、可审计、零依赖）；模型层留给接入 LLM 的判别器。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# 规则库：可扩展，每条规则 (类型, 说明, 正则)
RULES: list[tuple[str, str, str]] = [
    # 绝对化用语（《广告法》第九条）
    ("absolute", "绝对化用语", r"最好|最佳|最优|最强|第一品牌|唯一|独家|顶级|极品|国家级|世界级|绝对"),
    # 夸大宣传
    ("exaggeration", "夸大宣传", r"100%有效|100%安全|彻底|永久|永不|一次解决|包治|无效退款|立竿见影"),
    # 疗效/医疗暗示（食品、化妆品、日用品禁用的表述）
    ("medical", "疗效暗示", r"治疗|治愈|根治|疗效|抗癌|降血糖|降血压|消炎|药用|处方"),
    # 数据无来源声称
    ("unsourced_claim", "无来源数据声称", r"权威认证|专家推荐|销量领先|遥遥领先"),
]

_COMPILED = [(t, d, re.compile(p)) for t, d, p in RULES]


@dataclass
class ComplianceFlag:
    type: str
    label: str
    hit: str
    severity: str  # high / medium / low


SEVERITY = {"medical": "high", "absolute": "high", "exaggeration": "medium", "unsourced_claim": "low"}


def check_text(text: str) -> list[ComplianceFlag]:
    """扫描文本，返回命中的合规风险标记。"""
    flags: list[ComplianceFlag] = []
    seen: set[tuple[str, str]] = set()
    for ftype, label, pattern in _COMPILED:
        for m in pattern.finditer(text or ""):
            key = (ftype, m.group(0))
            if key in seen:
                continue
            seen.add(key)
            flags.append(
                ComplianceFlag(
                    type=ftype,
                    label=label,
                    hit=m.group(0),
                    severity=SEVERITY.get(ftype, "low"),
                )
            )
    return flags


def check_claim(claim: str) -> list[str]:
    """返回标记字符串列表，便于直接挂到知识条目上。"""
    return [f"{f.type}:{f.hit}" for f in check_text(claim)]


def risk_level(flags: list[ComplianceFlag]) -> str:
    if any(f.severity == "high" for f in flags):
        return "high"
    if any(f.severity == "medium" for f in flags):
        return "medium"
    if flags:
        return "low"
    return "none"


def annotate(text: str) -> dict:
    """对外输出：一段文本的合规体检结果。"""
    flags = check_text(text)
    return {
        "text": text,
        "risk_level": risk_level(flags),
        "flags": [f.__dict__ for f in flags],
    }
