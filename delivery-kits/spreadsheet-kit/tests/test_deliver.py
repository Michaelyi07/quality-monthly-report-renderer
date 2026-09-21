"""交付层测试：四件套是否齐备、内容是否与校验结论一致。"""

from __future__ import annotations

import csv
import datetime as dt
import json
from pathlib import Path

import pytest
from openpyxl import load_workbook

from cleankit.deliver import deliver
from cleankit.verify import verify
from helpers import build

CONFIG = {
    "version": 1,
    "columns": [
        {"name": "id", "source": ["编号"], "type": "text", "required": True, "missing": "drop"},
        {"name": "phone", "source": ["手机号"], "type": "phone", "missing": "flag", "on_invalid": "flag"},
        {"name": "amount", "source": ["金额"], "type": "number", "scale": 2, "missing": "flag",
         "on_invalid": "quarantine"},
        {"name": "order_date", "source": ["日期"], "type": "date", "missing": "flag",
         "on_invalid": "quarantine"},
    ],
    "dedupe": {"enabled": True, "keys": ["id"], "keep": "last"},
    "output": {
        "main_table": "cleaned_orders",
        "exception_table": "exceptions",
        "archive_table": "raw_archive",
    },
}

ROWS = [
    ["A1", "13800138000", "￥1,299.00", "2026-03-01"],
    ["A2", "１３８００１３８００１", "12.5", "2026/03/02"],
    ["A3", "1380013800", "30", "2026年3月3日"],
    ["A1", "13800138009", "99.99", "2026-03-05"],
    ["A4", "13800138003", "坏值", "2026-03-06"],
    ["A5", "13800138004", "20", "待确认"],
    ["", "13800138005", "11", "2026-03-07"],
]


@pytest.fixture
def delivered(tmp_path):
    raw, result, ruleset = build(tmp_path, ["编号", "手机号", "金额", "日期"], ROWS, CONFIG)
    report = verify(raw, result, sample_size=10, seed=11)
    manifest = deliver(raw, result, report, tmp_path / "out", command="python -m cleankit ...")
    return raw, result, report, manifest, tmp_path / "out"


def _read_csv(path: Path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.reader(handle))


def _read_xlsx(path: Path, sheet: str | None = None):
    workbook = load_workbook(path, data_only=True)
    worksheet = workbook[sheet] if sheet else workbook.worksheets[0]
    rows = [[cell.value for cell in row] for row in worksheet.iter_rows()]
    workbook.close()
    return rows


def test_all_deliverables_exist(delivered):
    _, _, _, _, outdir = delivered
    expected = [
        "cleaned_orders.xlsx",
        "cleaned_orders.csv",
        "exceptions.xlsx",
        "exceptions.csv",
        "raw_archive.xlsx",
        "raw_archive.csv",
        "change_log.csv",
        "PROCESSING_NOTE.md",
        "VERIFICATION_REPORT.md",
        "delivery_manifest.json",
    ]
    for name in expected:
        assert (outdir / name).exists(), f"缺少交付物 {name}"
    manifest = json.loads((outdir / "delivery_manifest.json").read_text(encoding="utf-8"))
    # 清单自身不列入 files，避免自引用导致的字节数失真
    assert [entry["path"] for entry in manifest["files"]] == expected[:-1]
    assert all((outdir / name).stat().st_size > 0 for name in expected)


def test_main_table_structure(delivered):
    _, result, _, _, outdir = delivered
    rows = _read_xlsx(outdir / "cleaned_orders.xlsx")
    assert rows[0] == ["row_id", "source_sheet", "source_row", "data_flags",
                       "id", "phone", "amount", "order_date"]
    assert len(rows) - 1 == len(result.main_rows)
    csv_rows = _read_csv(outdir / "cleaned_orders.csv")
    assert len(csv_rows) == len(rows)
    assert csv_rows[0] == rows[0]


def test_main_table_values_are_cleaned(delivered):
    _, result, _, _, outdir = delivered
    rows = _read_csv(outdir / "cleaned_orders.csv")
    header = rows[0]
    by_id = {row[header.index("id")]: row for row in rows[1:]}
    assert by_id["A1"][header.index("phone")] == "13800138009"
    assert by_id["A1"][header.index("amount")] == "99.99"
    assert by_id["A2"][header.index("phone")] == "13800138001"
    assert by_id["A2"][header.index("order_date")] == "2026-03-02"
    assert by_id["A2"][header.index("source_row")] == "3"


def test_main_table_flags_unresolved_fields(delivered):
    _, _, _, _, outdir = delivered
    rows = _read_csv(outdir / "cleaned_orders.csv")
    header = rows[0]
    flagged = [row for row in rows[1:] if row[header.index("data_flags")]]
    assert flagged, "存在未决字段时主表应带标记"
    assert any("phone:INVALID_VALUE" in row[header.index("data_flags")] for row in flagged)


