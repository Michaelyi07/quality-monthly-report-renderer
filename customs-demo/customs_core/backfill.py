"""回填核心：拆子SKU / 单位换算 / 批次汇总 / 合并报关 / 勾稽校验 —— #1364 customs-demo

对应需求（模块二）：
- 组合商品拆子 SKU 并做品类归属判定与层级分配（HSCODE 归类建议）
- 「按套卖/按个买」场景的数量单位自动换算
- 同批多层次合并报关（同渠道，按品名/型号/关码/货源/单价分组）与部分报关
- 单批采购单拆多批发货的一致性检查 + 缺项/勾稽不符自动告警

设计（含 2026-09-11 代码审查修复）：
- 全部合成数据，零第三方依赖
- 换算表 CONF_UNIT_RATE 可配置（甲方提供）
- 合并报关分组 key 必须含 unit：套装按"套"申报、单件按"件"申报，计量单位不同绝不并入一组
- 单位换算异常（无换算关系）转为结构化告警而非崩溃
- CheckResult.ok 只表示"无错误"（缺项/勾稽错）；数量不符属于"告警"（可能是合法部分报关，
  需要人工确认但不阻断）——语义分离，避免误判
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .hs import suggest_hs

# ---------- 可配置换算表（单位换算：按套 -> 按个） ----------

CONF_UNIT_RATE = {
    "套件": {"件": 12},   # 1 套 = 12 件（演示）
    "组": {"件": 6},
}
# 甲方可在项目期扩展，如 {"箱": {"个": 24, "千克": 6.5}}


# ---------- 组合商品拆子 SKU ----------

@dataclass
class BomItem:
    """子 SKU 组成（一个组合商品包含多个子件）。"""
    sub_sku: str
    sub_name: str
    material: str
    use: str
    hs_suggest: str | None = None
    certainty: str = "unknown"
    qty_per_set: float = 1.0     # 每套含子件数量
    unit: str = "件"


@dataclass
class ComboProduct:
    combo_sku: str
    combo_name: str          # 套卖名称
    items: list[BomItem] = field(default_factory=list)

    def decompose(self, total_sets: float) -> list[dict]:
        """按套数拆出子件需求量。"""
        out = []
        for it in self.items:
            hs = suggest_hs(material=it.material, use=it.use, name=it.sub_name)
            it.hs_suggest, it.certainty = hs.hs_code, hs.certainty
            out.append({
                "sub_sku": it.sub_sku,
                "sub_name": it.sub_name,
                "qty_required": round(total_sets * it.qty_per_set, 2),
                "unit": it.unit,
                "hs_suggest": hs.hs_code,
                "certainty": hs.certainty,
            })
        return out


# ---------- 单位换算 ----------

def convert_quantity(qty: float, from_unit: str, to_unit: str) -> float:
    """单位换算：支持 套->件 / 组->件 等。返回换算后数量；无换算关系抛 ValueError。"""
    if from_unit == to_unit:
        return qty
    table = CONF_UNIT_RATE.get(from_unit, {})
    rate = table.get(to_unit)
    if rate is None:
        raise ValueError(f"无换算关系: {from_unit} -> {to_unit}（请在 CONF_UNIT_RATE 配置）")
    return round(qty * rate, 4)


# ---------- 台账行 ----------

@dataclass
class LedgerLine:
    """一条回填台账记录（FBA 发货批次维度）。"""
    record_id: str
    customs_name: str        # 报关品名（归一化后）
    hs_code: str
    quantity: float
    unit: str
    unit_price: float
    amount: float
    fba_no: str
    shipment_batch: str
    source_of_goods: str = "一般贸易"     # 国内货源
    remarks: str = ""


# ---------- 汇总与合并报关 ----------

def group_key(ln: LedgerLine, include_unit: bool = True) -> str:
    """合并报关分组键：品名 / 计量单位 / 关码 / 货源 / 单价。

    使用 \x1f（单元分隔符，ASCII 控制符，报关品名/单位/货源中不会出现）
    而非 "|"——品名本身可能包含竖线等符号，用常见分隔符会造成分组合并碰撞
    （审查 P2 修复 2026-09-11）。
    计量单位必含：套装(套)与单件(件)即使品名相同也绝不能并入同一合并报关组。
    """
    parts = [ln.customs_name, ln.hs_code, ln.source_of_goods, str(ln.unit_price)]
    if include_unit:
        parts.insert(1, ln.unit)
    return "\x1f".join(parts)


def group_consolidated(ledger: list[LedgerLine],
                       include_unit: bool = True) -> dict[str, list[LedgerLine]]:
    """合并报关分组：同渠道，按 品名/计量单位/型号(忽略)/关码/货源/单价 分组。

    需求原文「consolidated customs declarations across multiple batches/multiple FBA
    numbers (same channel, grouped by product name/model/customs code/source of
    goods/unit price)」；型号为可选字段，这里忽略型号分组（可配置开关）。
    """
    groups: dict[str, list[LedgerLine]] = {}
    for ln in ledger:
        key = group_key(ln, include_unit=include_unit)
        groups.setdefault(key, []).append(ln)
    return groups


@dataclass
class ConsolidationGroup:
    """一组合并报关行（跨批次/跨FBA）。"""
    key: str
    lines: list[LedgerLine] = field(default_factory=list)
    total_qty: float = 0.0
    total_amount: float = 0.0
    partial: bool = False      # 是否为部分报关（按箱段切分）
    box_segment: str = ""

    def summarize(self) -> dict:
        self.total_qty = round(sum(l.quantity for l in self.lines), 4)
        self.total_amount = round(sum(l.amount for l in self.lines), 2)
        return {
            "key": self.key,
            "customs_name": self.lines[0].customs_name if self.lines else "",
            "hs_code": self.lines[0].hs_code if self.lines else "",
            "unit": self.lines[0].unit if self.lines else "",
            "total_qty": self.total_qty,
            "total_amount": self.total_amount,
            "partial": self.partial,
            "box_segment": self.box_segment,
        }


def build_consolidations(ledger: list[LedgerLine]) -> list[ConsolidationGroup]:
    """把台账行组装成合并报关组，自动汇总数量/金额。"""
    out = []
    for key, lines in group_consolidated(ledger).items():
        g = ConsolidationGroup(key=key, lines=lines)
        g.summarize()
        out.append(g)
    return out


# ---------- 部分报关（按箱段） ----------

def split_partial_shipment(ledger: list[LedgerLine], box_segment: str,
                           segment_lines: list[str]) -> tuple[list[ConsolidationGroup], list[ConsolidationGroup]]:
    """部分报关：把台账行按"本段明细"切分为 (本段合并组, 剩余待报合并组)。

    返回两个合并组列表，都按 group_key 重新聚合，保证部分报关真正影响汇总层
    （修复：原实现只标记 remarks，汇总层空转）。
    未选中的行保持原状、归入剩余组；被选中的行打上箱段标记并归入本段组。
    """
    seg_ids = set(segment_lines)
    seg_rows: list[LedgerLine] = []
    remain_rows: list[LedgerLine] = []
    for ln in ledger:
        if ln.record_id in seg_ids:
            ln.remarks = (ln.remarks + f" [部分报关:{box_segment}]").strip()
            seg_rows.append(ln)
        else:
            remain_rows.append(ln)
    seg_groups = build_consolidations(seg_rows)
    for g in seg_groups:
        g.partial = True
        g.box_segment = box_segment
        g.summarize()
    remain_groups = build_consolidations(remain_rows)
    return seg_groups, remain_groups


# ---------- 勾稽校验（同批拆多批发货 / 缺项 / 勾稽不符） ----------

@dataclass
class CheckResult:
    ok: bool                 # False 仅当存在"错误"（缺必填/数量<=0/金额勾稽错）
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)   # 数量不符等需人工确认项（含合法部分报关）


def check_shipment_consistency(po_qty: float, po_unit: str,
                               shipped_lines: list[LedgerLine]) -> CheckResult:
    """单笔采购单拆多批发货：汇总发货数量应等于采购数量（同单位）。

    语义分离（2026-09-11 修复）：
    - errors  = 缺填必填/数量<=0/金额勾稽不符（阻断）
    - warnings = 发货总量 != 采购量（可能是合法部分报关，转人工确认，不阻断）
    - ok = errors 为空
    单位换算异常被捕获并作为 error 返回，不崩溃。
    """
    r = CheckResult(ok=True)
    total_shipped = 0.0
    for ln in shipped_lines:
        if not ln.customs_name or not ln.hs_code or ln.quantity <= 0:
            r.errors.append(f"[{ln.record_id}] 缺必填字段或数量<=0")
        if abs(ln.amount - round(ln.quantity * ln.unit_price, 2)) > 0.005:
            r.errors.append(f"[{ln.record_id}] 金额勾稽不符: {ln.amount} != "
                            f"{round(ln.quantity * ln.unit_price, 2)}")
        try:
            total_shipped += convert_quantity(ln.quantity, ln.unit, po_unit)
        except ValueError as e:
            r.errors.append(f"[{ln.record_id}] 单位换算失败: {e}")
    if abs(total_shipped - po_qty) > 0.005:
        r.warnings.append(f"发货总量 {total_shipped} {po_unit} != 采购量 {po_qty} {po_unit}（"
                          f"可能为部分报关，请人工确认）")
    if r.errors:
        r.ok = False
    return r