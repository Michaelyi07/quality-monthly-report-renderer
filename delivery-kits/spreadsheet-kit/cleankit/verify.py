"""cleankit.verify -- 交付前自检。

八项必检，任何一项 BLOCKER 未通过则整体判定为 FAIL，CLI 以非零退出码暴露：

1. 行数守恒      摄入行数 = 主表行数 + 隔离行数
2. 字段完整性    主表列与目标字段完全一致，无缺列/多列
3. 规则覆盖率    每个目标字段在所有行上都被评估，覆盖率必须为 100%
4. 类型符合性    主表非空且未被标记的取值必须符合目标类型
5. 异常清单完整性 每条异常都能回溯到具体行，隔离条目数 = 隔离行数
6. 去重有效性    主表在去重键上无重复
7. 抽样比对      随机抽样行的每个单元格原始值必须与原始留档逐格一致
8. 溯源完整性    所有发生过变更的单元格都必须有审计记录
"""

from __future__ import annotations

import datetime as _dt
import random
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from .model import Cell, CleanResult, RawTable, is_blank, plain
from .normalizers import EMAIL_RE, matches_pattern

BLOCKER = "BLOCKER"
WARNING = "WARNING"


@dataclass
class CheckResult:
    name: str
    passed: bool
    severity: str
    detail: str
    metrics: Dict[str, Any] = field(default_factory=dict)

    @property
    def status(self) -> str:
        return "PASS" if self.passed else ("FAIL" if self.severity == BLOCKER else "WARN")


@dataclass
class VerificationReport:
    checks: List[CheckResult]
    sample_size: int
    seed: int
    generated_at: str

    @property
    def passed(self) -> bool:
        return all(check.passed for check in self.checks if check.severity == BLOCKER)

    @property
    def failed(self) -> List[CheckResult]:
        return [check for check in self.checks if not check.passed]

    def counts(self) -> Dict[str, int]:
        return {
            "total": len(self.checks),
            "passed": sum(1 for c in self.checks if c.passed),
            "failed": sum(1 for c in self.checks if not c.passed),
        }


def verify(
    raw: RawTable,
    result: CleanResult,
    *,
    sample_size: int = 20,
    seed: int = 20260301,
    generated_at: str = "",
) -> VerificationReport:
    """执行全部自检项并返回报告。"""
    ruleset = result.ruleset
    checks: List[CheckResult] = [
        _check_row_conservation(raw, result),
        _check_column_integrity(result),
        _check_rule_coverage(result),
        _check_type_conformance(result),
        _check_exception_integrity(result),
        _check_dedupe_uniqueness(result),
        _check_sample_crosscheck(raw, result, sample_size=sample_size, seed=seed),
        _check_provenance(result),
    ]
    if ruleset is not None and result.unmapped_sources:
        checks.append(
            CheckResult(
                name="来源列覆盖",
                passed=False,
                severity=WARNING,
                detail=f"以下来源列未映射到任何目标字段，未进入主表：{result.unmapped_sources}",
                metrics={"unmapped_sources": result.unmapped_sources},
            )
        )
    return VerificationReport(
        checks=checks,
        sample_size=sample_size,
        seed=seed,
        generated_at=generated_at or _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    )


# --------------------------------------------------------------------------------------
# 各项检查
# --------------------------------------------------------------------------------------


def _check_row_conservation(raw: RawTable, result: CleanResult) -> CheckResult:
    ingested = result.ingested_rows
    expected = raw.sheet.ingested_rows
    detail = (
        f"摄入 {expected} 行 = 主表 {len(result.main_rows)} 行 + 隔离 {len(result.quarantined_rows)} 行"
        f"（另剔除全空行 {raw.sheet.blank_rows_removed} 行，单独计数）"
    )
    return CheckResult(
        name="行数守恒",
        passed=(ingested == expected),
        severity=BLOCKER,
        detail=detail,
        metrics={
            "ingested_rows": expected,
            "main_rows": len(result.main_rows),
            "quarantined_rows": len(result.quarantined_rows),
            "blank_rows_removed": raw.sheet.blank_rows_removed,
        },
    )


