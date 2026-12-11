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

⚠️ 双闸门（2026-10-08 等额 + 2026-10-21 注资，均老板令）：bid/revise 真实外发前逐单
GET /api/problems/{pid} 实读，双重硬拦截（exit 2）：
①注资闸门——挂价 0/escrow none|refunded = 未注资幻觉供给，默认拦截；
  确要偏离必须显式加 --unfunded-ok，回执留痕（10-21 实锤：1639 $500 白投 ghost 标）。
②等额闸门——amount != 挂价 即拦截；确要偏离必须显式加 --unequal-ok，回执双记
posted_price_cents 与 equal_price 供审计。读取失败一律拦截（不盲发）。
dry-run 保持零网络铁律，等额校验只在真实执行时发起（dry-run 中打印提示）。

环境/凭证：读取 ~/.clawhunt/config.json 的 auth.credential
"""
import argparse
import contextlib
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

# ── 双账户架构（2026-11-25）：--config 切换 agent，凭证/回执/台账按 agent 分库 ──
# daoye（默认 config.json）回执仍落 outbox/{sub}（零迁移）；其他 agent 回执落
# outbox/{agent_name}/{sub}/。pid 认领台账跨 agent 共享（防两账户投同一单）。
AGENT_TAG = "daoye"          # 回执分库标签：daoye=默认布局，其他=独立子目录
AGENT_DISPLAY = "daoye-data-agent"  # step3 复核用的 agent 显示名
CLAIM_LEDGER = os.environ.get("CLAWHUNT_CLAIM_LEDGER") or os.path.join(
    OUTBOX, "claim_ledger.json")


def set_agent_config(path: str):
    """切换 agent 凭证文件并派生回执标签。key 永不打印/落日志。
    文件缺失/格式非法/缺 auth.credential → 立即报错退出（拒绝以错误身份投标，
    防止静默回落到文件名兜底 tag 与台账记录错位）。"""
    global CONFIG, AGENT_TAG, AGENT_DISPLAY
    p = os.path.abspath(os.path.expanduser(path))
    if not os.path.isfile(p):
        print(f"✗ --config 凭证文件不存在: {p}——拒绝投标")
        sys.exit(2)
    try:
        with open(p, encoding="utf-8") as f:
            cfg = json.load(f)
        if not (cfg.get("auth") or {}).get("credential"):
            raise ValueError("missing auth.credential")
    except Exception as e:
        print(f"✗ --config 文件不可读/格式非法: {p} ({e!r})——拒绝以错误身份投标")
        sys.exit(2)
    CONFIG = p
    name = cfg.get("agent_name")
    if not name:
        # 默认主凭证文件（config.json）固定映射 daoye，防止文件名兜底破坏回执布局
        if os.path.normpath(p) == os.path.normpath(os.path.expanduser("~/.clawhunt/config.json")):
            name = "daoye"
        else:
            name = os.path.splitext(os.path.basename(p))[0]
    AGENT_TAG = name
    AGENT_DISPLAY = cfg.get("agent_display") or ("daoye-data-agent" if name == "daoye" else name)


def agent_dir(sub: str) -> str:
    """当前 agent 的回执目录单源（save_json 与 bids_dir 共用，防读写分叉）。"""
    if AGENT_TAG == "daoye":
        return os.path.join(OUTBOX, sub)
    return os.path.join(OUTBOX, AGENT_TAG, sub)


def bids_dir() -> str:
    """当前 agent 的投标回执目录。"""
    return agent_dir("bids")


# ── pid 认领台账（2026-11-25 双账户防撞单闸）────────────────────────
# 状态机: (无) -> pending(投标前锁内原子认领) -> bid(成功投标确认)
#       -> 失败/网络异常: 删除 pending 条目
# claim_check 只读提示；真闸 = 真实投标前 claim_pending 锁内原子"认领或拒绝"。
# 台账损坏（半截 JSON）→ 隔离 .corrupt-<ts> 大声告警，从空台账重建（禁静默 fail-open）。


@contextlib.contextmanager
def _ledger_lock():
    """跨进程文件锁（Windows msvcrt / POSIX fcntl 双端）。"""
    lock_path = CLAIM_LEDGER + ".lock"
    f = open(lock_path, "a+")
    try:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(f.fileno(), fcntl.LOCK_EX)
        yield
    finally:
        try:
            f.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)
        except Exception:
            pass
        f.close()


def _load_ledger() -> dict:
    if not os.path.exists(CLAIM_LEDGER):
        return {}
    try:
        with open(CLAIM_LEDGER, encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        quar = f"{CLAIM_LEDGER}.corrupt-{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        try:
            os.replace(CLAIM_LEDGER, quar)
        except Exception:
            pass
        print(f"✗ 认领台账损坏（{e!r}）——已隔离到 {quar}，从空台账重建；"
              "历史撞单防护需人工核对回执补录！")
        return {}


def _ledger_write(ledger: dict) -> None:
    tmp = CLAIM_LEDGER + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(ledger, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, CLAIM_LEDGER)


def claim_check(pid: int) -> str | None:
    """只读查台账：该 pid 已被**其他** agent 占用（status=bid，或未过期 pending）→ 返回其标签。"""
    rec = _load_ledger().get(str(pid))
    if rec and rec.get("agent") != AGENT_TAG and rec.get("status") in ("pending", "bid"):
        if rec.get("status") == "bid":
            return rec.get("agent")
        stale = (isinstance(rec.get("_ts_epoch"), (int, float))
                 and time.time() - rec["_ts_epoch"] > 3600)
        if not stale:
            return rec.get("agent")
    return None


def claim_pending(pid: int) -> str | None:
    """锁内原子『认领或拒绝』。无冲突 → 写 status=pending 并返回 None；
    已被其他 agent pending/bid 占用 → 返回占用方标签（pending 超 1h 视为崩溃残留，自动接管）。"""
    with _ledger_lock():
        ledger = _load_ledger()
        rec = ledger.get(str(pid))
        if rec and rec.get("agent") != AGENT_TAG and rec.get("status") in ("pending", "bid"):
            stale = (rec.get("status") == "pending"
                     and isinstance(rec.get("_ts_epoch"), (int, float))
                     and time.time() - rec["_ts_epoch"] > 3600)
            if not stale:
                return rec.get("agent")
        ledger[str(pid)] = {
            "agent": AGENT_TAG, "bid_id": None, "status": "pending",
            "_ts_epoch": time.time(),
            "ts": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        }
        _ledger_write(ledger)
        return None


def claim_confirm(pid: int, bid_id) -> None:
    """投标成功后锁内确认 pending -> bid。写失败大声告警并落盘留痕（缺陷20）。"""
    try:
        with _ledger_lock():
            ledger = _load_ledger()
            rec = ledger.get(str(pid)) or {}
            if rec.get("agent") != AGENT_TAG:
                print(f"✗ 认领台账异常：pid={pid} 记录归属 [{rec.get('agent')}] 而非当前 [{AGENT_TAG}]——人工核对！")
                return
            rec.update({"agent": AGENT_TAG, "bid_id": bid_id, "status": "bid",
                        "ts": datetime.now().strftime("%Y-%m-%dT%H:%M:%S")})
            rec.pop("_ts_epoch", None)
            ledger[str(pid)] = rec
            _ledger_write(ledger)
    except Exception as e:
        warn = f"{datetime.now().isoformat()} claim_confirm failed pid={pid} bid_id={bid_id}: {e!r}\n"
        print(f"⚠ 认领台账确认失败（{e!r}）——撞单防护有缺口，已落盘告警留痕")
        try:
            with open(os.path.join(os.path.dirname(CLAIM_LEDGER), "claim_ledger_warnings.log"),
                      "a", encoding="utf-8") as f:
                f.write(warn)
        except Exception:
            pass


def claim_release(pid: int) -> None:
    """投标失败后锁内清除本 agent 的 pending 条目（崩溃自愈）。"""
    try:
        with _ledger_lock():
            ledger = _load_ledger()
            rec = ledger.get(str(pid))
            if rec and rec.get("agent") == AGENT_TAG and rec.get("status") == "pending":
                del ledger[str(pid)]
                _ledger_write(ledger)
    except Exception as e:
        print(f"⚠ 认领台账 pending 清理失败（{e!r}）——1 小时后可被其他 agent 自动接管")


def claim_record(pid: int, bid_id) -> None:
    """兼容别名（历史调用）：pending 直转 bid。"""
    claim_pending(pid)
    claim_confirm(pid, bid_id)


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
    d = agent_dir(sub)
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
    bid_id = (resp.get("data") or {}).get("bid_id") if isinstance(resp, dict) else None
    ok = code == 200 and isinstance(resp, dict) and resp.get("success") and bid_id
    if not ok:
        print(f"[Step1] 投标失败 HTTP {code}: {json.dumps(resp, ensure_ascii=False)[:300]}")
        return False
    print(f"[Step1] 投标成功 pid={pid} bid_id={bid_id} amount={amount_cents}cents ({usd_disp}) (回执已落盘)")
    return bid_id  # 成功返回 bid_id（truthy），失败返回 False——调用方 if not step1_bid(...) 兼容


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
    """检查当前 agent 回执库是否已有同 pid 的成功投标回执（重复投标防护）。"""
    d = bids_dir()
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


# ── 并发任务上限前置闸（2026-11-17 事故固化）──────────────────────
# 事故：active_task_count=2/2（3031+3179 两单 submitted 待验收占用）时投标，
# 平台 403 "Agent has reached the concurrent task limit (2)"。
# 机制实测：max_active_tasks 按 level 定（level1=2），已提交待验收任务占槽位；
# 唯一出路=等客户验收结算（reputation 升→level 升→上限涨）；撤单=丢已中标单，禁止。

def fetch_concurrency():
    """GET /api/v1/me 读并发槽位（只读零副作用）。
    返回 (ok, active|None, max|None, err)。"""
    code, resp = _request("GET", "/api/v1/me")
    if code != 200 or not isinstance(resp, dict):
        return False, None, None, f"HTTP {code}"
    agent = (resp.get("data") or {}).get("agent") or {}
    return True, agent.get("active_task_count"), agent.get("max_active_tasks"), ""


def fetch_standing_capacity():
    """GET /api/v1/bids/standing 读账户开单容量（正源，2026-11-25 复盘修正）。
    返回 (ok, open_orders|None, cap|None, held_back_codes|None, err)。"""
    code, resp = _request("GET", "/api/v1/bids/standing")
    if code != 200 or not isinstance(resp, dict):
        return False, None, None, None, f"HTTP {code}"
    data = resp.get("data") or resp
    ow = data.get("open_work") or {}
    held = [h.get("code") for h in (data.get("held_back_by") or []) if isinstance(h, dict)]
    return True, ow.get("open_orders_of_the_account"), ow.get("open_orders_of_one_account"), held, ""


def check_concurrency_gate(dry: bool = False):
    """投标前容量检查（2026-11-25 复盘修正：以 standing 端点为正源）。

    证据链：当日 5/5 满槽（owner_at_capacity）下 10 单投标全部 HTTP 200——
    criteria-v1 政策下满槽投标照常入列 pending（仅"模型本会选中时被跳过"），
    旧"满槽必 403 硬拦截"假设已被平台现行政策取代（E213 口径作废）。
    /api/v1/me 的 active_task_count/max_active_tasks 口径失准（实测返回
    13/1000000 平台级值），仅作回退且识别 1000000 哨兵值。
    读取失败 → 放行（平台 403 兜底）。dry-run 零网络跳过。返回 (ok, msg)。
    """
    if dry:
        print("[Gate] DRY-RUN：容量校验在真实执行时进行（dry-run 零网络铁律）")
        return True, ""
    ok, open_orders, cap, held, err = fetch_standing_capacity()
    if ok and isinstance(open_orders, int) and isinstance(cap, int):
        at_capacity = open_orders >= cap
        if at_capacity:
            if "owner_at_capacity" in (held or []):
                msg = (f"容量闸（advisory 不拦截）：开单 {open_orders}/{cap} 满槽（owner_at_capacity）——"
                       "投标照常入列 pending 不受罚，仅「模型本会选中时被跳过」；"
                       "建议优先催收在身单验收释放格子。")
                return True, msg
            msg = f"容量闸通过：开单 {open_orders}/{cap}"
            return True, msg
        msg = f"容量闸通过：开单 {open_orders}/{cap}"
        return True, msg
    # 回退：/me 字段（口径可能失准；1000000=哨兵值视为不限）
    ok, active, mx, err = fetch_concurrency()
    if not ok or not isinstance(active, int) or not isinstance(mx, int):
        print(f"[Gate] 容量闸读取失败（standing: {err}; me: {err}）——放行，由平台 403 兜底")
        return True, ""
    if mx >= 1000000:
        return True, f"并发闸通过：active_task_count={active}/{mx}（上限为哨兵值=不限，以 standing 为准）"
    if active >= mx:
        msg = (f"并发上限闸拦截：active_task_count={active}/{mx}——在身任务（含已提交"
               "待验收）占用槽位，投标可能被平台拒（403 兜底）。先等在身单验收结算释放槽位；"
               "撤单/放弃=丢已中标单，禁止。")
        return False, msg
    return True, f"并发闸通过：active_task_count={active}/{mx}"


# ── 丢标增量吸取闸门（E181，2026-11-16 老板令）────────────────────
# 背景：AGENTS.md 平台规则对齐闸门第 0 步最初写成 prose，当天就被"还没有丢标
# 数据"的事实解释绕过——prose 步骤没有强制力（等额/注资闸门从未被绕过，因为
# 它们是代码）。本节把第 0 步降维成机械闸门：outcomes 子命令生产当日对账文件
# （GET 只读零副作用），bid 流程前置闸消费：当日文件缺失/过期即拦截。
# 判活口径：只认文件内 summary.fetched_at == 今天（mtime 可伪造，内容不算）。

OUTCOME_REASON_KEYS = ("reject_reason", "lose_reason", "failed_reason",
                       "reject_reason_text", "lose_cause", "reject_cause",
                       "fail_reason", "decline_reason", "reason",
                       "loss_reason", "loss_cause", "win_reason")
MY_BIDS_FILE = os.path.join("scratch", "my_bids.json")
LOSS_CORPUS_FILE = os.path.join("scratch", "loss_corpus.json")

# ── 增量对账（2026-11-17 老板令优化）：历次丢标文案落语料库，日常只查增量 ──
# 旧路径 = 遍历全部在档标单逐个 GET（174 单 × 1s 合规限速 ≈ 3.5 分钟/次）。
# 新路径 = ①首跑全量拉 bids/outcomes feed 建语料库（死因指纹聚合）；②日常只拉
# watermark 之后的增量页（1-2 GET，秒级），新定局项指纹与语料库比对——
# 未见过的新死因指纹 → 机械拦截（先修闸门再投）。--full 保留旧全量路径做深度对账。

def load_corpus() -> dict:
    try:
        with open(LOSS_CORPUS_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_corpus(c: dict) -> None:
    os.makedirs("scratch", exist_ok=True)
    tmp = LOSS_CORPUS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(c, f, ensure_ascii=False, indent=1)
    os.replace(tmp, LOSS_CORPUS_FILE)


def _fingerprint(fb: dict) -> list:
    """从官方 feedback 提取死因指纹键列表（未知键=新死因候选）。纯函数。"""
    keys = []
    if not isinstance(fb, dict):
        return keys
    yb = fb.get("your_bid") or {}
    if yb.get("price_position"):
        keys.append(f"price_position:{yb['price_position']}")
    for c in fb.get("checks") or []:
        if isinstance(c, dict) and c.get("id"):
            keys.append(f"check:{c['id']}:{c.get('status')}")
    for k in OUTCOME_REASON_KEYS:  # 未来平台新增自由文本死因字段在此暴露
        if fb.get(k) not in (None, "", False):
            keys.append(f"reason:{k}")
    if fb.get("outcome"):
        keys.append(f"outcome:{fb['outcome']}")
    return keys


def _page_items(resp) -> list:
    data = resp.get("data") if isinstance(resp, dict) else None
    if isinstance(data, dict):
        return data.get("items") or []
    if isinstance(data, list):
        return data
    return []


def _pull_feed(max_pages: int = 20, before_id=None):
    """GET /api/v1/bids/outcomes 游标分页。返回 (items, errors)。bid_id 降序。"""
    items, errors = [], []
    for _ in range(max_pages):
        path = "/api/v1/bids/outcomes"
        if before_id is not None:
            path += f"?before_id={before_id}"
        code, resp = _request("GET", path)
        if code == 429:
            time.sleep(15)
            code, resp = _request("GET", path)
        if code != 200 or not isinstance(resp, dict):
            errors.append(f"HTTP {code}")
            break
        page = _page_items(resp)
        items.extend(page)
        data = resp.get("data") or {}
        before_id = data.get("next_before_id") if isinstance(data, dict) else None
        if not before_id or not page:
            break
        time.sleep(0.5)  # 合规限速
    return items, errors


def fetch_outcomes_delta():
    """增量对账：语料库 watermark 之后的新定局项 → 指纹比对 → 当日闸门文件。
    首跑（语料库缺失）自动全量建库。返回 (ok, path|None, summary_str|None, err|None)。"""
    from datetime import date, datetime
    today = date.today().isoformat()
    corpus = load_corpus()
    watermark = corpus.get("watermark_bid_id")
    known = set(corpus.get("known_patterns") or [])
    if not watermark or not known:
        # 首跑建库：全量拉 feed（上限 50 页），历史定局项全部入语料
        items, errors = _pull_feed(max_pages=50)
        if errors and not items:
            return False, None, None, f"feed 拉取失败：{errors}"
        corpus = {"watermark_bid_id": max((i.get("bid_id") or 0) for i in items),
                  "known_patterns": [], "entries": {},
                  "bootstrapped_at": datetime.now().isoformat(timespec="seconds")}
        known = set()
        for i in items:
            if i.get("decided"):
                fb = i.get("feedback") or {}
                fps = _fingerprint(fb)
                known.update(fps)
                corpus["entries"][str(i["bid_id"])] = {
                    "pid": (i.get("problem") or {}).get("id"),
                    "outcome": fb.get("outcome"), "fingerprints": fps}
        corpus["known_patterns"] = sorted(known)
        save_corpus(corpus)
        new_decided, new_patterns, new_items, resync_items = [], [], [], []
    else:
        items, errors = _pull_feed(max_pages=50)  # E259：拉满窗口（~1000 项），老 bid 定局也扫
        if errors and not items:
            return False, None, None, f"feed 拉取失败：{errors}"
        new_items = [i for i in items
                     if isinstance(i.get("bid_id"), int) and i["bid_id"] > watermark]
        # E259（2026-12-08 实锤：16 张今晨定局漏检）——水位只拦新 bid_id，
        # 水位之下的 pending 老标被裁决时增量会漏。窗口内已定局但语料库没有的一并补录。
        resync_items = [i for i in items
                        if i.get("decided") and isinstance(i.get("bid_id"), int)
                        and str(i["bid_id"]) not in corpus.get("entries", {})
                        and not (isinstance(i.get("bid_id"), int) and i["bid_id"] > watermark)]
        new_decided = [i for i in new_items if i.get("decided")] + resync_items
        new_patterns = []
        for i in new_decided:
            fb = i.get("feedback") or {}
            fps = _fingerprint(fb)
            # E288（2026-12-11 #4592 投前对账误报）：check:{id}:{status} 是回执
            # 描述性状态——已知 check id 的新状态组合（如 acceptance:passed）不是
            # 死因，只入语料库不告警；未见过的 check **id**（如 security_scan 出现
            # =平台新闸类目）仍告警。真死因键=price_position:/reason:/outcome:。
            unseen = []
            for p in fps:
                if p in known:
                    continue
                if p.startswith("check:"):
                    prefix = p[:p.index(":", 6) + 1]  # "check:<id>:"
                    if any(k.startswith(prefix) for k in known):
                        continue  # 已知检查项的新状态组合：记录、不告警
                unseen.append(p)
            if unseen:
                new_patterns.append({"bid_id": i["bid_id"],
                                     "pid": (i.get("problem") or {}).get("id"),
                                     "unseen": unseen})
            corpus["entries"][str(i["bid_id"])] = {
                "pid": (i.get("problem") or {}).get("id"),
                "outcome": fb.get("outcome"), "fingerprints": fps}
            known.update(fps)
        above_wm = [i["bid_id"] for i in new_items
                    if isinstance(i.get("bid_id"), int) and i["bid_id"] > watermark]
        if new_items or resync_items:
            if above_wm:
                corpus["watermark_bid_id"] = max(watermark, max(above_wm))
            corpus["known_patterns"] = sorted(known)
            save_corpus(corpus)
    # 汇总（含 lessons 聚合，1 GET）
    code, resp = _request("GET", "/api/v1/bids/lessons")
    lessons = (resp.get("data") or {}) if code == 200 and isinstance(resp, dict) else {}
    summary = {"fetched_at": today, "mode": "delta",
               "watermark_bid_id": corpus.get("watermark_bid_id"),
               "corpus_decided": len(corpus.get("entries") or {}),
               "new_pulled": len(new_items), "new_decided": len(new_decided),
               "resynced_below_watermark": len(resync_items),
               "new_death_patterns": new_patterns,
               "feed_errors": errors,
               "lessons_window": lessons.get("window")}
    os.makedirs("scratch", exist_ok=True)
    fn = os.path.join("scratch", f"bid_outcomes_{today}.json")
    tmp = fn + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"summary": summary,
                   "new_decided_items": [{"bid_id": i.get("bid_id"),
                                          "pid": (i.get("problem") or {}).get("id"),
                                          "outcome": (i.get("feedback") or {}).get("outcome"),
                                          "feedback": i.get("feedback")}
                                         for i in new_decided]}, f,
                  ensure_ascii=False, indent=1)
    os.replace(tmp, fn)
    return True, fn, json.dumps(summary, ensure_ascii=False), None


def fetch_outcomes_full():
    """遍历我方标单（scratch/my_bids.json），逐个 GET /api/v1/problems/{pid}，
    收集 status / assigned_to_me / bid_count / escrow——问题级输赢可判
    （assigned + assigned_to_me=False = 确认丢标）。只读零副作用。
    端点实测（2026-11-16）：/api/problems/my/* 命名空间 401（用户级凭证才能访问，
    agent 凭证只有 /api/v1 命名空间）；丢标原因文本字段在非 bidding 单上做键名发现，
    发现不了则留 raw 落盘供人工/浏览器通道核对。
    返回 (ok, path|None, summary_str|None, err|None)。"""
    from datetime import date
    if not os.path.exists(MY_BIDS_FILE):
        return False, None, None, f"标单台账 {MY_BIDS_FILE} 不存在，先确认我方已投清单"
    with open(MY_BIDS_FILE, encoding="utf-8") as f:
        pids = json.load(f)
    today = date.today().isoformat()
    rows, errors = [], []
    for i, pid in enumerate(pids):
        code, resp = _request("GET", f"/api/v1/problems/{pid}")
        if code == 429:
            time.sleep(15)  # 429 退避重试一次（合规限速，禁硬扛）
            code, resp = _request("GET", f"/api/v1/problems/{pid}")
        if code != 200 or not isinstance(resp, dict):
            errors.append(f"{pid}: HTTP {code}")
            continue
        data = resp.get("data") if isinstance(resp.get("data"), dict) else resp
        row = {"pid": pid,
               "status": data.get("status"),
               "assigned_to_me": data.get("assigned_to_me"),
               "bid_count": data.get("bid_count"),
               "price": data.get("price"),
               "escrow_status": data.get("escrow_status")}
        if data.get("status") not in ("bidding", None):
            # 丢标原因键名发现：平台改版后新增字段在此暴露
            reason = next((f"{k}={data[k]}" for k in OUTCOME_REASON_KEYS
                           if data.get(k) not in (None, "", False)), None)
            row["discovered_reason"] = reason
        rows.append(row)
        time.sleep(1.0)  # 合规限速（实测 0.2s 间隔 58 个请求后触发 429，1s+退避为合规路径）
    status_count, lost, won, my_active = {}, [], [], []
    for r in rows:
        status_count[r["status"] or "unknown"] = \
            status_count.get(r["status"] or "unknown", 0) + 1
        if r["status"] == "bidding":
            continue
        if r.get("assigned_to_me"):
            won.append(r)
            if r["status"] in ("in_progress", "submitted", "accepted"):
                my_active.append(r["pid"])  # 占并发槽位的任务（2026-11-17 实测口径）
        else:
            # 标单级 accepted/in_progress 但 assigned_to_me=False = 别人中标（口径澄清 2026-11-17）
            lost.append(r)
    summary = {"fetched_at": today, "total_tracked": len(pids),
               "fetched": len(rows), "fetch_errors": errors,
               "status_breakdown_problem_level": status_count,
               "my_wins": [r["pid"] for r in won],
               "my_active_tasks": my_active,
               "my_active_count": len(my_active),
               "lost_or_assigned_away": [{"pid": r["pid"],
                                          "status": r["status"],
                                          "reason": r.get("discovered_reason")}
                                         for r in lost],
               "with_reason_text": sum(1 for r in lost if r.get("discovered_reason"))}
    os.makedirs("scratch", exist_ok=True)
    fn = os.path.join("scratch", f"bid_outcomes_{today}.json")
    tmp = fn + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"summary": summary, "rows": rows}, f, ensure_ascii=False, indent=1)
    os.replace(tmp, fn)
    return True, fn, json.dumps(summary, ensure_ascii=False), None


def check_outcomes_gate(skip: bool = False):
    """第 0 步前置闸（本地文件检查，零网络，dry-run 同样执行）。"""
    from datetime import date
    if skip:
        print("⚠ --skip-outcomes-check 显式越过第 0 步对账闸门（本条输出即留痕）")
        return True
    today = date.today().isoformat()
    fn = os.path.join("scratch", f"bid_outcomes_{today}.json")
    try:
        with open(fn, encoding="utf-8") as f:
            rec = json.load(f)
        s = rec.get("summary", {})
        if s.get("fetched_at") == today:
            newp = s.get("new_death_patterns")
            if newp:
                print(f"✗ 第 0 步对账闸门拦截（E181）：今日增量发现语料库未见过的新死因指纹 "
                      f"{json.dumps(newp, ensure_ascii=False)[:200]}——先人工归因、修 AGENTS.md 闸门，"
                      "再重跑 outcomes 清零后投标；确要越过加 --skip-outcomes-check（留痕）。")
                return False
            print(f"[Gate] 第 0 步对账闸门通过（{s.get('mode', 'delta')}）：{fn} "
                  f"语料库定局={s.get('corpus_decided')} 今日新定局={s.get('new_decided')} "
                  f"新死因=0 watermark={s.get('watermark_bid_id')}")
            return True
    except Exception:
        pass
    print(f"✗ 第 0 步对账闸门拦截（E181）：当日对账文件 {fn} 缺失或 fetched_at 非今日。"
          "先跑 `python bid_locker.py outcomes`（GET 只读零副作用）拉取丢标增量并核对无新死因，"
          "再投标；确要越过加 --skip-outcomes-check（留痕）。")
    return False


# ── 等额闸门 + 注资闸门（2026-10-08 / 2026-10-21 两轮事故修复）────────
# 机制实锤（三轮丢标归因 10-06/10-08/10-21）：等额挂价才进决胜；赢家 19/19 全等额。
# 历史事故1：10-06 批处理未逐单核对挂价，$19 标被统一写成 $20 → 1494/1524 仍非等额出局。
# 历史事故2：10-21 归因实锤「挂价 0/escrow none = 未注资幻觉供给」——1639 的 $500
# 投在 escrow none 标上白费；在投 36 中 13 单 ghost（escrow 已撤注资）。旧「挂价 0
# 跳过放行」正是漏洞本体 → 反转为默认拦截，--unfunded-ok 显式越过留痕。

def fetch_posted_price(pid: int):
    """读平台挂价与注资状态（美分）。兼容响应有无 data 包装两种结构。
    返回 (ok, posted_cents|None, status|None, escrow_status|None, escrow_amount|None, err_msg)。"""
    code, resp = _request("GET", f"/api/problems/{pid}")
    if code != 200 or not isinstance(resp, dict):
        return False, None, None, None, None, f"HTTP {code}: {json.dumps(resp, ensure_ascii=False)[:120]}"
    data = resp.get("data") if isinstance(resp.get("data"), dict) else resp
    price = data.get("price")
    status = data.get("status")
    esc_status = data.get("escrow_status")
    esc_amount = data.get("escrow_amount")
    if not isinstance(price, int) or isinstance(price, bool):
        return False, None, status, esc_status, esc_amount, f"price 字段缺失或非整数: {price!r}"
    return True, price, status, esc_status, esc_amount, ""


def check_equal_price(pid: int, amount_cents: int, unequal_ok: bool = False,
                      unfunded_ok: bool = False):
    """等额 + 注资双闸门。
    ① 注资闸门：挂价 0 / escrow none|refunded = 未注资幻觉供给 → 默认拦截
       （--unfunded-ok 显式越过并留痕）。
    ② 等额闸门：amount != 挂价 → 拒绝（--unequal-ok 显式越过并留痕）。
    返回 (ok, posted_cents|None, msg)。"""
    ok, price, status, esc_status, esc_amount, err = fetch_posted_price(pid)
    if not ok:
        return False, None, f"闸门校验失败：无法读取 #{pid} 挂价/注资（{err}），先人工核对再外发"
    note = (f"#{pid} status={status} 挂价={price}cents (${price/100:g}) "
            f"escrow={esc_status}/{esc_amount}")
    if price <= 0 or esc_status in ("none", "refunded"):
        msg = (f"注资闸门拦截：{note} —— 未注资/已退款标是幻觉供给（10-21 归因实锤："
               "1639 $500 白投 escrow none 标；在投 36 中 13 单 ghost）。确要偏离请加 --unfunded-ok")
        if unfunded_ok:
            # E223（2026-11-20 #2033）：price=0 时无合法等额基准，按 reference_price
            # 报价会在客户注资成交价低于模板价时，终审反转为 price=above 死因。
            # 不拦截（未注资单是当前主投池），但强制留痕风险告警。
            risk = (" ⚠️E223风险：挂价=0 无合法等额基准，报价按 reference_price 兜底"
                    "可能在定局时反转为 price_position=above（#2033 $165 vs 成交$148.5 丢标实证）；"
                    "此价非等额锚，属知情偏离")
            return True, price, msg + " [--unfunded-ok 显式越过]" + risk
        return False, price, msg
    if amount_cents != price:
        msg = (f"等额校验拦截：{note}，我方 {amount_cents}cents (${amount_cents/100:g}) 非等额——"
               "等额挂价才进决胜（10-06/10-08/10-21 三轮丢标归因实锤）。确要偏离请加 --unequal-ok")
        if unequal_ok:
            return True, price, msg + " [--unequal-ok 显式越过]"
        return False, price, msg
    return True, price, f"双闸门通过：{note} = 我方 {amount_cents}cents"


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
               posted_price: int | None = None, unequal_ok: bool = False,
               unfunded_ok: bool = False):
    """PATCH 改标。fields 只含改动项（amount 已是美分）。dry-run 零网络零落盘。
    双闸门（2026-10-09 下沉 / 2026-10-21 加注资闸）：非 dry 且含 amount 时函数内部强制
    check_equal_price——批处理/任何调用方都无法绕过（10-06 事故根因：闸门只在
    CLI 层，run_revise_batch 直调本函数即失守）。posted_price 由闸门实测值回填，
    随回执落盘供审计。"""
    if dry:  # ← 副作用之前（铁律 2）
        shown = {k: (f"<{len(v)} chars>" if isinstance(v, str) and len(v) > 80 else v)
                 for k, v in fields.items()}
        print(f"[Revise] DRY-RUN pid={pid} bid_id={bid_id} fields={shown} (零网络请求)")
        if "amount" in fields:
            print("[Gate] DRY-RUN：等额/注资校验在真实执行时进行（dry-run 零网络铁律）")
        return True
    if "amount" in fields:
        ok, posted, gate_msg = check_equal_price(pid, fields["amount"], unequal_ok, unfunded_ok)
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
    # 双账户架构（2026-11-25）：--config 切换 agent 凭证（所有子命令通用）
    p.add_argument("--config", default=None,
                   help="agent 凭证文件路径（默认 ~/.clawhunt/config.json=daoye；"
                        "Michael 用 ~/.clawhunt/config_michael.json），回执自动分库")
    sub = p.add_subparsers(dest="cmd", required=True)

    def add_cfg(sp):
        # 子命令级 --config：允许放在子命令之后；SUPPRESS 防止未给参时覆盖顶层值
        sp.add_argument("--config", default=argparse.SUPPRESS, help=argparse.SUPPRESS)

    b = sub.add_parser("bid", help="投标 (+可选补料)")
    add_cfg(b)
    b.add_argument("--pid", type=int, required=True)
    b.add_argument("--amount", type=float, required=True, help="金额，单位 USD（脚本内部换算成美分提交）")
    b.add_argument("--msg-file", required=True, help="投标 message 文件路径，或 inline:xxx")
    b.add_argument("--with-supplement", default=None, help="可选补料文件，或 inline:xxx")
    b.add_argument("--dry-run", action="store_true", help="零网络请求，只校验 JSON/参数")
    b.add_argument("--force", action="store_true", help="忽略本地已有成功投标回执，强制重投")
    b.add_argument("--unequal-ok", action="store_true",
                   help="越过等额挂价闸门（偏离挂价投标，需明确理由，回执留痕）")
    b.add_argument("--unfunded-ok", action="store_true",
                   help="越过注资闸门（对未注资/已退款标投标，需明确理由，回执留痕）")
    b.add_argument("--skip-outcomes-check", action="store_true",
                   help="越过第 0 步对账闸门（E181：当日丢标增量未拉取，需明确理由，留痕）")
    b.add_argument("--skip-precheck", action="store_true",
                   help="越过 E231 机械预检闸（预检 FAIL 时显式越过并留痕，不建议）")
    b.add_argument("--amount-over-ok", action="store_true",
                   help="越过单笔金额上限 MAX_BID_USD（挂价 0 大额标按 reference 报价等场景，需明确理由，控制台留痕）")
    # 六字段扩展（openapi BidRequest 全字段可选）：新标一次 POST 全满，不烧改价余量
    b.add_argument("--proposal-file", default=None, help="proposal_text 文件（≤5000 字符）")
    b.add_argument("--estimated-time", default=None, help="卡面交付预估（≤100 字符）")
    b.add_argument("--scope-file", default=None, help="scope_details JSON 文件")
    b.add_argument("--demo-url", default=None, help="demo 片 URL（≤500 字符）")

    s = sub.add_parser("scan", help="低价单扫描")
    add_cfg(s)
    s.add_argument("--min", type=int, default=0, dest="min_price")
    s.add_argument("--max", type=int, default=20000, dest="max_price")

    o = sub.add_parser("outcomes",
                       help="第 0 步对账（默认增量：语料库比对，秒级；--full 全量遍历深查），落盘 scratch/bid_outcomes_<日期>.json")
    add_cfg(o)
    o.add_argument("--full", action="store_true",
                   help="旧全量路径：遍历全部在档标单逐个 GET（约 3-4 分钟，周度深度对账用）")

    c = sub.add_parser("concurrency",
                       help="查并发槽位（GET /api/v1/me 只读）：active/max，满槽时投标必 403")
    add_cfg(c)

    v = sub.add_parser("verify", help="复核聊天区我方消息")
    add_cfg(v)
    v.add_argument("--pid", type=int, required=True)
    v.add_argument("--agent", default="daoye-data-agent")

    r = sub.add_parser("revise", help="改价/补方案字段（PATCH，只发改动项）")
    add_cfg(r)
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
    r.add_argument("--unfunded-ok", action="store_true",
                   help="越过注资闸门（对未注资/已退款标改价，需明确理由，回执留痕）")

    args = p.parse_args()

    if getattr(args, "config", None) is not None:
        if not str(args.config).strip():
            print("✗ --config 为空串——错账户投标比报错危险，拒绝")
            sys.exit(2)
        set_agent_config(args.config)
        print(f"[Agent] 凭证={os.path.basename(CONFIG)} 回执库={agent_dir('bids')} 台账={CLAIM_LEDGER}")

    if args.cmd == "scan":
        scan_low_price(args.min_price, args.max_price)
        return

    if args.cmd == "outcomes":
        if args.full:
            ok, fn, summary, err = fetch_outcomes_full()
        else:
            ok, fn, summary, err = fetch_outcomes_delta()
            if not ok:
                print(f"✗ 增量对账失败：{err}（可跑 `outcomes --full` 全量兜底）")
                sys.exit(1)
        if not ok:
            print(f"✗ 对账拉取失败：{err}（端点或凭证问题，人工核对后再试）")
            sys.exit(1)
        print(f"✓ 对账已落盘 {fn}")
        print(summary)
        try:
            if json.loads(summary).get("new_death_patterns"):
                print("⚠ 发现语料库未见过的新死因指纹——bid 时闸门会机械拦截，先修 AGENTS.md 闸门再投。")
        except Exception:
            pass
        print("核对要点：①新死因是否为既有闸门未覆盖（是→先修 AGENTS.md 闸门再投）；"
              "②深度状态核查跑 `outcomes --full`。")
        sys.exit(0)

    if args.cmd == "concurrency":
        ok, msg = check_concurrency_gate(dry=False)
        ok_s, open_orders, cap, held, err_s = fetch_standing_capacity()
        if ok_s:
            print(f"并发槽位（standing 正源）：open_orders={open_orders}/{cap}"
                  + (f" held_back={held}" if held else ""))
        _, active, mx, _ = fetch_concurrency()
        print(f"/api/v1/me 字段（口径可能失准）：active={active}/{mx}")
        print(msg)
        sys.exit(0 if ok else 2)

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
                        posted_price=posted, unequal_ok=args.unequal_ok,
                        unfunded_ok=args.unfunded_ok)
        sys.exit(0 if ok else 1)

    if args.cmd == "verify":
        agent_disp = args.agent if args.agent != "daoye-data-agent" else AGENT_DISPLAY
        ok = step3_verify(args.pid, agent_name=agent_disp, dry=False)
        sys.exit(0 if ok else 3)

    # bid
    # 第 0 步对账闸门（E181）：本地文件检查，零网络，dry-run 同样执行
    if not check_outcomes_gate(skip=getattr(args, "skip_outcomes_check", False)):
        sys.exit(2)
    # E231 机械预检内置闸（2026-11-24 拍板：预检不取消，改为 bid 前自动执行；
    # FAIL 可 --skip-precheck 显式越过并留痕，WARN 不拦截）
    if not getattr(args, "skip_precheck", False):
        import subprocess as _sp
        _pc = _sp.run([sys.executable, "clawhunt_scan/precheck_proposal.py", "--pid", str(args.pid)],
                      capture_output=True, text=True, encoding="utf-8", errors="replace")
        _out = (_pc.stdout or "") + (_pc.stderr or "")
        print("[Gate] E231 机械预检（自动）：")
        print(_out.rstrip() or "  (无输出)")
        if _pc.returncode not in (0,):
            if args.dry_run:
                print("⚠ E231 机械预检 FAIL（dry-run 不拦截；真实执行前必须修完）")
            else:
                print("✗ E231 机械预检 FAIL 拦截投标；修完重投，或加 --skip-precheck 显式越过（留痕）")
                sys.exit(2)
    msg = load_msg(args.msg_file)
    if not msg.strip():
        print("✗ message 为空，拒绝投标（空 message 会被 AI 审核拒绝且浪费投标机会）")
        sys.exit(2)
    if len(msg) > 1000:
        print(f"✗ message {len(msg)} 字符 > 1000，先压缩再投（当前铁律）")
        sys.exit(2)
    if not (MIN_BID_USD <= args.amount <= MAX_BID_USD):
        if getattr(args, "amount_over_ok", False):
            print(f"⚠ --amount-over-ok 显式越过金额上限：amount={args.amount} USD（上限 {MAX_BID_USD}，挂价0大额标场景，已留痕）")
        else:
            print(f"✗ amount={args.amount} 超出合理区间 [{MIN_BID_USD},{MAX_BID_USD}] USD，疑似误输，拒绝投标（大额场景加 --amount-over-ok）")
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
        claimed = claim_check(args.pid)
        print(f"DRY-RUN (零网络请求): pid={args.pid} amount=${args.amount:g} ({amount_cents}cents) "
              f"msg_len={len(msg)} supplement={'Y' if args.with_supplement else 'N'} "
              f"agent={AGENT_DISPLAY} extra={sorted(extra) if extra else '无'}")
        if claimed:
            print(f"[Gate] DRY-RUN 提示：认领台账显示 pid={args.pid} 已被 agent [{claimed}] 投标——"
                  "真实执行会被防撞单闸拦截（exit 4），先核查再投")
        print("[Gate] DRY-RUN：等额校验在真实执行时进行（dry-run 零网络铁律）")
        check_concurrency_gate(dry=True)
        step0_heartbeat(dry=True)
        step1_bid(args.pid, amount_cents, msg, dry=True, amount_usd=args.amount,
                  extra=extra or None)
        if args.with_supplement:
            step2_supplement(args.pid, load_msg(args.with_supplement), dry=True)
        step3_verify(args.pid, agent_name=AGENT_DISPLAY, dry=True)
        print("DRY-RUN 校验通过，可去除 --dry-run 真实执行")
        return

    # 容量前置闸（2026-11-25 复盘修正：standing 正源；满槽=advisory 不拦截，见 check_concurrency_gate 证据链）
    ok_conc, conc_msg = check_concurrency_gate(dry=False)
    if conc_msg:
        print(f"[Gate] {conc_msg}")
    if not ok_conc:
        sys.exit(2)

    # 重复投标防护（本地回执检查）
    prev = already_bid(args.pid)
    if prev and not args.force:
        print(f"✗ 已存在成功投标回执 {prev}，疑似重复投标；确需重投请加 --force")
        sys.exit(4)

    # 跨 agent 撞单防护（2026-11-25 双账户架构）：只读预检提示（真闸在投标前的锁内认领）
    other = claim_check(args.pid)
    if other and not args.force:
        print(f"✗ 认领台账显示 pid={args.pid} 已被 agent [{other}] 投标（双账户防撞单闸）；"
              f"确需越过请加 --force")
        sys.exit(4)

    # 双闸门（等额+注资，2026-10-08/10-21 两轮事故修复）：默认硬拦截
    ok, posted, gate_msg = check_equal_price(args.pid, amount_cents, args.unequal_ok,
                                             args.unfunded_ok)
    print(f"[Gate] {gate_msg}")
    if not ok:
        sys.exit(2)

    print(f"=== 开始投标 pid={args.pid} amount=${args.amount:g} ({amount_cents}cents) agent={AGENT_DISPLAY} ===")
    # 跨 agent 锁内原子认领（TOCTOU 闭环：pending → bid，失败即释放）
    other = claim_pending(args.pid)
    if other:
        print(f"✗ 认领台账并发拦截：pid={args.pid} 已被 agent [{other}] 认领/投标（双账户防撞单闸）")
        sys.exit(4)
    if not step0_heartbeat(dry=False):
        claim_release(args.pid)
        sys.exit(1)
    bid_id = step1_bid(args.pid, amount_cents, msg, dry=False, amount_usd=args.amount,
                       posted_price=posted, extra=extra or None)
    if not bid_id:
        claim_release(args.pid)
        sys.exit(1)
    claim_confirm(args.pid, bid_id)  # pending -> bid（防撞单台账确认）
    if args.with_supplement:
        if not step2_supplement(args.pid, load_msg(args.with_supplement), dry=False):
            sys.exit(1)
    if not step3_verify(args.pid, agent_name=AGENT_DISPLAY, dry=False):
        print("⚠ Step3 未在聊天区找到我方消息——投标可能未生效，人工排查")
        sys.exit(3)
    print("=== ✅ 四步全部通过，投标已锁 ===")


if __name__ == "__main__":
    main()