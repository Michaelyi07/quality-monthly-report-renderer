"""cleankit.normalizers -- 取值规范化与类型强制转换。

所有函数均为纯函数：输入原始取值，输出规范化取值或抛出 ``ValueError``，
由规则引擎决定失败后的处置方式（隔离 / 标记 / 保留）。
"""

from __future__ import annotations

import datetime as _dt
import re
from decimal import Decimal, InvalidOperation
from typing import Any, List, Optional, Sequence

CURRENCY_CHARS = "¥￥$€£₽₩₹"
IDEOGRAPHIC_SPACE = "　"
_EXCEL_EPOCH = _dt.date(1899, 12, 30)

DEFAULT_DATE_FORMATS: Sequence[str] = (
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%Y.%m.%d",
    "%Y年%m月%d日",
    "%d/%m/%Y",
    "%m/%d/%Y",
    "%Y%m%d",
    "%Y-%m-%d %H:%M:%S",
    "%Y/%m/%d %H:%M",
)

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$")
DEFAULT_PHONE_PATTERN = r"^1[3-9]\d{9}$"


class NormalizationError(ValueError):
    """取值无法按目标类型解析时抛出。"""


# --------------------------------------------------------------------------------------
# 通用字符串规范化
# --------------------------------------------------------------------------------------


def to_halfwidth(value: Any) -> Any:
    """全角字符转半角（含全角空格 U+3000）。非字符串原样返回。"""
    if not isinstance(value, str):
        return value
    chars: List[str] = []
    for ch in value:
        code = ord(ch)
        if 0xFF01 <= code <= 0xFF5E:
            chars.append(chr(code - 0xFEE0))
        elif code == 0x3000:
            chars.append(" ")
        else:
            chars.append(ch)
    return "".join(chars)


def collapse_space(value: Any) -> Any:
    """去除不可见字符（NBSP / 零宽 / BOM），折叠连续空白。"""
    if not isinstance(value, str):
        return value
    for invisible in ("\xa0", "\u200b", "\ufeff"):
        value = value.replace(invisible, " " if invisible == "\xa0" else "")
    cleaned = value
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned


def trim(value: Any) -> Any:
    """去除首尾空白。"""
    if isinstance(value, str):
        return value.strip()
    return value


def strip_currency(value: Any) -> Any:
    """去除货币符号与千分位分隔符，括号金额视为负数。"""
    if not isinstance(value, str):
        return value
    text = to_halfwidth(value)
    text = collapse_space(text)
    negative = False
    stripped = text.strip()
    if stripped.startswith("(") and stripped.endswith(")"):
        negative = True
        stripped = stripped[1:-1]
    for ch in CURRENCY_CHARS + ",，、`' ":
        stripped = stripped.replace(ch, "")
    stripped = stripped.replace("－", "-").replace("−", "-")
    if stripped.endswith("%"):
        stripped = stripped[:-1]
    result = stripped.strip()
    if negative and result:
        result = "-" + result
    return result


def upper_case(value: Any) -> Any:
    return value.upper() if isinstance(value, str) else value


def lower_case(value: Any) -> Any:
    return value.lower() if isinstance(value, str) else value


def remove_spaces(value: Any) -> Any:
    if isinstance(value, str):
        return re.sub(r"\s+", "", value)
    return value


NORMALIZER_REGISTRY = {
    "halfwidth": to_halfwidth,
    "collapse_space": collapse_space,
    "trim": trim,
    "strip_currency": strip_currency,
    "upper": upper_case,
    "lower": lower_case,
    "remove_spaces": remove_spaces,
}


def apply_normalizers(value: Any, names: Sequence[str]) -> Any:
    """按配置顺序依次执行规范化函数。未知函数名直接报错，避免静默失效。"""
    for name in names:
        if name not in NORMALIZER_REGISTRY:
            raise NormalizationError(f"未知的规范化函数 '{name}'")
        value = NORMALIZER_REGISTRY[name](value)
    return value


# --------------------------------------------------------------------------------------
# 类型强制转换
# --------------------------------------------------------------------------------------


def to_text(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, str):
        return trim(value)
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def to_int(value: Any) -> Any:
    number = to_number(value)
    if number is None:
        return None
    return int(number)


