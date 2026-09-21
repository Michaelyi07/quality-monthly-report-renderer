"""摄入层测试：脏表头、空行、合并单元格、多工作表、编码与分隔符。"""

from __future__ import annotations

import csv

import pytest

from cleankit.ingest import IngestError, decode_bytes, load_table, normalize_headers
from helpers import write_csv, write_xlsx


def test_headers_are_normalized(tmp_path):
    raw = load_table(
        write_xlsx(
            tmp_path / "h.xlsx",
            [" 订单号\n", "金额", " 金额", None, "Ｅｍａｉｌ"],
            [["A1", 1, 2, 3, "a@b.com"]],
        )
    )
    assert raw.sheet.headers == ["订单号", "金额", "金额__2", "column_4", "Email"]


def test_fullwidth_space_in_header_is_converted(tmp_path):
    raw = load_table(write_xlsx(tmp_path / "f.xlsx", ["金　额", "订　单　号"], [[1, "A1"]]))
    assert raw.sheet.headers == ["金 额", "订 单 号"]


def test_duplicate_headers_get_suffix():
    assert normalize_headers(["金额", " 金额", "金额"]) == ["金额", "金额__2", "金额__3"]


def test_blank_rows_are_removed_and_counted(tmp_path):
    raw = load_table(
        write_xlsx(
            tmp_path / "b.xlsx",
            ["编号", "值"],
            [["A1", 1], [None, None], ["", ""], ["A2", 2]],
        )
    )
    assert raw.sheet.ingested_rows == 2
    assert raw.sheet.blank_rows_removed == 2
    assert raw.sheet.rows_scanned == 4


def test_merged_cells_are_propagated(tmp_path):
    raw = load_table(
        write_xlsx(
            tmp_path / "m.xlsx",
            ["客户", "金额"],
            [["张三", 10], [None, 20], ["李四", 30]],
            merges=("A2:A3",),
        )
    )
    assert [row.values["客户"] for row in raw.sheet.rows] == ["张三", "张三", "李四"]
    assert raw.sheet.merged_ranges == ("A2:A3",)


def test_multi_sheet_auto_selection(tmp_path):
    path = write_xlsx(
        tmp_path / "s.xlsx",
        ["编号"],
        [["A1"], ["A2"]],
        sheet="主表",
        extra_sheets={"杂项": [["导出人"], ["系统"]]},
    )
    raw = load_table(path)
    assert raw.active_sheet == "主表"
    assert set(raw.sheets) == {"主表", "杂项"}


def test_explicit_sheet_and_unknown_sheet(tmp_path):
    path = write_xlsx(
        tmp_path / "s2.xlsx",
        ["编号"],
        [["A1"]],
        sheet="主表",
        extra_sheets={"杂项": [["x"]]},
    )
    assert load_table(path, sheet="杂项").active_sheet == "杂项"
    with pytest.raises(IngestError, match="不存在"):
        load_table(path, sheet="不存在的表")


def test_header_row_offset(tmp_path):
    path = write_xlsx(
        tmp_path / "t.xlsx",
        ["标题行"],
        [["编号", "金额"], ["A1", 12.5]],
    )
    raw = load_table(path, header_row=2)
    assert raw.sheet.headers == ["编号", "金额"]
    assert raw.sheet.rows[0].values == {"编号": "A1", "金额": 12.5}
    assert raw.sheet.rows[0].source_ref("金额") == "Sheet1!B3"


def test_csv_gb18030_is_decoded(tmp_path):
    path = write_csv(
        tmp_path / "gb.csv",
        ["订单号", "客户"],
        [["A1", "张三"], ["A2", "李四"]],
        encoding="gb18030",
    )
    raw = load_table(path)
    assert raw.encoding.startswith("gb18030")
    assert [row.values["客户"] for row in raw.sheet.rows] == ["张三", "李四"]


def test_csv_utf8_bom_is_decoded(tmp_path):
    path = write_csv(tmp_path / "bom.csv", ["订单号"], [["A1"]], encoding="utf-8-sig")
    raw = load_table(path)
    assert raw.encoding.startswith("utf-8-sig")
    assert raw.sheet.headers == ["订单号"]


def test_csv_delimiter_is_sniffed(tmp_path):
    path = write_csv(
        tmp_path / "semi.csv",
        ["订单号", "金额"],
        [["A1", 12.5], ["A2", 8.0]],
        delimiter=";",
    )
    raw = load_table(path)
    assert raw.sheet.headers == ["订单号", "金额"]
    assert raw.sheet.rows[1].values["订单号"] == "A2"


def test_decode_bytes_falls_back_to_latin1():
    text, encoding = decode_bytes(b"\xff\xfe\xfd")
    assert encoding == "latin-1"
    assert isinstance(text, str)


def test_unsupported_extension_and_missing_file(tmp_path):
    bad = tmp_path / "a.txt.bak"
    bad.write_text("x", encoding="utf-8")
    with pytest.raises(IngestError, match="不支持的输入格式"):
        load_table(bad)
    with pytest.raises(IngestError, match="不存在"):
        load_table(tmp_path / "missing.xlsx")


def test_raw_value_lookup_supports_sampling(tmp_path):
    path = write_xlsx(tmp_path / "v.xlsx", ["编号", "值"], [["A1", "原始值"], ["A2", "第二个"]])
    raw = load_table(path)
    assert raw.raw_value("Sheet1", 2, "值") == "原始值"
    assert raw.raw_cell_index()[("Sheet1", "B3")] == "第二个"


def test_csv_roundtrip_keeps_row_numbers(tmp_path):
    path = write_csv(tmp_path / "n.csv", ["编号"], [["A1"], [None], ["A3"]])
    raw = load_table(path)
    assert [row.row_no for row in raw.sheet.rows] == [2, 4]
    with path.open(encoding="utf-8") as handle:
        assert next(csv.reader(handle)) == ["编号"]
