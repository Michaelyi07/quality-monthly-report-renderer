"""消费知识库 mini-demo —— ClawHunt #1339 第一阶段评估可运行原型。

零第三方依赖，Python 3.10+ 可直接运行。
"""

from .answer import Answer, Citation, generate
from .governance import KnowledgeBase
from .retrieval import HybridIndex
from .risk import annotate, check_claim, check_text
from .schema import KnowledgeEntry, Source, load_entries, validate

__all__ = [
    "Answer", "Citation", "generate",
    "KnowledgeBase", "HybridIndex",
    "annotate", "check_claim", "check_text",
    "KnowledgeEntry", "Source", "load_entries", "validate",
]
