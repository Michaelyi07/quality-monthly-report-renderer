"""cleankit.rules -- 配置驱动的清洗规则引擎。

执行顺序（顺序本身也会写进处理说明，便于甲方复核）：

1. 字段映射：目标字段 ← 来源列（别名比对 + 重名列合并）
2. 取值规范化：按配置的 normalize 链执行字符串级清洗
3. 类型强制：text / int / number / date / phone / email / enum / bool
4. 缺失值处置：fill（填充）/ drop（整行隔离）/ flag（保留并标记）
5. 非法值处置：flag / quarantine / keep
6. 异常值检测：iqr / zscore / range，命中后按 action 处置
7. 去重：按去重键分组，按 keep 策略保留一条，其余按 drop_disposition 处置

任何从主表移除的行都会进入异常表，因此恒有：
    摄入行数 = 主表行数 + 隔离行数
"""

from __future__ import annotations

import statistics
from decimal import Decimal
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .config import RuleSet, ColumnRule
from .ingest import canonical_key
from .model import (
    Cell,
    Change,
    CleanResult,
    ExceptionItem,
    RawRow,
    RawTable,
    Row,
    is_blank,
    plain,
)
from .normalizers import (
    DEFAULT_DATE_FORMATS,
    DEFAULT_PHONE_PATTERN,
    NormalizationError,
    apply_normalizers,
    matches_pattern,
    normalize_email,
    normalize_phone,
    to_bool,
    to_date,
    to_datetime,
    to_enum,
    to_int,
    to_number,
    to_text,
)


class RuleEngineError(RuntimeError):
    """规则执行过程中出现不可恢复的错误。"""


def apply_rules(raw: RawTable, ruleset: RuleSet) -> CleanResult:
    """对摄入结果执行全部规则，返回加工结果。"""
    sheet = raw.sheet
    column_mapping, unmapped = map_columns(sheet.headers, ruleset.columns)

    rows: List[Row] = []
    snapshots: Dict[str, RawRow] = {}
    field_exceptions: List[ExceptionItem] = []
    changes: List[Change] = []
    per_column: Dict[str, Dict[str, int]] = {
        col.name: {"evaluated": 0, "filled": 0, "missing": 0, "invalid": 0, "changed": 0}
        for col in ruleset.columns
    }

    for index, raw_row in enumerate(sheet.rows, start=1):
        row_id = f"R{index:05d}"
        row = Row(row_id=row_id, sheet=raw_row.sheet, source_row_no=raw_row.row_no)
        snapshots[row_id] = raw_row
        for rule in ruleset.columns:
            cell = _build_cell(row, raw_row, rule, column_mapping)
            row.cells[rule.name] = cell
            per_column[rule.name]["evaluated"] += 1
            _process_cell(row, cell, rule, field_exceptions, per_column)
        rows.append(row)

    outlier_notes = _apply_outliers(rows, ruleset)
    duplicate_notes = _apply_dedupe(rows, ruleset)

    quarantined_items: List[ExceptionItem] = []
    main_rows: List[Row] = []
    quarantined_rows: List[Row] = []
    for row in rows:
        if row.block_reasons:
            row.status = "quarantined"
            code, column, message = row.block_reasons[0]
            extra = ""
            if len(row.block_reasons) > 1:
                extra = "；其余命中：" + "、".join(
                    f"{col or '-'}:{msg}" for _, col, msg in row.block_reasons[1:]
                )
            quarantined_items.append(
                ExceptionItem(
                    row_id=row.row_id,
                    sheet=row.sheet,
                    source_row_no=row.source_row_no,
                    code=code,
                    scope="ROW",
                    column=column,
                    raw_value=_primary_raw(row, column),
                    current_value=None,
                    message=message + extra,
                    disposition="QUARANTINED",
                    snapshot=snapshots[row.row_id].values,
                )
            )
            quarantined_rows.append(row)
        else:
            main_rows.append(row)

    for row in rows:
        for cell in row.cells.values():
            changes.extend(cell.changes)
            if cell.changes:
                per_column[cell.column]["changed"] += 1

    stats: Dict[str, Any] = {
        "source_file": raw.source_path,
        "source_encoding": raw.encoding,
        "sheet": sheet.name,
        "sheets_available": list(raw.sheets.keys()),
        "rows_scanned": sheet.rows_scanned,
        "blank_rows_removed": sheet.blank_rows_removed,
        "ingested_rows": len(rows),
        "main_rows": len(main_rows),
        "quarantined_rows": len(quarantined_rows),
        "field_exceptions": len(field_exceptions),
        "changed_cells": len(changes),
        "merged_ranges": list(sheet.merged_ranges),
        "per_column": per_column,
        "outlier_notes": outlier_notes,
        "deduplication": duplicate_notes,
        "column_mapping": {name: list(headers) for name, headers in column_mapping.items()},
        "unmapped_sources": unmapped,
    }

    return CleanResult(
        columns=ruleset.column_names(),
        main_rows=main_rows,
        quarantined_rows=quarantined_rows,
        exception_items=quarantined_items + field_exceptions,
        changes=changes,
        column_mapping={name: list(headers) for name, headers in column_mapping.items()},
        unmapped_sources=unmapped,
        stats=stats,
        ruleset=ruleset,
    )


