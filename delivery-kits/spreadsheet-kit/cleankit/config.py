"""cleankit.config -- 规则配置的加载与校验。

规则一律从 YAML / JSON 外部配置加载，代码内不内置任何业务规则。
配置错误必须在运行前以清晰的中文报错暴露，不允许静默降级。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .normalizers import DEFAULT_DATE_FORMATS

SUPPORTED_TYPES = ("text", "int", "number", "date", "datetime", "phone", "email", "enum", "bool")
MISSING_STRATEGIES = ("fill", "drop", "flag")
INVALID_STRATEGIES = ("flag", "quarantine", "keep")
KEEP_POLICIES = ("first", "last")
OUTLIER_METHODS = ("iqr", "zscore", "range")
DEFAULT_NORMALIZE: Tuple[str, ...] = ("halfwidth", "collapse_space", "trim")


class ConfigError(ValueError):
    """配置不合法。"""


@dataclass
class OutlierRule:
    method: str = "iqr"
    factor: float = 3.0
    min: Optional[float] = None
    max: Optional[float] = None
    action: str = "flag"  # flag | quarantine

    def describe(self) -> str:
        if self.method == "range":
            return f"固定区间 [{self.min}, {self.max}] 之外视为异常，处置={self.action}"
        if self.method == "zscore":
            return f"均值 ± {self.factor} 倍标准差之外视为异常，处置={self.action}"
        return f"IQR 法，[Q1-{self.factor}×IQR, Q3+{self.factor}×IQR] 之外视为异常，处置={self.action}"


@dataclass
class ColumnRule:
    name: str
    source: Tuple[str, ...] = ()
    dtype: str = "text"
    required: bool = False
    missing: str = "flag"
    fill_value: Any = None
    normalize: Tuple[str, ...] = DEFAULT_NORMALIZE
    formats: Tuple[str, ...] = ()
    pattern: Optional[str] = None
    enum: Dict[str, Any] = field(default_factory=dict)
    scale: Optional[int] = None
    on_invalid: str = "flag"
    outlier: Optional[OutlierRule] = None

    @property
    def aliases(self) -> Tuple[str, ...]:
        return self.source or (self.name,)


@dataclass
class DedupeRule:
    enabled: bool = False
    keys: Tuple[str, ...] = ()
    keep: str = "last"  # first | last | max:<col> | min:<col>
    drop_disposition: str = "quarantine"


@dataclass
class OutputRule:
    main_table: str = "cleaned"
    exception_table: str = "exceptions"
    archive_table: str = "raw_archive"
    row_id_column: str = "row_id"
    flag_column: str = "data_flags"
    include_trace_columns: bool = True
    csv_encoding: str = "utf-8-sig"
    date_format: str = "%Y-%m-%d"


@dataclass
class RuleSet:
    version: int = 1
    sheet: Optional[str] = None
    header_row: int = 1
    columns: List[ColumnRule] = field(default_factory=list)
    dedupe: DedupeRule = field(default_factory=DedupeRule)
    output: OutputRule = field(default_factory=OutputRule)
    source_config_path: str = ""

    def column_names(self) -> List[str]:
        return [col.name for col in self.columns]

    def get_column(self, name: str) -> ColumnRule:
        for col in self.columns:
            if col.name == name:
                return col
        raise ConfigError(f"配置中不存在字段 '{name}'")


# --------------------------------------------------------------------------------------
# 加载入口
# --------------------------------------------------------------------------------------


def load_rules(path: str | Path) -> RuleSet:
    """从 YAML / JSON 文件加载规则集，并做完整校验。"""
    config_path = Path(path)
    if not config_path.exists():
        raise ConfigError(f"规则配置文件不存在：{config_path}")
    suffix = config_path.suffix.lower()
    text = config_path.read_text(encoding="utf-8")
    if suffix in (".yaml", ".yml"):
        data = _load_yaml(text)
    elif suffix == ".json":
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ConfigError(f"JSON 配置解析失败：{exc}") from exc
    else:
        raise ConfigError(f"不支持的配置文件格式 '{suffix}'，请使用 .yaml / .yml / .json")
    if not isinstance(data, dict):
        raise ConfigError("配置根节点必须是对象（mapping）")
    ruleset = parse_rules(data)
    ruleset.source_config_path = str(config_path)
    return ruleset


def _load_yaml(text: str) -> Dict[str, Any]:
    try:
        import yaml  # type: ignore
    except ImportError as exc:  # pragma: no cover - 环境相关
        raise ConfigError(
            "读取 YAML 配置需要 pyyaml（pip install pyyaml）；也可以改用等价的 JSON 配置。"
        ) from exc
    try:
        return yaml.safe_load(text) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"YAML 配置解析失败：{exc}") from exc


def parse_rules(data: Dict[str, Any]) -> RuleSet:
    """把配置字典解析为强类型的 ``RuleSet``，逐项校验。"""
    version = int(data.get("version", 1))
    if version != 1:
        raise ConfigError(f"不支持的配置版本 {version}，当前支持 version=1")

    raw_columns = data.get("columns")
    if not isinstance(raw_columns, list) or not raw_columns:
        raise ConfigError("配置缺少 columns 列表，或 columns 为空")

    seen: set[str] = set()
    columns: List[ColumnRule] = []
    for index, item in enumerate(raw_columns):
        if not isinstance(item, dict):
            raise ConfigError(f"columns[{index}] 必须是对象")
        name = item.get("name")
        if not name or not isinstance(name, str):
            raise ConfigError(f"columns[{index}].name 缺失或不是字符串")
        if name in seen:
            raise ConfigError(f"columns[{index}].name 重复：'{name}'")
        seen.add(name)

        dtype = str(item.get("type", item.get("dtype", "text")))
        if dtype not in SUPPORTED_TYPES:
            raise ConfigError(
                f"columns[{index}]('{name}').type 取值 '{dtype}' 不受支持，可选：{'|'.join(SUPPORTED_TYPES)}"
            )
        missing = str(item.get("missing", "flag"))
        if missing not in MISSING_STRATEGIES:
            raise ConfigError(
                f"columns[{index}]('{name}').missing 取值 '{missing}' 不受支持，可选：{'|'.join(MISSING_STRATEGIES)}"
            )
        on_invalid = str(item.get("on_invalid", "flag"))
        if on_invalid not in INVALID_STRATEGIES:
            raise ConfigError(
                f"columns[{index}]('{name}').on_invalid 取值 '{on_invalid}' 不受支持，可选：{'|'.join(INVALID_STRATEGIES)}"
            )
        normalize = tuple(item.get("normalize", DEFAULT_NORMALIZE))
        unknown_norm = [n for n in normalize if n not in _normalizer_names()]
        if unknown_norm:
            raise ConfigError(
                f"columns[{index}]('{name}').normalize 含未注册函数 {unknown_norm}，"
                f"可选：{'|'.join(sorted(_normalizer_names()))}"
            )
        formats = tuple(item.get("formats", ()))
        if formats and dtype not in ("date", "datetime"):
            raise ConfigError(f"columns[{index}]('{name}').formats 仅在 type=date/datetime 时有效")
        enum = dict(item.get("enum") or {})
        if enum and dtype != "enum":
            raise ConfigError(f"columns[{index}]('{name}').enum 仅在 type=enum 时有效")
        if dtype == "enum" and not enum:
            raise ConfigError(f"columns[{index}]('{name}') 声明为 enum 但未提供 enum 映射表")
        scale = item.get("scale")
        if scale is not None:
            scale = int(scale)
            if scale < 0 or scale > 10:
                raise ConfigError(f"columns[{index}]('{name}').scale 应在 0..10 之间")

        outlier = None
        raw_outlier = item.get("outlier")
        if raw_outlier:
            if not isinstance(raw_outlier, dict):
                raise ConfigError(f"columns[{index}]('{name}').outlier 必须是对象")
            method = str(raw_outlier.get("method", "iqr"))
            if method not in OUTLIER_METHODS:
                raise ConfigError(
                    f"columns[{index}]('{name}').outlier.method 取值 '{method}' 不受支持，"
                    f"可选：{'|'.join(OUTLIER_METHODS)}"
                )
            action = str(raw_outlier.get("action", "flag"))
            if action not in ("flag", "quarantine"):
                raise ConfigError(
                    f"columns[{index}]('{name}').outlier.action 取值 '{action}' 不受支持，可选：flag|quarantine"
                )
            outlier = OutlierRule(
                method=method,
                factor=float(raw_outlier.get("factor", 3.0)),
                min=_as_float(raw_outlier.get("min")),
                max=_as_float(raw_outlier.get("max")),
                action=action,
            )

        columns.append(
            ColumnRule(
                name=name,
                source=tuple(item.get("source") or (name,)),
                dtype=dtype,
                required=bool(item.get("required", False)),
                missing=missing,
                fill_value=item.get("fill_value"),
                normalize=normalize,
                formats=formats,
                pattern=item.get("pattern"),
                enum=enum,
                scale=scale,
                on_invalid=on_invalid,
                outlier=outlier,
            )
        )

    dedupe = _parse_dedupe(data.get("dedupe") or {}, columns)
    output = _parse_output(data.get("output") or {})
    header_row = int(data.get("header_row", 1))
    if header_row < 1:
        raise ConfigError("header_row 必须 >= 1")
    return RuleSet(
        version=version,
        sheet=data.get("sheet"),
        header_row=header_row,
        columns=columns,
        dedupe=dedupe,
        output=output,
    )


def _parse_dedupe(raw: Dict[str, Any], columns: List[ColumnRule]) -> DedupeRule:
    if not raw:
        return DedupeRule()
    if not isinstance(raw, dict):
        raise ConfigError("dedupe 必须是对象")
    keys = tuple(raw.get("keys") or ())
    if not keys:
        raise ConfigError("dedupe 已启用但缺少 keys")
    names = {col.name for col in columns}
    unknown = [k for k in keys if k not in names]
    if unknown:
        raise ConfigError(f"dedupe.keys 含未声明字段 {unknown}")
    keep = str(raw.get("keep", "last"))
    if keep not in KEEP_POLICIES and not keep.startswith(("max:", "min:")):
        raise ConfigError(f"dedupe.keep 取值 '{keep}' 不受支持，可选：first|last|max:<字段>|min:<字段>")
    if keep.startswith(("max:", "min:")):
        target = keep.split(":", 1)[1]
        if target not in names:
            raise ConfigError(f"dedupe.keep 引用的字段 '{target}' 未在 columns 中声明")
    disposition = str(raw.get("drop_disposition", "quarantine"))
    if disposition not in ("quarantine", "flag"):
        raise ConfigError("dedupe.drop_disposition 可选：quarantine|flag")
    return DedupeRule(enabled=bool(raw.get("enabled", True)), keys=keys, keep=keep, drop_disposition=disposition)


def _parse_output(raw: Dict[str, Any]) -> OutputRule:
    if not isinstance(raw, dict):
        raise ConfigError("output 必须是对象")
    return OutputRule(
        main_table=str(raw.get("main_table", "cleaned")),
        exception_table=str(raw.get("exception_table", "exceptions")),
        archive_table=str(raw.get("archive_table", "raw_archive")),
        row_id_column=str(raw.get("row_id_column", "row_id")),
        flag_column=str(raw.get("flag_column", "data_flags")),
        include_trace_columns=bool(raw.get("include_trace_columns", True)),
        csv_encoding=str(raw.get("csv_encoding", "utf-8-sig")),
        date_format=str(raw.get("date_format", "%Y-%m-%d")),
    )


def _as_float(value: Any) -> Optional[float]:
    return None if value is None else float(value)


def _normalizer_names() -> Sequence[str]:
    from .normalizers import NORMALIZER_REGISTRY

    return tuple(NORMALIZER_REGISTRY.keys())


def default_date_formats() -> Sequence[str]:
    return DEFAULT_DATE_FORMATS
