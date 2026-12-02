"""No-AI guard: the full render runs with networking blocked at socket level."""
from __future__ import annotations

import socket
import subprocess

import pytest


@pytest.fixture()
def block_network(monkeypatch):
    def _blocked(*args, **kwargs):
        raise AssertionError("network access attempted during rendering")

    def _blocked_subprocess(*args, **kwargs):
        raise AssertionError("subprocess spawn attempted during rendering")

    monkeypatch.setattr(socket, "socket", _blocked)
    monkeypatch.setattr(socket, "create_connection", _blocked)
    monkeypatch.setattr(subprocess, "Popen", _blocked_subprocess)
    monkeypatch.setattr(subprocess, "run", _blocked_subprocess)
    yield


def test_render_runs_with_network_blocked(block_network, tmp_path):
    from report_renderer.pipeline import generate

    result = generate(out_dir=tmp_path / "out", make_pdf=False)
    assert result.docx.is_file()
    assert result.markdown.is_file()
    assert all(c.is_file() for c in result.charts)


def test_guard_actually_blocks(block_network):
    """Sanity: the guard itself is active (a socket attempt would raise)."""
    with pytest.raises(AssertionError):
        socket.socket()
