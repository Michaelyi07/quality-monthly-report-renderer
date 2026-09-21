"""pytest 引导：隔离日志目录 + 启动真实 HTTP 服务（随机端口）。"""

from __future__ import annotations

import json
import os
import socket
import sys
import threading
from http.client import HTTPConnection
from pathlib import Path
from urllib.parse import quote

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# 必须在使用前的 fixture 里完成环境变量设置后再 import
@pytest.fixture(scope="session", autouse=True)
def _isolate_env(tmp_path_factory):
    log_dir = tmp_path_factory.mktemp("logs")
    os.environ["CPH_LOG_DIR"] = str(log_dir)
    os.environ["CPH_PROBE_CACHE"] = str(ROOT / "probe_files")
    os.environ["CPH_WEBHOOK_SECRET"] = "test-secret-for-hmac"
    os.environ["CPH_PORT"] = str(_free_port())
    yield
    os.environ.pop("CPH_WEBHOOK_SECRET", None)


@pytest.fixture(scope="session")
def app(_isolate_env):
    import app as _app

    return _app


@pytest.fixture(scope="session")
def server(app):
    port = int(os.environ["CPH_PORT"])
    srv = app.build_server("127.0.0.1", port)
    t = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
    t.start()
    yield srv
    srv.shutdown()
    srv.server_close()


@pytest.fixture()
def port(server) -> int:
    return int(os.environ["CPH_PORT"])


class Client:
    """轻量 HTTP 客户端，支持任意自定义 method。"""

    def __init__(self, port: int):
        self.port = port

    def request(self, method: str, path: str, body: bytes | str | None = None, headers: dict | None = None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        # http.client 的请求行必须 latin-1 可编码 -> 非 ASCII 路径先百分号编码
        path = quote(path, safe="/?&=+:%*,")
        conn = HTTPConnection("127.0.0.1", self.port, timeout=20)
        try:
            hdrs = dict(headers or {})
            if body is not None and "Content-Type" not in {k.title() for k in hdrs}:
                hdrs["Content-Type"] = "application/json"
            conn.request(method, path, body=body, headers=hdrs)
            resp = conn.getresponse()
            raw = resp.read()
            return {
                "status": resp.status,
                "headers": {k.lower(): v for k, v in resp.getheaders()},
                "body": raw,
            }
        finally:
            conn.close()

    def json(self, method: str, path: str, obj=None, headers: dict | None = None):
        """发 JSON 请求并解析响应 JSON。"""
        body = None
        if obj is not None:
            body = obj if isinstance(obj, (bytes, str)) else json.dumps(obj)
        r = self.request(method, path, body=body, headers=headers)
        try:
            r["json"] = json.loads(r["body"].decode("utf-8")) if r["body"] else None
        except Exception:
            r["json"] = None
        return r


@pytest.fixture()
def client(port) -> Client:
    return Client(port)
