"""一键演示：检索 → 风险标记 → 溯源答案 → 合规体检 —— #1339 mini-demo

运行： python demo.py
"""

from __future__ import annotations

from pathlib import Path

from consumer_kb.answer import generate
from consumer_kb.governance import KnowledgeBase
from consumer_kb.retrieval import HybridIndex
from consumer_kb.risk import annotate
from consumer_kb.schema import load_entries

DATA = Path(__file__).parent / "data" / "kb_sample.jsonl"


def show(question: str, index: HybridIndex) -> None:
    ans = generate(question, index, top_k=3)
    print("=" * 72)
    print(f"Q: {question}")
    print("-" * 72)
    print(ans.text)
    if ans.citations:
        print("\n[溯源]")
        for c in ans.citations:
            print(f"  - {c.entry_id} | {c.brand} | 可信度 {c.credibility} | {c.source_name}")
            print(f"    {c.source_url}")
            if c.risk_tags:
                print(f"    风险标记: {', '.join(c.risk_tags)}")
            if c.compliance_flags:
                print(f"    合规标记: {', '.join(c.compliance_flags)}")
    print(f"\n[风险汇总] level={ans.risk_summary['level']} 高风险品牌={ans.risk_summary.get('high_risk_brands')}")


def main() -> None:
    entries, rejected = load_entries(str(DATA))
    kb = KnowledgeBase()
    report = kb.ingest(entries)
    index = HybridIndex(kb.all())

    print(f"知识库载入：{len(kb.entries)} 条（校验拒绝 {len(rejected)} 条）")
    print(f"摄入报告：入库 {report['accepted']} / 去重 {report['deduped']} / 合规打标 {report['compliance_flagged']}")
    print()

    show("控糖人群适合喝什么饮用水", index)
    show("母婴喂养选奶粉要注意什么", index)

    print("=" * 72)
    print("合规体检示例：")
    for text in ["这款是最好的选择，销量遥遥领先", "钠含量符合标示值，开封后请冷藏"]:
        r = annotate(text)
        print(f"  文本: {text}\n  -> level={r['risk_level']} flags={[f['label'] + ':' + f['hit'] for f in r['flags']]}")


if __name__ == "__main__":
    main()
