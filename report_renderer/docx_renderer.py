"""DOCX rendering via docxtpl. Gray low-sample styling is applied per-run via
RichText color; the P0 banner is a styled rich-text paragraph."""
from __future__ import annotations

from pathlib import Path

from docxtpl import DocxTemplate, InlineImage, RichText
from docx.shared import Mm

GRAY = "808080"
P0_ZERO_COLOR = "1B5E20"
P0_NONZERO_COLOR = "C00000"


def _rt(value, low: bool = False):
    """docxtpl {{r }} cells require RichText objects; plain str renders empty."""
    if low:
        return RichText(str(value), color=GRAY)
    return RichText(str(value))


def render_docx(model, template_path: Path, out_path: Path, workdir: Path) -> Path:
    tpl = DocxTemplate(str(template_path))
    trend_png = workdir / "charts" / "trend.png"
    rejection_png = workdir / "charts" / "rejection_reasons.png"

    ctx = {
        "period": model.period,
        "data_as_of": model.data_as_of,
        "conclusion_facts": model.conclusion_facts,
        "capability_rows": [
            {"tool": _rt(r["tool"], r["low"]), "sample": _rt(r["sample"], r["low"]), "rate": _rt(r["rate"], r["low"])}
            for r in model.capability_rows
        ],
        "capability_footnote": RichText(model.capability_footnote, color=GRAY, italic=True),
        "chart_trend": InlineImage(tpl, str(trend_png), width=Mm(150)),
        "p0_banner": RichText(
            model.p0_banner_text,
            bold=True,
            color=P0_ZERO_COLOR if model.p0_zero else P0_NONZERO_COLOR,
        ),
        "p1_count": str(model.p1_count),
        "redteam_cases": str(model.redteam_cases),
        "finding_rows": [
            {k: _rt(v) for k, v in r.items()} for r in model.finding_rows
        ],
        "p0_items": model.p0_items,
        "adoption_rows": [
            {k: _rt(v, r.get("low", False)) for k, v in r.items()} for r in model.adoption_rows
        ],
        "adoption_footnote": RichText(model.adoption_footnote, color=GRAY, italic=True),
        "rejection_rows": [
            {k: _rt(v) for k, v in r.items()} for r in model.rejection_rows
        ],
        "chart_rejection": InlineImage(tpl, str(rejection_png), width=Mm(150)),
        "top_failure_rows": [
            {k: _rt(v) for k, v in r.items()} for r in model.top_failure_rows
        ],
        "improvement_items": model.improvement_items,
        "definition_rows": [
            {k: _rt(v) for k, v in r.items()} for r in model.definition_rows
        ],
        "version_rows": [
            {k: _rt(v) for k, v in r.items()} for r in model.version_rows
        ],
    }
    tpl.render(ctx)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tpl.save(str(out_path))
    return out_path
