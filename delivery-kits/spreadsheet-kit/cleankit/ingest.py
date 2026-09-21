"""cleankit.ingest -- 读取 xlsx / csv，产出统一的原始中间表示。

覆盖范围（对应真实导出文件的常见脏情况）：

* 多工作表：全部读入，按配置或数据量自动选定生效 sheet。
* 混合编码：UTF-8 BOM / UTF-8 / GB18030 / UTF-16 / Big5 依次探测。
* 脏表头：全角半角、不可见字符、重复列名、空列名。
* 合并单元格残留：以左上角锚点值填充被合并区域，并登记合并区域清单。
* 空行：整行全空的行被剔除，但单独计数，保证行数可核对。
"""

from __future__ import annotations

import csv
import io
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from .model import RawRow, RawSheet, RawTable

ENCODING_CANDIDATES: Tuple[str, ...] = ("utf-8-sig", "utf-8", "gb18030", "big5", "utf-16", "latin-1")
CSV_DELIMITER_CANDIDATES: Tuple[str, ...] = (",", ";", "\t", "|")


class IngestError(RuntimeError):
    """摄入失败。"""


def load_table(path: str | Path, sheet: Optional[str] = None, header_row: int = 1) -> RawTable:
    """读取文件并返回 ``RawTable``。"""
    source = Path(path)
    if not source.exists():
        raise IngestError(f"输入文件不存在：{source}")
    suffix = source.suffix.lower()
    if suffix in (".xlsx", ".xlsm"):
        return _load_xlsx(source, sheet=sheet, header_row=header_row)
    if suffix in (".csv", ".txt", ".tsv"):
        return _load_csv(source, sheet=sheet, header_row=header_row)
    raise IngestError(f"不支持的输入格式 '{suffix}'，请使用 .xlsx / .xlsm / .csv")


# --------------------------------------------------------------------------------------
# xlsx
# --------------------------------------------------------------------------------------


def _load_xlsx(source: Path, sheet: Optional[str], header_row: int) -> RawTable:
    try:
        workbook = load_workbook(filename=str(source), data_only=True)
    except Exception as exc:  # openpyxl 异常类型较多，统一包装
        raise IngestError(f"无法打开工作簿 {source.name}：{exc}") from exc

    sheets: Dict[str, RawSheet] = {}
    try:
        for worksheet in workbook.worksheets:
            grid: List[List[Any]] = [
                [cell.value for cell in row] for row in worksheet.iter_rows()
            ]
            merged = tuple(str(rng) for rng in worksheet.merged_cells.ranges)
            grid = _fill_merged_cells(grid, worksheet.merged_cells.ranges)
            raw_sheet = _build_sheet(
                name=worksheet.title,
                grid=grid,
                header_row=header_row,
                merged_ranges=merged,
            )
            sheets[worksheet.title] = raw_sheet
    finally:
        workbook.close()

    if not sheets:
        raise IngestError(f"工作簿 {source.name} 中没有可用的工作表")
    active = _select_sheet(sheets, sheet)
    return RawTable(source_path=str(source), sheets=sheets, active_sheet=active, encoding="xlsx/binary")


def _fill_merged_cells(grid: List[List[Any]], ranges) -> List[List[Any]]:
    """把合并区域左上角的值填充到被合并覆盖的每个单元格。"""
    for rng in ranges:
        if not grid:
            break
        anchor = grid[rng.min_row - 1][rng.min_col - 1]
        for row_idx in range(rng.min_row, rng.max_row + 1):
            if row_idx - 1 >= len(grid):
                continue
            for col_idx in range(rng.min_col, rng.max_col + 1):
                if col_idx - 1 < len(grid[row_idx - 1]):
                    grid[row_idx - 1][col_idx - 1] = anchor
    return grid


# --------------------------------------------------------------------------------------
# csv / 文本
# --------------------------------------------------------------------------------------


def _load_csv(source: Path, sheet: Optional[str], header_row: int) -> RawTable:
    data = source.read_bytes()
    text, encoding = decode_bytes(data)
    delimiter = sniff_delimiter(text)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
    grid = [row for row in reader]
    name = source.stem
    raw_sheet = _build_sheet(name=name, grid=grid, header_row=header_row, merged_ranges=())
    sheets = {name: raw_sheet}
    return RawTable(
        source_path=str(source),
        sheets=sheets,
        active_sheet=name,
        encoding=f"{encoding} / delimiter={_delimiter_label(delimiter)}",
    )


