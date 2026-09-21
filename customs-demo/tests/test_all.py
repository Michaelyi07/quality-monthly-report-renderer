"""#1364 customs-demo 测试套件（unittest，零第三方依赖）

运行： python -m unittest discover -s tests -v
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from customs_core.normalize import consolidate, normalize_name, strip_brand_words  # noqa: E402
from customs_core.hs import suggest_hs  # noqa: E402
from customs_core.contract import (  # noqa: E402
    ContractLine, ensure_three_names_consistent, generate_contract, render_contract_text,
)
from customs_core.backfill import (  # noqa: E402
    ComboProduct, BomItem, LedgerLine, build_consolidations, check_shipment_consistency,
    convert_quantity, group_consolidated, split_partial_shipment,
)


def _line(rid: str, name: str = "不锈钢餐刀", hs: str = "8215.9900", qty: float = 12,
          unit: str = "件", price: float = 1.2, amount: float | None = None,
          fba: str = "FBA-1", batch: str = "B1") -> LedgerLine:
    amt = amount if amount is not None else round(qty * price, 2)
    return LedgerLine(record_id=rid, customs_name=name, hs_code=hs, quantity=qty, unit=unit,
                      unit_price=price, amount=amt, fba_no=fba, shipment_batch=batch)


# ---------------- normalize ----------------

class TestNormalize(unittest.TestCase):
    def test_strip_brand(self):
        self.assertEqual(strip_brand_words("AlphaTech 不锈钢餐刀"), "不锈钢餐刀")

    def test_generic_suffix_word_not_butchered(self):
        # 通用后缀词不误删真实品名（审查 P0 回归：Professional/supermarket 不得被破坏）
        self.assertEqual(strip_brand_words("Professional"), "Professional")
        self.assertEqual(strip_brand_words("supermarket"), "supermarket")
        self.assertEqual(strip_brand_words("Ultra 不锈钢餐刀"), "Ultra 不锈钢餐刀")  # Ultra 不在表

    def test_cn_brand_word_only_standalone(self):
        # 中文品牌词仅独立出现才移除：不破坏"优品旗舰店"这类真实组合词
        self.assertEqual(strip_brand_words("优品旗舰店"), "优品旗舰店")
        self.assertEqual(strip_brand_words("优品 收纳盒"), "收纳盒")

    def test_strip_noise(self):
        # "3L" 是容积整体单位，去杂词后保留；CJK/数字边界只在数字后补空格不拆 3L
        self.assertEqual(normalize_name("Nova 升级版 便携塑料收纳盒 3L 黑色"), "便携塑料收纳盒 3L")

    def test_cjk_alnum_boundary_pad(self):
        # 中文与数字之间补空格，保证"套装12件" 与 "套装 12件" 归一化一致
        self.assertEqual(normalize_name("304不锈钢餐具套装12件"), "304 不锈钢餐具套装 12 件")
        self.assertEqual(normalize_name("不锈钢餐具套装 12件"), "不锈钢餐具套装 12 件")

    def test_fullwidth_halfwidth(self):
        self.assertEqual(normalize_name("ＡＢＣ １２３"), "ABC 123")

    def test_consolidate_merge_same(self):
        raw = [
            {"name": "AlphaTech 新款304不锈钢餐具套装12件", "hs_code": "8215.9900",
             "material": "不锈钢", "use": "餐具", "unit": "套"},
            {"name": "304不锈钢餐具套装 12件", "hs_code": "8215.9900",
             "material": "不锈钢", "use": "餐具", "unit": "套"},
        ]
        kb = consolidate(raw)
        # 两款原始品名归一化后应归并为一个唯一品名
        self.assertEqual(len(kb), 1)
        entry = next(iter(kb.values()))
        self.assertEqual(len(entry.source_names), 2)

    def test_consolidate_keep_distinct(self):
        raw = [
            {"name": "不锈钢餐刀", "material": "不锈钢", "use": "餐具", "unit": "件"},
            {"name": "便携塑料收纳盒", "material": "塑料", "use": "收纳", "unit": "个"},
        ]
        kb = consolidate(raw)
        self.assertEqual(len(kb), 2)

    def test_consolidate_material_mismatch_alias(self):
        raw = [
            {"name": "Nova 收纳盒", "material": "塑料", "use": "收纳", "unit": "个"},
            {"name": "收纳盒", "material": "纸", "use": "收纳", "unit": "个"},
        ]
        kb = consolidate(raw)
        self.assertEqual(len(kb), 1)
        entry = next(iter(kb.values()))
        self.assertTrue(any("材质不一致" in a for a in entry.aliases))

    def test_consolidate_unit_mismatch_not_merged(self):
        # 计量单位不同（套 vs 件）绝不归并：套件与单件是两种申报单位（审查 P1 回归）
        raw = [
            {"name": "不锈钢餐具套装12件", "material": "不锈钢", "use": "餐具", "unit": "套"},
            {"name": "不锈钢餐具 12件", "material": "不锈钢", "use": "餐具", "unit": "件"},
        ]
        kb = consolidate(raw)
        self.assertEqual(len(kb), 2)  # 不合并
        for k, v in kb.items():
            self.assertTrue(any("单位不一致" in a for a in v.aliases) or len(v.source_names) == 1)


# ---------------- hs ----------------

class TestHs(unittest.TestCase):
    def test_exact_match(self):
        s = suggest_hs(material="不锈钢", use="餐具")
        self.assertEqual(s.certainty, "exact")
        self.assertEqual(s.hs_code, "8215.9900")

    def test_multi_candidates(self):
        # 塑料+收纳 同时命中(塑料,收纳) 与(硅胶,厨具)无，但(塑料,收纳)唯一 -> exact
        s = suggest_hs(material="塑料", use="收纳")
        self.assertEqual(s.hs_code, "3924.9090")

    def test_unknown(self):
        s = suggest_hs(material="未知", use="未知")
        self.assertEqual(s.certainty, "unknown")
        self.assertIsNone(s.hs_code)

    def test_combo_items_get_hs(self):
        combo = ComboProduct(combo_sku="CB-1001", combo_name="餐具套装",
                             items=[BomItem(sub_sku="S1", sub_name="不锈钢餐刀",
                                            material="不锈钢", use="餐具",
                                            qty_per_set=4, unit="件")])
        sub = combo.decompose(total_sets=3)
        self.assertEqual(sub[0]["hs_suggest"], "8215.9900")
        self.assertEqual(sub[0]["qty_required"], 12)


# ---------------- contract ----------------

class TestContract(unittest.TestCase):
    def test_three_names_consistent_ok(self):
        errs = ensure_three_names_consistent("不锈钢餐叉", "不锈钢餐叉", "不锈钢餐叉")
        self.assertEqual(errs, [])

    def test_three_names_mismatch(self):
        errs = ensure_three_names_consistent("AlphaTech 304不锈钢餐具套装12件",
                                             "不锈钢餐具套装", "不锈钢餐具套装")
        self.assertNotEqual(errs, [])

    def test_generate_contract_valid(self):
        line = ContractLine(product_name="不锈钢餐叉", hs_code="8215.9900",
                            quantity=144, unit="件", unit_price=1.10, amount=158.40)
        c = generate_contract("HT-01", "供应商A", "买方B", [line], "2026-09-11")
        self.assertEqual(c.checklist, [])
        self.assertEqual(c.total_amount(), 158.40)

    def test_generate_contract_invalid_qty(self):
        line = ContractLine(product_name="不锈钢餐叉", hs_code="8215.9900",
                            quantity=0, unit="件", unit_price=1.10, amount=0)
        c = generate_contract("HT-02", "供应商A", "买方B", [line])
        self.assertNotEqual(c.checklist, [])

    def test_render_blocked_on_unchecked(self):
        line = ContractLine(product_name="", hs_code="", quantity=0, unit="件",
                            unit_price=0, amount=0)
        cc = generate_contract("HT-03", "A", "B", [line])
        self.assertNotEqual(cc.checklist, [])
        with self.assertRaises(ValueError):
            render_contract_text(cc)


# ---------------- backfill ----------------

class TestBackfill(unittest.TestCase):
    def test_convert_quantity(self):
        self.assertEqual(convert_quantity(3, "套件", "件"), 36)
        with self.assertRaises(ValueError):
            convert_quantity(3, "箱", "件")

    def test_group_consolidated(self):
        rows = [
            _line("R1", name="不锈钢餐刀", qty=12, fba="FBA-1", batch="B1"),
            _line("R2", name="不锈钢餐刀", qty=12, fba="FBA-2", batch="B2"),
            _line("R3", name="不锈钢餐叉", qty=12, fba="FBA-1", batch="B1"),
        ]
        groups = group_consolidated(rows)
        # 同品名/同关码/同货源/同单价 -> 合并为2组（餐刀1组、餐叉1组）
        self.assertEqual(len(groups), 2)
        key_knife = [k for k in groups if "不锈钢餐刀" in k][0]
        self.assertEqual(len(groups[key_knife]), 2)

    def test_build_consolidations_summary(self):
        rows = [
            _line("R1", name="不锈钢餐刀", qty=12),
            _line("R2", name="不锈钢餐刀", qty=12),
        ]
        gs = build_consolidations(rows)
        self.assertEqual(len(gs), 1)
        self.assertEqual(gs[0].total_qty, 24)
        self.assertEqual(gs[0].total_amount, 28.80)

    def test_check_consistency_ok(self):
        rows = [_line("R1", qty=12), _line("R2", qty=12), _line("R3", qty=12), _line("R4", qty=12)]
        r = check_shipment_consistency(48, "件", rows)
        self.assertTrue(r.ok)

    def test_check_consistency_warn_qty(self):
        rows = [_line("R1", qty=12), _line("R2", qty=12)]  # 发货 24 件
        r = check_shipment_consistency(48, "件", rows)     # 采购 48 件 -> 数量不符告警
        self.assertTrue(r.ok)          # 无错误（缺项/勾稽），只是发货量<采购量 -> 告警不阻断
        self.assertEqual(len(r.warnings), 1)

    def test_check_consistency_amount_mismatch(self):
        rows = [_line("R1", qty=12, amount=99.0)]  # 12*1.2=14.4 != 99
        r = check_shipment_consistency(12, "件", rows)
        self.assertFalse(r.ok)
        self.assertEqual(len(r.errors), 1)

    def test_check_consistency_convert_failure(self):
        # 无换算关系的单位：转 error 而非崩溃（审查 P1 回归）
        rows = [_line("R1", qty=1, unit="箱", amount=14.4)]
        r = check_shipment_consistency(12, "件", rows)
        self.assertFalse(r.ok)
        self.assertTrue(any("单位换算失败" in e for e in r.errors))

    def test_group_key_includes_unit(self):
        # 同品名不同计量单位（套 vs 件）绝不能并入同一合并报关组（审查 P1 回归）
        a = _line("R1", name="不锈钢餐具套装", qty=1, unit="套", price=12.0, amount=12.0)
        b = _line("R2", name="不锈钢餐具套装", qty=12, unit="件", price=1.0, amount=12.0, fba="FBA-2", batch="B2")
        groups = group_consolidated([a, b])
        self.assertEqual(len(groups), 2)

    def test_group_key_no_pipe_collision(self):
        # 品名含 "|" 与不含 "|" 但引用不同货物的记录不得碰撞（审查 P2 回归）
        a = _line("R1", name="A|B", qty=1, unit="件", price=1.0, amount=1.0)
        # 构造一个名义上可能碰撞的对照：品名不同但同为 "件/关码/货源/单价" 也要分开
        b = _line("R2", name="A", qty=1, unit="件", price=1.0, amount=1.0, fba="FBA-2", batch="B2")
        groups = group_consolidated([a, b])
        self.assertEqual(len(groups), 2)

    def test_partial_shipment(self):
        rows = [_line("R1"), _line("R2"), _line("R3")]
        seg, remain = split_partial_shipment(rows, "箱段A", ["R1", "R3"])
        self.assertEqual(len(seg), 1)                # R1/R3 同键 -> 合为一组
        self.assertEqual(seg[0].total_qty, 24)       # 12+12
        self.assertTrue(seg[0].partial)
        self.assertEqual(seg[0].box_segment, "箱段A")
        self.assertEqual(len(remain), 1)             # R2 剩余组
        self.assertEqual(remain[0].total_qty, 12)
        self.assertFalse(remain[0].partial)


if __name__ == "__main__":
    unittest.main()