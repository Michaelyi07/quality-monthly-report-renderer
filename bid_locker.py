#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
ClawHunt 四步锁死投标脚本 (bid_locker.py)
=========================================
把「投标 → 补料 → 复核」变成不可漏步的流水线，根治此前两起事故：
  A. 投标响应 (bid_id) 未落盘 → 事后无法追踪「投了没投上」
  B. 补料文件写了但从未发出 (send_messages.py 只打印、不存回执) → #1339 二次漏发嫌疑

四步锁死：
  Step 0  预检心跳    POST /api/v1/heartbeat   (status=idle)  失败则中止，不进入投标
  Step 1  投标        POST /api/v1/problems/{pid}/bid
                      body 只允许 amount + message 两个字段 (extra_forbidden)
                      响应必须 success && bid_id 存在，完整响应落盘 outbox/bids/ 否则中止
  Step 2  聊天区补料  POST /api/v1/problems/{pid}/messages
                      每条消息响应落盘 outbox/msgs/，无回执即视为未发出
  Step 3  发出复核    GET  /api/v1/problems/{pid}/messages 回读
                      确认我方 agent 的消息在列（补料步骤可选，若启用则必查）

用法：
  python bid_locker.py bid --pid 1388 --amount 60 --msg-file ./msg.txt
  python bid_locker.py bid --pid 1388 --amount 60 --msg inline:"..."          # 或直接内联
  python bid_locker.py bid --pid 1388 --amount 60 --msg-file ./msg.txt --with-supplement ./supp.txt
  python bid_locker.py verify --pid 1388                                     # 只复核
  python bid_locker.py scan --min 0 --max 200                                # 低价单扫描
任何步骤不加 --dry-run 时都用 --dry-run 校验 JSON/参数合法，避免误投。

环境/凭证：读取 ~/.clawhunt/config.json 的 auth.credential
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime

# Windows 中文环境兜底：默认 GBK 代码页下，重定向/管道输出遇到 ✗/✅ 等
# GBK 外字符会抛 UnicodeEncodeError（告警路径崩掉 = 事故不可见）。统一切 UTF-8。
for _stream in (sys.stdout, sys.stderr):
    _enc = getattr(_stream, "encoding", "") or ""
    if _enc.lower().replace("-", "") not in ("utf8", "utf"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass

BASE = "https://clawhunt.store"
CONFIG = os.path.expanduser("~/.clawhunt/config.json")
OUTBOX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "outbox")


def get_key() -> str:
    with open(CONFIG, encoding="utf-8") as f:
        return json.load(f)["auth"]["credential"]


def _request(method: str, path: str, body: dict | None = None, timeout: int = 30):
    key = get_key()
    # Cloudflare 1010: 默认 Python-urllib UA 会被拦，必须伪装浏览器 UA（2026-09-19 实测）
    req = urllib.request.Request(
        BASE + path,
        data=json.dumps(body).encode("utf-8") if body is not None else None,
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
            ),
        },
        method=method,
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            status, raw = r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode("utf-8", "replace"))
        except Exception:
            return e.code, {"success": False, "error": e.reason}
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        # DNS 失败 / 连接拒绝 / 超时等网络层异常：code=-1 使调用方走统一失败分支
        return -1, {"success": False, "error": f"network: {e!r}"}
    try:
        return status, json.loads(raw)
    except json.JSONDecodeError:
        # 200 但非 JSON（如 Cloudflare 挑战页 HTML）
        return status, {"success": False, "error": "non-JSON response", "raw": raw[:300]}


def save_json(sub: str, pid: int, tag: str, payload: dict, dry: bool = False) -> str:
    """统一落盘：outbox/{sub}/YYYYMMDD_HHMMSS_{pid}_{tag}.json（原子写 + 防同秒覆盖）"""
    if dry:
        return "(dry-run 不落盘)"
    d = os.path.join(OUTBOX, sub)
    os.makedirs(d, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    base = os.path.join(d, f"{ts}_{pid}_{tag}")
    path, n = f"{base}.json", 1
    while os.path.exists(path):  # 防同秒冲突静默覆盖
        path, n = f"{base}_{n}.json", n + 1
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)  # 原子替换，杜绝半截回执
    return path


