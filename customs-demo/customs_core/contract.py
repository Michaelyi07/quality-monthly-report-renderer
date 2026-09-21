"""采购合同生成与三名称一致性校验 —— #1364 customs-demo

对应需求（模块一）：自动生成采购合同；合同品名 = 发票品名 = 报关品名，强制一致；
数量/单位/规格锁定；合同要件检查与归档（供应商盖章回传）。

核心逻辑：
- ensure_three_names_consistent(): 对同一笔的 合同品名/发票品名/报关品名 做归一化后必须一致
- generate_contract(): 基于已锁定要素（品名/HSCODE/数量/单位/单价/金额）生成合同文本
- ContractChecklist: 要件检查（编号/日期/双方抬头/品名/数量/金额/签章位）
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from .normalize import normalize_name


@dataclass
class ContractLine:
    """合同单项（已锁定要素）。"""
    product_name: str       # 报关品名（归一化后）
    hs_code: str
    quantity: float
    unit: str
    unit_price: float
    amount: float           # = quantity * unit_price
    spec: str = ""          # 规格（单位换算前锁定）

    def validate(self) -> list[str]:
        errs: list[str] = []
        if self.quantity <= 0:
            errs.append("quantity must > 0")
        if self.unit_price < 0:
            errs.append("unit_price must >= 0")
        if not self.product_name or not self.hs_code:
            errs.append("product_name and hs_code required")
        # 金额勾稽：amount 必须等于 数量×单价（四舍五入到分）
        expect = round(self.quantity * self.unit_price, 2)
        if abs(self.amount - expect) > 0.005:
            errs.append(f"amount {self.amount} != quantity*unit_price {expect}")
        return errs


def ensure_three_names_consistent(contract_name: str, invoice_name: str,
                                  customs_name: str) -> list[str]:
    """三名称强制一致性：归一化后必须两两相等。

    返回值：不一致错误列表（空 = 通过）
    """
    norm = lambda s: normalize_name(s) if s else ""
    a, b, c = norm(contract_name), norm(invoice_name), norm(customs_name)
    errs: list[str] = []
    if a != b:
        errs.append(f"合同名[{contract_name}] != 发票名[{invoice_name}]")
    if b != c:
        errs.append(f"发票名[{invoice_name}] != 报关名[{customs_name}]")
    if a != c:
        errs.append(f"合同名[{contract_name}] != 报关名[{customs_name}]")
    return errs


@dataclass
class Contract:
    contract_no: str
    supplier: str
    buyer: str
    contract_date: str
    lines: list[ContractLine] = field(default_factory=list)
    checklist: list[str] = field(default_factory=list)
    status: str = "draft"   # draft -> pending_stamp -> archived

    def total_amount(self) -> float:
        return round(sum(l.amount for l in self.lines), 2)

    def run_checklist(self) -> list[str]:
        """要件检查：编号/日期/双方抬头/品名/数量/金额/签章位。"""
        errs: list[str] = []
        if not self.contract_no:
            errs.append("缺少合同编号")
        if not self.contract_date:
            errs.append("缺少合同日期")
        if not self.supplier or not self.buyer:
            errs.append("缺少买卖双方抬头")
        if not self.lines:
            errs.append("缺少合同条目")
        for li in self.lines:
            errs.extend(f"条目[{li.product_name}]: {e}" for e in li.validate())
        if self.total_amount() <= 0:
            errs.append("合同金额必须 > 0")
        self.checklist = errs
        return errs


def generate_contract(contract_no: str, supplier: str, buyer: str,
                      lines: list[ContractLine], contract_date: str | None = None) -> Contract:
    """生成合同并执行要件检查。"""
    c = Contract(
        contract_no=contract_no,
        supplier=supplier,
        buyer=buyer,
        contract_date=contract_date or date.today().isoformat(),
        lines=lines,
    )
    c.run_checklist()
    return c


def render_contract_text(c: Contract) -> str:
    """渲染合同文本（可落盘/归档）。"""
    if c.checklist:
        raise ValueError("合同要件未通过检查，无法归档: " + "; ".join(c.checklist))
    lines = [f"采购合同 {c.contract_no}", f"日期: {c.contract_date}",
             f"买方: {c.buyer}", f"卖方: {c.supplier}", "-" * 40]
    for li in c.lines:
        lines.append(f"{li.product_name} | HS {li.hs_code} | {li.quantity} {li.unit} "
                     f"x {li.unit_price} = {li.amount:.2f}")
    lines.append("-" * 40)
    lines.append(f"合计金额: {c.total_amount():.2f}")
    lines.append("签章位: 买方盖章 ______  卖方盖章 ______")
    return "\n".join(lines)