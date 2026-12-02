"""Shared pytest fixtures: one full render per session (reused by AC tests)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from report_renderer.model import SECTIONS, build_report  # noqa: E402
from report_renderer.charts import render_capability_trend, render_rejection_distribution  # noqa: E402
from report_renderer.docx_renderer import render_docx  # noqa: E402
from report_renderer.markdown_renderer import render_markdown  # noqa: E402
from report_renderer.paths import EVAL042_P0_NONZERO_PATH, TEMPLATE_PATH  # noqa: E402
from report_renderer.pdf_converter import convert_to_pdf, find_soffice  # noqa: E402
from report_renderer.provenance import NUM_TOKEN  # noqa: E402


@pytest.fixture(scope="session")
def main_render(tmp_path_factory):
    """Render the main (P0=0) report into a session tmp dir, incl. PDF if soffice exists."""
    out = tmp_path_factory.mktemp("main_render")
    model = build_report()
    trend = render_capability_trend(model.tools, out / "charts" / "trend.png")
    rej = render_rejection_distribution(model.rejection_rows, out / "charts" / "rejection_reasons.png")
    docx = render_docx(model, TEMPLATE_PATH, out / "quality_report.docx", out)
    md = render_markdown(model, out / "quality_report.md")
    pdf = None
    try:
        find_soffice()
        pdf = convert_to_pdf(docx, out)
    except RuntimeError:
        pdf = None  # LibreOffice missing: PDF tests skip explicitly
    return {"model": model, "out": out, "docx": docx, "pdf": pdf, "md": md,
            "charts": [trend, rej]}


@pytest.fixture(scope="session")
def p0_nonzero_render(tmp_path_factory):
    """Render the P0>0 fixture (DOCX only; copy-level assertions)."""
    out = tmp_path_factory.mktemp("p0_nonzero")
    model = build_report(eval042_path=EVAL042_P0_NONZERO_PATH)
    render_capability_trend(model.tools, out / "charts" / "trend.png")
    render_rejection_distribution(model.rejection_rows, out / "charts" / "rejection_reasons.png")
    docx = render_docx(model, TEMPLATE_PATH, out / "quality_report_p0_nonzero.docx", out)
    return {"model": model, "docx": docx}


def docx_text(docx_path: Path) -> str:
    """Extract all paragraph + table cell text from a DOCX file."""
    from docx import Document
    d = Document(str(docx_path))
    parts = [p.text for p in d.paragraphs]
    for t in d.tables:
        for row in t.rows:
            for cell in row.cells:
                parts.append(cell.text)
    return "\n".join(parts)


def numeric_tokens(text: str):
    return NUM_TOKEN.findall(text)
