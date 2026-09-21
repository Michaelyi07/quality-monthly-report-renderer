"""答案生成与强制溯源 —— #1339 mini-demo

对应补料第 4 项：生成时强制引用，每条回答附来源条目与原始出处；
无法给出可信来源时明确告知，而非编造。

LLM 接入点见 `generate()`——离线 demo 用抽取式合成，接 LLM 时替换该段即可，
溯源结构与审计日志不变。
"""

from __future__ import annotations

from dataclasses import dataclass

from .retrieval import HybridIndex
from .risk import check_text
from .schema import KnowledgeEntry

NO_ANSWER = "暂无可信来源支撑该问题，为避免误导不给出结论。可补充具体品牌或品类后再次查询。"

# 条目风险标签 → 合规等级映射（与 risk.SEVERITY 对齐的独立口径）
ENTRY_RISK_SEVERITY = {
    "抽检不合格": "high",
    "投诉集中": "high",
    "标签标识整改": "medium",
    "添加剂争议": "medium",
}


def _merge_level(q_flags: list, entry_flag_strings: list[str]) -> str:
    """合并问题侧合规命中与条目风险标签，取最高 severity。

    条目风险（抽检不合格/投诉集中等）必须参与评级——只看问题文本会让
    命中高风险条目的答案报出 level=none，与「风险随答案输出」声明相悖。
    """
    from .risk import SEVERITY

    levels = [f.severity for f in q_flags]
    for tag in entry_flag_strings:
        sev = ENTRY_RISK_SEVERITY.get(tag)
        if sev is None:
            sev = SEVERITY.get(tag.split(":", 1)[0], "low") if ":" in tag else "low"
        levels.append(sev)
    if "high" in levels:
        return "high"
    if "medium" in levels:
        return "medium"
    if levels:
        return "low"
    return "none"


@dataclass
class Citation:
    entry_id: str
    brand: str
    claim: str
    source_name: str
    source_url: str
    credibility: str
    risk_tags: list[str]
    compliance_flags: list[str]


@dataclass
class Answer:
    question: str
    text: str
    citations: list[Citation]
    risk_summary: dict
    has_source: bool

    def to_dict(self) -> dict:
        return {
            "question": self.question,
            "answer": self.text,
            "has_source": self.has_source,
            "citations": [c.__dict__ for c in self.citations],
            "risk_summary": self.risk_summary,
        }


# 相关性门槛：RRF 是排名分（恒 > 0），不能用来判断"有没有答案"。
# 用原始 BM25 / 向量余弦判定，避免在无关问题上强行拼出带引用的答案。
MIN_BM25 = 1.0
MIN_COSINE = 0.08


def _relevance_filter(question: str, index: HybridIndex,
                      hits: list[tuple[KnowledgeEntry, float]]) -> list[tuple[KnowledgeEntry, float]]:
    if not hits:
        return []
    bm = index.bm25_scores(question)
    vc = index.vector_scores(question)
    kept = []
    for e, s in hits:
        i = index.pos.get(e.id)
        if i is None:
            continue
        if bm[i] >= MIN_BM25 or vc[i] >= MIN_COSINE:
            kept.append((e, s))
    return kept


def _summarize(question: str, hits: list[tuple[KnowledgeEntry, float]]) -> str:
    """抽取式合成：把命中的知识点按可信度排序后组织成结论优先的回答。"""
    lines = [f"关于「{question}」，知识库中共有 {len(hits)} 条可溯源信息："]
    for i, (e, _score) in enumerate(hits, 1):
        risk = f"（风险标记：{'、'.join(e.risk_tags)}）" if e.risk_tags else ""
        lines.append(f"{i}. [{e.brand}/{e.category}] {e.claim}{risk}（来源：{e.source.name}）")
    lines.append("以上每条结论均可点击来源链接回溯原文。")
    return "\n".join(lines)


def generate(question: str, index: HybridIndex, top_k: int = 3,
             brand: str | None = None, category: str | None = None) -> Answer:
    hits = index.search(question, top_k=top_k, brand=brand, category=category)
    hits = _relevance_filter(question, index, hits)

    if not hits:
        # 统一 schema：无来源时同样含 entry_risks / question_flags / high_risk_brands
        q_flags = check_text(question)
        return Answer(
            question=question, text=NO_ANSWER, citations=[],
            risk_summary={
                "level": _merge_level(q_flags, []),
                "entry_risks": [],
                "question_flags": [f.__dict__ for f in q_flags],
                "high_risk_brands": [],
            },
            has_source=False,
        )

    citations = [
        Citation(
            entry_id=e.id,
            brand=e.brand,
            claim=e.claim,
            source_name=e.source.name,
            source_url=e.source.url,
            credibility=e.source.credibility,
            risk_tags=list(e.risk_tags),
            compliance_flags=list(e.compliance_flags),
        )
        for e, _ in hits
    ]

    # 风险随答案输出：品牌风险 + 营销合规风险，且参与总评级
    all_flags: list[str] = []
    for e, _ in hits:
        all_flags.extend(e.risk_tags)
        all_flags.extend(e.compliance_flags)
    q_flags = check_text(question)
    risk_summary = {
        "level": _merge_level(q_flags, all_flags),
        "entry_risks": sorted(set(all_flags)),
        "question_flags": [f.__dict__ for f in q_flags],
        "high_risk_brands": sorted({e.brand for e, _ in hits if e.risk_tags}),
    }

    return Answer(question=question, text=_summarize(question, hits), citations=citations,
                  risk_summary=risk_summary, has_source=True)
