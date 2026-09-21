"""cleankit.model -- 表格加工流水线的统一中间表示（IR）。

设计约束（对应 Problem #1462 验收标准）：

* 每一个取值都能回溯到原始文件的具体单元格（``source_ref``，形如 ``订单导出!C12``）。
* 每一次取值变更都留下一条不可变审计记录（``Change``），支持逐格溯源。
* 任何从主表移除的行都必须以 ``ExceptionItem`` 形式落在异常表，保证行数守恒。
"""

from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple


def plain(value: Any) -> Any:
    """把 IR 内部值转换为可写入 CSV / JSON 的标量。"""
    if value is None:
        return ""
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, (_dt.datetime,)):
        return value.isoformat(sep=" ")
    if isinstance(value, (_dt.date,)):
        return value.isoformat()
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    return value


# --------------------------------------------------------------------------------------
# 审计记录
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Change:
    """一次取值变更的审计记录，禁止就地修改。"""

    row_id: str
    column: str
    source_ref: str
    rule: str
    before: Any
    after: Any
    note: str = ""

    def as_record(self) -> Dict[str, Any]:
        return {
            "row_id": self.row_id,
            "column": self.column,
            "source_ref": self.source_ref,
            "rule": self.rule,
            "before": plain(self.before),
            "after": plain(self.after),
            "note": self.note,
        }


@dataclass
class Cell:
    """一个目标字段在一行中的取值及其溯源信息。"""

    column: str
    row_id: str = ""
    source_ref: str = ""
    raw: Any = None
    value: Any = None
    invalid: bool = False
    changes: List[Change] = field(default_factory=list)

    @property
    def is_empty(self) -> bool:
        return is_blank(self.value)

    @property
    def is_changed(self) -> bool:
        return bool(self.changes)

    def set_value(self, value: Any, rule: str, note: str = "") -> None:
        """写入新取值；仅当取值真正变化时登记审计记录。"""
        before = self.value
        if before is value and not isinstance(value, str):
            return
        if type(before) is type(value) and before == value:
            return
        self.value = value
        self.changes.append(
            Change(
                row_id=self.row_id,
                column=self.column,
                source_ref=self.source_ref,
                rule=rule,
                before=before,
                after=value,
                note=note,
            )
        )


def is_blank(value: Any) -> bool:
    """判定取值是否为空：None、空字符串、仅空白字符均视为空。"""
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip() == ""
    return False


@dataclass
class Row:
    """主表中的一行（清洗后的规范化记录）。"""

    row_id: str
    sheet: str
    source_row_no: int
    cells: Dict[str, "Cell"] = field(default_factory=dict)
    flags: List[str] = field(default_factory=list)
    block_reasons: List[tuple] = field(default_factory=list)
    status: str = "clean"  # clean | quarantined

    def value(self, column: str) -> Any:
        cell = self.cells.get(column)
        return None if cell is None else cell.value

    def values(self) -> Dict[str, Any]:
        return {name: cell.value for name, cell in self.cells.items()}


@dataclass
class ExceptionItem:
    """一条未决事项：既包括被隔离的整行，也包括保留在主表但无法解析的字段。"""

    row_id: str
    sheet: str
    source_row_no: int
    code: str
    scope: str  # ROW | FIELD
    column: Optional[str]
    raw_value: Any
    current_value: Any
    message: str
    disposition: str  # QUARANTINED | FLAGGED
    snapshot: Dict[str, Any] = field(default_factory=dict)

    def as_record(self) -> Dict[str, Any]:
        return {
            "row_id": self.row_id,
            "source_sheet": self.sheet,
            "source_row": self.source_row_no,
            "code": self.code,
            "scope": self.scope,
            "column": self.column or "",
            "raw_value": plain(self.raw_value),
            "current_value": plain(self.current_value),
            "disposition": self.disposition,
            "message": self.message,
            "snapshot": _snapshot_text(self.snapshot),
        }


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
# 摄入层中间表示
# --------------------------------------------------------------------------------------


@dataclass
class RawRow:
    """摄入层的一行：仅保留原始取值与单元格坐标，不做任何业务加工。"""

    sheet: str
    row_no: int
    values: Dict[str, Any] = field(default_factory=dict)
    coords: Dict[str, str] = field(default_factory=dict)

    def source_ref(self, header: str) -> str:
        coord = self.coords.get(header)
        if coord:
            return f"{self.sheet}!{coord}"
        return f"{self.sheet}!R{self.row_no}"


@dataclass
class RawSheet:
    """摄入层的一个工作表。"""

    name: str
    headers: List[str]
    rows: List[RawRow]
    merged_ranges: Tuple[str, ...] = ()
    blank_rows_removed: int = 0
    rows_scanned: int = 0

    @property
    def ingested_rows(self) -> int:
        return len(self.rows)


@dataclass
class RawTable:
    """摄入层的整表：多 sheet 原样保留，同时给出当前生效的 sheet。"""

    source_path: str
    sheets: Dict[str, RawSheet]
    active_sheet: str
    encoding: str = ""

    @property
    def sheet(self) -> RawSheet:
        return self.sheets[self.active_sheet]

    def raw_value(self, sheet: str, row_no: int, header: str) -> Any:
        """按（工作表, 原始行号, 来源列名）取原始值，供抽样交叉核对使用。"""
        target = self.sheets.get(sheet)
        if target is None:
            return None
        for row in target.rows:
            if row.row_no == row_no:
                return row.values.get(header)
        return None

    def raw_cell_index(self) -> Dict[Tuple[str, str], Any]:
        """构建 ``(sheet, 单元格坐标) -> 原始值`` 索引。"""
        index: Dict[Tuple[str, str], Any] = {}
        for sheet_name, sheet in self.sheets.items():
            for row in sheet.rows:
                for header, coord in row.coords.items():
                    index[(sheet_name, coord)] = row.values.get(header)
        return index


# --------------------------------------------------------------------------------------
# 加工结果
# --------------------------------------------------------------------------------------


@dataclass
class CleanResult:
    """规则引擎的完整输出。"""

    columns: List[str]
    main_rows: List[Row]
    quarantined_rows: List[Row]
    exception_items: List[ExceptionItem]
    changes: List[Change]
    column_mapping: Dict[str, List[str]]
    unmapped_sources: List[str]
    stats: Dict[str, Any]
    ruleset: Any = None

    @property
    def ingested_rows(self) -> int:
        return len(self.main_rows) + len(self.quarantined_rows)

    def exception_counts(self) -> Dict[str, int]:
        counts: Dict[str, int] = {}
        for item in self.exception_items:
            counts[item.code] = counts.get(item.code, 0) + 1
        return dict(sorted(counts.items()))
