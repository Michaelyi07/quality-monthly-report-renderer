"""cleankit.deliver -- 交付物生成。

输出四件套（对应 Problem #1462 的四条验收标准）：

1. 清洗后主表（xlsx + csv）              -> 交付格式与字段一致
2. 异常 / 未决事项分表（xlsx + csv）     -> 无法按规则处理的行单独列出
3. 原始数据只读留档（xlsx + csv）        -> 保留原始数据供交叉核对
4. 处理说明 + 校验报告（md）             -> 简要处理说明与校验结果

附带 ``change_log.csv``（逐格变更审计）与 ``delivery_manifest.json``（机器可读清单）。
"""

from __future__ import annotations

import csv
import datetime as _dt
import json
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .model import CleanResult, RawTable, plain
from .verify import VerificationReport

HEADER_FILL = PatternFill("solid", fgColor="1F3864")
HEADER_FONT = Font(color="FFFFFF", bold=True, size=11)
MAX_COLUMN_WIDTH = 46


@dataclass
class DeliveryManifest:
    outdir: str
    files: List[Dict[str, str]]
    stats: Dict[str, Any]
    verification: Dict[str, Any]

    def as_dict(self) -> Dict[str, Any]:
        return {"outdir": self.outdir, "files": self.files, "stats": self.stats,
                "verification": self.verification}


