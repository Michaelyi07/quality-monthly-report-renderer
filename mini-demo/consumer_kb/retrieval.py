"""混合检索：BM25 + 向量(tf-idf 余弦) + RRF 重排 —— #1339 mini-demo

对应补料第 4 项：向量 + 关键词（BM25）混合检索，加重排序，兼顾语义与精确匹配。

零第三方依赖：
- 中文切分用「单字 + 二元组」(char unigram/bigram)，无需 jieba
- 向量用 tf-idf 稀疏向量 + 余弦相似度
- 融合用 RRF (Reciprocal Rank Fusion)，无需调权重
"""

from __future__ import annotations

import math
import re
from collections import Counter

from .schema import KnowledgeEntry

_TOKEN_RE = re.compile(r"[a-zA-Z0-9]+|[\u4e00-\u9fff]")

# 中文虚词/通用词：不加停用词会让"的/在/不/品牌"这类高频字把无关查询的
# BM25 顶到 4 分以上，导致无关问题也能拼出"带引用的答案"。
STOPWORDS = {
    "的", "了", "在", "是", "和", "与", "及", "就", "都", "而", "这", "那", "有", "也", "很",
    "到", "说", "要", "去", "会", "着", "没", "看", "好", "不", "无", "等", "更", "最", "已",
    "并", "但", "或", "把", "被", "对", "从", "向", "为", "以", "于", "其", "之", "者", "所",
    "如", "若", "则", "且", "又", "再", "还", "只", "才", "太", "个", "什么", "可以", "因为",
    "所以", "自己", "一个", "品牌", "产品", "选择", "适合", "需要", "注意", "相关", "问题",
    "如何", "怎么", "哪些", "进行", "使用", "方面", "情况", "一下", "这个", "那个", "我们",
}


def tokenize(text: str) -> list[str]:
    """中文按字切一元/二元，英文数字按词；虚词与含虚词的二元组一律丢弃。"""
    units = _TOKEN_RE.findall(text or "")
    tokens: list[str] = []
    for i, u in enumerate(units):
        is_cjk = "\u4e00" <= u <= "\u9fff"
        # 中文只保留二元组：单字信息量低且噪声大（"品"在"食品"里高频，
        # 会让无关查询也能命中），二元组已覆盖其语义。
        if not is_cjk:
            tokens.append(u)
        if is_cjk and i + 1 < len(units):
            nxt = units[i + 1]
            if "\u4e00" <= nxt <= "\u9fff":
                tokens.append(u + nxt)
    return [
        t for t in tokens
        if t not in STOPWORDS and not (len(t) == 2 and (t[0] in STOPWORDS or t[1] in STOPWORDS))
    ]


class HybridIndex:
    def __init__(self, entries: list[KnowledgeEntry], k1: float = 1.5, b: float = 0.75):
        self.entries = entries
        self.pos = {e.id: i for i, e in enumerate(entries)}  # id -> 内部下标
        self.k1, self.b = k1, b
        self.docs = [tokenize(f"{e.brand} {e.category} {e.scene} {e.claim}") for e in entries]
        self.doc_len = [len(d) for d in self.docs]
        self.avg_len = (sum(self.doc_len) / len(self.doc_len)) if self.doc_len else 0.0
        self.tf: list[Counter] = [Counter(d) for d in self.docs]
        self.df: Counter = Counter()
        for t in self.tf:
            self.df.update(t.keys())
        self.n = len(entries)
        self._build_vectors()

    # ---------- BM25 ----------
    def _idf(self, term: str) -> float:
        d = self.df.get(term, 0)
        return math.log(1 + (self.n - d + 0.5) / (d + 0.5))

    def bm25_scores(self, query: str) -> list[float]:
        q = tokenize(query)
        scores = [0.0] * self.n
        for term in q:
            idf = self._idf(term)
            for i, tf_counter in enumerate(self.tf):
                f = tf_counter.get(term, 0)
                if not f:
                    continue
                denom = f + self.k1 * (1 - self.b + self.b * self.doc_len[i] / (self.avg_len or 1))
                scores[i] += idf * (f * (self.k1 + 1)) / denom
        return scores

    # ---------- 向量 (tf-idf 余弦) ----------
    def _build_vectors(self) -> None:
        self.vecs: list[dict[str, float]] = []
        for tf_counter in self.tf:
            v: dict[str, float] = {}
            for term, f in tf_counter.items():
                v[term] = (1 + math.log(f)) * self._idf(term)
            norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
            self.vecs.append({t: x / norm for t, x in v.items()})

    def _query_vector(self, query: str) -> dict[str, float]:
        qtf = Counter(tokenize(query))
        v = {t: (1 + math.log(f)) * self._idf(t) for t, f in qtf.items()}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        return {t: x / norm for t, x in v.items()}

    def vector_scores(self, query: str) -> list[float]:
        qv = self._query_vector(query)
        out = []
        for v in self.vecs:
            # 稀疏点积：按较短的一侧迭代。
            # 注意：不能把交换结果写回 qv 本身，否则第一轮之后查询向量就被
            # 文档向量覆盖，后续文档全部算错（RRF 随之失效）。
            a, b = (v, qv) if len(qv) > len(v) else (qv, v)
            out.append(sum(x * b.get(t, 0.0) for t, x in a.items()))
        return out

    # ---------- 融合 ----------
    @staticmethod
    def _ranks(scores: list[float]) -> list[int]:
        """只给真正得分的文档排名；0 分文档统一给最差名次。

        否则大批 0 分文档会按数组顺序抢占靠前名次，RRF 反而把命中文档压下去。
        """
        worst = len(scores) + 1
        ranks = [worst] * len(scores)
        scored = [i for i, s in enumerate(scores) if s > 0]
        scored.sort(key=lambda i: -scores[i])
        for r, i in enumerate(scored):
            ranks[i] = r
        return ranks

    def search(self, query: str, top_k: int = 5, rrf_k: int = 60,
               brand: str | None = None, category: str | None = None
               ) -> list[tuple[KnowledgeEntry, float]]:
        bm = self.bm25_scores(query)
        vc = self.vector_scores(query)
        rb, rv = self._ranks(bm), self._ranks(vc)
        fused = [1.0 / (rrf_k + rb[i]) + 1.0 / (rrf_k + rv[i]) for i in range(self.n)]

        cands = []
        for i, e in enumerate(self.entries):
            if brand and e.brand != brand:
                continue
            if category and e.category != category:
                continue
            # 质量加权：来源可信度 × 新鲜度
            cands.append((e, fused[i] * (0.6 + 0.4 * e.weight())))
        cands.sort(key=lambda x: -x[1])
        return cands[:top_k]
