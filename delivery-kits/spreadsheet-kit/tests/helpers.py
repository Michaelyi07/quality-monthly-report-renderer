"""测试辅助工具：构造脏数据文件、写规则配置、跑流水线。"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Dict, Sequence

import yaml
from openpyxl import Workbook

from cleankit import load_rules, load_table, apply_rules


def write_xlsx(
    path,
    headers: Sequence[Any],
    rows: Sequence[Sequence[Any]],
    *,
    sheet: str = "Sheet1",
    merges: Sequence[str] = (),
    extra_sheets: Dict[str, Sequence[Sequence[Any]]] | None = None,
) -> Path:
    path = Path(path)
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = sheet
    worksheet.append(list(headers))
    for row in rows:
        worksheet.append(list(row))
    for merge in merges:
        worksheet.merge_cells(str(merge))
    for name, content in (extra_sheets or {}).items():
        extra = workbook.create_sheet(name)
        for row in content:
            extra.append(list(row))
    workbook.save(str(path))
    return path


def write_csv(
    path,
    headers: Sequence[Any],
    rows: Sequence[Sequence[Any]],
    *,
    encoding: str = "utf-8",
    delimiter: str = ",",
) -> Path:
    path = Path(path)
    with path.open("w", encoding=encoding, newline="") as handle:
        writer = csv.writer(handle, delimiter=delimiter)
        writer.writerow(list(headers))
        for row in rows:
            writer.writerow(list(row))
    return path


def write_config(path, data: Dict[str, Any]) -> Path:
    path = Path(path)
    if path.suffix.lower() == ".json":
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        path.write_text(
            yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8"
        )
    return path


def build(
    tmp_path: Path,
    headers: Sequence[Any],
    rows: Sequence[Sequence[Any]],
    config: Dict[str, Any],
    *,
    config_name: str = "rules.yaml",
    input_name: str = "input.xlsx",
    sheet: str | None = None,
    **xlsx_kwargs,
):
    """写入输入与配置，执行 摄入 -> 清洗，返回 (raw, result, ruleset)。"""
    input_path = write_xlsx(tmp_path / input_name, headers, rows, **xlsx_kwargs)
    config_path = write_config(tmp_path / config_name, config)
    ruleset = load_rules(config_path)
    raw = load_table(input_path, sheet=sheet or ruleset.sheet, header_row=ruleset.header_row)
    result = apply_rules(raw, ruleset)
    return raw, result, ruleset


def value_column_config(**overrides) -> Dict[str, Any]:
    """两列配置：恒非空的 ``id`` 列 + 被测的 ``value`` 列。

    单列且取值为空的行会被摄入层判定为整行全空而剔除，
    因此测试缺失值策略时必须另设一列保证该行有效。
    """
    column: Dict[str, Any] = {
        "name": "value",
        "source": ["值"],
        "type": "text",
        "missing": "flag",
        "on_invalid": "flag",
    }
    column.update(overrides)
    return {
        "version": 1,
        "columns": [
            {"name": "id", "source": ["编号"], "type": "text", "missing": "flag"},
            column,
        ],
    }


def single_column_config(**overrides) -> Dict[str, Any]:
    """生成仅含一个字段的规则配置，便于针对单条规则做断言。"""
    column: Dict[str, Any] = {
        "name": "value",
        "source": ["值"],
        "type": "text",
        "missing": "flag",
        "on_invalid": "flag",
    }
    column.update(overrides)
    return {"version": 1, "columns": [column]}
