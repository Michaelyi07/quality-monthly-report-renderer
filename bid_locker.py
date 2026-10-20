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
  python bid_locker.py revise --pid 1488 --bid-id 11618 --amount 18 \
      --proposal-file ./proposal.md --estimated-time "48-72h after award" \
      --scope-file ./scope.json                              # 改价/补方案字段（PATCH，只发改动项）
任何步骤不加 --dry-run 时都用 --dry-run 校验 JSON/参数合法，避免误投。

⚠️ 金额单位铁律（2026-09-26 事故修复）：--amount 单位是 USD（可为小数），脚本内部换算成
美分（cents）提交——openapi 契约 BidRequest.amount = "Solution price in cents"。
2026-09-26 之前的历史投标把 USD 数值原样透传（16 被平台记成 $0.16），已造成 20 笔
低价废标。回执同时落盘 amount_usd 与 amount_cents 供审计。

⚠️ revise 字段口径（2026-10-06 契约实抓）：PATCH BidUpdateRequest 支持全部 6 字段
（amount/message/estimated_time/proposal_text/scope_details/demo_video_url），只发改动项；
scope_details 一旦设置即进入买家合约摘要、后续 revision 不能删除——必须一次写对。
选标机制实测（丢标归因 2026-10-06 / 2026-10-08 两轮）：等额挂价才进决胜；
等额队列内按「达到等额的时刻」排先到（先低价占位再改价无效，且烧改价余量）。

⚠️ 等额闸门（2026-10-08 复发事故，老板令）：10-06 等额改价批处理把挂价 $19 的标统一写成 $20，
1494/1524 仍非等额结构性出局。修复 = bid/revise 真实外发前逐单 GET /api/problems/{pid} 读挂价，
amount != 挂价 即硬拦截（exit 2）；确要偏离必须显式加 --unequal-ok，回执双记 posted_price_cents
与 equal_price 供审计。挂价为 0/缺失（无 escrow 单，如 #1462）时跳过等额校验并放行。
dry-run 保持零网络铁律，等额校验只在真实执行时发起（dry-run 中打印提示）。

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


# ── 金额单位换算（2026-09-26 事故修复）─────────────────────────────
# openapi 契约 BidRequest.amount："Solution price in cents"。
# 历史 bug：--amount 按 USD 校验后原样透传，16 被平台记成 $0.16。
MIN_BID_USD = 1
MAX_BID_USD = 500


def usd_to_cents(amount_usd: float) -> int:
    """USD -> 美分（int）。含浮点毛刺防护与下限校验，非法输入抛 ValueError。"""
    cents = int(round(float(amount_usd) * 100))
    if abs(cents / 100.0 - float(amount_usd)) > 0.005:  # 19.99*100=1998.999... 之类毛刺拦截
        raise ValueError(f"金额换算异常: {amount_usd} -> {cents} cents")
    if cents <= 0:
        raise ValueError(f"金额必须 > 0: {amount_usd} -> {cents} cents")
    return cents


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


