"""生成示例用的合成脏数据（电商订单导出场景）。

产物：
* ``examples/dirty_orders.xlsx``        多工作表 + 合并单元格 + 脏表头 + 空行
* ``examples/dirty_orders_gb18030.csv`` 同一批数据的 GB18030 编码版本

数据完全由固定随机种子生成，可重复复现。
"""

from __future__ import annotations

import csv
import random
from pathlib import Path
from typing import Any, Dict, List

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font

SEED = 20260301
DATA_ROWS = 120
BLANK_ROW_POSITIONS = (8, 24, 46, 69, 91)

SURNAMES = "赵钱孙李周吴郑王冯陈褚卫蒋沈韩杨"
GIVEN_NAMES = ["伟", "芳", "娜", "敏", "静", "磊", "强", "军", "洋", "勇", "艳", "杰"]

INVALID_PHONES = ["未知", "1380013800", "0755-12345678", "１２３４５", "1380013800a", "未提供"]
INVALID_EMAILS = ["zhang@", "李四@示例", "no-at-symbol", "@example.com", "a b@c.com"]
INVALID_DATES = ["待确认", "2026-02-30"]
DATE_FORMATS = ["%Y-%m-%d", "%Y/%m/%d", "%Y年%m月%d日", "%d/%m/%Y"]
STATUSES = ["paid", "PAID", "已支付", "待发货", "REFUNDED", "已取消", "shipped"]
NOTES = [
    "客户要求周末配送",
    "已电话确认",
    "（全角括号备注）",
    "需开票",
    "　全角空格开头",
    "",
]

DUP_INDICES = (15, 18, 22, 29, 34, 41, 47, 53, 58, 66, 73, 88)
MISSING_ORDER_ID = (3, 51, 97)
MISSING_PHONE = tuple(range(5, 19))
INVALID_PHONE_IDX = (20, 21, 30, 31, 60, 61)
FULLWIDTH_PHONE_IDX = tuple(range(70, 78))
SEPARATED_PHONE_IDX = tuple(range(80, 90))
PLUS86_PHONE_IDX = tuple(range(95, 101))
UPPER_EMAIL_IDX = tuple(range(10, 20))
PADDED_EMAIL_IDX = tuple(range(25, 33))
INVALID_EMAIL_IDX = (35, 36, 62, 63, 64)
INVALID_DATE_IDX = (40, 41)
MISSING_DATE_IDX = (42, 43, 44)
CURRENCY_AMOUNT_IDX = tuple(range(0, 30))
FULLWIDTH_AMOUNT_IDX = tuple(range(100, 108))
PAREN_AMOUNT_IDX = (108, 109, 110)
OUTLIER_IDX = (112, 113, 114)
MISSING_AMOUNT_IDX = (115, 116, 117, 118, 119)
AMOUNT_FALLBACK_IDX = (115, 116, 117)
MISSING_RECEIVER_IDX = tuple(range(50, 59))
FULLWIDTH_RECEIVER_IDX = tuple(range(85, 105))

# 表头（脏）与内部字段名一一对应：前者写入文件，后者用于组装数据
FIELD_KEYS = [
    "订单号",
    "客户姓名",
    "手机号",
    "Ｅｍａｉｌ",
    "下单日期",
    "金额",
    " 金额",
    "订单状态",
    "收货人",
    "备注",
    "内部标签",
]

HEADERS = [
    " 订单号\n",
    "客户姓名",
    "手机号",
    "Ｅｍａｉｌ",
    "下单 日期",
    "金额",
    " 金额",
    "订单状态",
    "收货人",
    "备注",
    "内部标签",
]


def _name(rng: random.Random) -> str:
    return rng.choice(SURNAMES) + rng.choice(GIVEN_NAMES)


def _fullwidth(text: str) -> str:
    result = []
    for ch in text:
        code = ord(ch)
        if 0x21 <= code <= 0x7E:
            result.append(chr(code + 0xFEE0))
        elif ch == " ":
            result.append("　")
        else:
            result.append(ch)
    return "".join(result)


