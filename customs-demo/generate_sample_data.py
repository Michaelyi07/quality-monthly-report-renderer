"""生成 #1364 customs-demo 合成示例数据（全部虚构，不含任何客户真实数据）"""

from __future__ import annotations

import json
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"


def main() -> None:
    # 1. 原始品名集合（含品牌词/杂词，验证归一化+归并）
    raw_names = [
        {"name": "AlphaTech 新款304不锈钢餐具套装12件", "hs_code": "8215.9900", "material": "不锈钢", "use": "餐具", "unit": "套"},
        {"name": "304不锈钢餐具套装 12件", "hs_code": "8215.9900", "material": "不锈钢", "use": "餐具", "unit": "套"},
        {"name": "Nova 升级版 便携塑料收纳盒 3L 黑色", "hs_code": "3924.9090", "material": "塑料", "use": "收纳", "unit": "个"},
        {"name": "便携塑料收纳盒 3L", "hs_code": "3924.9090", "material": "塑料", "use": "收纳", "unit": "个"},
        {"name": "Pure10 玻璃保温杯 500ml 白色", "hs_code": "7013.3700", "material": "玻璃", "use": "杯", "unit": "个"},
        {"name": "玻璃保温杯 500ml", "hs_code": "7013.3700", "material": "玻璃", "use": "杯", "unit": "个"},
        {"name": "硅胶儿童饭勺 4件套", "hs_code": "3924.9090", "material": "硅胶", "use": "厨具", "unit": "套"},
        {"name": "五金厨房挂钩架 加厚", "hs_code": "7323.9300", "material": "五金", "use": "厨具", "unit": "个"},
        {"name": "纸质包装盒 定制 促销", "hs_code": "4819.1000", "material": "纸", "use": "包装", "unit": "个"},
    ]
    (DATA / "raw_products.json").write_text(
        json.dumps(raw_names, ensure_ascii=False, indent=2), encoding="utf-8")

    # 2. 组合商品拆子 SKU
    combo = {
        "combo_sku": "CB-1001",
        "combo_name": "304不锈钢餐具套装12件",
        "items": [
            {"sub_sku": "S-001", "sub_name": "不锈钢餐刀", "material": "不锈钢", "use": "餐具", "qty_per_set": 4, "unit": "件"},
            {"sub_sku": "S-002", "sub_name": "不锈钢餐叉", "material": "不锈钢", "use": "餐具", "qty_per_set": 4, "unit": "件"},
            {"sub_sku": "S-003", "sub_name": "不锈钢汤勺", "material": "不锈钢", "use": "餐具", "qty_per_set": 4, "unit": "件"},
        ],
    }
    (DATA / "combo_products.json").write_text(
        json.dumps([combo], ensure_ascii=False, indent=2), encoding="utf-8")

    # 3. 台账行（跨批次/跨 FBA，验证合并报关与部分报关）
    ledger = [
        {"record_id": "R101", "customs_name": "不锈钢餐刀", "hs_code": "8215.9900", "quantity": 12, "unit": "件",
         "unit_price": 1.20, "amount": 14.40, "fba_no": "FBA-1", "shipment_batch": "B1", "source_of_goods": "一般贸易"},
        {"record_id": "R102", "customs_name": "不锈钢餐刀", "hs_code": "8215.9900", "quantity": 12, "unit": "件",
         "unit_price": 1.20, "amount": 14.40, "fba_no": "FBA-2", "shipment_batch": "B2", "source_of_goods": "一般贸易"},
        {"record_id": "R103", "customs_name": "不锈钢餐叉", "hs_code": "8215.9900", "quantity": 12, "unit": "件",
         "unit_price": 1.10, "amount": 13.20, "fba_no": "FBA-1", "shipment_batch": "B1", "source_of_goods": "一般贸易"},
        {"record_id": "R104", "customs_name": "不锈钢汤勺", "hs_code": "8215.9900", "quantity": 12, "unit": "件",
         "unit_price": 1.00, "amount": 12.00, "fba_no": "FBA-1", "shipment_batch": "B1", "source_of_goods": "一般贸易"},
        {"record_id": "R105", "customs_name": "便携塑料收纳盒", "hs_code": "3924.9090", "quantity": 24, "unit": "个",
         "unit_price": 0.45, "amount": 10.80, "fba_no": "FBA-3", "shipment_batch": "B3", "source_of_goods": "一般贸易"},
        {"record_id": "R106", "customs_name": "玻璃保温杯", "hs_code": "7013.3700", "quantity": 6, "unit": "个",
         "unit_price": 3.00, "amount": 18.00, "fba_no": "FBA-4", "shipment_batch": "B4", "source_of_goods": "一般贸易"},
    ]
    (DATA / "ledger.json").write_text(
        json.dumps(ledger, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"合成数据已生成: {DATA}")


if __name__ == "__main__":
    main()