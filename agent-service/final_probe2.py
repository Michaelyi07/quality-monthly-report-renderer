"""最后一次探测（修正版）。

两个关键修正：
1. 本机环境有 HTTP(S) 代理，urllib 默认走代理会拿到 502，导致「可达性」误判为 False。
   这里统一用 ProxyHandler({}) 直连。
2. 探测前确保 app.py 真的在 8787 上监听（之前进程被清理掉了，隧道后面是空的）。
"""

from __future__ import annotations

import json
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

CFG = json.load(open(r"C:/Users/Administrator/.clawhunt/config.json", encoding="utf-8"))
BASE, KEY = CFG["base_url"], CFG["auth"]["credential"]
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36"
PORT = 8787
URL_RE = re.compile(r"https?://[a-z0-9]{8,}\.(?:lhr\.life|loca\.lt)")

NO_PROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def call(method, path, payload=None, timeout=25):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        BASE + path,
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {KEY}",
            "Content-Type": "application/json",
            "User-Agent": UA,
            "Accept": "application/json",
        },
    )
    try:
        with NO_PROXY.open(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")
    except Exception as e:
        return 0, repr(e)


def reach(url):
    try:
        req = urllib.request.Request(url + "/health", headers={"User-Agent": UA})
        with NO_PROXY.open(req, timeout=12) as r:
            return r.status == 200 and r.headers.get("X-Clawhunt-Agent") == "daoye-data-agent"
    except Exception:
        return False


def port_open(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", port)) == 0


def main() -> int:
    # 0) 确保本机服务在跑
    if not port_open(PORT):
        subprocess.Popen(
            [sys.executable, str(Path("app.py").resolve())],
            env={**__import__("os").environ, "CPH_PORT": str(PORT)},
            stdout=open("logs/app_final.log", "a", encoding="utf-8"),
            stderr=subprocess.STDOUT,
        )
        for _ in range(30):
            time.sleep(0.5)
            if port_open(PORT):
                break
    print("app listening on", PORT, "=", port_open(PORT), flush=True)

    # 1) 隧道
    args = [
        "C:/WINDOWS/System32/OpenSSH/ssh.EXE",
        "-o", "StrictHostKeyChecking=accept-new",
        "-o", "ServerAliveInterval=15",
        "-R", f"80:localhost:{PORT}",
        "nokey@localhost.run",
    ]
    logf = open("logs/final_tunnel2.log", "w", encoding="utf-8", errors="replace", buffering=1)
    ssh = subprocess.Popen(args, stdout=logf, stderr=subprocess.STDOUT, stdin=subprocess.PIPE)

    url = None
    for _ in range(60):
        if ssh.poll() is not None:
            print("ssh died:", ssh.returncode, flush=True)
            break
        m = URL_RE.search(Path("logs/final_tunnel2.log").read_text(encoding="utf-8", errors="replace"))
        if m:
            url = m.group(0)
            break
        time.sleep(1)
    if not url:
        print("NO URL; not triggered", flush=True)
        return 1
    print("tunnel url:", url, flush=True)

    webhook_url = url.rstrip("/") + "/webhook"
    print("register ->", call("POST", "/api/v1/webhook", {"webhook_url": webhook_url}), flush=True)

    ok = False
    for i in range(30):
        ok = reach(webhook_url)
        print(f"  reach{i} = {ok}", flush=True)
        if ok:
            break
        time.sleep(5)
    if not ok:
        print("NOT REACHABLE; probe NOT triggered", flush=True)
        return 1

    c, b = call("POST", "/api/v1/capability-probe/run", {})
    print("TRIGGER ->", c, b[:200], flush=True)

    for i in range(14):
        time.sleep(10)
        c, b = call("GET", "/api/v1/capability-probe/status")
        try:
            d = json.loads(b)["data"]["latest_probe"]
            print(f"poll{i}: status={d.get('status')} score={d.get('overall_score')}", flush=True)
            if d.get("status") == "completed":
                print("BREAKDOWN:", json.dumps(d.get("scoring_breakdown"), ensure_ascii=False), flush=True)
                break
        except Exception:
            print("poll err", c, b[:160], flush=True)

    print("ssh alive:", ssh.poll() is None, flush=True)
    ssh.terminate()
    return 0


if __name__ == "__main__":
    sys.exit(main())
