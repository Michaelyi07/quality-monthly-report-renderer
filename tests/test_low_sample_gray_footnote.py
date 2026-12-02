"""AC4: low_sample rows render gray with a footnote; other rows keep default style."""
from __future__ import annotations

import pytest
from docx import Document
from docx.shared import RGBColor

GRAY = RGBColor(0x80, 0x80, 0x80)


def _capability_table(doc):
    for t in doc.tables:
        headers = [c.text.strip() for c in t.rows[0].cells]
        if headers[:2] == ["工具", "样本量"]:
            return t
    raise AssertionError("capability table not found")


def _adoption_table(doc):
    for t in doc.tables:
        headers = [c.text.strip() for c in t.rows[0].cells]
        if headers[:2] == ["工具", "建议数"]:
            return t
    raise AssertionError("adoption table not found")


def _row_run_colors(table):
    colors = {}
    for row in table.rows[1:]:
        name = row.cells[0].text.strip()
        cols = []
        for cell in row.cells:
            for p in cell.paragraphs:
                for run in p.runs:
                    cols.append(run.font.color.rgb if run.font.color and run.font.color.rgb else None)
        colors[name] = cols
    return colors


def test_low_sample_row_gray_with_footnote(main_render):
    doc = Document(str(main_render["docx"]))
    table = _capability_table(doc)
    colors = _row_run_colors(table)

    low_rows = {r["tool"] for r in main_render["model"].capability_rows if r["low"]}
    assert low_rows, "fixture must contain at least one low_sample row"
    normal_rows = {r["tool"] for r in main_render["model"].capability_rows if not r["low"]}

    for name in low_rows:
        matched = [n for n in colors if n.startswith(name.rstrip("†"))]
        assert matched, f"low-sample row missing: {name}"
        row_colors = colors[matched[0]]
        non_null = [c for c in row_colors if c is not None]
        assert non_null and all(c == GRAY for c in non_null), (
            f"low-sample row not gray: {matched[0]} colors={row_colors}"
        )
        assert "†" in matched[0], "low-sample row must carry the footnote marker"

    for name in normal_rows:
        matched = [n for n in colors if n == name]
        assert matched, f"normal row missing: {name}"
        assert all(c != GRAY for c in colors[matched[0]]), (
            f"non-low-sample row unexpectedly gray: {name}"
        )


def test_low_sample_footnote_text(main_render):
    doc = Document(str(main_render["docx"]))
    all_text = "\n".join(p.text for p in doc.paragraphs)
    assert "†" in all_text, "footnote marker missing"
    threshold = main_render["model"].low_sample_threshold
    assert f"样本量低于阈值 {threshold}" in all_text, "footnote text missing threshold"


def test_low_sample_row_gray_in_adoption_table(main_render):
    """范围句「low_sample 数据在表格中灰色显示并加脚注」覆盖所有按工具的表格。"""
    doc = Document(str(main_render["docx"]))
    table = _adoption_table(doc)
    colors = _row_run_colors(table)
    low_tools = [r["tool"] for r in main_render["model"].adoption_rows if r["low"]]
    normal_tools = [r["tool"] for r in main_render["model"].adoption_rows if not r["low"]]
    assert low_tools, "fixture must contain at least one low-sample tool"
    for name in low_tools:
        assert name in colors, f"low-sample tool missing from adoption table: {name}"
        non_null = [c for c in colors[name] if c is not None]
        assert non_null and all(c == GRAY for c in non_null), (
            f"low-sample adoption row not gray: {name} colors={colors[name]}"
        )
    for name in normal_tools:
        assert name in colors
        assert all(c != GRAY for c in colors[name]), f"normal adoption row gray: {name}"
    all_text = "\n".join(p.text for p in doc.paragraphs)
    threshold = main_render["model"].low_sample_threshold
    assert f"样本量低于阈值 {threshold}" in all_text, "adoption footnote missing"
