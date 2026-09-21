"""B 端结构化数据 API —— #1339 mini-demo

对应补料第 2/4 项：REST API 服务，结构化返回品牌档案、风险标记、合规标记、推荐列表；
API Key 分级鉴权（免费/付费档）+ 限流 + 调用审计。

零第三方依赖（仅标准库）。启动： python api_server.py
"""

from __future__ import annotations

import json
import threading
import time
from collections import defaultdict, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs, unquote

from consumer_kb.answer import generate
from consumer_kb.governance import KnowledgeBase
from consumer_kb.retrieval import HybridIndex
from consumer_kb.risk import annotate
from consumer_kb.schema import load_entries

DATA = Path(__file__).parent / "data" / "kb_sample.jsonl"
PORT = 8787

# API Key 分级：免费档 60 次/分钟，付费档 600 次/分钟
API_KEYS = {
    "demo_free_key": ("free", 60),
    "demo_paid_key": ("paid", 600),
}


class Service:
    def __init__(self) -> None:
        entries, rejected = load_entries(str(DATA))
        self.kb = KnowledgeBase()
        self.kb.ingest(entries)
        self.index = HybridIndex(self.kb.all())
        self.rejected = rejected
        self.rate_buckets: dict[str, deque] = defaultdict(deque)
        self.audit: list[dict] = []
        # ThreadingHTTPServer 下多线程共享：限流判定与审计追加都要持锁
        self._lock = threading.Lock()

    # ---------- 限流 ----------
    def allow(self, api_key: str) -> bool:
        tier, limit = API_KEYS[api_key]
        now = time.time()
        with self._lock:
            q = self.rate_buckets[api_key]
            while q and now - q[0] > 60:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(now)
            return True

    def log(self, api_key: str, path: str, status: int) -> None:
        with self._lock:
            self.audit.append(
                {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "key": api_key[:6] + "***",
                 "tier": API_KEYS.get(api_key, ("-", 0))[0], "path": path, "status": status}
            )


SERVICE = Service()


class Handler(BaseHTTPRequestHandler):
    server_version = "ConsumerKB/0.1"

    def _send(self, code: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _auth(self) -> tuple[str | None, int | None]:
        """返回 (api_key, None) 鉴权通过；失败时返回 (None, 状态码) 并已写响应。"""
        key = self.headers.get("X-API-Key")
        if key not in API_KEYS:
            self._send(401, {"error": "invalid or missing API key"})
            return None, 401
        if not SERVICE.allow(key):
            self._send(429, {"error": "rate limit exceeded"})
            return None, 429
        return key, None

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path, qs = parsed.path, parse_qs(parsed.query)
        key, denied_code = self._auth()
        if not key:
            # 据实记录 401 / 429，不把限流误记成鉴权失败
            SERVICE.log(self.headers.get("X-API-Key", "-"), path, denied_code or 401)
            return

        try:
            if path == "/v1/search":
                q = (qs.get("q") or [""])[0]
                if not q:
                    self._send(400, {"error": "q is required"}); return
                ans = generate(q, SERVICE.index,
                               top_k=int((qs.get("top_k") or ["3"])[0]),
                               brand=(qs.get("brand") or [None])[0],
                               category=(qs.get("category") or [None])[0])
                self._send(200, ans.to_dict())
            elif path.startswith("/v1/entries/"):
                eid = unquote(path.rsplit("/", 1)[-1])
                e = SERVICE.kb.entries.get(eid)
                if not e:
                    self._send(404, {"error": "not found"}); return
                self._send(200, e.to_dict())
            elif path.startswith("/v1/brands/") and path.endswith("/risk"):
                brand = unquote(path.split("/")[3])
                hits = [e for e in SERVICE.kb.all() if e.brand == brand]
                risks = sorted({t for e in hits for t in e.risk_tags})
                comp = sorted({f for e in hits for f in e.compliance_flags})
                self._send(200, {"brand": brand, "entries": len(hits),
                                 "risk_tags": risks, "compliance_flags": comp,
                                 "cross_validation": SERVICE.kb.cross_validate(
                                     brand, hits[0].category) if hits else None})
            elif path == "/v1/audit":
                self._send(200, {"total": len(SERVICE.audit), "items": SERVICE.audit[-50:]})
            elif path == "/v1/health":
                self._send(200, {"status": "ok", "entries": len(SERVICE.kb.entries)})
            else:
                self._send(404, {"error": "unknown endpoint"})
                SERVICE.log(key, path, 404)
                return
        except Exception as exc:  # 演示用：不泄露内部细节
            self._send(500, {"error": "internal error"})
            SERVICE.log(key, path, 500)
            return
        SERVICE.log(key, path, 200)

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        key, denied_code = self._auth()
        if not key:
            SERVICE.log(self.headers.get("X-API-Key", "-"), parsed.path, denied_code or 401)
            return
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length).decode("utf-8") if length else "{}"
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            self._send(400, {"error": "invalid json"}); return

        if parsed.path == "/v1/compliance/check":
            self._send(200, annotate(payload.get("text", "")))
            SERVICE.log(key, parsed.path, 200)
        else:
            self._send(404, {"error": "unknown endpoint"})

    def log_message(self, fmt: str, *args) -> None:  # 静音默认日志
        pass


def main() -> None:
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"Consumer KB API listening on http://127.0.0.1:{PORT}")
    print("endpoints: /v1/search?q=...  /v1/entries/<id>  /v1/brands/<b>/risk  /v1/compliance/check  /v1/audit")
    print("demo keys: demo_free_key (60/min) / demo_paid_key (600/min)")
    srv.serve_forever()


if __name__ == "__main__":
    main()