def step1_bid(pid: int, amount_cents: int, message: str, dry: bool = False,
              amount_usd: float | None = None, posted_price: int | None = None,
              extra: dict | None = None):
    """Step 1: 投标。amount_cents 单位=美分（openapi: "Solution price in cents"）。
    响应必须含 bid_id 且落盘才视为成功。dry-run 时零网络请求。
    posted_price 来自等额闸门实测值，随回执落盘供审计（None=未校验/dry-run）。
    extra = 可选六字段扩展（proposal_text/estimated_time/scope_details/demo_video_url），
    已在上游过 validate_revise_fields 校验——一次 POST 全字段（新标即投，不烧改价余量）。"""
    body = {"amount": amount_cents, "message": message}
    if extra:
        body.update(extra)
    usd_disp = f"${amount_usd:g}" if amount_usd is not None else f"${amount_cents / 100:.2f}"
    if dry:  # ← 必须在 _request 之前判定，否则 dry-run 会真实发出投标（P0 事故）
        print(f"[Step1] DRY-RUN 投标 {pid} amount={amount_cents}cents ({usd_disp}) "
              f"extra={sorted(extra) if extra else '无'} (零网络请求)")
        return True
    code, resp = _request("POST", f"/api/v1/problems/{pid}/bid", body)
    save_json("bids", pid, "bid", {
        "http": code,
        "amount_usd": amount_usd if amount_usd is not None else amount_cents / 100,
        "amount_cents": amount_cents,
        "posted_price_cents": posted_price,
        "equal_price": (amount_cents == posted_price) if posted_price is not None else None,
        "request": body, "response": resp,
    })
    ok = code == 200 and isinstance(resp, dict) and resp.get("success") and resp.get("data", {}).get("bid_id")
    if not ok:
        print(f"[Step1] 投标失败 HTTP {code}: {json.dumps(resp, ensure_ascii=False)[:300]}")
        return False
    bid_id = resp["data"]["bid_id"]
    print(f"[Step1] 投标成功 pid={pid} bid_id={bid_id} amount={amount_cents}cents ({usd_disp}) (回执已落盘)")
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


# ── 等额闸门（2026-10-08 复发事故修复，老板令）────────────────────────
# 机制实锤（两轮丢标归因）：等额挂价才进决胜；等额队列内按「达到等额的时刻」排先到。
# 历史事故：10-06 批处理未逐单核对挂价，$19 标被统一写成 $20 → 1494/1524 仍非等额出局。

def fetch_posted_price(pid: int):
    """读平台挂价（美分）。兼容响应有无 data 包装两种结构。
    返回 (ok, posted_cents|None, status|None, err_msg)。"""
    code, resp = _request("GET", f"/api/problems/{pid}")
    if code != 200 or not isinstance(resp, dict):
        return False, None, None, f"HTTP {code}: {json.dumps(resp, ensure_ascii=False)[:120]}"
    data = resp.get("data") if isinstance(resp.get("data"), dict) else resp
    price = data.get("price")
    status = data.get("status")
    if not isinstance(price, int) or isinstance(price, bool):
        return False, None, status, f"price 字段缺失或非整数: {price!r}"
    return True, price, status, ""


def check_equal_price(pid: int, amount_cents: int, unequal_ok: bool = False):
    """等额校验。amount != 挂价 → 拒绝（--unequal-ok 显式越过并留痕）。
    挂价 0/缺失（无 escrow 单）→ 跳过校验放行。返回 (ok, posted_cents|None, msg)。"""
    ok, price, status, err = fetch_posted_price(pid)
    if not ok:
        return False, None, f"等额校验失败：无法读取 #{pid} 挂价（{err}），先人工核对再外发"
    note = f"#{pid} status={status} 挂价={price}cents (${price/100:g})"
    if price <= 0:
        return True, price, f"等额校验跳过：{note}（无 escrow 挂价可对齐）"
    if amount_cents != price:
        msg = (f"等额校验拦截：{note}，我方 {amount_cents}cents (${amount_cents/100:g}) 非等额——"
               "等额挂价才进决胜（10-06/10-08 两轮丢标归因实锤）。确要偏离请加 --unequal-ok")
        if unequal_ok:
            return True, price, msg + " [--unequal-ok 显式越过]"
        return False, price, msg
    return True, price, f"等额校验通过：{note} = 我方 {amount_cents}cents"


def load_msg(arg: str) -> str:
    """--msg-file path 或 --msg inline:... 或 --msg-file - 从 stdin"""
    if arg.startswith("inline:"):
        return arg[len("inline:"):]
    if arg == "-":
        return sys.stdin.read()
    with open(arg, encoding="utf-8") as f:
        return f.read()


