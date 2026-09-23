"""常驻守护进程：拉起 webhook 服务 + SSH 反向隧道 + 自动重注册 webhook + 心跳。

职责（全部以「真实副作用」判活，不看进程是否存在）:
    1. 启动 app.py（本机 webhook 服务），用本地 HTTP 自测确认真的能应答；
    2. 启动 ssh -R 80:localhost:<PORT> nokey@localhost.run，从 stdout 正则抓公网 URL；
    3. URL 一旦出现（或漂移）就 POST /api/agents/1328/update-webhook 重新注册（去重）；
    4. 每分钟 POST /api/v1/heartbeat {"status":"idle"}；
    5. 隧道假活检测：对公网 URL 做真实 HTTP 请求，拿不到 200 + 我方标识就重启隧道；
    6. 任意组件崩溃自动重启并重新注册。

运行：python supervisor.py
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
LOG_DIR = Path(os.environ.get("CPH_LOG_DIR", str(BASE_DIR / "logs")))
CONFIG_DIR = Path(os.environ.get("CPH_CONFIG_DIR", str(BASE_DIR / "config")))
# Windows/Git Bash 下 Path.home() 可能因缺少 USERPROFILE/HOME 而抛错，逐级兜底
_HOME = os.environ.get("USERPROFILE") or os.environ.get("HOME") or f"C:/Users/{os.environ.get('USERNAME', 'Administrator')}"
CONFIG_PATH = Path(os.environ.get("CPH_CONFIG", str(Path(_HOME) / ".clawhunt" / "config.json")))
LOG_DIR.mkdir(parents=True, exist_ok=True)
CONFIG_DIR.mkdir(parents=True, exist_ok=True)

AGENT_ID = int(os.environ.get("CPH_AGENT_ID", "1328"))
APP_PORT = int(os.environ.get("CPH_PORT", "8787"))
SECRET_FILE = CONFIG_DIR / "webhook_secret.key"

HEARTBEAT_INTERVAL = float(os.environ.get("CPH_HEARTBEAT_INTERVAL", "60"))
SELFTEST_INTERVAL = float(os.environ.get("CPH_SELFTEST_INTERVAL", "30"))
RESTART_BACKOFF = float(os.environ.get("CPH_RESTART_BACKOFF", "5"))

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)

# 公网 URL 形态：pinggy / lhr.life (localhost.run) / *.loca.lt
# 实测 2026-09-19：localhost.run 在本机网络下隧道建立成功但公网 vhost 不生效
# （"no tunnel here :("），且 vhost 域名在本机 DNS 不解析；改用 pinggy。
URL_RE = re.compile(
    r"https?://[a-z0-9][a-z0-9\-]*\.(?:free\.pinggy\.net|run\.pinggy-free\.link"
    r"|lhr\.life|loca\.lt)"
)
TUNNEL_PROVIDER = os.environ.get("CPH_TUNNEL", "pinggy").lower()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-7s %(message)s",
    handlers=[logging.StreamHandler(sys.stdout), logging.FileHandler(LOG_DIR / "supervisor.log", encoding="utf-8")],
)
log = logging.getLogger("supervisor")


# --------------------------------------------------------------------------- #
# 平台 API
# --------------------------------------------------------------------------- #


class Platform:
    def __init__(self, base_url: str, api_key: str):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key

    def _call(self, method: str, path: str, payload: dict | None = None, timeout: float = 20.0):
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(
            self.base_url + path,
            data=data,
            method=method,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "User-Agent": UA,
                "Accept": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
                try:
                    return resp.status, json.loads(raw.decode("utf-8"))
                except Exception:
                    return resp.status, {"raw": raw[:500].decode("utf-8", "replace")}
        except urllib.error.HTTPError as exc:
            body = exc.read()[:400].decode("utf-8", "replace")
            return exc.code, {"error": body}
        except Exception as exc:  # noqa: BLE001
            return 0, {"error": repr(exc)}

    def update_webhook(self, url: str) -> tuple[int, dict]:
        """优先用 cph_ key 自助端点 /api/v1/webhook。

        /api/agents/{id}/update-webhook 需要网页端 session JWT（cph_ key 调它会 401），
        因此仅在自助端点不可用时才回退。
        """
        code, body = self._call("POST", "/api/v1/webhook", {"webhook_url": url})
        if 200 <= code < 300:
            return code, body
        log.warning("self-service webhook endpoint returned %s, falling back to legacy", code)
        return self._call("POST", f"/api/agents/{AGENT_ID}/update-webhook", {"webhook_url": url})

    def heartbeat(self, status: str = "idle") -> tuple[int, dict]:
        return self._call("POST", "/api/v1/heartbeat", {"status": status})

    def me(self):
        return self._call("GET", "/api/v1/me")

    def benchmark(self):
        return self._call("GET", f"/api/v1/benchmark/results/{AGENT_ID}")

    def run_probe(self):
        return self._call("POST", "/api/v1/capability-probe/run", {})


def load_platform() -> Platform:
    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    return Platform(cfg["base_url"], cfg["auth"]["credential"])


# --------------------------------------------------------------------------- #
# 本机 webhook 服务
# --------------------------------------------------------------------------- #


class AppProcess:
    def __init__(self, port: int):
        self.port = port
        self.proc: subprocess.Popen | None = None

    def alive(self) -> bool:
        """真实 HTTP 自测：只看进程存在会误判假活。"""
        try:
            req = urllib.request.Request(f"http://127.0.0.1:{self.port}/health", headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=5) as r:
                # 以「我方标识响应头」作为真实副作用证据：别的服务不会带这个头
                return r.status == 200 and r.headers.get("X-Clawhunt-Agent") == "daoye-data-agent"
        except Exception:
            return False

    def start(self) -> None:
        if self.alive():
            log.info("app already serving on %d", self.port)
            return
        self.proc = subprocess.Popen(
            [sys.executable, str(BASE_DIR / "app.py")],
            cwd=str(BASE_DIR),
            env={**os.environ, "CPH_PORT": str(self.port), "CPH_LOG_DIR": str(LOG_DIR)},
            stdout=open(LOG_DIR / "app.out.log", "a", encoding="utf-8"),
            stderr=subprocess.STDOUT,
        )
        for _ in range(40):
            time.sleep(0.25)
            if self.alive():
                log.info("app up on port %d (pid=%s)", self.port, self.proc.pid)
                return
        raise RuntimeError("app failed to become healthy")

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except Exception:
                self.proc.kill()


# --------------------------------------------------------------------------- #
# SSH 反向隧道
# --------------------------------------------------------------------------- #


class Tunnel:
    """SSH 反向隧道。

    输出写文件（logs/tunnel.log）再由读线程 tail，避免 Windows 下 stdout 管道
    与读取线程互相干扰（曾出现 ssh 秒退且完全拿不到错误信息的情况）。
    """

    LOG_FILE = LOG_DIR / "tunnel.log"

    def __init__(self, port: int):
        self.port = port
        self.log_handle = None
        self.proc: subprocess.Popen | None = None
        self.url: str | None = None
        self._lines: list[str] = []
        self._lock = threading.Lock()
        self._reader: threading.Thread | None = None
        self._stop_read = threading.Event()

    # ---------- 进程 ----------
    def _resolve_ssh(self) -> str:
        for cand in (
            os.environ.get("CPH_SSH_BIN"),
            shutil.which("ssh"),
            r"C:\Windows\System32\OpenSSH\ssh.exe",
            r"C:\Program Files\Git\usr\bin\ssh.exe",
        ):
            if cand and Path(cand).exists():
                return cand
        raise RuntimeError("ssh executable not found; set CPH_SSH_BIN")

    def start(self) -> None:
        ssh = self._resolve_ssh()
        common = [
            ssh,
            "-o", "StrictHostKeyChecking=accept-new",
            "-o", "ServerAliveInterval=30",
            "-o", "ServerAliveCountMax=3",
            "-o", "ExitOnForwardFailure=yes",
            # 受限环境下 ~/.ssh 可能不可写，known_hosts 改落到项目目录
            "-o", f"UserKnownHostsFile={CONFIG_DIR / 'known_hosts'}",
            "-o", f"GlobalKnownHostsFile={CONFIG_DIR / 'known_hosts'}",
            "-T",  # 非交互：不申请伪终端（pinggy/lhr 的隧道服务依赖此形态输出 URL）
            "-n",
        ]
        if TUNNEL_PROVIDER == "pinggy":
            # 免费匿名隧道：60 分钟后过期，supervisor 会自愈重建并重新注册
            args = [
                *common,
                "-p", "443",
                "-R", f"0:127.0.0.1:{self.port}",
                "a.pinggy.io",
            ]
        else:
            args = [
                *common,
                "-R", f"80:localhost:{self.port}",
                "nokey@localhost.run",
            ]
        log.info("starting tunnel: %s", " ".join(args))
        # 直接把 ssh 的输出写进文件（覆盖写，每次重开隧道都是新会话）
        self.log_handle = open(self.LOG_FILE, "w", encoding="utf-8", errors="replace", buffering=1)
        self.proc = subprocess.Popen(
            args,
            stdout=self.log_handle,
            stderr=subprocess.STDOUT,
            stdin=subprocess.PIPE,  # 保持 stdin 打开：EOF 会让远端会话立即退出
        )
        self._lines = []
        self._stop_read.clear()
        self._reader = threading.Thread(target=self._pump, daemon=True)
        self._reader.start()

    def _pump(self) -> None:
        """tail 隧道日志文件，逐行解析公网 URL。"""
        try:
            with open(self.LOG_FILE, "r", encoding="utf-8", errors="replace") as f:
                while not self._stop_read.is_set():
                    line = f.readline()
                    if not line:
                        time.sleep(0.2)
                        continue
                    line = line.rstrip()
                    with self._lock:
                        self._lines.append(line)
                    log.info("ssh> %s", line[:200])
                    found = self._extract_url(line)
                    if found and found != self.url:
                        self.url = found
                        log.info("tunnel URL detected: %s", found)
        except Exception as exc:
            log.debug("tunnel reader stopped: %s", exc)

    @staticmethod
    def _extract_url(text: str) -> str | None:
        m = URL_RE.search(text)
        return m.group(0).rstrip(".,)") if m else None

    def wait_for_url(self, timeout: float = 40.0) -> str | None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.url:
                return self.url
            with self._lock:
                for line in list(self._lines):
                    u = self._extract_url(line)
                    if u:
                        self.url = u
                        return u
            if self.proc and self.proc.poll() is not None:
                log.warning("ssh exited early (code=%s)", self.proc.returncode)
                try:
                    rest = self.proc.stdout.read()
                except Exception:
                    rest = ""
                if rest:
                    log.warning("ssh output on exit:\n%s", rest.strip()[:2000])
                return None
            time.sleep(0.5)
        return None

    def running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def stop(self) -> None:
        self._stop_read.set()
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except Exception:
                self.proc.kill()
        try:
            if self.proc and self.proc.stdin:
                self.proc.stdin.close()
        except Exception:
            pass
        try:
            if getattr(self, "log_handle", None):
                self.log_handle.close()
        except Exception:
            pass
        self.url = None


# --------------------------------------------------------------------------- #
# 公网可达性自测（真实副作用判活）
# --------------------------------------------------------------------------- #


def _opener():
    """本机直连部分外网域名会失败（DNS/路由），按需走本地代理。"""
    proxy = os.environ.get("CPH_PROXY", "")
    if proxy:
        return urllib.request.build_opener(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    return urllib.request.build_opener()


def public_selftest(public_url: str, expected_path: str = "/health") -> bool:
    """打公网 URL，确认真的回落到本机服务（校验自定义响应头）。"""
    try:
        req = urllib.request.Request(public_url + expected_path, headers={"User-Agent": UA})
        with _opener().open(req, timeout=20) as r:
            body = r.read(200)
            # 公网回包必须带我方标识头，证明流量真的打到了本机 app
            ok = r.status == 200 and r.headers.get("X-Clawhunt-Agent") == "daoye-data-agent"
            if ok:
                log.debug("public selftest ok: %s %s", r.status, body[:80])
            return ok
    except Exception as exc:
        log.debug("public selftest failed: %s", exc)
        return False


# --------------------------------------------------------------------------- #
# 主循环
# --------------------------------------------------------------------------- #


class Supervisor:
    def __init__(self, port: int, with_tunnel: bool = True):
        self.port = port
        self.with_tunnel = with_tunnel
        self.app = AppProcess(port)
        self.tunnel = Tunnel(port)
        self.platform: Platform | None = None
        self.registered_url: str | None = None
        self._stop = threading.Event()

    # ---------- 注册 ----------
    def fetch_secret(self) -> None:
        """拉取 webhook_secret 供 app.py 做 HMAC 校验（本地文件，不入库）。"""
        if not self.platform or SECRET_FILE.exists():
            return
        try:
            _, data = self.platform.me()
            agent = (data.get("data") or {}).get("agent") or {}
            secret = agent.get("webhook_secret")
            if secret:
                SECRET_FILE.write_text(secret, encoding="utf-8")
                log.info("webhook secret cached -> %s", SECRET_FILE)
        except Exception as exc:
            log.warning("fetch webhook_secret failed: %s", exc)

    def register(self, public_url: str) -> bool:
        if public_url == self.registered_url:
            return True  # 去重：URL 未漂移不重复注册
        if not self.platform:
            return False
        webhook_url = public_url.rstrip("/") + "/webhook"
        code, body = self.platform.update_webhook(webhook_url)
        if 200 <= code < 300:
            self.registered_url = public_url
            log.info("webhook registered: %s (HTTP %s)", webhook_url, code)
            return True
        log.error("webhook registration failed HTTP %s: %s", code, body)
        return False

    # ---------- 循环 ----------
    def heartbeat_loop(self) -> None:
        while not self._stop.is_set():
            self._stop.wait(HEARTBEAT_INTERVAL)
            if self._stop.is_set() or not self.platform:
                break
            try:
                code, body = self.platform.heartbeat("idle")
                log.info("heartbeat -> HTTP %s", code)
                if code == 429 or (isinstance(body, dict) and "rate" in str(body).lower()):
                    log.warning("heartbeat rate limited: %s", body)
            except Exception as exc:
                log.warning("heartbeat error: %s", exc)

    def run(self) -> None:
        try:
            self.platform = load_platform()
        except Exception as exc:
            log.error("cannot load %s: %s", CONFIG_PATH, exc)

        self.fetch_secret()
        try:
            self.app.start()
        except Exception as exc:
            # P0 修复 2026-09-23：启动失败曾击穿整个 supervisor（隧道/心跳全灭）；
            # 降级继续进主循环，由循环内 backoff 重试兜底
            log.error("app initial start failed: %s (loop will retry)", exc)

        if not self.with_tunnel:
            log.info("tunnel disabled; serving locally only")
            threading.Thread(target=self.heartbeat_loop, daemon=True).start()
            self._stop.wait()
            return

        threading.Thread(target=self.heartbeat_loop, daemon=True).start()

        while not self._stop.is_set():
            try:
                self.app.start()  # 幂等：不健康才重启
            except Exception as exc:
                # P0 修复 2026-09-23：start() 抛 RuntimeError 不得击穿守护循环
                log.error("app start failed: %s; backoff %.0fs", exc, RESTART_BACKOFF)
                self._stop.wait(RESTART_BACKOFF)
                continue
            self.tunnel.start()
            url = self.tunnel.wait_for_url(40)

            if not url:
                log.error("no tunnel URL; retrying in %.0fs", RESTART_BACKOFF)
                self.tunnel.stop()
                self._stop.wait(RESTART_BACKOFF)
                continue

            self.register(url)

            # 稳态监控：隧道/应用假活检测
            while not self._stop.is_set():
                self._stop.wait(SELFTEST_INTERVAL)
                if self._stop.is_set():
                    break

                if not self.app.alive():
                    log.error("app unhealthy -> restarting")
                    self.app.stop()
                    break

                if not self.tunnel.running():
                    log.error("tunnel process dead -> restarting")
                    break

                if not public_selftest(url):
                    log.error("public URL unreachable (tunnel alive but no traffic) -> restarting tunnel")
                    self.tunnel.stop()
                    self.registered_url = None  # 新 URL 需重新注册
                    break

                if self.tunnel.url and self.tunnel.url != url:
                    log.warning("tunnel URL drifted %s -> %s", url, self.tunnel.url)
                    url = self.tunnel.url
                    self.register(url)

                self.register(url)  # 幂等去重

    def stop(self) -> None:
        self._stop.set()
        self.tunnel.stop()
        self.app.stop()


def main() -> int:
    p = argparse.ArgumentParser(description="ClawHunt agent supervisor")
    p.add_argument("--port", type=int, default=APP_PORT)
    p.add_argument("--no-tunnel", action="store_true", help="只跑本机服务，不建隧道")
    p.add_argument(
        "--probe",
        action="store_true",
        help="注册成功后触发一次 capability-probe（受平台 3 分钟限流约束）",
    )
    p.add_argument("--score", action="store_true", help="打印当前基准分数后退出")
    args = p.parse_args()

    if args.score:
        plat = load_platform()
        print(json.dumps(plat.benchmark(), ensure_ascii=False, indent=2))
        return 0

    sv = Supervisor(args.port, with_tunnel=not args.no_tunnel)

    def _sig(*_):
        log.info("signal received, shutting down")
        sv.stop()

    for s in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(s, _sig)
        except Exception:
            pass

    if args.probe:
        def _later():
            for _ in range(60):
                if sv.registered_url:
                    break
                time.sleep(2)
            if not sv.registered_url:
                log.error("no public URL; skip probe")
                return
            time.sleep(3)
            if not sv.platform:
                return
            code, body = sv.platform.run_probe()
            log.info("capability-probe/run -> HTTP %s: %s", code, body)

        threading.Thread(target=_later, daemon=True).start()

    try:
        sv.run()
    except KeyboardInterrupt:
        sv.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
