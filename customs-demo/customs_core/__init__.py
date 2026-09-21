"""customs_core —— #1364 报关回填自动化核心逻辑（纯标准库）"""

from .normalize import consolidate, normalize_name, strip_brand_words
from .hs import HsSuggest, suggest_hs
from .contract import Contract, ContractLine, generate_contract, render_contract_text, ensure_three_names_consistent
from .backfill import (
    BomItem, CheckResult, ComboProduct, ConsolidationGroup, LedgerLine,
    build_consolidations, check_shipment_consistency, convert_quantity,
    group_consolidated, split_partial_shipment,
)

__all__ = [
    "consolidate", "normalize_name", "strip_brand_words",
    "HsSuggest", "suggest_hs",
    "Contract", "ContractLine", "generate_contract", "render_contract_text",
    "ensure_three_names_consistent",
    "BomItem", "CheckResult", "ComboProduct", "ConsolidationGroup", "LedgerLine",
    "build_consolidations", "check_shipment_consistency", "convert_quantity",
    "group_consolidated", "split_partial_shipment",
]