# --------------------------------------------------------------------------------------
# 字段映射
# --------------------------------------------------------------------------------------



def _block(row: Row, code: str, column: Optional[str], message: str) -> None:
    """登记整行隔离原因；一旦命中，该行立即不再参与后续异常处理与去重。"""
    row.block_reasons.append((code, column, message))
    row.status = "quarantined"


def header_match_keys(header: str) -> set:
    """来源列的匹配键集合。

    除列名本身外，还包含去掉重复列序号后缀（``__2``、``__3`` ...）后的基名，
    这样导出文件中重名的列（如两个「金额」）会被同一个目标字段合并吸收。
    """
    keys = {canonical_key(header)}
    base, separator, suffix = header.rpartition("__")
    if separator and suffix.isdigit() and base:
        keys.add(canonical_key(base))
    return keys


def map_columns(headers: Sequence[str], columns: Sequence[ColumnRule]) -> Tuple[Dict[str, List[str]], List[str]]:
    """把来源列名映射到目标字段；未匹配的来源列单独列出，避免静默丢列。"""
    mapping: Dict[str, List[str]] = {}
    consumed: set[str] = set()
    for rule in columns:
        matched: List[str] = []
        for alias in rule.aliases:
            key = canonical_key(alias)
            for header in headers:
                if header in consumed:
                    continue
                if key in header_match_keys(header) and header not in matched:
                    matched.append(header)
        mapping[rule.name] = matched
        consumed.update(matched)
    unmapped = [header for header in headers if header not in consumed]
    return mapping, unmapped


def _build_cell(row: Row, raw_row: RawRow, rule: ColumnRule, mapping: Dict[str, List[str]]) -> Cell:
    """定位来源列并构建单元格；同一目标字段匹配到多列时取首个非空值。"""
    candidates = mapping.get(rule.name) or []
    if not candidates:
        return Cell(column=rule.name, row_id=row.row_id, source_ref=f"{raw_row.sheet}!R{raw_row.row_no}")

    chosen_index = 0
    chosen_value = raw_row.values.get(candidates[0])
    for index in range(1, len(candidates)):
        if is_blank(chosen_value):
            chosen_index = index
            chosen_value = raw_row.values.get(candidates[index])
        else:
            break
    header = candidates[chosen_index]
    cell = Cell(
        column=rule.name,
        row_id=row.row_id,
        source_ref=raw_row.source_ref(header),
        raw=chosen_value,
        value=chosen_value,
    )
    if chosen_index > 0:
        cell.changes.append(
            Change(
                row_id=row.row_id,
                column=rule.name,
                source_ref=cell.source_ref,
                rule="column-merge",
                before=None,
                after=chosen_value,
                note=f"目标字段匹配到多个来源列，已取首个非空列 '{header}'",
            )
        )
    return cell


# --------------------------------------------------------------------------------------
# 单元格级处理
# --------------------------------------------------------------------------------------