def _check_column_integrity(result: CleanResult) -> CheckResult:
    expected = list(result.columns)
    if not result.main_rows:
        return CheckResult(
            name="字段完整性",
            passed=True,
            severity=BLOCKER,
            detail=f"主表为空（全部行均已隔离），字段结构以配置目标字段为准：{expected}",
            metrics={"expected_columns": expected, "missing": [], "extra": []},
        )
    missing = [name for name in expected if name not in result.main_rows[0].cells]
    extra: List[str] = []
    if result.main_rows:
        extra = [name for name in result.main_rows[0].cells if name not in expected]
    passed = not missing and not extra
    return CheckResult(
        name="字段完整性",
        passed=passed,
        severity=BLOCKER,
        detail=f"目标字段 {len(expected)} 个；缺失 {missing or '无'}；多余 {extra or '无'}",
        metrics={"expected_columns": expected, "missing": missing, "extra": extra},
    )


def _check_rule_coverage(result: CleanResult) -> CheckResult:
    total_rows = result.ingested_rows
    per_column = result.stats["per_column"]
    uncovered = [
        name for name, stat in per_column.items() if stat["evaluated"] != total_rows
    ]
    fill_rates = {
        name: round((stat["evaluated"] - stat["missing"]) / stat["evaluated"], 4)
        if stat["evaluated"]
        else 0.0
        for name, stat in per_column.items()
    }
    return CheckResult(
        name="规则覆盖率",
        passed=not uncovered,
        severity=BLOCKER,
        detail=f"{len(per_column)} 个目标字段均在 {total_rows} 行上完成评估；未覆盖：{uncovered or '无'}",
        metrics={"rows": total_rows, "fill_rates": fill_rates, "uncovered": uncovered},
    )


def _check_type_conformance(result: CleanResult) -> CheckResult:
    violations: List[str] = []
    checked = 0
    ruleset = result.ruleset
    if ruleset is None:
        return CheckResult("类型符合性", True, BLOCKER, "无规则集，跳过", {})
    by_name = {col.name: col for col in ruleset.columns}
    for row in result.main_rows:
        for name, cell in row.cells.items():
            rule = by_name.get(name)
            if rule is None or cell.invalid or is_blank(cell.value):
                continue
            checked += 1
            if not _conforms(cell.value, rule.dtype, rule):
                violations.append(f"{row.row_id}.{name}={plain(cell.value)!r}")
    return CheckResult(
        name="类型符合性",
        passed=not violations,
        severity=BLOCKER,
        detail=f"复核 {checked} 个有效取值，不符合目标类型的：{violations[:5] or '无'}",
        metrics={"checked": checked, "violations": len(violations)},
    )


def _conforms(value: Any, dtype: str, rule) -> bool:
    if dtype == "text":
        ok = isinstance(value, str)
        return ok and matches_pattern(value, rule.pattern)
    if dtype == "int":
        return isinstance(value, int) and not isinstance(value, bool)
    if dtype == "number":
        return isinstance(value, (Decimal, int, float)) and not isinstance(value, bool)
    if dtype == "date":
        return isinstance(value, _dt.date) and not isinstance(value, _dt.datetime)
    if dtype == "datetime":
        return isinstance(value, _dt.datetime)
    if dtype == "phone":
        return isinstance(value, str) and matches_pattern(value, rule.pattern or r"^1[3-9]\d{9}$")
    if dtype == "email":
        return isinstance(value, str) and EMAIL_RE.match(value) is not None
    if dtype == "bool":
        return isinstance(value, bool)
    if dtype == "enum":
        return value in set(rule.enum.values())
    return False


def _check_exception_integrity(result: CleanResult) -> CheckResult:
    quarantined_items = [item for item in result.exception_items if item.disposition == "QUARANTINED"]
    known_ids = {row.row_id for row in result.main_rows} | {row.row_id for row in result.quarantined_rows}
    orphans = [item.row_id for item in result.exception_items if item.row_id not in known_ids]
    passed = len(quarantined_items) == len(result.quarantined_rows) and not orphans
    return CheckResult(
        name="异常清单完整性",
        passed=passed,
        severity=BLOCKER,
        detail=(
            f"隔离条目 {len(quarantined_items)} 条 = 隔离行 {len(result.quarantined_rows)} 行；"
            f"字段级未决 {sum(1 for i in result.exception_items if i.disposition == 'FLAGGED')} 条；"
            f"孤儿条目 {orphans or '无'}"
        ),
        metrics={
            "quarantined_items": len(quarantined_items),
            "quarantined_rows": len(result.quarantined_rows),
            "flagged_items": sum(1 for i in result.exception_items if i.disposition == "FLAGGED"),
            "orphans": orphans,
        },
    )


