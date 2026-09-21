"""知识库治理：去重、冲突消解、版本快照与回滚、双源交叉验证 —— #1339 mini-demo

对应补料第 3 项：增量更新进暂存区校验、数据快照 + 变更日志、可回滚可审计、
来源可信度分级、关键事实双源交叉验证、过期数据降权。
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field

from .risk import check_claim
from .schema import CREDIBILITY_WEIGHT, KnowledgeEntry


@dataclass
class ChangeRecord:
    at: str
    action: str          # upsert / reject / dedupe / resolve
    entry_id: str
    detail: str


@dataclass
class KnowledgeBase:
    entries: dict[str, KnowledgeEntry] = field(default_factory=dict)
    changelog: list[ChangeRecord] = field(default_factory=list)
    _snapshots: dict[str, dict[str, dict]] = field(default_factory=dict, repr=False)

    # ---------- 摄入 ----------
    def ingest(self, candidates: list[KnowledgeEntry], dry_run: bool = False) -> dict:
        """新数据先进暂存区校验，再入库。"""
        report = {"accepted": 0, "deduped": 0, "rejected": 0, "compliance_flagged": 0, "details": []}
        seen_fp: dict[str, str] = {}
        for e in self.entries.values():
            seen_fp.setdefault(e.fingerprint(), e.id)

        for e in candidates:
            # 1) 合规预检：命中规则不直接丢弃，打标后降级收录
            flags = check_claim(e.claim)
            if flags:
                e.compliance_flags = sorted(set(e.compliance_flags + flags))
                report["compliance_flagged"] += 1

            # 2) 近重复判定
            fp = e.fingerprint()
            if fp in seen_fp:
                existing = self.entries[seen_fp[fp]]
                if CREDIBILITY_WEIGHT.get(e.source.credibility, 0.3) > CREDIBILITY_WEIGHT.get(
                    existing.source.credibility, 0.3
                ):
                    if not dry_run:
                        # 沿用原 key 作为主键：下游（API /v1/entries/<id>、答案引用、
                        # seen_fp 索引）都以该 id 寻址，替换后必须保持一致，
                        # 否则引用链接指向一个不存在的 id（溯源链路断裂）。
                        e.id = existing.id
                        e.version = existing.version + 1
                        self.entries[existing.id] = e
                        self._log("resolve", e.id, f"replaced v{existing.version} by higher-credibility source")
                    report["accepted"] += 1
                    report["details"].append({"id": e.id, "action": "resolve", "flags": flags})
                else:
                    report["deduped"] += 1
                    report["details"].append({"id": e.id, "action": "dedupe"})
                continue

            # 3) 入库
            if not dry_run:
                self.entries[e.id] = e
                seen_fp[fp] = e.id
                self._log("upsert", e.id, f"v{e.version} from {e.source.name}")
            report["accepted"] += 1
            report["details"].append({"id": e.id, "action": "upsert", "flags": flags})
        return report

    # ---------- 双源交叉验证 ----------
    def cross_validate(self, brand: str, category: str, min_sources: int = 2) -> dict:
        hits = [e for e in self.entries.values() if e.brand == brand and e.category == category]
        sources = {e.source.name for e in hits}
        return {
            "brand": brand,
            "category": category,
            "entries": len(hits),
            "independent_sources": len(sources),
            "verified": len(sources) >= min_sources,
            "source_names": sorted(sources),
        }

    # ---------- 版本快照 / 回滚 ----------
    def snapshot(self, name: str | None = None) -> str:
        name = name or f"snap_{int(time.time())}"
        self._snapshots[name] = {k: v.to_dict() for k, v in self.entries.items()}
        self._log("snapshot", name, f"{len(self.entries)} entries")
        return name

    def rollback(self, name: str) -> bool:
        if name not in self._snapshots:
            return False
        self.entries = {k: KnowledgeEntry.from_dict(v) for k, v in self._snapshots[name].items()}
        self._log("rollback", name, f"restored {len(self.entries)} entries")
        return True

    # ---------- 变更日志 ----------
    def _log(self, action: str, entry_id: str, detail: str) -> None:
        self.changelog.append(
            ChangeRecord(at=time.strftime("%Y-%m-%dT%H:%M:%S"), action=action, entry_id=entry_id, detail=detail)
        )

    def export_changelog(self, path: str) -> None:
        with open(path, "w", encoding="utf-8") as f:
            json.dump([c.__dict__ for c in self.changelog], f, ensure_ascii=False, indent=2)

    # ---------- 查询辅助 ----------
    def all(self) -> list[KnowledgeEntry]:
        return list(self.entries.values())
