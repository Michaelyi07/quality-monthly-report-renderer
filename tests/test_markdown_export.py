"""Markdown export: mirrors the seven-section structure with data-driven values."""
from __future__ import annotations

from report_renderer.model import SECTIONS

from .conftest import numeric_tokens


def _read_md(main_render):
    return (main_render["out"] / "quality_report.md").read_text(encoding="utf-8")


def test_markdown_sections_in_order(main_render):
    md = _read_md(main_render)
    positions = [md.index(h) for h in SECTIONS]
    assert positions == sorted(positions)


def test_markdown_numbers_match_provenance(main_render):
    md = _read_md(main_render)
    missing = main_render["model"].provenance.missing(set(numeric_tokens(md)))
    assert not missing, f"numbers without provenance binding in Markdown: {missing}"


def test_markdown_references_charts(main_render):
    md = _read_md(main_render)
    assert "charts/trend.png" in md
    assert "charts/rejection_reasons.png" in md
