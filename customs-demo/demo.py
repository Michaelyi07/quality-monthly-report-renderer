"""#1364 customs-demo 端到端演示

演示链路（模块一 + 模块二核心）：
1. 品名归一化归并（去品牌词/杂词）-> 沉淀知识库
2. HSCODE 归类建议（新品走供应商确认流）
3. 组合商品拆子 SKU + 单位换算
4. 采购合同生成 + 三名称一致性 + 要件检查
5. 台账回填 + 合并报关分组 + 部分报关
6. 拆批一致性/勾稽校验告警
"""

from __future__ import annotations

import sys
import json
from pathlib import Path

# Windows 中文环境兜底：默认 GBK 代码页下，重定向/管道输出遇到 ✓ 等
# GBK 外字符会抛 UnicodeEncodeError。统一把 stdout 切到 UTF-8 并降级替换。
def _force_utf8_stdout() -> None:
    for stream in (sys.stdout, sys.stderr):
        enc = getattr(stream, "encoding", "") or ""
        if enc.lower().replace("-", "") not in ("utf8", "utf"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (AttributeError, ValueError):
                pass  # 非 TextIOWrapper（如已被替换）则跳过

_force_utf8_stdout()

from customs_core.normalize import consolidate
from customs_core.hs import suggest_hs
from customs_core.contract import (
    ContractLine, ensure_three_names_consistent, generate_contract, render_contract_text,
)
from customs_core.backfill import (
    ComboProduct, BomItem, LedgerLine, build_consolidations,
    check_shipment_consistency, convert_quantity, split_partial_shipment,
)

DATA = Path(__file__).resolve().parent / "data"


def _load(name: str):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def main() -> None:
    print("=" * 60)
    print("#1364 报关回填自动化 · 端到端演示（合成数据）")
    print("=" * 60)

    # ---------- 1. 品名归一化归并 ----------
    print("\n[1] 品名归一化与归并（模块一）")
    raw = _load("raw_products.json")
    kb = consolidate(raw)
    print(f"  原始 {len(raw)} 条 -> 归并后 {len(kb)} 个唯一品名")
    for norm, p in list(kb.items())[:4]:
        print(f"  ✓ {norm}  <hs {p.hs_code} | {p.material}/{p.use}/{p.unit}> 合并自 {len(p.source_names)} 条")

    # ---------- 2. HSCODE 归类建议 ----------
    print("\n[2] HSCODE 归类建议（新品走确认流）")
    for mat, use in [("塑料", "收纳"), ("不锈钢", "餐具"), ("陶瓷", "餐具"), ("未知材质", "收纳")]:
        s = suggest_hs(material=mat, use=use)
        print(f"  {mat}+{use} -> {s.hs_code} ({s.certainty}) {s.reason}")

    # ---------- 3. 组合商品拆子 SKU + 单位换算 ----------
    print("\n[3] 组合商品拆子 SKU + 单位换算（模块二）")
    combo_raw = _load("combo_products.json")[0]
    combo = ComboProduct(combo_sku=combo_raw["combo_sku"], combo_name=combo_raw["combo_name"],
                         items=[BomItem(**it) for it in combo_raw["items"]])
    sub = combo.decompose(total_sets=3)
    for it in sub:
        print(f"  {it['sub_sku']} {it['sub_name']} x{it['qty_required']}{it['unit']} -> hs {it['hs_suggest']} ({it['certainty']})")
    q = convert_quantity(3, "套件", "件")
    print(f"  单位换算: 3套件 -> {q}件")

    # ---------- 4. 合同生成 + 三名称一致性 ----------
    print("\n[4] 采购合同生成 + 三名称一致性（模块一）")
    ok = ensure_three_names_consistent("不锈钢餐叉", "不锈钢餐叉", "不锈钢餐叉")
    bad = ensure_three_names_consistent("AlphaTech 304不锈钢餐具套装12件", "不锈钢餐具套装 12件", "不锈钢餐具套装")
    print(f"  一致情形 errs={ok}；品牌/杂词差异情形 errs={bad}")
    line = ContractLine(product_name="不锈钢餐叉", hs_code="8215.9900", quantity=144, unit="件",
                        unit_price=1.10, amount=158.40)
    c = generate_contract("HT-20260911-001", "Nova 供应链有限公司", "Shenzhen Export Co., Ltd.",
                          [line])
    print(f"  合同 generate errs={c.checklist}")
    print("  ---合同文本---")
    print("\n".join("  " + ln for ln in render_contract_text(c).splitlines()))

    # ---------- 5. 台账回填 + 合并报关 + 部分报关 ----------
    print("\n[5] 台账回填 + 合并报关 + 部分报关（模块二）")
    rows = [LedgerLine(**d) for d in _load("ledger.json")]
    groups = build_consolidations(rows)
    print(f"  台账 {len(rows)} 行 -> 合并报关组 {len(groups)} 组")
    for g in groups:
        s = g.summarize()
        print(f"  ✓ {s['customs_name']} hs{s['hs_code']} qty={s['total_qty']}{s['unit']} "
              f"amt={s['total_amount']} partial={s['partial']}")
    seg, remain = split_partial_shipment(rows, "箱段A", ["R101", "R102"])
    print(f"  部分报关: 箱段A 本段 {len(seg)} 组 / 剩余 {len(remain)} 组")
    for g in seg:
        s = g.summarize()
        print(f"    ✓ 本段[{s['box_segment']}] {s['customs_name']} qty={s['total_qty']}{s['unit']} partial={s['partial']}")
    for g in remain:
        s = g.summarize()
        print(f"    · 剩余 {s['customs_name']} qty={s['total_qty']}{s['unit']} partial={s['partial']}\n")

    # ---------- 6. 一致性/勾稽校验 ----------
    print("\n[6] 拆批一致性 + 勾稽校验告警（模块二）")
    r_ok = check_shipment_consistency(48, "件", rows[:4])       # 4批共48件 == 采购48 -> 通过
    r_warn = check_shipment_consistency(24, "件", rows[:4])     # 只发出48中的24 -> 数量不符告警(可能部分报关)
    bad_rows = [LedgerLine(record_id="R-X", customs_name="不锈钢餐刀", hs_code="8215.9900",
                           quantity=12, unit="件", unit_price=1.20, amount=99.00,  # 金额勾稽错
                           fba_no="FBA-X", shipment_batch="BX")]
    r_err = check_shipment_consistency(12, "件", bad_rows)      # 金额勾稽不符 -> 错误
    print(f"  PO=48: ok={r_ok.ok} warn={r_ok.warnings} err={r_ok.errors}")
    print(f"  PO=24: ok={r_warn.ok} warn={r_warn.warnings} err={r_warn.errors}")
    print(f"  勾稽错: ok={r_err.ok} warn={r_err.warnings} err={r_err.errors}")

    print("\n演示完毕。全部使用合成数据，未连接任何真实系统。")


if __name__ == "__main__":
    main()