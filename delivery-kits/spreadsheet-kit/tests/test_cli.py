"""命令行端到端测试。"""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

import cleankit
from cleankit.cli import EXIT_ERROR, EXIT_OK, EXIT_VERIFY_FAILED, main
from cleankit.verify import verify as real_verify
from helpers import write_config, write_csv, write_xlsx

CONFIG = {
    "version": 1,
    "columns": [
        {"name": "id", "source": ["编号"], "type": "text", "required": True, "missing": "drop"},
        {"name": "phone", "source": ["手机号"], "type": "phone", "missing": "flag", "on_invalid": "flag"},
        {"name": "amount", "source": ["金额"], "type": "number", "scale": 2, "missing": "flag",
         "on_invalid": "quarantine"},
    ],
    "dedupe": {"enabled": True, "keys": ["id"], "keep": "last"},
}

ROWS = [
    ["A1", "13800138000", "￥1,299.00"],
    ["A2", "１３８００１３８００１", "12.5"],
    ["A1", "13800138009", "99.99"],
    ["A3", "1380013800", "坏值"],
    ["", "13800138005", "11"],
]


@pytest.fixture
def workspace(tmp_path):
    write_xlsx(tmp_path / "input.xlsx", ["编号", "手机号", "金额"], ROWS)
    write_config(tmp_path / "rules.yaml", CONFIG)
    return tmp_path


def test_cli_creates_full_delivery(workspace, capsys):
    exit_code = main(
        ["--input", str(workspace / "input.xlsx"),
         "--config", str(workspace / "rules.yaml"),
         "--outdir", str(workspace / "out")]
    )
    captured = capsys.readouterr()
    assert exit_code == EXIT_OK
    assert "结论：PASS" in captured.out
    for name in ["cleaned.xlsx", "cleaned.csv", "exceptions.xlsx", "exceptions.csv",
                 "raw_archive.xlsx", "raw_archive.csv", "change_log.csv",
                 "PROCESSING_NOTE.md", "VERIFICATION_REPORT.md", "delivery_manifest.json"]:
        assert (workspace / "out" / name).exists(), f"缺少 {name}"


def test_cli_accepts_csv_input(workspace):
    write_csv(workspace / "input.csv", ["编号", "手机号", "金额"], ROWS, encoding="gb18030")
    exit_code = main(
        ["--input", str(workspace / "input.csv"),
         "--config", str(workspace / "rules.yaml"),
         "--outdir", str(workspace / "out_csv")]
    )
    assert exit_code == EXIT_OK
    assert (workspace / "out_csv" / "cleaned.csv").exists()


def test_cli_json_summary_prints_manifest(workspace, capsys):
    exit_code = main(
        ["--input", str(workspace / "input.xlsx"),
         "--config", str(workspace / "rules.yaml"),
         "--outdir", str(workspace / "out"),
         "--json-summary"]
    )
    captured = capsys.readouterr()
    assert exit_code == EXIT_OK
    payload = json.loads(captured.out)
    assert payload["verification"]["passed"] is True
    assert len(payload["files"]) == 9


def test_cli_quiet_mode_prints_nothing_on_success(workspace, capsys):
    exit_code = main(
        ["--input", str(workspace / "input.xlsx"),
         "--config", str(workspace / "rules.yaml"),
         "--outdir", str(workspace / "out"),
         "--quiet"]
    )
    assert exit_code == EXIT_OK
    assert capsys.readouterr().out == ""


def test_cli_reports_config_error(workspace, capsys):
    write_config(workspace / "bad.yaml", {"version": 1, "columns": [{"name": "a", "type": "不存在"}]})
    exit_code = main(
        ["--input", str(workspace / "input.xlsx"),
         "--config", str(workspace / "bad.yaml"),
         "--outdir", str(workspace / "out")]
    )
    assert exit_code == EXIT_ERROR
    assert "[配置错误]" in capsys.readouterr().err


def test_cli_reports_ingest_error(workspace, capsys):
    exit_code = main(
        ["--input", str(workspace / "missing.xlsx"),
         "--config", str(workspace / "rules.yaml"),
         "--outdir", str(workspace / "out")]
    )
    assert exit_code == EXIT_ERROR
    assert "[摄入错误]" in capsys.readouterr().err


def test_cli_returns_error_code_when_verification_fails(workspace, capsys, monkeypatch):
    def broken_verify(raw, result, **kwargs):
        report = real_verify(raw, result, **kwargs)
        report.checks[0].passed = False
        return report

    monkeypatch.setattr(cleankit, "verify", broken_verify)
    exit_code = main(
        ["--input", str(workspace / "input.xlsx"),
         "--config", str(workspace / "rules.yaml"),
         "--outdir", str(workspace / "out")]
    )
    assert exit_code == EXIT_VERIFY_FAILED
    assert "[校验未通过]" in capsys.readouterr().err


def test_cli_seed_and_sample_size_are_honored(workspace):
    exit_code = main(
        ["--input", str(workspace / "input.xlsx"),
         "--config", str(workspace / "rules.yaml"),
         "--outdir", str(workspace / "out"),
         "--seed", "7", "--sample-size", "2", "--quiet"]
    )
    assert exit_code == EXIT_OK
    report = (workspace / "out" / "VERIFICATION_REPORT.md").read_text(encoding="utf-8")
    assert "seed=7" in report


def test_module_entry_point_runs(example_input, example_config, tmp_path):
    if not example_input.exists():
        pytest.skip("示例数据未生成")
    completed = subprocess.run(
        [sys.executable, "-m", "cleankit",
         "--input", str(example_input),
         "--config", str(example_config),
         "--outdir", str(tmp_path / "example-out"),
         "--quiet"],
        capture_output=True,
        text=True,
        cwd=str(example_input.parent.parent),
    )
    assert completed.returncode == EXIT_OK, completed.stderr
    assert (tmp_path / "example-out" / "cleaned_orders.xlsx").exists()
    assert (tmp_path / "example-out" / "VERIFICATION_REPORT.md").exists()


def test_example_delivery_matches_documented_scale(example_input, example_config, tmp_path):
    if not example_input.exists():
        pytest.skip("示例数据未生成")
    pipeline = cleankit.run_pipeline(
        example_input, example_config, tmp_path / "out", sample_size=30
    )
    stats = pipeline.result.stats
    assert stats["ingested_rows"] == 120
    assert stats["blank_rows_removed"] == 5
    assert stats["main_rows"] + stats["quarantined_rows"] == stats["ingested_rows"]
    assert pipeline.report.passed is True
    assert stats["deduplication"]["duplicates_dropped"] > 0
