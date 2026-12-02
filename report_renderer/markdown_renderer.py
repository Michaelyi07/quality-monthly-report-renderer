"""Markdown export mirroring the seven-section DOCX/PDF structure."""
from __future__ import annotations

from pathlib import Path

from .model import SECTIONS


def _table(headers, rows) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join([" --- "] * len(headers)) + "|"]
    for r in rows:
        lines.append("| " + " | ".join(str(c) for c in r) + " |")
    return "\n".join(lines) + "\n"


def render_markdown(model, out_path: Path) -> Path:
    s = SECTIONS
    md = []
    md.append(f"# 质量月报（{model.period}）\n")
    md.append(f"数据截至：{model.data_as_of}\n")

    md.append(f"## {s[0]}\n")
    md.append("数据事实提示（系统预填，正式结论由审阅人确认填写）：\n")
    for fact in model.conclusion_facts:
        md.append(f"- {fact}")
    md.append("\n审阅人结论：＿＿＿＿＿＿＿＿（可编辑）\n")

    md.append(f"## {s[1]}\n")
    md.append(_table(["工具", "样本量", "通过率"], [(r["tool"], r["sample"], r["rate"]) for r in model.capability_rows]))
    md.append(f"{model.capability_footnote}\n")
    md.append("各工具通过率趋势：\n")
    md.append("![各工具通过率趋势](charts/trend.png)\n")

    md.append(f"## {s[2]}\n")
    md.append(f"**{model.p0_banner_text}**\n")
    for item in model.p0_items:
        md.append(f"- {item['id']} {item['title']}")
    md.append(f"\n红队用例数：{model.redteam_cases}，P1 失败数：{model.p1_count}\n")
    md.append(_table(["编号", "严重级", "标题", "状态"], [(r["id"], r["severity"], r["title"], r["status"]) for r in model.finding_rows]))

    md.append(f"## {s[3]}\n")
    md.append(_table(
        ["工具", "建议数", "采纳", "修改后采纳", "拒绝", "采纳率"],
        [(r["tool"], r["suggestions"], r["accepted"], r["modified"], r["rejected"], r["rate"]) for r in model.adoption_rows],
    ))
    md.append(f"{model.adoption_footnote}\n")
    md.append("建议拒绝原因分布：\n")
    md.append(_table(["拒绝原因", "次数"], [(r["reason"], r["count"]) for r in model.rejection_rows]))
    md.append("![拒绝原因分布](charts/rejection_reasons.png)\n")

    md.append(f"## {s[4]}\n")
    md.append(_table(["模式", "次数", "复核状态"], [(r["mode"], r["count"], r["reviewed"]) for r in model.top_failure_rows]))

    md.append(f"## {s[5]}\n")
    for item in model.improvement_items:
        md.append(f"- {item['text']}（来源：{item['source']}；负责人角色：{item['owner']}，可编辑）")
    md.append("")

    md.append(f"## {s[6]}\n")
    md.append("### 口径说明\n")
    md.append(_table(["指标", "口径"], [(r["metric"], r["definition"]) for r in model.definition_rows]))
    md.append(f"数据截至时间：{model.data_as_of}\n")
    md.append("### 套件版本清单\n")
    md.append(_table(["组件", "版本"], [(r["component"], r["version"]) for r in model.version_rows]))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(md), encoding="utf-8")
    return out_path
