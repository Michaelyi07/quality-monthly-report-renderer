"""交付前自检测试：不仅校验通过路径，也逐项验证失败能被检出。"""

from __future__ import annotations

from decimal import Decimal

import pytest

from cleankit.model import Change, ExceptionItem
from cleankit.verify import BLOCKER, verify
from helpers import build

CONFIG = {
    "version": 1,
    "columns": [
        {"name": "id", "source": ["编号"], "type": "text", "required": True, "missing": "drop"},
        {"name": "phone", "source": ["手机号"], "type": "phone", "missing": "flag", "on_invalid": "flag"},
        {"name": "amount", "source": ["金额"], "type": "number", "scale": 2, "missing": "flag",
         "on_invalid": "quarantine"},
        {"name": "date", "source": ["日期"], "type": "date", "missing": "flag", "on_invalid": "quarantine"},
    ],
    "dedupe": {"enabled": True, "keys": ["id"], "keep": "last"},
}

ROWS = [
    ["A1", "13800138000", "￥1,299.00", "2026-03-01"],
    ["A2", "１３８００１３８００１", "12.5", "2026/03/02"],
    ["A3", "1380013800", "30", "2026年3月3日"],   # 手机号非法 -> 标记
    ["A1", "13800138009", "99.99", "2026-03-05"],  # 与 A1 重复 -> 保留后者
    ["A4", "13800138003", "坏值", "2026-03-06"],   # 金额非法 -> 隔离
    ["A5", "13800138004", "20", "待确认"],         # 日期非法 -> 隔离
    ["", "13800138005", "11", "2026-03-07"],       # 单号缺失 -> 隔离
]


@pytest.fixture
def pipeline(tmp_path):
    raw, result, ruleset = build(
        tmp_path, ["编号", "手机号", "金额", "日期"], ROWS, CONFIG
    )
    return raw, result, ruleset


def _find(report, name):
    return next(check for check in report.checks if check.name == name)


def test_all_blockers_pass(pipeline):
    raw, result, _ = pipeline
    report = verify(raw, result)
    assert report.passed is True
    assert report.failed == []
    assert len([c for c in report.checks if c.severity == BLOCKER]) == 8


def test_row_conservation_is_exact(pipeline):
    raw, result, _ = pipeline
    check = _find(verify(raw, result), "行数守恒")
    assert check.metrics["ingested_rows"] == (
        check.metrics["main_rows"] + check.metrics["quarantined_rows"]
    )


def test_row_conservation_detects_missing_row(pipeline):
    raw, result, _ = pipeline
    result.main_rows.pop()
    check = _find(verify(raw, result), "行数守恒")
    assert check.passed is False
    assert verify(raw, result).passed is False


def test_column_integrity_detects_extra_column(pipeline):
    raw, result, _ = pipeline
    result.main_rows[0].cells["多出来的列"] = result.main_rows[0].cells["id"]
    check = _find(verify(raw, result), "字段完整性")
    assert check.passed is False
    assert "多出来的列" in check.metrics["extra"]


def test_rule_coverage_detects_unevaluated_column(pipeline):
    raw, result, _ = pipeline
    result.stats["per_column"]["phone"]["evaluated"] -= 1
    check = _find(verify(raw, result), "规则覆盖率")
    assert check.passed is False
    assert check.metrics["uncovered"] == ["phone"]


def test_type_conformance_detects_bad_value(pipeline):
    raw, result, _ = pipeline
    cell = result.main_rows[0].cells["amount"]
    cell.value = "不是数字"
    cell.invalid = False
    check = _find(verify(raw, result), "类型符合性")
    assert check.passed is False
    assert check.metrics["violations"] == 1


def test_exception_integrity_detects_orphan(pipeline):
    raw, result, _ = pipeline
    result.exception_items.append(
        ExceptionItem(
            row_id="R99999", sheet="Sheet1", source_row_no=999, code="MISSING_VALUE",
            scope="FIELD", column="id", raw_value=None, current_value=None,
            message="孤儿条目", disposition="FLAGGED",
        )
    )
    check = _find(verify(raw, result), "异常清单完整性")
    assert check.passed is False
    assert check.metrics["orphans"] == ["R99999"]


def test_exception_integrity_detects_count_mismatch(pipeline):
    raw, result, _ = pipeline
    result.quarantined_rows.pop()
    check = _find(verify(raw, result), "异常清单完整性")
    assert check.passed is False


def test_dedupe_check_detects_leftover_duplicate(pipeline):
    raw, result, _ = pipeline
    duplicate = result.main_rows[0]
    result.main_rows.append(duplicate)
    check = _find(verify(raw, result), "去重有效性")
    assert check.passed is False
    assert check.metrics["duplicates"] >= 1


def test_sample_crosscheck_detects_tampered_raw_value(pipeline):
    raw, result, _ = pipeline
    result.main_rows[0].cells["amount"].raw = "被篡改"
    check = _find(verify(raw, result), "抽样比对")
    assert check.passed is False
    assert check.metrics["mismatches"] >= 1


def test_sample_crosscheck_detects_broken_change_chain(pipeline):
    raw, result, _ = pipeline
    cell = next(
        cell for row in result.main_rows for cell in row.cells.values() if cell.changes
    )
    cell.changes[-1] = Change(
        row_id=cell.row_id, column=cell.column, source_ref=cell.source_ref,
        rule="coerce:number", before=cell.changes[-1].before, after="与当前值不一致",
    )
    check = _find(verify(raw, result), "抽样比对")
    assert check.passed is False


def test_provenance_detects_change_without_rule(pipeline):
    raw, result, _ = pipeline
    cell = next(
        cell for row in result.main_rows for cell in row.cells.values() if cell.changes
    )
    cell.changes.append(
        Change(row_id=cell.row_id, column=cell.column, source_ref="", rule="",
               before=1, after=2)
    )
    check = _find(verify(raw, result), "溯源完整性")
    assert check.passed is False


def test_unmapped_source_produces_warning_but_keeps_pass(tmp_path):
    raw, result, _ = build(
        tmp_path,
        ["编号", "手机号", "金额", "日期", "无关列"],
        [row + ["x"] for row in ROWS],
        CONFIG,
    )
    report = verify(raw, result)
    check = _find(report, "来源列覆盖")
    assert check.passed is False
    assert check.severity == "WARNING"
    assert report.passed is True


def test_sampling_is_deterministic(pipeline):
    raw, result, _ = pipeline
    first = verify(raw, result, sample_size=3, seed=7)
    second = verify(raw, result, sample_size=3, seed=7)
    assert first.checks == second.checks


def test_sample_size_is_clamped_to_population(pipeline):
    raw, result, _ = pipeline
    report = verify(raw, result, sample_size=999)
    assert _find(report, "抽样比对").metrics["sampled_rows"] == len(result.main_rows)


def test_empty_main_table_is_handled(tmp_path):
    raw, result, _ = build(
        tmp_path,
        ["编号", "手机号", "金额", "日期"],
        [["", "13800138000", "1", "2026-03-01"]],
        CONFIG,
    )
    report = verify(raw, result)
    assert result.main_rows == []
    assert report.passed is True


def test_amount_rounding_and_phone_normalization_survive_verification(pipeline):
    raw, result, _ = pipeline
    amounts = {row.value("id"): row.value("amount") for row in result.main_rows}
    assert amounts["A1"] == Decimal("99.99")  # 去重保留最后一次导出
    phones = {row.value("id"): row.value("phone") for row in result.main_rows}
    assert phones["A2"] == "13800138001"