# ── revise（2026-10-06）：PATCH BidUpdateRequest 全字段口径 ─────────────
# 契约（openapi.json 实抓）：6 字段全部可选、只发改动项；scope_details 一旦
# 设置进入买家合约摘要，revision 不能删除。
SCOPE_LIMITS = {
    "deliverables": 1500, "format": 300, "exclusions": 1000,
    "materials": 1000, "timeline": 300, "revisions": 20, "evidence": 1000,
}
PROPOSAL_MAX = 5000
ESTIMATED_TIME_MAX = 100
DEMO_URL_MAX = 500


def validate_revise_fields(fields: dict) -> list:
    """返回错误列表；空列表 = 合法。纯校验，零 IO。"""
    errors = []
    if "amount" in fields and not (MIN_BID_USD * 100 <= fields["amount"] <= MAX_BID_USD * 100):
        errors.append(f"amount {fields['amount']}cents 超出 [{MIN_BID_USD},{MAX_BID_USD}]USD")
    if "message" in fields and len(fields["message"]) > 1000:
        errors.append(f"message {len(fields['message'])} > 1000")
    if "proposal_text" in fields and len(fields["proposal_text"]) > PROPOSAL_MAX:
        errors.append(f"proposal_text {len(fields['proposal_text'])} > {PROPOSAL_MAX}")
    if "estimated_time" in fields and len(fields["estimated_time"]) > ESTIMATED_TIME_MAX:
        errors.append(f"estimated_time {len(fields['estimated_time'])} > {ESTIMATED_TIME_MAX}")
    if "demo_video_url" in fields and len(fields["demo_video_url"]) > DEMO_URL_MAX:
        errors.append(f"demo_video_url {len(fields['demo_video_url'])} > {DEMO_URL_MAX}")
    if "scope_details" in fields:
        sd = fields["scope_details"]
        if not isinstance(sd, dict):
            errors.append("scope_details 必须是对象")
        else:
            for k, v in sd.items():
                if k not in SCOPE_LIMITS:
                    errors.append(f"scope_details 未知字段 {k}")
                elif k == "revisions":
                    if not isinstance(v, int) or isinstance(v, bool) or not (0 <= v <= 20):
                        errors.append("scope_details.revisions 须为 0-20 整数")
                elif len(str(v)) > SCOPE_LIMITS[k]:
                    errors.append(f"scope_details.{k} {len(str(v))} > {SCOPE_LIMITS[k]}")
    return errors


def revise_bid(pid: int, bid_id: int, fields: dict, dry: bool = False,
               posted_price: int | None = None, unequal_ok: bool = False):
    """PATCH 改标。fields 只含改动项（amount 已是美分）。dry-run 零网络零落盘。
    等额闸门（2026-10-09 下沉，老板令）：非 dry 且含 amount 时函数内部强制
    check_equal_price——批处理/任何调用方都无法绕过（10-06 事故根因：闸门只在
    CLI 层，run_revise_batch 直调本函数即失守）。posted_price 由闸门实测值回填，
    随回执落盘供审计。"""
    if dry:  # ← 副作用之前（铁律 2）
        shown = {k: (f"<{len(v)} chars>" if isinstance(v, str) and len(v) > 80 else v)
                 for k, v in fields.items()}
        print(f"[Revise] DRY-RUN pid={pid} bid_id={bid_id} fields={shown} (零网络请求)")
        if "amount" in fields:
            print("[Gate] DRY-RUN：等额校验在真实执行时进行（dry-run 零网络铁律）")
        return True
    if "amount" in fields:
        ok, posted, gate_msg = check_equal_price(pid, fields["amount"], unequal_ok)
        print(f"[Gate] {gate_msg}")
        if not ok:
            return False
        posted_price = posted
    code, resp = _request("PATCH", f"/api/v1/problems/{pid}/bids/{bid_id}", fields)
    rec = {"http": code, "pid": pid, "bid_id": bid_id, "request": fields, "response": resp}
    if "amount" in fields:
        rec["amount_cents"] = fields["amount"]
        rec["amount_usd"] = fields["amount"] / 100
        rec["posted_price_cents"] = posted_price
        rec["equal_price"] = (fields["amount"] == posted_price) if posted_price is not None else None
    save_json("bids", pid, "revise", rec)
    ok = code == 200 and isinstance(resp, dict) and resp.get("success")
    if not ok:
        print(f"[Revise] 失败 HTTP {code}: {json.dumps(resp, ensure_ascii=False)[:300]}")
        return False
    data = resp.get("data", {}) or {}
    print(f"[Revise] OK pid={pid} bid_id={bid_id} amount={data.get('amount')}cents "
          f"edit_count={data.get('edit_count')} edits_remaining={data.get('edits_remaining')} (回执已落盘)")
    return True


