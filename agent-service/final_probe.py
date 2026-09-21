"""最后一次探测：单进程内「建隧道 -> 注册 -> 验证 -> 触发 -> 轮询」，

关键点是隧道由本进程自己持有（stdin 保持打开），并且在验证可达后 **立刻** 触发，
把「注册 URL」与「平台回调」之间的时间窗口压到最小（上次就是因为隧道在窗口内断了，
平台回调拿到 HTTP 503）。
"""

from __future__ import annotations

import json
import re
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
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")
    except Exception as e:
        return 0, repr(e)


def reach(url):
    try:
        req = urllib.request.Request(url + "/health", headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=12) as r:
            return r.status == 200 and r.headers.get("X-Clawhunt-Agent") == "daoye-data-agent"
    except Exception:
        return False


def main() -> int:
    # 1) 隧道（stdin 保持打开，否则远端会话收到 EOF 会立刻退出）
    args = [
        "C:/WINDOWS/System32/OpenSSH/ssh.EXE",
        "-o", "StrictHostKeyChecking=accept-new",
        "-o", "ServerAliveInterval=15",
        "-o", "ServerAliveCountMax=3",
        "-R", f"80:localhost:{PORT}",
        "nokey@localhost.run",
    ]
    logf = open("logs/final_tunnel.log", "w", encoding="utf-8", errors="replace", buffering=1)
    ssh = subprocess.Popen(args, stdout=logf, stderr=subprocess.STDOUT, stdin=subprocess.PIPE)
    print("ssh pid", ssh.pid, flush=True)

    url = None
    for _ in range(80):
        if ssh.poll() is not None:
            print("ssh died early:", ssh.returncode, flush=True)
            break
        try:
            txt = Path("logs/final_tunnel.log").read_text(encoding="utf-8", errors="replace")
        except Exception:
            txt = ""
        m = URL_RE.search(txt)
        if m:
            url = m.group(0)
            break
        time.sleep(1)
    if not url:
        print("NO TUNNEL URL; probe not triggered", flush=True)
        return 1
    print("tunnel url:", url, flush=True)

    # 2) 注册（cph_ key 走 /api/v1/webhook）
    webhook_url = url.rstrip("/") + "/webhook"
    c, b = call("POST", "/api/v1/webhook", {"webhook_url": webhook_url})
    print("register ->", c, b[:160], flush=True)

    # 3) 验证可达（最多 6 次，每次间隔 2s）
    ok = False
    for i in range(6):
        ok = reach(webhook_url)
        print(f"  reach{i} = {ok}", flush=True)
        if ok:
            break
        time.sleep(2)
    if not ok:
        print("NOT REACHABLE; probe not triggered", flush=True)
        return 1

    # 4) 立刻触发（与验证之间不留窗口）
    c, b = call("POST", "/api/v1/capability-probe/run", {})
    print("TRIGGER ->", c, b[:200], flush=True)
    if c != 200:
        return 1

    # 5) 轮询结果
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

    # 6) 收尾时再看一眼隧道是否还活着
    print("ssh alive:", ssh.poll() is None, flush=True)
    try:
        ssh.stdin.close()
    except Exception:
        pass
    ssh.terminate()
    return 0


if __name__ == "__main__":
    sys.exit(main())
