"""规则引擎测试：各类策略、类型边界、去重、异常值、配置校验、可追溯性。"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

import pytest

from cleankit.config import ConfigError, load_rules
from cleankit.ingest import load_table
from cleankit.rules import map_columns
from helpers import build, single_column_config, value_column_config, write_config, write_xlsx

# --------------------------------------------------------------------------------------
# 缺失值策略
# --------------------------------------------------------------------------------------


def test_missing_fill_uses_configured_value(tmp_path):
    _, result, _ = build(
        tmp_path,
        ["编号", "值"],
        [["R1", "有值"], ["R2", None], ["R3", "   "]],
        value_column_config(type="text", missing="fill", fill_value="未知"),
    )
    assert len(result.main_rows) == 3
    assert result.main_rows[1].value("value") == "未知"
    assert result.main_rows[2].value("value") == "未知"
    assert result.exception_items == []


def test_missing_drop_quarantines_row(tmp_path):
    _, result, _ = build(
        tmp_path,
        ["编号", "值"],
        [["R1", "A"], ["R2", None]],
        value_column_config(type="text", required=True, missing="drop"),
    )
    assert len(result.main_rows) == 1
    assert len(result.quarantined_rows) == 1
    assert result.exception_items[0].code == "REQUIRED_MISSING"
    assert result.exception_items[0].disposition == "QUARANTINED"


def test_missing_drop_without_required_uses_own_code(tmp_path):
    _, result, _ = build(
        tmp_path,
        ["编号", "值"],
        [["R1", "A"], ["R2", ""]],
        value_column_config(type="text", missing="drop"),
    )
    assert result.exception_items[0].code == "MISSING_DROPPED"


def test_missing_flag_keeps_row_and_reports(tmp_path):
    _, result, _ = build(
        tmp_path, ["编号", "值"], [["R1", "A"], ["R2", None]], value_column_config(missing="flag")
    )
    assert len(result.main_rows) == 2
    item = result.exception_items[0]
    assert item.code == "MISSING_VALUE"
    assert item.disposition == "FLAGGED"
    assert "value:MISSING_VALUE" in result.main_rows[1].flags


# --------------------------------------------------------------------------------------
# 去重
# --------------------------------------------------------------------------------------


def _dedupe_config(keep: str) -> dict:
    return {
        "version": 1,
        "columns": [
            {"name": "id", "source": ["编号"], "type": "text", "required": True, "missing": "drop"},
            {"name": "amount", "source": ["金额"], "type": "number", "missing": "flag"},
        ],
        "dedupe": {"enabled": True, "keys": ["id"], "keep": keep},
    }


def test_dedupe_keep_last(tmp_path):
    _, result, _ = build(
        tmp_path,
        ["编号", "金额"],
        [["A1", 10], ["A1", 99], ["A2", 5]],
        _dedupe_config("last"),
    )
    assert [row.value("id") for row in result.main_rows] == ["A1", "A2"]
    assert result.main_rows[0].value("amount") == Decimal("99")
    dropped = [i for i in result.exception_items if i.code == "DUPLICATE_DROPPED"]
    assert len(dropped) == 1
    assert dropped[0].snapshot["编号"] == "A1"


def test_dedupe_keep_first(tmp_path):
    _, result, _ = build(
        tmp_path,
        ["编号", "金额"],
        [["A1", 10], ["A1", 99]],
        _dedupe_config("first"),
    )
    assert result.main_rows[0].value("amount") == Decimal("10")
    assert len(result.quarantined_rows) == 1


def test_dedupe_keep_max_by_column(tmp_path):
    _, result, _ = build(
        tmp_path,
        ["编号", "金额"],
        [["A1", 10], ["A1", 99], ["A1", 50]],
        _dedupe_config("max:amount"),
    )
    assert len(result.main_rows) == 1
    assert result.main_rows[0].value("amount") == Decimal("99")


def test_dedupe_missing_key_is_flagged_not_dropped(tmp_path):
    _, result, _ = build(
        tmp_path,
        ["编号", "金额"],
        [["", 10], ["", 20]],
        _dedupe_config("last"),
    )
    assert len(result.main_rows) == 0  # 编号为空按 missing=drop 隔离
    assert all(item.code == "REQUIRED_MISSING" for item in result.exception_items)


def test_dedupe_can_flag_instead_of_quarantine(tmp_path):
    config = _dedupe_config("last")
    config["dedupe"]["drop_disposition"] = "flag"
    _, result, _ = build(tmp_path, ["编号", "金额"], [["A1", 10], ["A1", 99]], config)
    assert len(result.main_rows) == 2
    assert any("dedupe:DUPLICATE" in row.flags for row in result.main_rows)


# --------------------------------------------------------------------------------------
# 类型与规范化
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw_value,expected",
    [
        ("１３８００１３８０００", "13800138000"),   # 全角数字
        ("138-0013-8000", "13800138000"),       # 分隔符
        ("+86 13800138000", "13800138000"),     # 国家码
        ("008613800138000", "13800138000"),     # 00 前缀国家码
    ],
)
def test_phone_is_normalized(tmp_path, raw_value, expected):
    _, result, _ = build(
        tmp_path, ["值"], [[raw_value]], single_column_config(type="phone")
    )
    assert result.main_rows[0].value("value") == expected


@pytest.mark.parametrize("raw_value", ["1380013800", "未知", "0755-12345678", "12345"])
def test_invalid_phone_is_flagged(tmp_path, raw_value):
    _, result, _ = build(
        tmp_path, ["值"], [[raw_value]], single_column_config(type="phone", on_invalid="flag")
    )
    assert result.main_rows[0].cells["value"].invalid is True
    assert result.exception_items[0].code == "INVALID_VALUE"
    assert result.main_rows[0].value("value") == raw_value


def test_invalid_phone_can_quarantine(tmp_path):
    _, result, _ = build(
        tmp_path, ["值"], [["1380013800"]], single_column_config(type="phone", on_invalid="quarantine")
    )
    assert len(result.quarantined_rows) == 1
    assert result.exception_items[0].code == "INVALID_VALUE"


def test_email_is_lowercased_and_trimmed(tmp_path):
    _, result, _ = build(
        tmp_path, ["值"], [["  User001@Example.COM "]], single_column_config(type="email")
    )
    assert result.main_rows[0].value("value") == "user001@example.com"


@pytest.mark.parametrize("raw_value", ["zhang@", "李四@示例", "no-at-symbol"])
def test_invalid_email_is_flagged(tmp_path, raw_value):
    _, result, _ = build(tmp_path, ["值"], [[raw_value]], single_column_config(type="email"))
    assert result.exception_items[0].code == "INVALID_VALUE"


@pytest.mark.parametrize(
    "raw_value,expected",
    [
        ("2026-03-05", dt.date(2026, 3, 5)),
        ("2026/03/05", dt.date(2026, 3, 5)),
        ("2026年3月5日", dt.date(2026, 3, 5)),
        ("13/04/2026", dt.date(2026, 4, 13)),
        ("20260305", dt.date(2026, 3, 5)),
    ],
)
def test_date_formats_are_parsed(tmp_path, raw_value, expected):
    config = single_column_config(
        type="date", formats=["%Y-%m-%d", "%Y/%m/%d", "%Y年%m月%d日", "%d/%m/%Y", "%Y%m%d"]
    )
    _, result, _ = build(tmp_path, ["值"], [[raw_value]], config)
    assert result.main_rows[0].value("value") == expected


def test_invalid_date_is_quarantined(tmp_path):
    config = single_column_config(type="date", on_invalid="quarantine")
    _, result, _ = build(tmp_path, ["值"], [["待确认"], ["2026-02-30"]], config)
    assert len(result.main_rows) == 0
    assert len(result.quarantined_rows) == 2


@pytest.mark.parametrize(
    "raw_value,expected",
    [
        ("￥1,299.00", Decimal("1299.00")),
        ("$89.9", Decimal("89.90")),
        ("１２３４.００", Decimal("1234.00")),
        ("(1,234.50)", Decimal("-1234.50")),
        ("  42 ", Decimal("42.00")),
    ],
)
def test_amount_is_normalized(tmp_path, raw_value, expected):
    _, result, _ = build(
        tmp_path, ["值"], [[raw_value]], single_column_config(type="number", scale=2)
    )
    assert result.main_rows[0].value("value") == expected


def test_unparsable_amount_is_quarantined(tmp_path):
    config = single_column_config(type="number", on_invalid="quarantine")
    _, result, _ = build(tmp_path, ["值"], [["RMB 12.00"], ["12.00"]], config)
    assert len(result.quarantined_rows) == 1
    assert result.exception_items[0].code == "INVALID_VALUE"


def test_enum_mapping_is_case_insensitive(tmp_path):
    config = single_column_config(
        type="enum", on_invalid="flag", enum={"paid": "已支付", "已取消": "已取消"}
    )
    _, result, _ = build(tmp_path, ["值"], [["PAID"], ["已取消"]], config)
    assert result.main_rows[0].value("value") == "已支付"
    assert result.main_rows[1].value("value") == "已取消"


def test_enum_unknown_value_is_flagged(tmp_path):
    config = single_column_config(type="enum", on_invalid="flag", enum={"paid": "已支付"})
    _, result, _ = build(tmp_path, ["值"], [["unknown"]], config)
    assert result.exception_items[0].code == "INVALID_VALUE"


def test_int_and_bool_types(tmp_path):
    config = {
        "version": 1,
        "columns": [
            {"name": "qty", "source": ["数量"], "type": "int"},
            {"name": "flag", "source": ["是否"], "type": "bool"},
        ],
    }
    _, result, _ = build(tmp_path, ["数量", "是否"], [["12", "是"], [" 3 ", "否"]], config)
    assert result.main_rows[0].value("qty") == 12
    assert result.main_rows[1].value("qty") == 3
    assert result.main_rows[0].value("flag") is True
    assert result.main_rows[1].value("flag") is False


def test_fullwidth_text_is_normalized(tmp_path):
    _, result, _ = build(tmp_path, ["值"], [["　张三（Ａ） "]], single_column_config(type="text"))
    assert result.main_rows[0].value("value") == "张三(A)"


# --------------------------------------------------------------------------------------
# 异常值
# --------------------------------------------------------------------------------------


def test_outlier_iqr_quarantines_extreme(tmp_path):
    config = single_column_config(
        type="number", outlier={"method": "iqr", "factor": 3.0, "action": "quarantine"}
    )
    rows = [[10], [11], [12], [13], [12], [11], [10], [999]]
    _, result, _ = build(tmp_path, ["值"], rows, config)
    assert len(result.quarantined_rows) == 1
    assert result.exception_items[0].code == "OUTLIER"
    assert result.stats["outlier_notes"][0]["hits"] == 1


def test_outlier_flag_keeps_row_in_main(tmp_path):
    config = single_column_config(
        type="number", outlier={"method": "iqr", "factor": 3.0, "action": "flag"}
    )
    _, result, _ = build(tmp_path, ["值"], [[10], [11], [12], [13], [12], [11], [10], [999]], config)
    assert len(result.main_rows) == 8
    assert any("value:OUTLIER" in row.flags for row in result.main_rows)


def test_outlier_range_method(tmp_path):
    config = single_column_config(
        type="number", outlier={"method": "range", "min": 0, "max": 1000, "action": "quarantine"}
    )
    _, result, _ = build(tmp_path, ["编号", "值"], [["R1", 10], ["R2", 20], ["R3", 30], ["R4", 5000]], config)
    assert len(result.quarantined_rows) == 1


def test_outlier_zscore_method(tmp_path):
    config = single_column_config(
        type="number", outlier={"method": "zscore", "factor": 0.5, "action": "quarantine"}
    )
    rows = [[10]] * 11 + [[100]]
    _, result, _ = build(tmp_path, ["值"], rows, config)
    assert len(result.quarantined_rows) == 1


def test_outlier_skipped_when_sample_too_small(tmp_path):
    config = single_column_config(
        type="number", outlier={"method": "iqr", "factor": 1.5, "action": "quarantine"}
    )
    _, result, _ = build(tmp_path, ["值"], [[10], [20]], config)
    assert result.stats["outlier_notes"][0]["status"].startswith("skipped")
    assert len(result.main_rows) == 2


# --------------------------------------------------------------------------------------
# 字段映射与可追溯性
# --------------------------------------------------------------------------------------


def test_duplicate_source_columns_are_merged(tmp_path):
    _, result, _ = build(
        tmp_path,
        ["编号", "值", "值"],
        [["R1", "首选", "备选"], ["R2", None, "仅备选"], ["R3", None, None]],
        value_column_config(type="text", missing="flag"),
    )
    assert result.main_rows[0].value("value") == "首选"
    assert result.main_rows[1].value("value") == "仅备选"
    merge_changes = [c for c in result.changes if c.rule == "column-merge"]
    assert merge_changes, "重名列取非空值时应记录来源"
    assert merge_changes[0].source_ref.endswith("C3")
    assert result.main_rows[2].value("value") is None


def test_column_mapping_and_unmapped_sources(tmp_path):
    _, result, _ = build(
        tmp_path,
        ["值", "无关列"],
        [["A", "x"]],
        single_column_config(type="text"),
    )
    assert result.column_mapping == {"value": ["值"]}
    assert result.unmapped_sources == ["无关列"]


def test_alias_matching_ignores_case_and_separators(tmp_path):
    _, result, _ = build(
        tmp_path, ["Order ID"], [["A1"]], single_column_config(source=["order_id"], type="text")
    )
    assert result.column_mapping == {"value": ["Order ID"]}


def test_every_change_is_traceable(tmp_path):
    _, result, _ = build(tmp_path, ["值"], [["　ＡＢＣ "]], single_column_config(type="text"))
    change = result.changes[0]
    assert change.source_ref == "Sheet1!A2"
    assert change.rule
    assert change.before == "　ＡＢＣ "
    assert change.after == "ABC"
    assert change.row_id == result.main_rows[0].row_id


def test_row_conservation_identity(tmp_path):
    _, result, _ = build(
        tmp_path,
        ["编号", "值"],
        [["R1", "A"], ["R2", None], ["R3", "B"]],
        value_column_config(type="text", required=True, missing="drop"),
    )
    assert result.ingested_rows == len(result.main_rows) + len(result.quarantined_rows) == 3


def test_multiple_block_reasons_are_reported(tmp_path):
    config = {
        "version": 1,
        "columns": [
            {"name": "a", "source": ["甲"], "type": "number", "on_invalid": "quarantine"},
            {"name": "b", "source": ["乙"], "type": "number", "on_invalid": "quarantine"},
        ],
    }
    _, result, _ = build(tmp_path, ["甲", "乙"], [["坏值", "也是坏值"]], config)
    assert len(result.quarantined_rows) == 1
    assert "其余命中" in result.exception_items[0].message


def test_map_columns_matches_duplicate_suffix():
    from cleankit.config import parse_rules

    ruleset = parse_rules({"version": 1, "columns": [{"name": "amount", "source": ["金额"], "type": "number"}]})
    mapping, _ = map_columns(["金额", "金额__2", "金额__3"], ruleset.columns)
    assert mapping == {"amount": ["金额", "金额__2", "金额__3"]}


# --------------------------------------------------------------------------------------
# 配置校验
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "config,message",
    [
        ({"version": 1, "columns": [{"name": "a", "type": "bogus"}]}, "不受支持"),
        ({"version": 1, "columns": [{"name": "a", "missing": "bogus"}]}, "missing"),
        ({"version": 1, "columns": [{"name": "a", "on_invalid": "bogus"}]}, "on_invalid"),
        ({"version": 1, "columns": [{"name": "a", "normalize": ["bogus"]}]}, "未注册函数"),
        ({"version": 1, "columns": [{"name": "a", "formats": ["%Y"]}]}, "仅在 type=date"),
        ({"version": 1, "columns": [{"name": "a", "enum": {"x": "y"}}]}, "仅在 type=enum"),
        ({"version": 1, "columns": [{"name": "a", "type": "enum"}]}, "未提供 enum"),
        ({"version": 1, "columns": [{"name": "a"}, {"name": "a"}]}, "重复"),
        ({"version": 1, "columns": []}, "columns"),
        ({"version": 2, "columns": [{"name": "a"}]}, "配置版本"),
        ({"version": 1, "columns": [{"name": "a"}], "dedupe": {"keys": ["不存在"]}}, "未声明字段"),
        ({"version": 1, "columns": [{"name": "a"}], "dedupe": {"enabled": True}}, "缺少 keys"),
        ({"version": 1, "columns": [{"name": "a"}], "dedupe": {"keys": ["a"], "keep": "bogus"}}, "dedupe.keep"),
        ({"version": 1, "columns": [{"name": "a"}], "header_row": 0}, "header_row"),
    ],
)
def test_invalid_config_raises(tmp_path, config, message):
    path = write_config(tmp_path / "bad.yaml", config)
    with pytest.raises(ConfigError, match=message):
        load_rules(path)


def test_missing_config_file_raises(tmp_path):
    with pytest.raises(ConfigError, match="不存在"):
        load_rules(tmp_path / "nope.yaml")


def test_unsupported_config_extension(tmp_path):
    path = tmp_path / "rules.ini"
    path.write_text("[a]\nb=1", encoding="utf-8")
    with pytest.raises(ConfigError, match="不支持的配置文件格式"):
        load_rules(path)


def test_json_config_is_equivalent_to_yaml(tmp_path):
    config = single_column_config(type="phone", missing="fill", fill_value="")
    yaml_path = write_config(tmp_path / "r.yaml", config)
    json_path = write_config(tmp_path / "r.json", config)
    assert load_rules(yaml_path).columns[0].dtype == load_rules(json_path).columns[0].dtype == "phone"


def test_unknown_sheet_in_config_raises(tmp_path):
    write_xlsx(tmp_path / "x.xlsx", ["值"], [["A"]], sheet="数据表")
    path = write_config(tmp_path / "r.yaml", {**single_column_config(), "sheet": "别的表"})
    ruleset = load_rules(path)
    from cleankit.ingest import IngestError

    with pytest.raises(IngestError, match="不存在"):
        load_table(tmp_path / "x.xlsx", sheet=ruleset.sheet, header_row=1)