def decode_bytes(data: bytes) -> Tuple[str, str]:
    """按 BOM 与编码候选依次探测，返回 (文本, 编码名)。"""
    if data.startswith(b"\xef\xbb\xbf"):
        return data.decode("utf-8-sig"), "utf-8-sig"
    if data.startswith(b"\xff\xfe") or data.startswith(b"\xfe\xff"):
        try:
            return data.decode("utf-16"), "utf-16"
        except UnicodeDecodeError:
            pass  # 并非真正的 UTF-16 文本，继续按候选编码探测
    for encoding in ENCODING_CANDIDATES:
        try:
            return data.decode(encoding), encoding
        except (UnicodeDecodeError, LookupError):
            continue
    return data.decode("latin-1"), "latin-1"


def sniff_delimiter(text: str) -> str:
    """优先使用 csv.Sniffer，失败时按首行出现频次回退。"""
    sample = text[:8192]
    try:
        return csv.Sniffer().sniff(sample, delimiters="".join(CSV_DELIMITER_CANDIDATES)).delimiter
    except csv.Error:
        first_line = sample.splitlines()[0] if sample.splitlines() else ""
        best, best_count = ",", 0
        for candidate in CSV_DELIMITER_CANDIDATES:
            count = first_line.count(candidate)
            if count > best_count:
                best, best_count = candidate, count
        return best


def _delimiter_label(delimiter: str) -> str:
    return {",": "comma", ";": "semicolon", "\t": "tab", "|": "pipe"}.get(delimiter, repr(delimiter))


# --------------------------------------------------------------------------------------
# 通用建表
# --------------------------------------------------------------------------------------


def _build_sheet(
    name: str,
    grid: List[List[Any]],
    header_row: int,
    merged_ranges: Tuple[str, ...],
) -> RawSheet:
    if not grid:
        return RawSheet(name=name, headers=[], rows=[], merged_ranges=merged_ranges)

    header_index = header_row - 1
    if header_index >= len(grid):
        raise IngestError(f"工作表 '{name}' 只有 {len(grid)} 行，无法在第 {header_row} 行取表头")

    raw_header = grid[header_index]
    headers = normalize_headers(raw_header)

    rows: List[RawRow] = []
    blank_rows = 0
    scanned = 0
    for offset, raw_row in enumerate(grid[header_index + 1 :], start=1):
        scanned += 1
        row_no = header_row + offset
        values: Dict[str, Any] = {}
        coords: Dict[str, str] = {}
        for column_index, header in enumerate(headers):
            value = raw_row[column_index] if column_index < len(raw_row) else None
            values[header] = value
            coords[header] = f"{get_column_letter(column_index + 1)}{row_no}"
        if all(value is None or (isinstance(value, str) and value.strip() == "") for value in values.values()):
            blank_rows += 1
            continue
        rows.append(RawRow(sheet=name, row_no=row_no, values=values, coords=coords))

    return RawSheet(
        name=name,
        headers=headers,
        rows=rows,
        merged_ranges=merged_ranges,
        blank_rows_removed=blank_rows,
        rows_scanned=scanned,
    )


def normalize_headers(raw_header: List[Any]) -> List[str]:
    """规范化表头：全角转半角、折叠空白、补空列名、消解重复列名。"""
    headers: List[str] = []
    counter: Dict[str, int] = {}
    for index, value in enumerate(raw_header):
        if value is None:
            base = ""
        else:
            base = _clean_header(str(value))
        if base == "":
            base = f"column_{index + 1}"
        counter[base] = counter.get(base, 0) + 1
        if counter[base] > 1:
            headers.append(f"{base}__{counter[base]}")
        else:
            headers.append(base)
    return headers


def _clean_header(text: str) -> str:
    cleaned = []
    for ch in text:
        code = ord(ch)
        if 0xFF01 <= code <= 0xFF5E:
            cleaned.append(chr(code - 0xFEE0))
        elif code == 0x3000:
            cleaned.append(" ")
        elif ch in ("\xa0", "\u200b", "\ufeff"):
            continue
        else:
            cleaned.append(ch)
    collapsed = re.sub(r"\s+", " ", "".join(cleaned))
    return collapsed.strip()


def _select_sheet(sheets: Dict[str, RawSheet], sheet: Optional[str]) -> str:
    if sheet:
        if sheet not in sheets:
            available = "、".join(sheets.keys())
            raise IngestError(f"配置指定的工作表 '{sheet}' 不存在，可用工作表：{available}")
        return sheet

    def score(name: str) -> int:
        target = sheets[name]
        return sum(
            1
            for row in target.rows
            for value in row.values.values()
            if value is not None and str(value).strip() != ""
        )

    return max(sheets.keys(), key=score)


def canonical_key(text: str) -> str:
    """用于列名 / 别名比对的规范化键：转半角、小写、去除分隔符与空白。"""
    cleaned = _clean_header(str(text)).lower()
    return re.sub(r"[\s_\-\./\\()（）]+", "", cleaned)