def test_archive_keeps_original_values(delivered):
    raw, _, _, _, outdir = delivered
    rows = _read_csv(outdir / "raw_archive.csv")
    assert rows[0] == ["source_sheet", "source_row", "编号", "手机号", "金额", "日期"]
    assert len(rows) - 1 == len(raw.sheet.rows)
    first = rows[1]
    assert first[2:] == ["A1", "13800138000", "￥1,299.00", "2026-03-01"]
    assert "￥" in rows[1][4], "留档必须保留未经清洗的原始字符串"


def test_archive_sheet_is_protected(delivered):
    _, _, _, _, outdir = delivered
    workbook = load_workbook(outdir / "raw_archive.xlsx")
    assert workbook.worksheets[0].protection.sheet is True
    workbook.close()


def test_exception_table_lists_quarantined_rows(delivered):
    _, result, _, _, outdir = delivered
    rows = _read_csv(outdir / "exceptions.csv")
    header = rows[0]
    assert rows[0][:4] == ["row_id", "source_sheet", "source_row", "code"]
    quarantined = [row for row in rows[1:] if row[header.index("disposition")] == "QUARANTINED"]
    assert len(quarantined) == len(result.quarantined_rows)
    assert all(row[header.index("snapshot")] for row in quarantined)
    codes = {row[header.index("code")] for row in rows[1:]}
    assert {"REQUIRED_MISSING", "INVALID_VALUE", "DUPLICATE_DROPPED"} & codes


def test_change_log_records_every_change(delivered):
    _, result, _, _, outdir = delivered
    rows = _read_csv(outdir / "change_log.csv")
    assert rows[0] == ["row_id", "source_ref", "column", "rule", "before", "after", "note"]
    assert len(rows) - 1 == len(result.changes)
    rules = {row[3] for row in rows[1:]}
    assert "coerce:number" in rules
    assert all(row[1] for row in rows[1:]), "每条变更都必须带来源单元格坐标"


def test_processing_note_sections(delivered):
    _, _, _, _, outdir = delivered
    text = (outdir / "PROCESSING_NOTE.md").read_text(encoding="utf-8")
    for section in ["# 处理说明", "## 一、字段映射", "## 二、执行的处理规则",
                    "## 三、去重", "## 五、未决事项与异常处置", "## 六、交付物", "## 七、复现命令"]:
        assert section in text, f"处理说明缺少章节：{section}"
    assert "python -m cleankit" in text


def test_verification_report_sections(delivered):
    _, _, report, _, outdir = delivered
    text = (outdir / "VERIFICATION_REPORT.md").read_text(encoding="utf-8")
    for section in ["# 校验报告", "结论：PASS", "## 一、检查项明细", "## 二、行数守恒核对",
                    "## 三、字段填充率", "## 五、抽样交叉核对"]:
        assert section in text, f"校验报告缺少章节：{section}"
    for check in report.checks:
        assert check.name in text


def test_manifest_carries_stats_and_verdict(delivered):
    _, result, report, manifest, _ = delivered
    data = manifest.as_dict()
    assert data["verification"]["passed"] == report.passed is True
    assert data["stats"]["main_rows"] == len(result.main_rows)
    assert data["stats"]["quarantined_rows"] == len(result.quarantined_rows)
    assert data["outdir"].endswith("out")


def test_dates_and_decimals_are_serialized_consistently(delivered):
    _, _, _, _, outdir = delivered
    rows = _read_xlsx(outdir / "cleaned_orders.xlsx")
    header = rows[0]
    date_index = header.index("order_date")
    amount_index = header.index("amount")
    id_index = header.index("id")
    row_a1 = next(row for row in rows[1:] if row[id_index] == "A1")
    assert isinstance(row_a1[date_index], (dt.date, dt.datetime))
    assert isinstance(row_a1[amount_index], float)
    csv_row_a1 = next(
        row for row in _read_csv(outdir / "cleaned_orders.csv")[1:] if row[id_index] == "A1"
    )
    assert csv_row_a1[date_index] == "2026-03-05"
    assert csv_row_a1[amount_index] == "99.99"


def test_delivery_is_idempotent(delivered):
    raw, result, report, _, outdir = delivered
    first = (outdir / "cleaned_orders.csv").read_bytes()
    deliver(raw, result, report, outdir)
    assert (outdir / "cleaned_orders.csv").read_bytes() == first


def test_trace_columns_can_be_disabled(delivered, tmp_path):
    raw, result, report, _, _ = delivered
    result.ruleset.output.include_trace_columns = False
    deliver(raw, result, report, tmp_path / "out2")
    rows = _read_csv(tmp_path / "out2" / "cleaned_orders.csv")
    assert rows[0] == ["id", "phone", "amount", "order_date"]