def _phone(rng: random.Random, index: int) -> str:
    base = "1" + rng.choice("3456789") + "".join(rng.choice("0123456789") for _ in range(9))
    if index in MISSING_PHONE:
        return ""
    if index in INVALID_PHONE_IDX:
        return INVALID_PHONES[index % len(INVALID_PHONES)]
    if index in FULLWIDTH_PHONE_IDX:
        return _fullwidth(base)
    if index in SEPARATED_PHONE_IDX:
        return f"{base[:3]}-{base[3:7]}-{base[7:]}"
    if index in PLUS86_PHONE_IDX:
        return f"+86 {base}"
    return base


def _email(rng: random.Random, index: int, name: str) -> str:
    if index in INVALID_EMAIL_IDX:
        return INVALID_EMAILS[index % len(INVALID_EMAILS)]
    handle = f"user{index:03d}"
    domain = rng.choice(["example.com", "test.cn", "mail.example.org"])
    email = f"{handle}@{domain}"
    if index in UPPER_EMAIL_IDX:
        email = email.upper()
    if index in PADDED_EMAIL_IDX:
        email = f"  {email} "
    return email


def _order_date(rng: random.Random, index: int) -> str:
    import datetime as dt

    if index in MISSING_DATE_IDX:
        return ""
    if index in INVALID_DATE_IDX:
        return INVALID_DATES[index % len(INVALID_DATES)]
    day = dt.date(2026, 3, 1) + dt.timedelta(days=index % 28)
    fmt = DATE_FORMATS[index % len(DATE_FORMATS)]
    return day.strftime(fmt)


def _amount(rng: random.Random, index: int) -> str:
    if index in MISSING_AMOUNT_IDX:
        return ""
    if index in OUTLIER_IDX:
        value = rng.choice([999999.0, 888888.0, 1500000.0])
    else:
        value = round(rng.uniform(19.9, 4999.0), 2)
    if index in CURRENCY_AMOUNT_IDX:
        symbol = rng.choice(["¥", "￥", "$", "€", "RMB "])
        return f"{symbol}{value:,.2f}"
    if index in FULLWIDTH_AMOUNT_IDX:
        return _fullwidth(f"{value:.2f}")
    if index in PAREN_AMOUNT_IDX:
        return f"({value:,.2f})"
    return f"{value:.2f}"


def build_rows() -> List[Dict[str, Any]]:
    rng = random.Random(SEED)
    rows: List[Dict[str, Any]] = []
    for index in range(DATA_ROWS):
        name = _name(rng)
        if index in DUP_INDICES:
            order_id = rows[index - 9]["订单号"]
        elif index in MISSING_ORDER_ID:
            order_id = ""
        else:
            order_id = f"SO20260301{index + 1:04d}"
        receiver = ""
        if index not in MISSING_RECEIVER_IDX:
            receiver = _name(rng)
            if index in FULLWIDTH_RECEIVER_IDX:
                receiver = _fullwidth(receiver)
        customer = name
        if index % 7 == 0:
            customer = f" {customer} "
        phone = _phone(rng, index)
        if index in DUP_INDICES and phone == "":
            # 重复行模拟“后补录的修正版本”，手机号应为完整可用值
            phone = "1" + rng.choice("356789") + "".join(rng.choice("0123456789") for _ in range(9))
        rows.append(
            {
                "订单号": order_id,
                "客户姓名": customer,
                "手机号": phone,
                "Ｅｍａｉｌ": _email(rng, index, name),
                "下单日期": _order_date(rng, index),
                "金额": _amount(rng, index),
                " 金额": f"{round(rng.uniform(19.9, 999.0), 2):.2f}" if index in AMOUNT_FALLBACK_IDX else "",
                "订单状态": STATUSES[index % len(STATUSES)],
                "收货人": receiver,
                "备注": NOTES[index % len(NOTES)],
                "内部标签": rng.choice(["A类", "B类", ""]),
            }
        )
    return rows


