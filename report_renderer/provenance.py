"""Number provenance registry.

Every numeric token that reaches the rendered report must be registered here
with the dataset pointer (or computed formula) it came from. The test suite
walks the rendered DOCX and fails on any token absent from this registry.
"""
from __future__ import annotations

import re
from typing import Dict, List

NUM_TOKEN = re.compile(r"\d+(?:\.\d+)*")


class Provenance:
    def __init__(self) -> None:
        self.bindings: Dict[str, List[str]] = {}

    def register(self, value, source: str) -> str:
        """Register all numeric tokens inside ``value`` under ``source``.

        Returns the string form of ``value`` so callers can reuse it.
        """
        s = value if isinstance(value, str) else str(value)
        for tok in NUM_TOKEN.findall(s):
            self.bindings.setdefault(tok, []).append(source)
        return s

    def register_dataset(self, doc, prefix: str) -> None:
        """Register every leaf of a dataset document under JSON-pointer paths."""
        def walk(node, path: str) -> None:
            if isinstance(node, dict):
                for k, v in node.items():
                    walk(v, f"{path}/{k}")
            elif isinstance(node, list):
                for i, v in enumerate(node):
                    walk(v, f"{path}/{i}")
            else:
                self.register(node, f"{prefix}#{path}")

        walk(doc, "")

    def missing(self, tokens) -> List[str]:
        return [t for t in tokens if t not in self.bindings]
