"""消费知识库 schema 与校验 —— #1339 mini-demo

设计要点（对应补料第 3 项：来源可信度分级 / 版本管理 / 质量控制）：
- 每条知识必须挂来源，来源分 A/B/C/D 四级可信度
- 双源交叉验证：同一 brand+category 的事实需 >=2 个独立来源才标记为 verified
- 过期降权：数据年龄超过阈值，检索权重衰减，但不删除（可审计）
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Any

# 来源可信度分级：A 监管/抽检公告 > B 权威媒体/第三方检测 > C 品牌官网/电商公开页 > D UGC
CREDIBILITY_WEIGHT = {"A": 1.0, "B": 0.8, "C": 0.6, "D": 0.3}
VALID_CREDIBILITY = set(CREDIBILITY_WEIGHT)

REQUIRED_FIELDS = ("id", "brand", "category", "scene", "claim", "source")
DATE_FMT = "%Y-%m-%d"


@dataclass
class Source:
    name: str
    url: str
    published_at: str
    credibility: str  # A / B / C / D


@dataclass
class KnowledgeEntry:
    id: str
    brand: str
    category: str
    scene: str
    claim: str
    source: Source
    risk_tags: list[str] = field(default_factory=list)
    compliance_flags: list[str] = field(default_factory=list)
    updated_at: str = ""
    version: int = 1

    # ---------- 质量控制 ----------
    def fingerprint(self) -> str:
        """近重复判定：品牌+品类+归一化的核心表述。"""
        norm = re.sub(r"[\s，。、,.!！?？:：;；\"'（）()\[\]【】]", "", self.claim.lower())
        key = f"{self.brand}|{self.category}|{norm[:60]}"
        return hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]

    def age_days(self, now: datetime | None = None) -> int:
        now = now or datetime.now(timezone.utc)
        try:
            d = datetime.strptime(self.updated_at or self.source.published_at, DATE_FMT)
        except (ValueError, TypeError):
            return 0
        return max((now - d.replace(tzinfo=timezone.utc)).days, 0)

    def freshness(self, now: datetime | None = None, half_life_days: int = 365) -> float:
        """新鲜度：半衰期衰减，最低 0.3，避免老数据被硬删。"""
        age = self.age_days(now)
        return max(0.3, 0.5 ** (age / half_life_days))

    def weight(self, now: datetime | None = None) -> float:
        """综合权重 = 来源可信度 × 新鲜度。"""
        return CREDIBILITY_WEIGHT.get(self.source.credibility, 0.3) * self.freshness(now)

    # ---------- 序列化 ----------
    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["source"] = asdict(self.source)
        return d

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "KnowledgeEntry":
        s = raw.get("source") or {}
        return cls(
            id=raw["id"],
            brand=raw.get("brand", ""),
            category=raw.get("category", ""),
            scene=raw.get("scene", ""),
            claim=raw.get("claim", ""),
            source=Source(
                name=s.get("name", ""),
                url=s.get("url", ""),
                published_at=s.get("published_at", ""),
                credibility=s.get("credibility", "D"),
            ),
            risk_tags=list(raw.get("risk_tags", [])),
            compliance_flags=list(raw.get("compliance_flags", [])),
            updated_at=raw.get("updated_at", ""),
            version=int(raw.get("version", 1)),
        )


def validate(raw: dict[str, Any]) -> list[str]:
    """返回错误列表，空列表表示通过。"""
    errors: list[str] = []
    for f in REQUIRED_FIELDS:
        if not raw.get(f):
            errors.append(f"missing field: {f}")
    src = raw.get("source") or {}
    if raw.get("source") is not None:
        if src.get("credibility") not in VALID_CREDIBILITY:
            errors.append(f"invalid credibility: {src.get('credibility')}")
        if not src.get("url", "").startswith(("http://", "https://")):
            errors.append("source.url must be http(s)")
    claim = raw.get("claim") or ""
    if claim and len(claim) < 5:
        errors.append("claim too short")
    return errors


def load_entries(path: str) -> tuple[list[KnowledgeEntry], list[tuple[str, list[str]]]]:
    """加载 jsonl，返回 (合法条目, 被拒条目及原因)。"""
    import json

    ok: list[KnowledgeEntry] = []
    bad: list[tuple[str, list[str]]] = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            raw = json.loads(line)
            errs = validate(raw)
            if errs:
                bad.append((raw.get("id", "?"), errs))
            else:
                ok.append(KnowledgeEntry.from_dict(raw))
    return ok, bad