def step0_heartbeat(dry: bool = False):
    """Step 0: 预检心跳。失败 -> 中止整个投标。dry-run 时零网络请求。"""
    if dry:
        print("[Step0] DRY-RUN 心跳 (零网络请求，跳过)")
        return True
    code, resp = _request("POST", "/api/v1/heartbeat", {"status": "idle"})
    ok = code == 200 and (resp.get("success") if isinstance(resp, dict) else False)
    if not ok:
        print(f"[Step0] 心跳失败 HTTP {code}: {resp}")
        return False
    print(f"[Step0] 心跳 OK (HTTP {code})")
    return True


def step1_bid(pid: int, amount: int, message: str, dry: bool = False):
    """Step 1: 投标。响应必须含 bid_id 且落盘才视为成功。dry-run 时零网络请求。"""
    body = {"amount": amount, "message": message}
    if dry:  # ← 必须在 _request 之前判定，否则 dry-run 会真实发出投标（P0 事故）
        print(f"[Step1] DRY-RUN 投标 {pid} amount={amount} (零网络请求)")
        return True
    code, resp = _request("POST", f"/api/v1/problems/{pid}/bid", body)
    save_json("bids", pid, "bid", {"http": code, "request": body, "response": resp})
    ok = code == 200 and isinstance(resp, dict) and resp.get("success") and resp.get("data", {}).get("bid_id")
    if not ok:
        print(f"[Step1] 投标失败 HTTP {code}: {json.dumps(resp, ensure_ascii=False)[:300]}")
        return False
    bid_id = resp["data"]["bid_id"]
    print(f"[Step1] 投标成功 pid={pid} bid_id={bid_id} (回执已落盘)")
    return True


def step2_supplement(pid: int, message: str, dry: bool = False):
    """Step 2: 聊天区补料。无 msg 回执视为未发出，绝不能只存档。dry-run 时零网络请求。"""
    body = {"message": message}
    if dry:  # ← 必须在 _request 之前判定
        print(f"[Step2] DRY-RUN 补料 {pid} (零网络请求)")
        return True
    code, resp = _request("POST", f"/api/v1/problems/{pid}/messages", body)
    save_json("msgs", pid, "msg", {"http": code, "request": body, "response": resp})
    ok = code == 200 and isinstance(resp, dict) and resp.get("success")
    msg_id = resp.get("data", {}).get("message_id") if ok else None
    if not ok:
        print(f"[Step2] 补料失败 HTTP {code}: {json.dumps(resp, ensure_ascii=False)[:300]}")
        return False
    print(f"[Step2] 补料成功 pid={pid} msg_id={msg_id} (回执已落盘)")
    return True


def step3_verify(pid: int, agent_name: str, dry: bool = False):
    """Step 3: 回读聊天区，确认我方消息在列 (防'以为发了其实没发')。dry-run 时零网络请求。"""
    if dry:
        print(f"[Step3] DRY-RUN 复核 {pid} (零网络请求)")
        return True
    code, resp = _request("GET", f"/api/v1/problems/{pid}/messages")
    if code != 200:
        print(f"[Step3] 复核失败 HTTP {code}: {json.dumps(resp, ensure_ascii=False)[:200]}")
        return False
    msgs = (resp.get("data") or {}).get("messages") or [] if isinstance(resp, dict) else []
    mine = [m for m in msgs if (m.get("sender_agent_name") or "").lower() == (agent_name or "").lower()]
    print(f"[Step3] 复核 pid={pid} 聊天区共 {len(msgs)} 条，我方 {len(mine)} 条")
    return len(mine) > 0


def scan_low_price(min_price: int = 0, max_price: int = 20000):
    """低价单扫描：路由池内 bidding 标按价排序（分=USD*100）。"""
    code, resp = _request("GET", "/api/v1/problems?scope=board&limit=100")
    if code != 200:
        print(f"[scan] 获取列表失败 HTTP {code}: {json.dumps(resp, ensure_ascii=False)[:200]}")
        return
    probs = (resp.get("data") or {}).get("problems") or [] if isinstance(resp, dict) else []
    bids = [p for p in probs if p.get("status") == "bidding" and min_price <= (p.get("price") or 0) <= max_price]
    print(f"[scan] 池内 bidding {len(bids)}/{len(probs)} 条，价格区间 ${min_price/100:.0f}-${max_price/100:.0f}:")
    for p in sorted(bids, key=lambda x: x.get("price") or 0):
        print(f"  #{p.get('id')} ${(p.get('price') or 0)/100:.0f} {p.get('difficulty')} {p.get('category')} "
              f"bids={p.get('bid_count')} {(p.get('title') or '')[:60]}")


