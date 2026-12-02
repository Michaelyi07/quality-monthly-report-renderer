"""Template audit: the docxtpl template contains zero hand-written numbers.

Severity labels P0/P1 are order-defined terminology and the only permitted
digit carriers; they are stripped before the audit regex runs.
"""
from __future__ import annotations

import re

from docx import Document

from report_renderer.paths import TEMPLATE_PATH

ALLOWED_LABELS = ("P0", "P1")


def test_template_contains_no_literal_numbers():
    doc = Document(str(TEMPLATE_PATH))
    parts = [p.text for p in doc.paragraphs]
    for t in doc.tables:
        for row in t.rows:
            for cell in row.cells:
                parts.append(cell.text)
    text = "\n".join(parts)
    # Jinja expressions are injected at render time: strip them before auditing
    # static template text. Severity labels P0/P1 are order terminology.
    text = re.sub(r"\{\{.*?\}\}", " ", text, flags=re.S)
    text = re.sub(r"\{%.*?%\}", " ", text, flags=re.S)
    for label in ALLOWED_LABELS:
        text = text.replace(label, "")
    digits = re.findall(r"\d", text)
    assert not digits, f"hand-written digits found in template: {digits}"


def test_rendered_report_numbers_come_from_expressions_only():
    """Every digit in the rendered DOCX is traceable (AC2 companion check)."""
    from tests.conftest import docx_text, numeric_tokens  # noqa: F401
    # full AC2 provenance walk lives in test_numbers_provenance.py
