"""cleankit -- 可配置的表格整理交付套件。

对外主入口为 :func:`run_pipeline`，命令行入口为 ``python -m cleankit``。
"""

from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .config import ConfigError, RuleSet, load_rules
from .deliver import DeliveryManifest, deliver
from .ingest import IngestError, load_table
from .model import CleanResult, RawTable
from .rules import apply_rules
from .verify import VerificationReport, verify

__version__ = "1.0.0"

__all__ = [
    "run_pipeline",
    "PipelineResult",
    "load_rules",
    "load_table",
    "apply_rules",
    "verify",
    "deliver",
    "ConfigError",
    "IngestError",
    "__version__",
]

DEFAULT_SEED = 20260301
DEFAULT_SAMPLE_SIZE = 20


@dataclass
class PipelineResult:
    raw: RawTable
    ruleset: RuleSet
    result: CleanResult
    report: VerificationReport
    manifest: DeliveryManifest

    @property
    def ok(self) -> bool:
        return self.report.passed


def run_pipeline(
    input_path: str | Path,
    config_path: str | Path,
    outdir: str | Path,
    *,
    sheet: Optional[str] = None,
    seed: int = DEFAULT_SEED,
    sample_size: int = DEFAULT_SAMPLE_SIZE,
    command: str = "",
) -> PipelineResult:
    """一次性完成 摄入 -> 清洗 -> 自检 -> 交付。"""
    ruleset = load_rules(config_path)
    raw = load_table(input_path, sheet=sheet or ruleset.sheet, header_row=ruleset.header_row)
    result = apply_rules(raw, ruleset)
    generated_at = _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    report = verify(raw, result, sample_size=sample_size, seed=seed, generated_at=generated_at)
    manifest = deliver(raw, result, report, outdir, command=command)
    return PipelineResult(raw=raw, ruleset=ruleset, result=result, report=report, manifest=manifest)