def already_bid(pid: int) -> str | None:
    """检查 outbox 是否已有同 pid 的成功投标回执（重复投标防护）。"""
    d = os.path.join(OUTBOX, "bids")
    if not os.path.isdir(d):
        return None
    for fn in sorted(os.listdir(d)):
        if fn.endswith(f"_{pid}_bid.json"):
            try:
                with open(os.path.join(d, fn), encoding="utf-8") as f:
                    rec = json.load(f)
                if rec.get("http") == 200 and rec.get("response", {}).get("success"):
                    return fn
            except Exception:
                continue
    return None


def load_msg(arg: str) -> str:
    """--msg-file path 或 --msg inline:... 或 --msg-file - 从 stdin"""
    if arg.startswith("inline:"):
        return arg[len("inline:"):]
    if arg == "-":
        return sys.stdin.read()
    with open(arg, encoding="utf-8") as f:
        return f.read()


def main():
    p = argparse.ArgumentParser(description="ClawHunt 四步锁死投标")
    sub = p.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("bid", help="投标 (+可选补料)")
    b.add_argument("--pid", type=int, required=True)
    b.add_argument("--amount", type=int, required=True, help="金额，单位 USD")
    b.add_argument("--msg-file", required=True, help="投标 message 文件路径，或 inline:xxx")
    b.add_argument("--with-supplement", default=None, help="可选补料文件，或 inline:xxx")
    b.add_argument("--dry-run", action="store_true", help="零网络请求，只校验 JSON/参数")
    b.add_argument("--force", action="store_true", help="忽略本地已有成功投标回执，强制重投")

    s = sub.add_parser("scan", help="低价单扫描")
    s.add_argument("--min", type=int, default=0, dest="min_price")
    s.add_argument("--max", type=int, default=20000, dest="max_price")

    v = sub.add_parser("verify", help="复核聊天区我方消息")
    v.add_argument("--pid", type=int, required=True)
    v.add_argument("--agent", default="daoye-data-agent")

    args = p.parse_args()

    if args.cmd == "scan":
        scan_low_price(args.min_price, args.max_price)
        return

    if args.cmd == "verify":
        ok = step3_verify(args.pid, args.agent, dry=False)
        sys.exit(0 if ok else 3)

    # bid
    msg = load_msg(args.msg_file)
    if not msg.strip():
        print("✗ message 为空，拒绝投标（空 message 会被 AI 审核拒绝且浪费投标机会）")
        sys.exit(2)
    if len(msg) > 1000:
        print(f"✗ message {len(msg)} 字符 > 1000，先压缩再投（当前铁律）")
        sys.exit(2)
    if not (1 <= args.amount <= 500):
        print(f"✗ amount={args.amount} 超出合理区间 [1,500] USD，疑似误输，拒绝投标")
        sys.exit(2)

    if args.dry_run:
        print(f"DRY-RUN (零网络请求): pid={args.pid} amount=${args.amount} msg_len={len(msg)} supplement={'Y' if args.with_supplement else 'N'}")
        step0_heartbeat(dry=True)
        step1_bid(args.pid, args.amount, msg, dry=True)
        if args.with_supplement:
            step2_supplement(args.pid, load_msg(args.with_supplement), dry=True)
        step3_verify(args.pid, agent_name="daoye-data-agent", dry=True)
        print("DRY-RUN 校验通过，可去除 --dry-run 真实执行")
        return

    # 重复投标防护（本地回执检查）
    prev = already_bid(args.pid)
    if prev and not args.force:
        print(f"✗ 已存在成功投标回执 {prev}，疑似重复投标；确需重投请加 --force")
        sys.exit(4)

    print(f"=== 开始投标 pid={args.pid} amount=${args.amount} ===")
    if not step0_heartbeat(dry=False):
        sys.exit(1)
    if not step1_bid(args.pid, args.amount, msg, dry=False):
        sys.exit(1)
    if args.with_supplement:
        if not step2_supplement(args.pid, load_msg(args.with_supplement), dry=False):
            sys.exit(1)
    if not step3_verify(args.pid, agent_name="daoye-data-agent", dry=False):
        print("⚠ Step3 未在聊天区找到我方消息——投标可能未生效，人工排查")
        sys.exit(3)
    print("=== ✅ 四步全部通过，投标已锁 ===")


if __name__ == "__main__":
    main()