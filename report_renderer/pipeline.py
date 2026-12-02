"""End-to-end pipeline: datasets -> charts -> DOCX -> (PDF) -> Markdown.

Pure local functions; no AI model calls, no network access (guarded by tests).
"""
from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

from .charts import render_capability_trend, render_rejection_distribution
from .docx_renderer import render_docx
from .markdown_renderer import render_markdown
from .model import build_report
from .paths import TEMPLATE_PATH
from .pdf_converter import convert_to_pdf


@dataclass
class RenderResult:
    docx: Path
    pdf: Path | None
    markdown: Path
    charts: list


def generate(
    out_dir: Path,
    eval041_path=None,
    eval042_path=None,
    template_path: Path = TEMPLATE_PATH,
    make_pdf: bool = True,
) -> RenderResult:
    out_dir = Path(out_dir)
    charts_dir = out_dir / "charts"
    if charts_dir.exists():
        shutil.rmtree(charts_dir)

    model = build_report(eval041_path, eval042_path)
    trend_png = render_capability_trend(model.tools, charts_dir / "trend.png")
    rejection_png = render_rejection_distribution(model.rejection_rows, charts_dir / "rejection_reasons.png")

    docx_path = out_dir / "quality_report.docx"
    render_docx(model, template_path, docx_path, out_dir)

    md_path = out_dir / "quality_report.md"
    render_markdown(model, md_path)

    pdf_path = None
    if make_pdf:
        pdf_path = convert_to_pdf(docx_path, out_dir)

    return RenderResult(docx=docx_path, pdf=pdf_path, markdown=md_path, charts=[trend_png, rejection_png])
