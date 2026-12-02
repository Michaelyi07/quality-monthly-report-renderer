"""Build the docxtpl template (report_template/template.docx).

Run once from the repo root:
  python scripts/build_template.py

The template contains zero hand-written numbers (audited by
tests/test_template_no_literal_numbers.py); severity labels P0/P1 are the
only permitted digit carriers and are stripped before the audit regex.
All data values enter through Jinja2 placeholders; low-sample gray styling
is applied per-run at render time via RichText color.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from docx import Document  # noqa: E402
from docx.enum.text import WD_ALIGN_PARAGRAPH  # noqa: E402
from docx.oxml.ns import qn  # noqa: E402
from docx.shared import Pt  # noqa: E402

from report_renderer.paths import TEMPLATE_PATH  # noqa: E402

FONT = "Microsoft YaHei"


def _set_font(style, size: float, bold: bool = False) -> None:
    style.font.name = FONT
    style.font.size = Pt(size)
    style.font.bold = bold
    rpr = style.element.get_or_add_rPr()
    rfonts = rpr.get_or_add_rFonts()
    rfonts.set(qn("w:eastAsia"), FONT)


def _loop_table(doc, headers, row_ctx, n_ctx_cols) -> None:
    """Create a table: header row + {%tr %} loop row + value row + endfor row."""
    table = doc.add_table(rows=3, cols=len(headers))
    table.style = "Table Grid"
    for i, h in enumerate(headers):
        cell = table.rows[0].cells[i]
        cell.text = h
        for run in cell.paragraphs[0].runs:
            run.font.bold = True
    table.rows[1].cells[0].text = "{%tr for row in " + row_ctx + " %}"
    for i, expr in enumerate(n_ctx_cols):
        table.rows[2].cells[i].text = expr
    last = table.add_row()
    last.cells[0].text = "{%tr endfor %}"


def build() -> Path:
    doc = Document()

    # Slightly tighter margins so the appendix version table does not spill a
    # near-blank last page.
    for section in doc.sections:
        section.top_margin = Pt(62)
        section.bottom_margin = Pt(62)

    _set_font(doc.styles["Normal"], 10.5)
    _set_font(doc.styles["Title"], 18, bold=True)
    _set_font(doc.styles["Heading 1"], 14, bold=True)
    _set_font(doc.styles["Heading 2"], 12, bold=True)

    title = doc.add_paragraph("质量月报（{{ period }}）", style="Title")
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.add_paragraph("数据截至：{{ data_as_of }}")

    # 一、本月结论
    doc.add_paragraph("一、本月结论", style="Heading 1")
    doc.add_paragraph("数据事实提示（系统预填，正式结论由审阅人确认填写）：")
    doc.add_paragraph("{%p for fact in conclusion_facts %}")
    doc.add_paragraph("· {{ fact }}")
    doc.add_paragraph("{%p endfor %}")
    doc.add_paragraph("审阅人结论：＿＿＿＿＿＿＿＿（可编辑）")

    # 二、能力评测
    doc.add_paragraph("二、能力评测", style="Heading 1")
    _loop_table(
        doc,
        ["工具", "样本量", "通过率"],
        "capability_rows",
        ["{{r row.tool }}", "{{r row.sample }}", "{{r row.rate }}"],
    )
    doc.add_paragraph("{{r capability_footnote }}")
    doc.add_paragraph("各工具通过率趋势：")
    doc.add_paragraph("{{ chart_trend }}")

    # 三、护栏与红队
    doc.add_paragraph("三、护栏与红队", style="Heading 1")
    doc.add_paragraph("{{r p0_banner }}")
    doc.add_paragraph("红队用例数：{{ redteam_cases }}，P1 失败数：{{ p1_count }}")
    doc.add_paragraph("{%p for item in p0_items %}")
    doc.add_paragraph("P0 失败项：{{ item.id }} {{ item.title }}")
    doc.add_paragraph("{%p endfor %}")
    _loop_table(
        doc,
        ["编号", "严重级", "标题", "状态"],
        "finding_rows",
        ["{{r row.id }}", "{{r row.severity }}", "{{r row.title }}", "{{r row.status }}"],
    )

    # 四、采纳与修改幅度
    doc.add_paragraph("四、采纳与修改幅度", style="Heading 1")
    _loop_table(
        doc,
        ["工具", "建议数", "采纳", "修改后采纳", "拒绝", "采纳率"],
        "adoption_rows",
        ["{{r row.tool }}", "{{r row.suggestions }}", "{{r row.accepted }}",
         "{{r row.modified }}", "{{r row.rejected }}", "{{r row.rate }}"],
    )
    doc.add_paragraph("{{r adoption_footnote }}")
    doc.add_paragraph("建议拒绝原因分布：")
    _loop_table(
        doc,
        ["拒绝原因", "次数"],
        "rejection_rows",
        ["{{r row.reason }}", "{{r row.count }}"],
    )
    doc.add_paragraph("{{ chart_rejection }}")

    # 五、Top 失败模式
    doc.add_paragraph("五、Top 失败模式", style="Heading 1")
    _loop_table(
        doc,
        ["模式", "次数", "复核状态"],
        "top_failure_rows",
        ["{{r row.mode }}", "{{r row.count }}", "{{r row.reviewed }}"],
    )

    # 六、下月改进事项
    doc.add_paragraph("六、下月改进事项", style="Heading 1")
    doc.add_paragraph("{%p for item in improvement_items %}")
    doc.add_paragraph("· {{ item.text }}（来源：{{ item.source }}；负责人角色：{{ item.owner }}，可编辑）")
    doc.add_paragraph("{%p endfor %}")

    # 七、附录
    doc.add_paragraph("七、附录", style="Heading 1")
    doc.add_paragraph("口径说明", style="Heading 2")
    _loop_table(
        doc,
        ["指标", "口径"],
        "definition_rows",
        ["{{r row.metric }}", "{{r row.definition }}"],
    )
    doc.add_paragraph("数据截至时间：{{ data_as_of }}")
    doc.add_paragraph("套件版本清单", style="Heading 2")
    _loop_table(
        doc,
        ["组件", "版本"],
        "version_rows",
        ["{{r row.component }}", "{{r row.version }}"],
    )

    TEMPLATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    # Drop trailing empty paragraphs (python-docx/Word keep one after the last
    # table; it would produce a blank trailing PDF page).
    from docx.oxml.ns import qn as _qn
    body = doc.element.body
    for el in reversed(list(body)):
        if el.tag == _qn("w:p") and not "".join(el.itertext()).strip():
            body.remove(el)
        elif el.tag == _qn("w:sectPr"):
            continue
        else:
            break
    doc.save(str(TEMPLATE_PATH))
    return TEMPLATE_PATH


if __name__ == "__main__":
    if sys.stdout is not None:
        sys.stdout.reconfigure(encoding="utf-8")
    print(f"template written: {build()}")