def deliver(
    raw: RawTable,
    result: CleanResult,
    report: VerificationReport,
    outdir: str | Path,
    *,
    command: str = "",
) -> DeliveryManifest:
    """写出全部交付物，返回清单。"""
    output_dir = Path(outdir)
    output_dir.mkdir(parents=True, exist_ok=True)
    ruleset = result.ruleset
    out = ruleset.output if ruleset is not None else None
    prefix_main = out.main_table if out else "cleaned"
    prefix_exc = out.exception_table if out else "exceptions"
    prefix_arc = out.archive_table if out else "raw_archive"
    csv_encoding = out.csv_encoding if out else "utf-8-sig"
    include_trace = out.include_trace_columns if out else True
    date_format = out.date_format if out else "%Y-%m-%d"

    main_headers, main_rows = build_main_table(result, include_trace=include_trace)
    exc_headers, exc_rows = build_exception_table(result)
    arc_headers, arc_rows = build_archive_table(raw)

    files: List[Dict[str, str]] = []

    main_xlsx = output_dir / f"{prefix_main}.xlsx"
    _write_xlsx(main_xlsx, prefix_main, main_headers, main_rows, date_format=date_format)
    files.append(_entry(main_xlsx, "清洗后主表（Excel）"))

    main_csv = output_dir / f"{prefix_main}.csv"
    _write_csv(main_csv, main_headers, main_rows, encoding=csv_encoding)
    files.append(_entry(main_csv, "清洗后主表（CSV）"))

    exc_xlsx = output_dir / f"{prefix_exc}.xlsx"
    _write_xlsx(exc_xlsx, prefix_exc, exc_headers, exc_rows, date_format=date_format)
    files.append(_entry(exc_xlsx, "异常/未决事项分表（Excel）"))

    exc_csv = output_dir / f"{prefix_exc}.csv"
    _write_csv(exc_csv, exc_headers, exc_rows, encoding=csv_encoding)
    files.append(_entry(exc_csv, "异常/未决事项分表（CSV）"))

    arc_xlsx = output_dir / f"{prefix_arc}.xlsx"
    _write_xlsx(arc_xlsx, prefix_arc, arc_headers, arc_rows, date_format=date_format, protect=True)
    files.append(_entry(arc_xlsx, "原始数据只读留档（Excel，工作表已保护）"))

    arc_csv = output_dir / f"{prefix_arc}.csv"
    _write_csv(arc_csv, arc_headers, arc_rows, encoding=csv_encoding)
    files.append(_entry(arc_csv, "原始数据只读留档（CSV）"))

    change_csv = output_dir / "change_log.csv"
    _write_change_log(change_csv, result, encoding=csv_encoding)
    files.append(_entry(change_csv, "逐格变更审计流水（CSV）"))

    note_md = output_dir / "PROCESSING_NOTE.md"
    note_md.write_text(
        render_processing_note(raw, result, report, command=command), encoding="utf-8"
    )
    files.append(_entry(note_md, "处理说明（Markdown）"))

    verify_md = output_dir / "VERIFICATION_REPORT.md"
    verify_md.write_text(render_verification_report(raw, result, report), encoding="utf-8")
    files.append(_entry(verify_md, "校验报告（Markdown）"))

    # 清单文件本身不列入 files：自引用会让记录的字节数失真
    manifest = DeliveryManifest(
        outdir=str(output_dir),
        files=files,
        stats=result.stats,
        verification={
            "passed": report.passed,
            "generated_at": report.generated_at,
            "counts": report.counts(),
            "checks": [
                {"name": c.name, "status": c.status, "severity": c.severity, "detail": c.detail}
                for c in report.checks
            ],
        },
    )
    manifest_path = output_dir / "delivery_manifest.json"
    (output_dir / "delivery_manifest.json").write_text(
        json.dumps(manifest.as_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return manifest


def _entry(path: Path, description: str) -> Dict[str, str]:
    return {"path": path.name, "bytes": str(path.stat().st_size), "description": description}


# --------------------------------------------------------------------------------------
# 表构建
# --------------------------------------------------------------------------------------


def build_main_table(result: CleanResult, *, include_trace: bool = True) -> Tuple[List[str], List[List[Any]]]:
    ruleset = result.ruleset
    out = ruleset.output if ruleset is not None else None
    headers: List[str] = list(result.columns)
    trace_columns: List[str] = []
    if include_trace:
        trace_columns = [
            out.row_id_column if out else "row_id",
            "source_sheet",
            "source_row",
            out.flag_column if out else "data_flags",
        ]
        headers = trace_columns + headers

    flag_map: Dict[str, List[str]] = {}
    for item in result.exception_items:
        if item.disposition == "FLAGGED":
            flag_map.setdefault(item.row_id, []).append(f"{item.column}:{item.code}")

    rows: List[List[Any]] = []
    for row in result.main_rows:
        values: List[Any] = []
        if include_trace:
            values.extend(
                [
                    row.row_id,
                    row.sheet,
                    row.source_row_no,
                    "; ".join(dict.fromkeys(row.flags + flag_map.get(row.row_id, []))),
                ]
            )
        for name in result.columns:
            values.append(row.value(name))
        rows.append(values)
    return headers, rows


def build_exception_table(result: CleanResult) -> Tuple[List[str], List[List[Any]]]:
    headers = [
        "row_id",
        "source_sheet",
        "source_row",
        "code",
        "scope",
        "column",
        "raw_value",
        "current_value",
        "disposition",
        "message",
        "snapshot",
    ]
    rows = [
        [
            item.row_id,
            item.sheet,
            item.source_row_no,
            item.code,
            item.scope,
            item.column or "",
            plain(item.raw_value),
            plain(item.current_value),
            item.disposition,
            item.message,
            _snapshot_text(item.snapshot),
        ]
        for item in result.exception_items
    ]
    return headers, rows


def build_archive_table(raw: RawTable) -> Tuple[List[str], List[List[Any]]]:
    """原始留档：仅追加来源定位列，不修改任何原始取值。"""
    sheet = raw.sheet
    headers = ["source_sheet", "source_row"] + list(sheet.headers)
    rows: List[List[Any]] = []
    for row in sheet.rows:
        values: List[Any] = [row.sheet, row.row_no]
        values.extend(row.values.get(header) for header in sheet.headers)
        rows.append(values)
    return headers, rows


def _snapshot_text(snapshot: Dict[str, Any]) -> str:
    if not snapshot:
        return ""
    parts = []
    for key, value in snapshot.items():
        text = str(plain(value))
        if len(text) > 60:
            text = text[:57] + "..."
        parts.append(f"{key}={text}")
    return " | ".join(parts)


# --------------------------------------------------------------------------------------
# 写文件
# --------------------------------------------------------------------------------------


def _write_xlsx(
    path: Path,
    title: str,
    headers: Sequence[str],
    rows: Sequence[Sequence[Any]],
    *,
    date_format: str = "%Y-%m-%d",
    protect: bool = False,
) -> None:
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = title[:31]
    worksheet.append(list(headers))
    for cell in worksheet[1]:
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center")

    date_columns: List[int] = []
    for row in rows:
        worksheet.append([_to_xlsx_value(value) for value in row])
        for index, value in enumerate(row):
            if isinstance(value, _dt.datetime) and index not in date_columns:
                date_columns.append(index)

    for index in range(1, len(headers) + 1):
        letter = get_column_letter(index)
        width = _column_width(headers[index - 1], rows, index - 1)
        worksheet.column_dimensions[letter].width = width
        if (index - 1) in date_columns:
            for row_index in range(2, len(rows) + 2):
                worksheet.cell(row=row_index, column=index).number_format = date_format

    worksheet.freeze_panes = "A2"
    if rows:
        worksheet.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{len(rows) + 1}"
    if protect:
        worksheet.protection.sheet = True
        worksheet.protection.formatCells = False
    workbook.save(str(path))


def _to_xlsx_value(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, bool):
        return "是" if value else "否"
    return value


def _column_width(header: str, rows: Sequence[Sequence[Any]], index: int) -> int:
    longest = len(str(header))
    for row in rows:
        if index < len(row):
            text = str(plain(row[index]))
            longest = max(longest, min(len(text), MAX_COLUMN_WIDTH))
    return min(max(longest + 4, 10), MAX_COLUMN_WIDTH)


def _write_csv(path: Path, headers: Sequence[str], rows: Sequence[Sequence[Any]], *, encoding: str) -> None:
    with path.open("w", encoding=encoding, newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(list(headers))
        for row in rows:
            writer.writerow([_to_csv_value(value) for value in row])


def _to_csv_value(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, _dt.datetime):
        return value.isoformat(sep=" ")
    if isinstance(value, _dt.date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return format(value, "f")
    return value


def _write_change_log(path: Path, result: CleanResult, *, encoding: str) -> None:
    headers = ["row_id", "source_ref", "column", "rule", "before", "after", "note"]
    with path.open("w", encoding=encoding, newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(headers)
        for change in result.changes:
            record = change.as_record()
            writer.writerow(
                [
                    record["row_id"],
                    record["source_ref"],
                    record["column"],
                    record["rule"],
                    record["before"],
                    record["after"],
                    record["note"],
                ]
            )


# --------------------------------------------------------------------------------------
# Markdown 报告
# --------------------------------------------------------------------------------------


def _md(text: Any) -> str:
    return str(text if text is not None else "").replace("|", "\\|").replace("\n", " ").strip()


def _table(headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> str:
    lines = ["| " + " | ".join(_md(h) for h in headers) + " |",
             "|" + "|".join(["---"] * len(headers)) + "|"]
    for row in rows:
        lines.append("| " + " | ".join(_md(value) for value in row) + " |")
    return "\n".join(lines)


def render_processing_note(
    raw: RawTable, result: CleanResult, report: VerificationReport, *, command: str = ""
) -> str:
    stats = result.stats
    ruleset = result.ruleset
    lines: List[str] = []
    lines.append("# 处理说明（Processing Note）")
    lines.append("")
    lines.append(f"- 生成时间：{report.generated_at}")
    lines.append(f"- 输入文件：`{stats['source_file']}`")
    lines.append(f"- 文件编码/格式：{stats['source_encoding']}")
    lines.append(f"- 生效工作表：{stats['sheet']}（可选工作表：{'、'.join(stats['sheets_available'])}）")
    lines.append(
        f"- 扫描数据行 {stats['rows_scanned']} 行，剔除全空行 {stats['blank_rows_removed']} 行，"
        f"实际摄入 {stats['ingested_rows']} 行"
    )
    if stats["merged_ranges"]:
        lines.append(
            f"- 合并单元格区域 {len(stats['merged_ranges'])} 处，已用左上角锚点值填充："
            f"{'、'.join(stats['merged_ranges'])}"
        )
    lines.append(
        f"- 处理结果：主表 {stats['main_rows']} 行、隔离 {stats['quarantined_rows']} 行、"
        f"字段级未决 {stats['field_exceptions']} 条、变更单元格 {stats['changed_cells']} 个"
    )
    lines.append("")

    lines.append("## 一、字段映射（目标字段 <- 来源列）")
    lines.append("")
    rows = []
    for rule in ruleset.columns:
        sources = result.column_mapping.get(rule.name) or []
        rows.append(
            [
                rule.name,
                "、".join(f"`{s}`" for s in sources) if sources else "(未匹配)",
                rule.dtype,
                "必填" if rule.required else "选填",
                rule.missing,
                rule.on_invalid,
                rule.outlier.describe() if rule.outlier else "-",
            ]
        )
    lines.append(_table(["目标字段", "来源列", "类型", "必填", "缺失策略", "非法值策略", "异常值策略"], rows))
    lines.append("")
    if result.unmapped_sources:
        lines.append(
            f"> 未映射到目标字段的来源列（不进入主表，仅保留在原始留档）："
            f"{'、'.join(f'`{s}`' for s in result.unmapped_sources)}"
        )
        lines.append("")

    lines.append("## 二、执行的处理规则")
    lines.append("")
    lines.append("1. **表头规范化**：全角转半角、去除不可见字符、折叠空白、补空列名、重复列名加序号后缀。")
    lines.append("2. **空行剔除**：整行全空的行不计入加工，但单独计数并在校验报告中核对。")
    lines.append(
        "3. **合并单元格填充**：合并区域以左上角锚点值填充被覆盖单元格，区域清单见上文。"
    )
    lines.append("4. **字段映射与重名列合并**：同一目标字段命中多个来源列时，取首个非空值并记录来源。")
    for offset, rule in enumerate(ruleset.columns):
        segments = [f"`{rule.name}` 按 `{rule.dtype}` 解析"]
        if rule.normalize:
            segments.append("规范化链 " + " -> ".join(f"`{n}`" for n in rule.normalize))
        if rule.formats:
            segments.append("日期格式 " + "、".join(f"`{f}`" for f in rule.formats))
        if rule.enum:
            mapping = "、".join(f"`{k}`->`{v}`" for k, v in rule.enum.items())
            segments.append("枚举映射 " + mapping)
        segments.append(f"缺失值策略 `{rule.missing}`")
        segments.append(f"非法值策略 `{rule.on_invalid}`")
        if rule.scale is not None:
            segments.append(f"数值精度 {rule.scale} 位小数")
        if rule.outlier:
            segments.append("异常值：" + rule.outlier.describe())
        lines.append(f"{5 + offset}. " + "；".join(segments) + "。")
    lines.append("")

    dedupe = stats["deduplication"]
    lines.append("## 三、去重")
    lines.append("")
    if dedupe.get("enabled"):
        lines.append(
            f"- 去重键：{' + '.join(f'`{k}`' for k in dedupe['keys'])}；保留策略：`{dedupe['keep']}`；"
            f"重复组 {dedupe['groups']} 组，剔除 {dedupe['duplicates_dropped']} 行，"
            f"去重键为空的行 {dedupe['rows_with_missing_key']} 行（标记后保留在主表）。"
        )
        lines.append(f"- 被剔除的重复行处置方式：`{dedupe['drop_disposition']}`，可在异常分表中按 `DUPLICATE_DROPPED` 检索。")
    else:
        lines.append("- 未启用去重。")
    lines.append("")

    lines.append("## 四、异常值检测")
    lines.append("")
    if stats["outlier_notes"]:
        rows = [
            [n["column"], n["method"], n["status"], f"{n['bounds']}", n["hits"], n["action"]]
            for n in stats["outlier_notes"]
        ]
        lines.append(_table(["字段", "方法", "状态", "判定区间", "命中数", "处置"], rows))
    else:
        lines.append("- 未配置异常值检测。")
    lines.append("")

    lines.append("## 五、未决事项与异常处置")
    lines.append("")
    counts = result.exception_counts()
    if counts:
        rows = [[code, count, _code_explain(code)] for code, count in counts.items()]
        lines.append(_table(["异常代码", "条数", "含义与处置"], rows))
        lines.append("")
        lines.append(
            "- `QUARANTINED`：整行移出主表，完整原始快照保留在异常分表的 `snapshot` 列。"
        )
        lines.append("- `FLAGGED`：行保留在主表，问题字段写入主表标记列，同时在异常分表登记。")
    else:
        lines.append("- 无未决事项。")
    lines.append("")

    lines.append("## 六、交付物")
    lines.append("")
    names = ruleset.output
    lines.append(
        _table(
            ["文件", "说明"],
            [
                [f"`{names.main_table}.xlsx` / `{names.main_table}.csv`", "清洗后主表"],
                [f"`{names.exception_table}.xlsx` / `{names.exception_table}.csv`", "异常与未决事项分表"],
                [f"`{names.archive_table}.xlsx` / `{names.archive_table}.csv`", "原始数据只读留档"],
                ["`change_log.csv`", "逐格变更审计流水"],
                ["`PROCESSING_NOTE.md`", "本文件：处理说明"],
                ["`VERIFICATION_REPORT.md`", "校验报告"],
            ],
        )
    )
    lines.append("")
    lines.append("## 七、复现命令")
    lines.append("")
    lines.append("```bash")
    lines.append(command or "python -m cleankit --input <输入文件> --config <规则文件> --outdir <输出目录>")
    lines.append("```")
    lines.append("")
    return "\n".join(lines)


def render_verification_report(raw: RawTable, result: CleanResult, report: VerificationReport) -> str:
    stats = result.stats
    lines: List[str] = []
    lines.append("# 校验报告（Verification Report）")
    lines.append("")
    verdict = "PASS" if report.passed else "FAIL"
    counts = report.counts()
    lines.append(f"- **结论：{verdict}**（共 {counts['total']} 项检查，通过 {counts['passed']} 项，未通过 {counts['failed']} 项）")
    lines.append(f"- 生成时间：{report.generated_at}")
    lines.append(f"- 输入文件：`{stats['source_file']}`（工作表 `{stats['sheet']}`）")
    lines.append("- 判定口径：级别为 `BLOCKER` 的检查项全部通过才判定 PASS；"
                 "`WARNING` 仅提示人工关注，不影响结论。")
    lines.append("")

    lines.append("## 一、检查项明细")
    lines.append("")
    rows = [[c.name, c.status, c.severity, c.detail] for c in report.checks]
    lines.append(_table(["检查项", "结果", "级别", "说明"], rows))
    lines.append("")

    lines.append("## 二、行数守恒核对")
    lines.append("")
    lines.append("```")
    lines.append(
        f"扫描数据行          {stats['rows_scanned']}\n"
        f"- 全空行剔除        {stats['blank_rows_removed']}\n"
        f"= 摄入行数          {stats['ingested_rows']}\n"
        f"= 主表行数          {stats['main_rows']}\n"
        f"+ 隔离行数          {stats['quarantined_rows']}"
    )
    lines.append("```")
    lines.append("")

    lines.append("## 三、字段填充率")
    lines.append("")
    rows = []
    for name, stat in stats["per_column"].items():
        evaluated = stat["evaluated"] or 1
        rows.append(
            [
                name,
                stat["evaluated"],
                stat["missing"],
                stat["invalid"],
                stat["changed"],
                f"{(evaluated - stat['missing']) / evaluated:.2%}",
            ]
        )
    lines.append(_table(["字段", "评估行数", "缺失", "非法", "变更", "填充率"], rows))
    lines.append("")

    lines.append("## 四、异常清单统计")
    lines.append("")
    counts_map = result.exception_counts()
    if counts_map:
        lines.append(_table(["异常代码", "条数"], [[code, count] for code, count in counts_map.items()]))
    else:
        lines.append("- 无异常记录。")
    lines.append("")

    lines.append("## 五、抽样交叉核对")
    lines.append("")
    sample_check = next((c for c in report.checks if c.name == "抽样比对"), None)
    if sample_check:
        metrics = sample_check.metrics
        lines.append(
            f"- 随机抽样 {metrics.get('sampled_rows', 0)} 行（随机种子 seed={metrics.get('seed')}），"
            f"逐格比对 {metrics.get('compared_cells', 0)} 个单元格与原始留档，"
            f"差异 {metrics.get('mismatches', 0)} 处。"
        )
    lines.append("- 比对方式：主表每个单元格记录的原始值，必须与原始留档中同工作表、同单元格坐标的取值一致。")
    lines.append("")

    lines.append("## 六、已知限制")
    lines.append("")
    lines.append("- 异常值检测为统计方法（IQR / Z-score / 固定区间），结论供人工复核，不替代业务判断。")
    lines.append("- 日期解析按配置格式顺序匹配，`日/月/年` 与 `月/日/年` 存在歧义时以配置顺序为准。")
    lines.append("- 原始留档保存的是摄入层快照（已展开合并单元格），未保留单元格样式与公式。")
    lines.append("")
    return "\n".join(lines)


def _code_explain(code: str) -> str:
    return {
        "REQUIRED_MISSING": "必填字段为空，整行移入异常表待补",
        "MISSING_DROPPED": "字段为空且配置为 drop，整行移入异常表",
        "MISSING_VALUE": "字段为空且未允许填充，保留主表并标记",
        "INVALID_VALUE": "取值无法按目标类型解析，按配置隔离或标记",
        "OUTLIER": "数值超出统计区间，按配置隔离或标记",
        "DUPLICATE_DROPPED": "与保留行重复，整行移入异常表",
    }.get(code, "未决事项")