def to_number(value: Any, scale: Optional[int] = None) -> Optional[Decimal]:
    """解析为 Decimal；失败抛出 ``NormalizationError``。

    支持：货币符号、千分位、括号负数、百分号（自动除以 100）、Excel 数值。
    """
    if value is None:
        return None
    if isinstance(value, bool):
        return Decimal(int(value))
    if isinstance(value, Decimal):
        number = value
    elif isinstance(value, (int, float)):
        number = Decimal(str(value))
    else:
        text = strip_currency(value)
        if text is None or str(text).strip() == "":
            return None
        percent = False
        raw_text = to_halfwidth(str(value))
        if "%" in raw_text or "％" in raw_text:
            percent = True
        try:
            number = Decimal(str(text).strip())
        except (InvalidOperation, ValueError, TypeError) as exc:
            raise NormalizationError(f"无法解析为数值：{value!r}") from exc
        if percent:
            number = number / Decimal(100)
    if scale is not None:
        number = number.quantize(Decimal(1).scaleb(-scale))
    return number


def to_date(value: Any, formats: Sequence[str] = DEFAULT_DATE_FORMATS) -> Optional[_dt.date]:
    """解析为 ``datetime.date``；支持多格式混写与 Excel 序列值。"""
    if value is None:
        return None
    if isinstance(value, _dt.datetime):
        return value.date()
    if isinstance(value, _dt.date):
        return value
    if isinstance(value, bool):
        raise NormalizationError(f"布尔值无法解析为日期：{value!r}")
    if isinstance(value, (int, float, Decimal)):
        serial = float(value)
        if not 20000 <= serial <= 80000:
            raise NormalizationError(f"数值 {value!r} 不在合法的 Excel 日期序列范围内")
        return _EXCEL_EPOCH + _dt.timedelta(days=int(serial))
    if not isinstance(value, str):
        raise NormalizationError(f"无法解析为日期：{value!r}")

    text = to_halfwidth(collapse_space(value)).strip()
    if text == "":
        return None
    candidates = list(formats) + [fmt for fmt in DEFAULT_DATE_FORMATS if fmt not in formats]
    for fmt in candidates:
        try:
            return _dt.datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    try:
        return _dt.date.fromisoformat(text)
    except ValueError as exc:
        raise NormalizationError(f"无法按配置格式解析日期：{value!r}") from exc


def to_datetime(value: Any, formats: Sequence[str] = DEFAULT_DATE_FORMATS) -> Optional[_dt.datetime]:
    parsed = to_date(value, formats)
    if parsed is None:
        return None
    return _dt.datetime.combine(parsed, _dt.time(0, 0))


def normalize_phone(value: Any, pattern: str = DEFAULT_PHONE_PATTERN) -> Optional[str]:
    """规范化中国大陆手机号：去除分隔符与国家码后校验格式。"""
    if value is None:
        return None
    text = to_halfwidth(str(value))
    text = re.sub(r"[\s\-()（）\[\]+．.、]", "", text)
    text = text.replace("－", "")
    if text.startswith("00"):
        text = text[2:]
    if text.startswith("86") and len(text) > 11:
        text = text[2:]
    if text == "":
        return None
    if not re.match(pattern, text):
        raise NormalizationError(f"手机号格式不合法：{value!r} -> {text!r}")
    return text


def normalize_email(value: Any) -> Optional[str]:
    if value is None:
        return None
    text = trim(to_halfwidth(str(value))).lower()
    if text == "":
        return None
    if not EMAIL_RE.match(text):
        raise NormalizationError(f"邮箱格式不合法：{value!r}")
    return text


def to_bool(value: Any) -> Optional[bool]:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float, Decimal)):
        return bool(value)
    text = trim(to_halfwidth(str(value))).lower()
    truthy = {"true", "yes", "y", "1", "是", "有", "t"}
    falsy = {"false", "no", "n", "0", "否", "无", "f"}
    if text in truthy:
        return True
    if text in falsy:
        return False
    raise NormalizationError(f"无法解析为布尔值：{value!r}")


def to_enum(value: Any, mapping: Optional[dict], case_insensitive: bool = True) -> Any:
    """按配置的枚举映射表归一取值；未命中映射表即视为非法。"""
    if value is None:
        return None
    if not mapping:
        return trim(to_halfwidth(str(value)))
    text = trim(to_halfwidth(str(value)))
    if text in mapping:
        return mapping[text]
    if case_insensitive:
        lowered = {str(k).lower(): v for k, v in mapping.items()}
        if text.lower() in lowered:
            return lowered[text.lower()]
    raise NormalizationError(f"取值不在枚举映射表内：{value!r}")


def matches_pattern(value: Any, pattern: Optional[str]) -> bool:
    if not pattern:
        return True
    return re.match(pattern, str(value)) is not None
