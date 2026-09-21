"""HSCODE 归类建议 —— #1364 customs-demo

对应需求（模块一）：新品走「供应商确认 + 内部二次确认」并建议 HSCODE；
模块二：子 SKU 品类归属判定与层级分配（HSCODE 归类建议）。

简化模型（演示与核心逻辑）：
- HSCODE 前 4 位 = 品目章；材料知识：材质 + 用途 -> 候选品目
- 建议时给出「确定性等级」：exact（唯一命中）/ multi（多个候选，需人工确认）/
  unknown（材质未知，走供应商确认流）
- 「可配置」：规则表放在配置里（演示内置常见品目映射，甲方可替换）
"""

from __future__ import annotations

from dataclasses import dataclass, field

# ---------- 演示用 HSCODE 品目规则（可配置，甲方替换为真实品目表） ----------
# key: (材质关键词, 用途关键词) -> [候选 hs_code, ...]
RULE_TABLE: dict[tuple[str, str], list[str]] = {
    ("塑料", "收纳"): ["3924.9090"],
    ("塑料", "餐具"): ["3924.1000"],
    ("不锈钢", "餐具"): ["8215.9900"],
    ("陶瓷", "餐具"): ["6912.0000"],
    ("玻璃", "杯"): ["7013.3700"],
    ("硅胶", "厨具"): ["3924.9090"],
    ("纸", "包装"): ["4819.1000"],
    ("塑料", "包装"): ["3923.3000"],
    ("木材", "家具"): ["9403.6099"],
    ("纺织", "服装"): ["6104.4300"],
    ("五金", "厨具"): ["7323.9300"],
}


@dataclass
class HsSuggest:
    hs_code: str | None
    certainty: str          # exact / multi / unknown
    candidates: list[str] = field(default_factory=list)
    reason: str = ""


def _match_material(desc: str, material: str) -> bool:
    """材质关键词宽松匹配：物品描述或材质含关键词即算。"""
    if not material:
        return False
    return material in desc


def suggest_hs(material: str = "", use: str = "", name: str = "") -> HsSuggest:
    """按 材质 -> 用途 匹配 RULE_TABLE，返回建议结果。"""
    desc = f"{name} {material} {use}"
    hits: list[tuple[str, str]] = []
    for (mat, us), codes in RULE_TABLE.items():
        if _match_material(desc, mat) and (not us or us in desc):
            hits.extend((c, mat) for c in codes)
    if not hits:
        return HsSuggest(None, "unknown", reason=f"未匹配材质/用途（{material or '未填'}/{use or '未填'}）")
    unique = sorted({c for c, _ in hits})
    if len(unique) == 1:
        return HsSuggest(unique[0], "exact", candidates=unique,
                         reason=f"命中{len(hits)}条规则，唯一候选")
    return HsSuggest(unique[0], "multi", candidates=unique,
                     reason=f"命中{len(hits)}条规则，{len(unique)}个候选需人工确认")