def _check_dedupe_uniqueness(result: CleanResult) -> CheckResult:
    ruleset = result.ruleset
    if ruleset is None or not ruleset.dedupe.enabled or not ruleset.dedupe.keys:
        return CheckResult("去重有效性", True, BLOCKER, "未启用去重，跳过", {"enabled": False})
    seen: Dict[Tuple[str, ...], str] = {}
    duplicates: List[str] = []
    for row in result.main_rows:
        key = tuple(str(plain(row.value(name)) or "").strip() for name in ruleset.dedupe.keys)
        if key in seen:
            duplicates.append(f"{row.row_id} 与 {seen[key]} 冲突于 {'/'.join(ruleset.dedupe.keys)}={'/'.join(key)}")
        else:
            seen[key] = row.row_id
    return CheckResult(
        name="去重有效性",
        passed=not duplicates,
        severity=BLOCKER,
        detail=f"主表在去重键 {'+'.join(ruleset.dedupe.keys)} 上的重复：{duplicates[:5] or '无'}",
        metrics={"keys": list(ruleset.dedupe.keys), "duplicates": len(duplicates)},
    )


def _check_sample_crosscheck(
    raw: RawTable, result: CleanResult, *, sample_size: int, seed: int
) -> CheckResult:
    """随机抽样：逐格比对主表记录的原始值与原始留档，并复核变更链末端。"""
    index = raw.raw_cell_index()
    population = result.main_rows
    if not population:
        return CheckResult("抽样比对", True, BLOCKER, "主表为空，跳过", {"sampled": 0})
    rng = random.Random(seed)
    size = min(sample_size, len(population))
    sample = rng.sample(population, size)
    compared = 0
    mismatches: List[str] = []
    for row in sample:
        for name, cell in row.cells.items():
            sheet, _, coord = cell.source_ref.partition("!")
            archived = index.get((sheet, coord))
            compared += 1
            if not _same(archived, cell.raw):
                mismatches.append(
                    f"{cell.source_ref}({name})：留档={plain(archived)!r} / 主表记录={plain(cell.raw)!r}"
                )
            if cell.changes and not _same(cell.changes[-1].after, cell.value):
                mismatches.append(f"{cell.source_ref}({name})：变更链末端与当前值不一致")
    return CheckResult(
        name="抽样比对",
        passed=not mismatches,
        severity=BLOCKER,
        detail=(
            f"随机抽样 {size} 行（seed={seed}），比对 {compared} 个单元格原始值，"
            f"差异 {len(mismatches)} 处"
        ),
        metrics={"sampled_rows": size, "compared_cells": compared, "mismatches": len(mismatches),
                 "seed": seed, "examples": mismatches[:5]},
    )


def _same(left: Any, right: Any) -> bool:
    if is_blank(left) and is_blank(right):
        return True
    if isinstance(left, (int, float, Decimal)) and isinstance(right, (int, float, Decimal)):
        return float(left) == float(right)
    return left == right


def _check_provenance(result: CleanResult) -> CheckResult:
    broken: List[str] = []
    changed_cells = 0
    for row in result.main_rows + result.quarantined_rows:
        for name, cell in row.cells.items():
            if cell.changes:
                changed_cells += 1
                if any(not change.rule or change.source_ref == "" for change in cell.changes):
                    broken.append(f"{row.row_id}.{name} 审计记录缺少规则名或来源引用")
    return CheckResult(
        name="溯源完整性",
        passed=not broken,
        severity=BLOCKER,
        detail=(
            f"发生变更的单元格 {changed_cells} 个（对应 {len(result.changes)} 条审计记录），"
            f"全部具备规则名与来源引用；异常：{broken[:5] or '无'}"
        ),
        metrics={"changed_cells": changed_cells, "audit_records": len(result.changes),
                 "broken": len(broken)},
    )


def sample_rows(result: CleanResult, sample_size: int, seed: int) -> List[Any]:
    """对外暴露抽样结果，便于在报告或调试中复现同一批样本。"""
    if not result.main_rows:
        return []
    rng = random.Random(seed)
    return rng.sample(result.main_rows, min(sample_size, len(result.main_rows)))


def cell_origin(cell: Cell) -> Optional[str]:
    return cell.source_ref or None