def _process_cell(
    row: Row,
    cell: Cell,
    rule: ColumnRule,
    field_exceptions: List[ExceptionItem],
    per_column: Dict[str, Dict[str, int]],
) -> None:
    if is_blank(cell.value):
        per_column[rule.name]["missing"] += 1
        if rule.missing == "fill":
            cell.set_value(rule.fill_value, "missing:fill", f"按配置填充默认值 {rule.fill_value!r}")
            per_column[rule.name]["filled"] += 1
            return
        if rule.missing == "drop":
            code = "REQUIRED_MISSING" if rule.required else "MISSING_DROPPED"
            _block(row, code, rule.name, f"字段 '{rule.name}' 为空，按配置整行隔离")
            return
        item = ExceptionItem(
            row_id=row.row_id,
            sheet=row.sheet,
            source_row_no=row.source_row_no,
            code="MISSING_VALUE",
            scope="FIELD",
            column=rule.name,
            raw_value=cell.raw,
            current_value=None,
            message=f"字段 '{rule.name}' 为空且配置未允许填充，保留在主表并标记待补",
            disposition="FLAGGED",
        )
        field_exceptions.append(item)
        row.flags.append(f"{rule.name}:MISSING_VALUE")
        return

    try:
        normalized = apply_normalizers(cell.value, rule.normalize)
        if normalized != cell.value:
            cell.set_value(normalized, "normalize", "按配置的 normalize 链规范化")
        coerced = _coerce(normalized, rule)
        if not matches_pattern(coerced, rule.pattern) and rule.dtype == "text":
            raise NormalizationError(f"取值不匹配配置的正则：{coerced!r}")
        cell.set_value(coerced, f"coerce:{rule.dtype}", f"按类型 {rule.dtype} 强制转换")
    except NormalizationError as exc:
        per_column[rule.name]["invalid"] += 1
        cell.invalid = True
        if rule.on_invalid == "quarantine":
            _block(row, "INVALID_VALUE", rule.name, f"字段 '{rule.name}' 解析失败：{exc}")
        elif rule.on_invalid == "flag":
            field_exceptions.append(
                ExceptionItem(
                    row_id=row.row_id,
                    sheet=row.sheet,
                    source_row_no=row.source_row_no,
                    code="INVALID_VALUE",
                    scope="FIELD",
                    column=rule.name,
                    raw_value=cell.raw,
                    current_value=cell.value,
                    message=f"字段 '{rule.name}' 解析失败：{exc}（保留原值并标记）",
                    disposition="FLAGGED",
                )
            )
            row.flags.append(f"{rule.name}:INVALID_VALUE")
        # on_invalid == "keep"：保留原始取值，不做标记


def _coerce(value: Any, rule: ColumnRule) -> Any:
    if rule.dtype == "text":
        return to_text(value)
    if rule.dtype == "int":
        return to_int(value)
    if rule.dtype == "number":
        return to_number(value, rule.scale)
    if rule.dtype == "date":
        return to_date(value, rule.formats or DEFAULT_DATE_FORMATS)
    if rule.dtype == "datetime":
        return to_datetime(value, rule.formats or DEFAULT_DATE_FORMATS)
    if rule.dtype == "phone":
        return normalize_phone(value, rule.pattern or DEFAULT_PHONE_PATTERN)
    if rule.dtype == "email":
        return normalize_email(value)
    if rule.dtype == "bool":
        return to_bool(value)
    if rule.dtype == "enum":
        return to_enum(value, rule.enum)
    raise RuleEngineError(f"未实现的类型 '{rule.dtype}'")


def _primary_raw(row: Row, column: Optional[str]) -> Any:
    if column and column in row.cells:
        return row.cells[column].raw
    for cell in row.cells.values():
        if not is_blank(cell.raw):
            return cell.raw
    return None


# --------------------------------------------------------------------------------------
# 异常值检测
# --------------------------------------------------------------------------------------