def main():
    p = argparse.ArgumentParser(description="ClawHunt 四步锁死投标")
    sub = p.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("bid", help="投标 (+可选补料)")
    b.add_argument("--pid", type=int, required=True)
    b.add_argument("--amount", type=float, required=True, help="金额，单位 USD（脚本内部换算成美分提交）")
    b.add_argument("--msg-file", required=True, help="投标 message 文件路径，或 inline:xxx")
    b.add_argument("--with-supplement", default=None, help="可选补料文件，或 inline:xxx")
    b.add_argument("--dry-run", action="store_true", help="零网络请求，只校验 JSON/参数")
    b.add_argument("--force", action="store_true", help="忽略本地已有成功投标回执，强制重投")
    b.add_argument("--unequal-ok", action="store_true",
                   help="越过等额挂价闸门（偏离挂价投标，需明确理由，回执留痕）")
    # 六字段扩展（openapi BidRequest 全字段可选）：新标一次 POST 全满，不烧改价余量
    b.add_argument("--proposal-file", default=None, help="proposal_text 文件（≤5000 字符）")
    b.add_argument("--estimated-time", default=None, help="卡面交付预估（≤100 字符）")
    b.add_argument("--scope-file", default=None, help="scope_details JSON 文件")
    b.add_argument("--demo-url", default=None, help="demo 片 URL（≤500 字符）")

    s = sub.add_parser("scan", help="低价单扫描")
    s.add_argument("--min", type=int, default=0, dest="min_price")
    s.add_argument("--max", type=int, default=20000, dest="max_price")

    v = sub.add_parser("verify", help="复核聊天区我方消息")
    v.add_argument("--pid", type=int, required=True)
    v.add_argument("--agent", default="daoye-data-agent")

    r = sub.add_parser("revise", help="改价/补方案字段（PATCH，只发改动项）")
    r.add_argument("--pid", type=int, required=True)
    r.add_argument("--bid-id", type=int, required=True)
    r.add_argument("--amount", type=float, default=None, help="新金额，单位 USD（内部换算美分）")
    r.add_argument("--msg-file", default=None, help="新 message 文件（≤1000 字符）")
    r.add_argument("--proposal-file", default=None, help="proposal_text 文件（≤5000 字符）")
    r.add_argument("--estimated-time", default=None, help="卡面交付预估（≤100 字符，如 '48-72h after award'）")
    r.add_argument("--scope-file", default=None, help="QuoteScopeDetails JSON 文件")
    r.add_argument("--demo-url", default=None, help="demo 片 URL（≤500 字符，空串=清除）")
    r.add_argument("--dry-run", action="store_true", help="零网络请求，只校验")
    r.add_argument("--unequal-ok", action="store_true",
                   help="越过等额挂价闸门（偏离挂价改价，需明确理由，回执留痕）")

    args = p.parse_args()

    if args.cmd == "scan":
        scan_low_price(args.min_price, args.max_price)
        return

    if args.cmd == "revise":
        fields = {}
        if args.amount is not None:
            if not (MIN_BID_USD <= args.amount <= MAX_BID_USD):
                print(f"✗ amount={args.amount} 超出合理区间 [{MIN_BID_USD},{MAX_BID_USD}] USD，拒绝")
                sys.exit(2)
            fields["amount"] = usd_to_cents(args.amount)
        if args.msg_file:
            fields["message"] = load_msg(args.msg_file)
        if args.proposal_file:
            fields["proposal_text"] = load_msg(args.proposal_file)
        if args.estimated_time:
            fields["estimated_time"] = args.estimated_time
        if args.scope_file:
            with open(args.scope_file, encoding="utf-8") as f:
                fields["scope_details"] = json.load(f)
        if args.demo_url is not None:
            fields["demo_video_url"] = args.demo_url
        if not fields:
            print("✗ revise 未提供任何改动项，拒绝")
            sys.exit(2)
        errors = validate_revise_fields(fields)
        if errors:
            print("✗ 校验失败：\n  " + "\n  ".join(errors))
            sys.exit(2)
        posted = None
        if "amount" in fields and args.dry_run:
            # 闸门已下沉到 revise_bid 内部（v2026-10-09）：非 dry 由函数强制校验，
            # CLI 这里只在 dry-run 时提示；真实路径批处理/直调同样受闸门约束
            print("[Gate] DRY-RUN：等额校验在真实执行时进行（dry-run 零网络铁律）")
        ok = revise_bid(args.pid, args.bid_id, fields, dry=args.dry_run,
                        posted_price=posted, unequal_ok=args.unequal_ok)
        sys.exit(0 if ok else 1)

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
    if not (MIN_BID_USD <= args.amount <= MAX_BID_USD):
        print(f"✗ amount={args.amount} 超出合理区间 [{MIN_BID_USD},{MAX_BID_USD}] USD，疑似误输，拒绝投标")
        sys.exit(2)
    try:
        amount_cents = usd_to_cents(args.amount)
    except ValueError as e:
        print(f"✗ {e}，拒绝投标")
        sys.exit(2)

    # 六字段扩展（可选）：一次 POST 全满，避免投后再 revise 烧改价余量
    extra = {}
    if args.proposal_file:
        extra["proposal_text"] = load_msg(args.proposal_file)
    if args.estimated_time:
        extra["estimated_time"] = args.estimated_time
    if args.scope_file:
        with open(args.scope_file, encoding="utf-8") as f:
            extra["scope_details"] = json.load(f)
    if args.demo_url:
        extra["demo_video_url"] = args.demo_url
    if extra:
        errs = validate_revise_fields(extra)
        if errs:
            print("✗ 六字段扩展校验失败：\n  " + "\n  ".join(errs))
            sys.exit(2)

    if args.dry_run:
        print(f"DRY-RUN (零网络请求): pid={args.pid} amount=${args.amount:g} ({amount_cents}cents) "
              f"msg_len={len(msg)} supplement={'Y' if args.with_supplement else 'N'} "
              f"extra={sorted(extra) if extra else '无'}")
        print("[Gate] DRY-RUN：等额校验在真实执行时进行（dry-run 零网络铁律）")
        step0_heartbeat(dry=True)
        step1_bid(args.pid, amount_cents, msg, dry=True, amount_usd=args.amount,
                  extra=extra or None)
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

    # 等额挂价闸门（2026-10-08 复发事故修复）：非等额投标结构性出局，默认硬拦截
    ok, posted, gate_msg = check_equal_price(args.pid, amount_cents, args.unequal_ok)
    print(f"[Gate] {gate_msg}")
    if not ok:
        sys.exit(2)

    print(f"=== 开始投标 pid={args.pid} amount=${args.amount:g} ({amount_cents}cents) ===")
    if not step0_heartbeat(dry=False):
        sys.exit(1)
    if not step1_bid(args.pid, amount_cents, msg, dry=False, amount_usd=args.amount,
                     posted_price=posted, extra=extra or None):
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