"""cleankit.cli -- 命令行入口。

    python -m cleankit --input <file> --config <rules.yaml> --outdir <dir>

退出码：0 成功；1 配置或摄入错误；2 校验未通过。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Optional, Sequence

from . import DEFAULT_SAMPLE_SIZE, DEFAULT_SEED, __version__, run_pipeline
from .config import ConfigError
from .ingest import IngestError

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_VERIFY_FAILED = 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m cleankit",
        description="可配置的表格整理流水线：摄入 -> 清洗 -> 自检 -> 交付",
    )
    parser.add_argument("--input", required=True, help="输入文件（.xlsx / .xlsm / .csv）")
    parser.add_argument("--config", required=True, help="规则配置文件（.yaml / .yml / .json）")
    parser.add_argument("--outdir", required=True, help="交付物输出目录")
    parser.add_argument("--sheet", default=None, help="指定生效工作表，默认按数据量自动选择")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED, help="抽样比对的随机种子")
    parser.add_argument("--sample-size", type=int, default=DEFAULT_SAMPLE_SIZE, help="抽样比对的行数")
    parser.add_argument("--json-summary", action="store_true", help="以 JSON 输出运行摘要")
    parser.add_argument("--quiet", action="store_true", help="仅输出错误信息")
    parser.add_argument("--version", action="version", version=f"cleankit {__version__}")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    command = (
        f"python -m cleankit --input {args.input} --config {args.config} --outdir {args.outdir}"
        f" --seed {args.seed} --sample-size {args.sample_size}"
    )
    try:
        pipeline = run_pipeline(
            args.input,
            args.config,
            args.outdir,
            sheet=args.sheet,
            seed=args.seed,
            sample_size=args.sample_size,
            command=command,
        )
    except ConfigError as exc:
        print(f"[配置错误] {exc}", file=sys.stderr)
        return EXIT_ERROR
    except IngestError as exc:
        print(f"[摄入错误] {exc}", file=sys.stderr)
        return EXIT_ERROR
    except Exception as exc:  # 兜底，避免把堆栈直接抛给使用者
        print(f"[运行错误] {type(exc).__name__}: {exc}", file=sys.stderr)
        return EXIT_ERROR

    outdir = Path(args.outdir)
    if args.json_summary:
        print(json.dumps(pipeline.manifest.as_dict(), ensure_ascii=False, indent=2))
    elif not args.quiet:
        _print_summary(pipeline, outdir)

    if not pipeline.report.passed:
        print("\n[校验未通过] 以下检查项未通过：", file=sys.stderr)
        for check in pipeline.report.failed:
            print(f"  - {check.name}（{check.severity}）：{check.detail}", file=sys.stderr)
        return EXIT_VERIFY_FAILED
    return EXIT_OK


def _print_summary(pipeline, outdir: Path) -> None:
    stats = pipeline.result.stats
    print("=" * 68)
    print(f"cleankit {__version__} | 输入 {stats['source_file']}")
    print("=" * 68)
    print(
        f"工作表 {stats['sheet']} | 扫描 {stats['rows_scanned']} 行 | "
        f"剔除空行 {stats['blank_rows_removed']} 行 | 摄入 {stats['ingested_rows']} 行"
    )
    print(
        f"主表 {stats['main_rows']} 行 | 隔离 {stats['quarantined_rows']} 行 | "
        f"字段级未决 {stats['field_exceptions']} 条 | 变更单元格 {stats['changed_cells']} 个"
    )
    print("-" * 68)
    print("校验项：")
    for check in pipeline.report.checks:
        print(f"  [{check.status:4}] {check.name:<10} {check.detail}")
    print("-" * 68)
    print(f"交付目录：{outdir}")
    for entry in pipeline.manifest.files:
        print(f"  - {entry['path']:<24} {entry['bytes']:>8} bytes  {entry['description']}")
    print("-" * 68)
    print(f"结论：{'PASS' if pipeline.report.passed else 'FAIL'}")
    return None


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
