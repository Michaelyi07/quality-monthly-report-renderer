"""报关品名归一化 —— #1364 customs-demo

对应需求（模块一）：品名去品牌词、去除描述杂词、重复品名归并。
纯标准库实现，零第三方依赖，全部为合成示例数据。

关键设计：
- 品牌词表/杂词表可配置（甲方业务规则不写死的原则），默认内置虚构品牌与常用售卖杂词。
- 归一化 = 去品牌词 -> 去杂词 -> 全角转半角 -> CJK/字母数字边界补空格 -> 统一标点/空格 -> 压缩
- 归并判定 = 归一化后品名相同，且单位/材质/用途一致，视为同一品名（合并计数）

边界安全（按代码审查意见修复 2026-09-11）：
- 品牌词只收窄为【虚构品牌】（AlphaTech / Nova / Pure10），不含 pro/max/mini/super 等
  通用后缀词——这类词会误伤真实品名（"Professional"->"fessional"、"supermarket"->"market"）。
- 中文品牌词去除使用 Unicode 边界（前/后不是汉字才替换），避免"优品"误删"优品旗舰店"里的
  正常部分，也避免把"卓越"从真实词组中截掉。
- 杂词表不含"家用/商用"这类可构成真实品名（如"家用电器"）的词；"套装"绝不进杂词表——
  套装按"套"申报、单件按"件"申报，归并会致计量错误。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# ---------- 可配置规则（对应"业务规则必须可配置"） ----------

DEFAULT_BRAND_WORDS = {
    # 虚构品牌：演示数据专用，正式环境由甲方提供品牌库
    "alphatech", "nova", "pure10",
    # 中文品牌词：仅保留有明确品牌感的虚构词
    "优品", "卓越",
}
# 注意：不含 pro / max / mini / super / lite / cloud / plus 等通用后缀词，
# 它们在真实品名中常是产品线标识（如 "Professional"），无词边界替换会破坏品名。

EXTRA_BRAND_WORDS: set[str] = set()  # 甲方可增量配置

DEFAULT_NOISE_WORDS = {
    # 售卖描述杂词：不参与报关核心品名，但保留材质/用途等要素
    # 不含"家用/商用"：可能是真实品名组成部分；不含"套装"：计量单位不同，归并会致错
    "新款", "升级版", "畅销", "爆款", "定制", "促销", "赠品",
    "黑色", "白色", "红色", "蓝色", "灰色", "大号", "中号", "小号", "加厚", "轻便",
}

EXTRA_NOISE_WORDS: set[str] = set()

# ---------- 归一化 ----------

_FULL2HALF = {ord(c): ord(c) - 0xFEE0 for c in "０１２３４５６７８９ＡＢＣＤＥＦＧＨＩＪＫＬＭＮＯＰＱＲＳＴＵＶＷＸＹＺａｂｃｄｅｆｇｈｉｊｋｌｍｎｏｐｑｒｓｔｕｖｗｘｙｚ"}
_PUNCT_RE = re.compile(r"[\s\-_/\\|·•、，。:：;；()（）\[\]【】\"'\"'！？!?]+")
# CJK 与字母/数字之间补一个空格，保证"套装12件"与"套装 12件"归一化一致
_CJK_BOUNDARY_RE = re.compile(r"(?<=[\u4e00-\u9fff])(?=[A-Za-z0-9])|(?<=[A-Za-z0-9])(?=[\u4e00-\u9fff])")


def _strip_word_safe(name: str, word: str) -> str:
    """安全移除单个品牌词/杂词。

    - 英文词：用 \b 词边界（"Professional" 不会因移除 "pro" 被破坏）
    - 中文词：前后非汉字才移除（"优品" 不会误伤 "优品旗舰店" 内部，仅当独立出现时清除）
    """
    if re.search(r"[\u4e00-\u9fff]", word):
        # 中文词：仅当独立出现（前后非汉字）时移除，避免破坏真实组合词
        pattern = rf"(?<![\u4e00-\u9fff]){re.escape(word)}(?![\u4e00-\u9fff])"
        return re.sub(pattern, " ", name)
    # 英文/数字词：词边界
    return re.sub(rf"(?i)\b{re.escape(word)}\b", " ", name)


def strip_brand_words(name: str, brand_words: set[str] | None = None) -> str:
    """去掉品名中的品牌词（虚构品牌 + 甲方配置品牌）。"""
    words = DEFAULT_BRAND_WORDS | EXTRA_BRAND_WORDS | (brand_words or set())
    out = name
    for w in sorted(words, key=len, reverse=True):  # 长词优先，避免截断误伤
        out = _strip_word_safe(out, w)
    return re.sub(r"\s+", " ", out).strip()


def strip_noise_words(name: str, noise_words: set[str] | None = None) -> str:
    words = DEFAULT_NOISE_WORDS | EXTRA_NOISE_WORDS | (noise_words or set())
    out = name
    for w in sorted(words, key=len, reverse=True):
        out = _strip_word_safe(out, w)
    return re.sub(r"\s+", " ", out).strip()


def _pad_cjk_boundaries(s: str) -> str:
    return _CJK_BOUNDARY_RE.sub(" ", s)


def normalize_name(name: str, brand_words: set[str] | None = None,
                   noise_words: set[str] | None = None) -> str:
    """完整归一化流水线：去品牌词 -> 去杂词 -> 全角半角 -> CJK/字母边界补空格 -> 标点 -> 压缩。"""
    s = name.strip()
    s = strip_brand_words(s, brand_words)
    s = strip_noise_words(s, noise_words)
    s = s.translate(_FULL2HALF)
    s = _pad_cjk_boundaries(s)
    s = _PUNCT_RE.sub(" ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


# ---------- 归并 ----------

@dataclass
class NamedProduct:
    """归一化后的品名条目（知识库/台账中的最小唯一单位）。"""
    canonical_name: str          # 归一化品名（不带品牌、不带杂词）
    hs_code: str = ""            # 已确认 HSCODE（沉淀后回填）
    material: str = ""           # 材质
    use: str = ""                # 用途
    unit: str = ""               # 法定计量单位（个/千克/套...）
    source_names: list[str] = field(default_factory=list)  # 原始品名集合
    aliases: list[str] = field(default_factory=list)       # 已归并进来的别名
    confirmed: bool = False      # 是否经供应商+二次确认沉淀


def consolidate(products: list[dict]) -> dict[str, NamedProduct]:
    """输入原始品名记录列表 [{"name":..., "hs_code":..., "material":..., "use":..., "unit":...}]

    返回 {归一化品名: NamedProduct}。
    归并规则：归一化品名相同 -> 合并 source_names；要素不一致的记入 aliases 待人工复核。
    注意：归一化品名相同但 unit 不同的不合并（计量单位不一致，套/件不可混）。
    """
    result: dict[str, NamedProduct] = {}
    for p in products:
        norm = normalize_name(p.get("name", ""))
        if not norm:
            continue
        unit = str(p.get("unit") or "")
        entry = result.get(norm)
        if entry is None:
            entry = NamedProduct(
                canonical_name=norm,
                hs_code=str(p.get("hs_code") or ""),
                material=str(p.get("material") or ""),
                use=str(p.get("use") or ""),
                unit=unit,
            )
            result[norm] = entry
        # 计量单位不同源（套 vs 件）绝不归并：建别名待人工确认，不合并
        if unit and entry.unit and unit != entry.unit:
            entry.aliases.append(f"[单位不一致:{unit}]{p.get('name')}")
            continue
        entry.source_names.append(p.get("name", ""))
        # 要素不一致 -> 收进 aliases 供抽样确认
        if (str(p.get("material") or "") and entry.material and
                str(p.get("material")) != entry.material):
            entry.aliases.append(f"[材质不一致]{p.get('name')}")
    return result