def write_xlsx(path: Path, rows: List[Dict[str, Any]]) -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "订单导出"
    sheet["A1"] = "2026年3月订单导出（系统原始导出，未经清洗）"
    sheet.merge_cells("A1:K1")
    sheet["A1"].font = Font(bold=True, size=13)
    sheet["A1"].alignment = Alignment(horizontal="left")
    sheet.append(HEADERS)

    for position, row in enumerate(rows, start=3):
        sheet.append([row[key] for key in FIELD_KEYS])
        if position in BLANK_ROW_POSITIONS:
            sheet.append([None] * len(HEADERS))

    # 合并单元格残留：同一客户跨两行合并（导出工具常见行为）
    sheet.merge_cells("B12:B13")
    sheet.merge_cells("B60:B61")

    junk = workbook.create_sheet("Sheet2")
    junk["A1"] = "导出参数"
    junk["A2"] = "导出人：系统定时任务"
    junk["A3"] = "导出时间：2026-03-01 02:15"
    junk["B1"] = "请勿手工修改本页"

    workbook.save(str(path))


def write_csv(path: Path, rows: List[Dict[str, Any]]) -> None:
    with path.open("w", encoding="gb18030", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(HEADERS)
        for position, row in enumerate(rows, start=1):
            writer.writerow([row[key] for key in FIELD_KEYS])
            if position in BLANK_ROW_POSITIONS:
                writer.writerow([""] * len(HEADERS))


def composition(rows: List[Dict[str, Any]]) -> List[tuple]:
    def count(predicate) -> int:
        return sum(1 for row in rows if predicate(row))

    return [
        ("数据行总数", len(rows)),
        ("重复订单号（沿用前序行的单号）", len(DUP_INDICES)),
        ("订单号为空", count(lambda r: r["订单号"] == "")),
        ("手机号为空", count(lambda r: r["手机号"] == "")),
        ("手机号格式非法", count(lambda r: r["手机号"] in INVALID_PHONES)),
        ("手机号为全角数字", len(FULLWIDTH_PHONE_IDX)),
        ("手机号含分隔符", len(SEPARATED_PHONE_IDX)),
        ("手机号带 +86 前缀", len(PLUS86_PHONE_IDX)),
        ("邮箱大小写混写", len(UPPER_EMAIL_IDX)),
        ("邮箱前后带空格", len(PADDED_EMAIL_IDX)),
        ("邮箱格式非法", len(INVALID_EMAIL_IDX)),
        ("日期四种格式混写", count(lambda r: r["下单日期"] != "") - len(INVALID_DATE_IDX)),
        ("日期非法/为空", len(INVALID_DATE_IDX) + len(MISSING_DATE_IDX)),
        ("金额带货币符号与千分位", len(CURRENCY_AMOUNT_IDX)),
        ("金额为全角数字", len(FULLWIDTH_AMOUNT_IDX)),
        ("金额为括号负数", len(PAREN_AMOUNT_IDX)),
        ("金额异常值（超大额）", len(OUTLIER_IDX)),
        ("金额缺失（其中 3 行由重名列补回）", len(MISSING_AMOUNT_IDX)),
        ("收货人为空", len(MISSING_RECEIVER_IDX)),
        ("收货人为全角字符", len(FULLWIDTH_RECEIVER_IDX)),
        ("全角/半角混杂备注", count(lambda r: "（全角括号备注）" in r["备注"] or "　" in r["备注"])),
        ("空行（整行无值）", len(BLANK_ROW_POSITIONS)),
    ]


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    examples = root / "examples"
    examples.mkdir(parents=True, exist_ok=True)
    rows = build_rows()
    write_xlsx(examples / "dirty_orders.xlsx", rows)
    write_csv(examples / "dirty_orders_gb18030.csv", rows)

    print(f"已生成：{examples / 'dirty_orders.xlsx'}")
    print(f"已生成：{examples / 'dirty_orders_gb18030.csv'}")
    print("")
    print("脏数据构成：")
    for label, value in composition(rows):
        print(f"  - {label:<34} {value}")


if __name__ == "__main__":
    main()