def _apply_outliers(rows: List[Row], ruleset: RuleSet) -> List[Dict[str, Any]]:
    """对配置了 outlier 的数值字段做异常检测（仅统计尚未被隔离的行）。"""
    notes: List[Dict[str, Any]] = []
    for rule in ruleset.columns:
        if rule.outlier is None:
            continue
        spec = rule.outlier
        candidates = [
            (row, float(row.cells[rule.name].value))
            for row in rows
            if row.status == "clean"
            and not row.cells[rule.name].invalid
            and isinstance(row.cells[rule.name].value, (int, float, Decimal))
        ]
        note: Dict[str, Any] = {
            "column": rule.name,
            "method": spec.method,
            "action": spec.action,
            "sample_size": len(candidates),
            "status": "applied",
            "bounds": None,
            "hits": 0,
        }
        if len(candidates) < 4:
            note["status"] = "skipped(样本量不足 4)"
            notes.append(note)
            continue

        values = [value for _, value in candidates]
        lower, upper = _outlier_bounds(values, spec)
        note["bounds"] = [round(lower, 4), round(upper, 4)]
        for row, value in candidates:
            if value < lower or value > upper:
                note["hits"] += 1
                message = (
                    f"字段 '{rule.name}' 取值 {value:.2f} 超出统计区间 "
                    f"[{lower:.2f}, {upper:.2f}]（{spec.method} 法）"
                )
                if spec.action == "quarantine":
                    _block(row, "OUTLIER", rule.name, message)
                else:
                    row.flags.append(f"{rule.name}:OUTLIER")
        notes.append(note)
    return notes


def _outlier_bounds(values: List[float], spec) -> Tuple[float, float]:
    if spec.method == "range":
        lower = float(spec.min) if spec.min is not None else min(values)
        upper = float(spec.max) if spec.max is not None else max(values)
        return lower, upper
    if spec.method == "zscore":
        mean = statistics.fmean(values)
        stdev = statistics.pstdev(values)
        if stdev == 0:
            return mean, mean
        return mean - spec.factor * stdev, mean + spec.factor * stdev
    quantiles = statistics.quantiles(values, n=4, method="inclusive")
    q1, q3 = quantiles[0], quantiles[2]
    iqr = q3 - q1
    return q1 - spec.factor * iqr, q3 + spec.factor * iqr


# --------------------------------------------------------------------------------------
# 去重
# --------------------------------------------------------------------------------------


def _apply_dedupe(rows: List[Row], ruleset: RuleSet) -> Dict[str, Any]:
    dedupe = ruleset.dedupe
    summary: Dict[str, Any] = {
        "enabled": dedupe.enabled,
        "keys": list(dedupe.keys),
        "keep": dedupe.keep,
        "groups": 0,
        "duplicates_dropped": 0,
        "rows_with_missing_key": 0,
        "drop_disposition": dedupe.drop_disposition,
    }
    if not dedupe.enabled or not dedupe.keys:
        return summary

    groups: Dict[Tuple[str, ...], List[Row]] = {}
    for row in rows:
        if row.status != "clean":
            continue
        key_parts: List[str] = []
        missing_key = False
        for name in dedupe.keys:
            value = row.value(name)
            if is_blank(value):
                missing_key = True
                key_parts.append("")
            else:
                key_parts.append(str(plain(value)).strip())
        if missing_key:
            summary["rows_with_missing_key"] += 1
            row.flags.append("dedupe:KEY_MISSING")
            continue
        groups.setdefault(tuple(key_parts), []).append(row)

    for key, group in groups.items():
        if len(group) == 1:
            continue
        summary["groups"] += 1
        keeper = _select_keeper(group, dedupe.keep)
        for row in group:
            if row is keeper:
                continue
            summary["duplicates_dropped"] += 1
            message = (
                f"去重键 {'/'.join(dedupe.keys)}={'/'.join(key)} 与 {keeper.row_id} 重复，"
                f"按 keep={dedupe.keep} 策略保留 {keeper.row_id}"
            )
            if dedupe.drop_disposition == "quarantine":
                _block(row, "DUPLICATE_DROPPED", None, message)
            else:
                row.flags.append("dedupe:DUPLICATE")
    return summary


def _select_keeper(group: List[Row], keep: str) -> Row:
    if keep == "first":
        return group[0]
    if keep == "last":
        return group[-1]
    mode, _, column = keep.partition(":")

    def sort_key(row: Row):
        value = row.value(column)
        empty = is_blank(value)
        numeric = isinstance(value, (int, float, Decimal))
        return (empty, -float(value) if (numeric and mode == "max") else 0, str(plain(value)))

    ordered = sorted(group, key=sort_key)
    return ordered[0]


# --------------------------------------------------------------------------------------
# 主表标记列
# --------------------------------------------------------------------------------------


def build_flags(row: Row, result_flags: Dict[str, List[str]]) -> str:
    """把行级标记拼成可读字符串，写入主表标记列。"""
    flags = list(row.flags) + result_flags.get(row.row_id, [])
    return "; ".join(dict.fromkeys(flags))
