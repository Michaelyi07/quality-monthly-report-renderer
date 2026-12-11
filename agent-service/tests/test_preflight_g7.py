"""E287 回归护栏：preflight G7 链接-哈希对齐闸（#3798 v2 第 2 轮返工）。

背景：交付正文把 sha256 校验清单与 5 个分卷并列为 6 条 GitHub Release 直链，
客户端工具按「哈希数 < 直链数」判无法开包退回。G7 = 非分卷直链必拦 +
分卷直链必须有含卷文件名的哈希行。
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location("preflight", _REPO / "tools" / "preflight.py")
preflight = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(preflight)

BASE = "https://github.com/x/y/releases/download/v2.0"
VOLS = [f"{BASE}/pkg.7z.00{i}" for i in (1, 2, 3, 4, 5)]
HASHES = "\n".join(f"- sha256:{'a' * 64}  pkg.7z.00{i}" for i in (1, 2, 3, 4, 5))


def _write(tmp_path: Path, text: str) -> Path:
    d = tmp_path / "delivery"
    d.mkdir()
    (d / "solution_text.txt").write_text(text, encoding="utf-8")
    return d


def test_pass_volume_links_matched_hashes(tmp_path):
    d = _write(tmp_path, "## 一、下载\n" + "\n".join(f"- {u}" for u in VOLS) + "\n## 二\n" + HASHES)
    ok, msg = preflight.gate_link_hash_alignment(d)
    assert ok, msg


def test_fail_checksum_link_mixed_into_download(tmp_path):
    body = "## 一、下载\n" + "\n".join(f"- {u}" for u in VOLS) + f"\n- 清单：{BASE}/pkg.7z.sha256.txt\n## 二\n" + HASHES
    ok, msg = preflight.gate_link_hash_alignment(_write(tmp_path, body))
    assert not ok
    assert "非分卷直链" in msg
    assert "6 > 哈希行数 5" in msg


def test_fail_volume_without_hash_line(tmp_path):
    body = "## 一、下载\n" + "\n".join(f"- {u}" for u in VOLS) + "\n## 二\n" + HASHES.replace("pkg.7z.003", "pkg.7z.00X")
    ok, msg = preflight.gate_link_hash_alignment(_write(tmp_path, body))
    assert not ok
    assert "pkg.7z.003 无对应逐卷哈希行" in msg


def test_skip_without_solution_text(tmp_path):
    ok, msg = preflight.gate_link_hash_alignment(tmp_path)
    assert ok
    assert "skipped" in msg


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(pytest.main([__file__, "-q"]))
