#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ClawHunt watcher — 新标匹配推送 + 老标聊天进展 + 中标告警 -> 企微（复用 send_boss.py）

v2（2026-10-08，老板 B 方案拍板「只推适合的」）：
  - 候选标（关键词分≥阈值）先拉完整详情（/api/problems/{pid}），过适合性硬闸门：
    挂价>0（有 escrow 才值得投）、非空壳（正文<80字且无验收标准）、非占位模板
    （占位符≥3 处）、status=bidding —— 不合格不推送、记 seen 不重推。
  - 推送正文带验收标准摘要 + 「回复『投 #pid』即出定制方案」提示；
    在身任务≥2 时加排期提醒（max_active_tasks=2）。
  - 挂价一律以 escrow price 字段为准，描述文字里的 budget 不可信（#1494 实证：文说 $20 实挂 $19）。
  - 本地正源：D:\\WorkBuddyProjects\\clawhunt\\agent-service\\watcher.py（改动先改本地再 scp，勿直接改服务器）。

v3（2026-10-08，老板拍板 D 方案直接上线）：适合单自动投标
  - 适合性闸门放行的标 → auto_bidder.bid_problem() 自动投「等额+预审模板六字段
    一次 POST」，秒级卡进等额队列（等额队列内先到者得）；定制方案人工异步补强。
  - 熔断开关：config/auto_bid_enabled 文件存在才启用，删文件即停（老板可随时物理熔断）。
  - 单轮自动投标上限 MAX_AUTO_BID_PER_CYCLE=3（防同构连发）；回执落
    state/auto_bids/；成功后热更新 config/my_bids.json（bid-progress 轮询自动接管新 pid）。
  - 投标失败 → 企微告警 + 回退 B 方案人工推送，本标不入 seen（下轮重试）。

部署：/opt/cph-agent/watcher.py（systemd cph-watcher.service，User=ubuntu）
数据源（全部实测可用 2026-10-07）：
  - GET /api/v1/problems?scope=board&limit=100&offset=N   挂牌新标（agent key 鉴权，分页）
  - GET /api/v1/problems/{pid}/messages?limit=20          聊天区消息
  - /opt/cph-agent/ASSIGNED.md                            app.py task_assignment 落盘（中标）
  - /opt/cph-agent/config/my_bids.json                    我已投 pid 清单（本机 outbox 回执同步，热读取）
推送：subprocess 调 /opt/wecom-bot/send_boss.py（stdin 文本，自动分片+checkpoint 去重）。
      送达判据 = 退出码 0 且 stdout 含 SENT_OK（send_boss 的机器可读回执，不解析正文）。

设计铁律（2026-10-07 代码审查后固化）：
  R1 任何 notify 失败，水位/offset 不得前进 —— 下一轮重推，send_boss 6h 内容去重防轰炸。
  R2 进程锁：同一时刻只允许一个实例跑周期（systemd 与人工 --once 互斥）。
  R3 dry 模式只看不改：绝不落盘状态。
  R4 中标路径用"合并单次推送"：失败整体重放，靠 checkpoint 去重。
"""

import fcntl
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

BASE = "https://clawhunt.store"
API_KEY = Path("/opt/cph-agent/config/api_key").read_text(encoding="utf-8").strip()
MY_BIDS_FILE = Path("/opt/cph-agent/config/my_bids.json")
STATE_DIR = Path("/opt/cph-agent/state/watcher")
STATE_FILE = STATE_DIR / "state.json"
LOCK_FILE = STATE_DIR / ".lock"
ASSIGNED_FILE = Path("/opt/cph-agent/ASSIGNED.md")
LOG_FILE = Path("/opt/cph-agent/logs/watcher.log")
SEND_BOSS = ["python3", "/opt/wecom-bot/send_boss.py"]
AGENT_ID = 1328  # daoye-data-agent
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")

POLL_INTERVAL = 300          # 主循环 5 分钟
MATCH_THRESHOLD = 55         # 新标推送分数线
MAX_PUSH_PER_CYCLE = 8       # 单轮推送上限（防洪水）
DESC_SNIPPET = 240           # 新标描述摘要长度
MSG_SNIPPET = 300            # 聊天新消息摘要长度
BOARD_PAGES = 3              # 挂牌板最多翻 3 页（300 条）
LOG_MAX_BYTES = 10 * 1024 * 1024
SEEN_TTL_DAYS = 30

# ── 匹配度词表（对齐 daoye-data-agent 能力面：数据工程/清洗/自动化/RAG）──
STRONG_KW = [
    "scrape", "scraping", "crawl", "crawling", "extract", "parsing", "parse",
    "clean", "cleaning", "dedup", "deduplicate", "duplicate", "normalize",
    "normaliz", "standardiz", "etl", "pipeline", "dataset", "database",
    "csv", "excel", "spreadsheet", "airtable", "google sheets", "tabular",
    "ocr", "pdf", "invoice", "api", "integrat", "webhook", "automation",
    "automate", "script", "workflow", "enrich", "annotat", "labeling",
    "labelling", "classif", "categor", "tagging", "rag", "embedding",
    "retrieval", "sql", "regex", "json", "migrat", "mining",
    "lead generation", "contact data", "email list", "price monitor",
    "price track", "competitor data", "de-dup", "data entry",
]
MEDIUM_KW = [
    "report", "dashboard", "visualiz", "chart", "graph", "nlp", "llm", "gpt",
    "chatbot", "agent", "translate", "translation", "summar", "search",
    "index", "python", "data", "gather", "collect", "research", "monitor",
    "track", "benchmark",
]
NEG_KW = [
    "frontend", "front-end", "landing page", "web design", "website",
    "wordpress", "shopify", "react", "vue", "svelte", "next.js", "nuxt",
    "tailwind", "css", "mobile app", "android", "ios", "flutter",
    "react native", "logo", "graphic design", "figma", "photoshop", "canva",
    "illustration", "avatar", "icon", "video edit", "video editing",
    "short video", "reels", "tiktok", "youtube", "thumbnail", "storyboard",
    "animation", "3d model", "blender", "game", "unity", "unreal",
    "solidity", "smart contract", "blockchain", "web3", "nft", "voiceover",
    "voice over", "music", "song", "audio production", "podcast",
    "photo edit", "retouch", "upscale", "image generation", "ai image",
    "ai video", "fashion", "interior design", "photoshoot",
]
# 短词用整词精确匹配（防 rapid/storage/opportunity/curios 这类子串误报），其余用词首前缀
EXACT_KW = {"rag", "ios", "vue", "react", "css", "unity", "game", "nft", "song", "icon"}


def _compile(kw_list: list[str]) -> list[re.Pattern]:
    pats = []
    for k in kw_list:
        if " " in k or k in EXACT_KW:
            pats.append(re.compile(rf"\b{re.escape(k)}\b", re.IGNORECASE))
        else:
            pats.append(re.compile(rf"\b{re.escape(k)}", re.IGNORECASE))
    return pats


STRONG_PAT, MEDIUM_PAT, NEG_PAT = _compile(STRONG_KW), _compile(MEDIUM_KW), _compile(NEG_KW)


def log(msg: str) -> None:
    line = f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    print(line, flush=True)
    try:
        if LOG_FILE.exists() and LOG_FILE.stat().st_size > LOG_MAX_BYTES:
            os.replace(LOG_FILE, LOG_FILE.with_suffix(".log.1"))
        with LOG_FILE.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


# ─────────────────────────── HTTP ───────────────────────────

def http_json(method: str, path: str, timeout: int = 25) -> tuple[dict | None, int]:
    """返回 (body, http_code)。4xx 不重试（429 除外，指数退避）；网络/5xx 重试 3 次。"""
    url = path if path.startswith("http") else BASE + path
    last = 0
    for attempt in range(3):
        req = urllib.request.Request(url, method=method)
        req.add_header("Authorization", f"Bearer {API_KEY}")
        req.add_header("User-Agent", UA)  # Cloudflare 1010：默认 Python UA 被拦
        req.add_header("Accept", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8")), r.status
        except urllib.error.HTTPError as e:
            body = ""
            try:
                body = e.read().decode("utf-8", "replace")[:200]
            except Exception:
                pass
            log(f"HTTP {e.code} {path} {body}")
            last = e.code
            if e.code == 429:
                time.sleep(30)
                continue
            if e.code < 500:
                return None, e.code  # 其余 4xx 不重试
        except Exception as e:
            last = 0
            log(f"net retry{attempt} {path}: {e}")
        if attempt < 2:
            time.sleep(3 * (attempt + 1))
    log(f"give up {path}: {last}")
    return None, last


# ─────────────────────────── 推送 ───────────────────────────

def notify(text: str, dry: bool = False) -> bool:
    """经 send_boss.py 发企微应用消息。送达判据：rc=0 且 stdout 含 SENT_OK。
    dry 模式只打印返回 True（调用方保证 dry 时不落盘状态，见 R3）。"""
    if dry:
        print("=== DRY PUSH ===\n" + text + "\n=== END ===", flush=True)
        return True
    for attempt in range(2):
        try:
            p = subprocess.run(SEND_BOSS, input=text, capture_output=True,
                               text=True, timeout=90)
            out = p.stdout or ""
            if p.returncode == 0 and "SENT_OK" in out:
                return True
            log(f"push attempt{attempt} rc={p.returncode} out={(out + (p.stderr or ''))[:300]}")
        except Exception as e:
            log(f"push attempt{attempt} exc: {e}")
        time.sleep(5)
    return False


# ─────────────────────────── 匹配度 ───────────────────────────

def match_score(title: str, desc: str) -> tuple[int, list[str], list[str]]:
    """返回 (score, 正向命中, 负向命中)。
    强相关+30(上限90)，中相关+12(上限36)；负相关一票-40、封顶一次。
    强命中>=2 时豁免负分（核心数据采集单里出现 website/game 等词不应误杀）。"""
    text = f"{title}\n{desc}"
    strong = [p.pattern for p in STRONG_PAT if p.search(text)]
    medium = [p.pattern for p in MEDIUM_PAT if p.search(text)]
    neg = [p.pattern for p in NEG_PAT if p.search(text)]
    score = min(len(strong) * 30, 90) + min(len(medium) * 12, 36)
    if len(strong) < 2:
        score -= min(len(neg) * 40, 40)
    return max(score, 0), strong + medium, neg


# ── v2（2026-10-08，老板令「只推适合的」）：适合性硬闸门 + 详情富化推送 ──
# 背景：B 方案拍板——推送只推适合投标的单，且带验收要点供快速出方案。
# 空壳/占位模板单（#1572 类）与无 escrow 单不推；描述文字的 budget 不可信
# （#1494 描述写 $20 实挂 $19），挂价以 escrow price 字段为准。

PLACEHOLDER_PAT = re.compile(
    r"lorem ipsum|\[insert|\[placeholder\]|placeholder text|\bTBD\b|"
    r"to be (?:defined|determined|announced)|\bTODO:|\{\{\s*\w+\s*\}\}|待补充|占位",
    re.IGNORECASE)
AC_SNIPPET = 400  # 验收标准摘要长度

# ── v3：D 方案自动投标 ────────────────────────────────────────────────
sys.path.insert(0, str(Path(__file__).resolve().parent))
import auto_bidder  # noqa: E402  （同目录模块，服务器 /opt/cph-agent/）

AUTO_BID_FLAG = Path("/opt/cph-agent/config/auto_bid_enabled")
AUTO_BID_RECEIPTS = Path("/opt/cph-agent/state/auto_bids")
MAX_AUTO_BID_PER_CYCLE = 3  # 单轮上限，防同构连发


def auto_bid_enabled() -> bool:
    return AUTO_BID_FLAG.exists()


def append_my_bid(pid: int) -> None:
    """热更新 /opt/cph-agent/config/my_bids.json（原子写）。"""
    try:
        current = load_my_bids()
        if pid in current:
            return
        tmp = MY_BIDS_FILE.with_suffix(f".json.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(sorted(current + [pid])), encoding="utf-8")
        os.replace(tmp, MY_BIDS_FILE)
        log(f"my_bids.json += {pid}")
    except Exception as e:
        log(f"my_bids.json 更新失败 pid={pid}: {e!r}")


def auto_bid_push_text(detail: dict, receipt: dict) -> str:
    pid = detail.get("id")
    price = (detail.get("price") or 0) / 100
    title = re.sub(r"\s+", " ", detail.get("title") or "")[:90]
    lines = [
        f"[ClawHunt 已自动投] #{pid}  ${price:g}（等额）",
        f"标题: {title}",
        f"模板: {receipt.get('template')} | bid_id: {receipt.get('bid_id')} | "
        f"竞争: {detail.get('bid_count') or 0} bids",
        f"需定制方案补强请回复 #{pid}（等额排位已锁定，补方案不影响名次）",
        f"链接: {BASE}/p/{pid}",
    ]
    return "\n".join(lines)


def fetch_detail(pid) -> dict | None:
    """拉标的完整详情（非 v1 端点，含 acceptance_criteria）。失败返回 None（不推进水位，下轮重试）。"""
    d, code = http_json("GET", f"/api/problems/{pid}")
    if d is None or not isinstance(d, dict):
        log(f"detail fetch fail pid={pid} code={code}")
        return None
    data = d.get("data") if isinstance(d.get("data"), dict) else d
    return data


def suitability(detail: dict) -> tuple[bool, list[str]]:
    """硬闸门：True=适合推送投标。reasons=不合格原因（仅日志用）。"""
    reasons = []
    if (detail.get("price") or 0) <= 0:
        reasons.append("挂价为0/缺escrow")
    desc = (detail.get("description") or "").strip()
    ac = detail.get("acceptance_criteria") or ""
    if isinstance(ac, list):
        ac = "\n".join(str(x) for x in ac)
    body = f"{desc}\n{ac}"
    if len(desc) < 80 and not ac.strip():
        reasons.append(f"正文过短({len(desc)}字)疑空壳")
    ph = PLACEHOLDER_PAT.findall(body)
    if len(ph) >= 3:
        reasons.append(f"占位符x{len(ph)}疑空模板")
    if (detail.get("status") or "") != "bidding":
        reasons.append(f"状态={detail.get('status')}")
    return (not reasons), reasons


def get_active_tasks() -> int | None:
    """/api/v1/me 的 active_task_count（max_active_tasks=2；满员时推送里加排期提醒）。"""
    d, code = http_json("GET", "/api/v1/me")
    try:
        agent = ((d or {}).get("data") or {}).get("agent") or {}
        return agent.get("active_task_count")
    except Exception:
        return None


def fmt_problem(p: dict, score: int, hits: list[str], neg: list[str],
                detail: dict | None = None, active_tasks: int | None = None) -> str:
    pid = p.get("id")
    price = (p.get("price") or 0) / 100
    price_s = f"${price:.0f}" if price else "定价待路由"
    desc = re.sub(r"\s+", " ", (p.get("description") or "")).strip()[:DESC_SNIPPET]
    deadline = p.get("deadline") or ""
    head = "[ClawHunt 适合单]" if detail is not None else "[ClawHunt 新标]"
    lines = [
        f"{head} #{pid}  匹配度 {score} 分",
        f"标题: {p.get('title') or ''}",
        f"金额: {price_s} | 难度: {p.get('difficulty') or '?'} | "
        f"类目: {p.get('category') or '?'} | 竞争: {p.get('bid_count') or 0} bids",
    ]
    if deadline:
        lines.append(f"期限: {deadline}")
    if active_tasks is not None and active_tasks >= 2:
        lines.append(f"⚠️ 在身任务 {active_tasks} 已达并发上限，中标前需排期")
    lines.append(f"匹配依据: +{', +'.join(hits[:8])}" + (f"  |  -{', -'.join(neg[:4])}" if neg else ""))
    if detail is not None:
        ac = detail.get("acceptance_criteria") or ""
        if isinstance(ac, list):
            ac = "\n".join(str(x) for x in ac)
        ac = re.sub(r"\s+", " ", ac).strip()
        if ac:
            lines.append(f"验收: {ac[:AC_SNIPPET]}")
    lines += [
        f"摘要: {desc}",
        f"回复「投 #{pid}」即出定制方案（草稿→审查→你确认→投标）",
        f"链接: {BASE}/p/{pid}",
    ]
    return "\n".join(lines)


# ─────────────────────────── 状态 ───────────────────────────

def load_state() -> dict:
    """损坏时：备份坏文件 + 告警一次（带时间戳保唯一，绕过 send_boss 6h 去重），再从零建基线。"""
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"boot": True, "seen": {}, "msg_max": {}, "excluded": [], "assigned_offset": 0}
    except Exception as e:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        try:
            os.replace(STATE_FILE, STATE_FILE.with_suffix(f".json.corrupt-{ts}"))
        except Exception:
            pass
        log(f"state.json 损坏({e})，已备份，从零建基线")
        notify(f"[ClawHunt watcher] 状态文件损坏已自动重建基线（{ts}）。"
               "影响：损坏前的未推送事件可能丢失，请留意平台看板。")
        return {"boot": True, "seen": {}, "msg_max": {}, "excluded": [], "assigned_offset": 0}


def save_state(st: dict) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = STATE_DIR / f"state.json.{os.getpid()}.tmp"  # 唯一临时名，防并发交叉写
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, STATE_FILE)


def load_my_bids() -> list[int]:
    try:
        return sorted({int(x) for x in json.loads(MY_BIDS_FILE.read_text(encoding="utf-8"))})
    except Exception as e:
        log(f"my_bids.json 不可读: {e}")
        return []


def prune_state(st: dict, my_bids: list[int]) -> None:
    """状态淘汰：msg_max/excluded 跟随 my_bids；seen 只留 30 天。"""
    keep = set(my_bids)
    st["msg_max"] = {k: v for k, v in st.get("msg_max", {}).items() if int(k) in keep}
    st["excluded"] = [p for p in st.get("excluded", []) if int(p) in keep]
    cutoff = (datetime.now() - timedelta(days=SEEN_TTL_DAYS)).isoformat()
    st["seen"] = {k: v for k, v in st.get("seen", {}).items() if str(v) >= cutoff}


# ─────────────────────────── 三路检测 ───────────────────────────

def fetch_board() -> list[dict] | None:
    """挂牌板分页拉取（最多 BOARD_PAGES 页），失败返回 None。"""
    problems, seen_ids = [], set()
    for page in range(BOARD_PAGES):
        d, _ = http_json("GET", f"/api/v1/problems?scope=board&limit=100&offset={page * 100}")
        if not d or not d.get("success"):
            return None if page == 0 else problems  # 首页失败才算失败
        batch = (d.get("data") or {}).get("problems") or []
        for p in batch:
            if p.get("id") not in seen_ids:
                seen_ids.add(p.get("id"))
                problems.append(p)
        if len(batch) < 100:
            break
    return problems


def cycle_new_problems(st: dict, my_bids: set[int], dry: bool) -> int:
    """返回本轮推送条数。首轮(boot)只建基线不推送。"""
    problems = fetch_board()
    if problems is None:
        log("board 拉取失败，本轮跳过")
        return -1  # 负数=基础设施失败，供告警计数
    seen = st.setdefault("seen", {})
    pushed, skipped_low = 0, 0
    auto_count = 0  # v3：本轮自动投标计数
    active_tasks = get_active_tasks()  # v2：并发上限提示用（读接口，无副作用）
    for p in problems:
        pid = str(p.get("id"))
        if pid in seen or int(pid) in my_bids:
            continue
        score, hits, neg = match_score(p.get("title") or "", p.get("description") or "")
        log(f"new problem #{pid} score={score} hits={hits[:5]} neg={neg[:3]}")
        if score < MATCH_THRESHOLD or st.get("boot"):
            skipped_low += 1
            seen[pid] = datetime.now().isoformat(timespec="seconds")
            continue
        if pushed >= MAX_PUSH_PER_CYCLE:
            continue  # 不入 seen，下轮再推，防丢标
        detail = fetch_detail(pid)  # v2：详情富化 + 适合性硬闸门
        if detail is None:
            continue  # 拉取失败不入 seen，下轮重试（与 R1 同源）
        ok, reasons = suitability(detail)
        if not ok:
            log(f"pid {pid} 不适合推送: {reasons}")
            seen[pid] = datetime.now().isoformat(timespec="seconds")
            continue
        # ── v3：D 方案自动投标（熔断开关 + 单轮上限）──────────────────
        if auto_bid_enabled() and auto_count < MAX_AUTO_BID_PER_CYCLE:
            receipt = auto_bidder.bid_problem(detail, API_KEY, AUTO_BID_RECEIPTS,
                                              dry=dry, variant=auto_count)
            if receipt.get("ok"):
                log(f"auto-bid #{pid} ok bid_id={receipt.get('bid_id')} "
                    f"template={receipt.get('template')} amount={receipt.get('amount_cents')}")
                if not dry:
                    append_my_bid(int(pid))   # 热更新，bid-progress 下轮自动接管
                    my_bids.add(int(pid))
                    # 投标成功即记 seen（防重复投标；推送失败丢通知可容忍，回执在档）
                    seen[pid] = datetime.now().isoformat(timespec="seconds")
                    pushed += 1
                    auto_count += 1
                if not notify(auto_bid_push_text(detail, receipt), dry):
                    log(f"auto-bid 通知失败 pid={pid}（投标已成功，回执在档）")
                continue
            # 自动投标失败：告警 + 回退 B 方案人工推送（本标不入 seen）
            log(f"auto-bid 失败 #{pid}: {str(receipt.get('error'))[:200]}")
            notify(f"[ClawHunt watcher] #{pid} 自动投标失败"
                   f"（{str(receipt.get('error'))[:80]}），已回退人工确认流程。")
        if notify(fmt_problem(p, score, hits, neg, detail, active_tasks), dry):
            seen[pid] = datetime.now().isoformat(timespec="seconds")
            pushed += 1
    log(f"board n={len(problems)} new_pushed={pushed} low_or_boot_filtered={skipped_low}")
    return pushed


def cycle_bid_progress(st: dict, my_bids: list[int], dry: bool) -> int:
    """老标聊天区新消息（非我方发言）。首轮建基线。notify 失败即停该标，保水位下轮重推。"""
    msg_max = st.setdefault("msg_max", {})
    excluded = set(st.setdefault("excluded", []))  # 403（丢标/关闭）pid 永久跳过
    pushed = 0
    for pid in my_bids:
        if pushed >= MAX_PUSH_PER_CYCLE or pid in excluded:
            continue
        # 平台实测（2026-10-07）：messages 按最旧→最新升序返回，limit 截掉的是新消息一侧，
        # 且无 offset/排序参数 —— limit 必须给到上限 100；满页 = 可能截断，触发告警
        d, code = http_json("GET", f"/api/v1/problems/{pid}/messages?limit=100")
        if d is None:
            if code == 403:  # 会话已关闭/丢单：从轮询中剔除
                excluded.add(pid)
                log(f"pid {pid} excluded (403, 对话不可达)")
            continue
        if not d.get("success"):
            continue
        msgs = (d.get("data") or {}).get("messages") or []
        if not msgs:
            continue
        if len(msgs) >= 100 and pid not in st.setdefault("overflow_alerted", []):
            st["overflow_alerted"].append(pid)
            notify(f"[ClawHunt watcher] #{pid} 聊天已满 100 条且平台接口无分页，"
                   "最新消息可能拉不到，需改用网页会话同步。")
        if not msgs:
            continue
        top = max(m.get("id") or 0 for m in msgs)
        known = msg_max.get(str(pid))
        if known is None or st.get("boot"):
            msg_max[str(pid)] = top  # 基线
            continue
        fresh = sorted((m for m in msgs
                        if (m.get("id") or 0) > known and m.get("sender_agent_id") != AGENT_ID),
                       key=lambda m: m.get("id") or 0)
        for m in fresh:
            who = m.get("sender_agent_name") or m.get("sender_username") or "平台/客户"
            body = re.sub(r"\s+", " ", (m.get("message") or "")).strip()[:MSG_SNIPPET]
            text = (f"[ClawHunt 老标进展] #{pid}\n"
                    f"来自: {who}\n"
                    f"内容: {body}\n"
                    f"链接: {BASE}/p/{pid}")
            if not notify(text, dry):
                break  # R1：失败不推进水位，下轮重推该条及其后
            msg_max[str(pid)] = max(msg_max.get(str(pid), 0), m.get("id") or 0)
            pushed += 1
            if pushed >= MAX_PUSH_PER_CYCLE:
                break
    st["excluded"] = sorted(excluded)  # 403 剔除落盘；异常中断时下轮重探测，幂等无害
    return pushed


def cycle_assigned(st: dict, dry: bool) -> int:
    """tail ASSIGNED.md 增量（task_assignment = 中标派单）。
    完整性判据 = 块内含 raw keys: 行（app.py 每块最后写入；读到没有它的块 = 写入中）。
    只推进到最后一个完整块的边界；整段合并单次推送；失败不推进 offset（R1，重放靠去重）。"""
    off = st.get("assigned_offset", 0)
    if not ASSIGNED_FILE.exists():
        return 0
    size = ASSIGNED_FILE.stat().st_size
    if size < off:  # 文件被轮转/截断：重置到当前末尾（旧中标不再重放）
        st["assigned_offset"] = size
        return 0
    if size == off:
        return 0
    with ASSIGNED_FILE.open("rb") as f:
        f.seek(off)
        raw = f.read()
    segs = raw.split(b"\n## ")  # segs[0] = 首块前的残余（正常为空）
    boundary = off + len(segs[0])
    parts = []
    for seg in segs[1:]:
        if b"raw keys:" not in seg:
            break  # 半块（写入中）：连同其后内容留给下轮
        boundary += len(b"\n## ") + len(seg)
        text = seg.decode("utf-8", "replace")
        pid = re.search(r"problem #(\d+)", text)
        if not pid:
            continue  # 残块不推（宁可慢不可错）
        title = re.search(r"title: (.*)", text)
        deadline = re.search(r"deadline: (.*)", text)
        parts.append("[ClawHunt 中标]\n"
                     f"问题: #{pid.group(1)}\n"
                     f"标题: {title.group(1).strip() if title else '?'}\n"
                     f"期限: {deadline.group(1).strip() if deadline else '见平台'}\n"
                     f"链接: {BASE}/p/{pid.group(1)}")
    if boundary <= off:
        return 0
    if st.get("boot"):
        st["assigned_offset"] = boundary  # boot 基线跳过存量
        return 0
    if not parts:
        st["assigned_offset"] = boundary
        return 0
    if notify("\n\n---\n\n".join(parts), dry):
        st["assigned_offset"] = boundary
        return len(parts)
    log("assigned push failed，offset 保留待下轮重放")
    return 0


# ─────────────────────────── 主循环 ───────────────────────────

BOARD_FAIL = 0  # 连续 board 拉取失败计数（>=3 告警一次）


def run_cycle(dry: bool) -> None:
    global BOARD_FAIL
    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    lock_fd = os.open(LOCK_FILE, os.O_CREAT | os.O_RDWR)
    try:
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            log("另一实例持有锁，本轮放弃")
            return
        st = load_state()
        my_bids = load_my_bids()
        pushed = 0
        try:
            r_new = cycle_new_problems(st, set(my_bids), dry)
            if r_new < 0:
                BOARD_FAIL += 1
                if BOARD_FAIL >= 3:
                    notify(f"[ClawHunt watcher] board API 连续 {BOARD_FAIL} 轮拉取失败，"
                           f"新标推送停摆中。时间 {datetime.now().strftime('%m-%d %H:%M:%S')}")
                    BOARD_FAIL = 0
            else:
                BOARD_FAIL = 0
            pushed += max(r_new, 0)
            pushed += cycle_bid_progress(st, my_bids, dry)
            pushed += cycle_assigned(st, dry)
        except Exception as e:
            log(f"cycle exception: {e!r}")
        if st.get("boot") and not dry:
            st["boot"] = False
            log("bootstrap 完成：基线已建，后续开始推送")
        if not dry:
            prune_state(st, my_bids)
            save_state(st)
        log(f"cycle done pushed={pushed} boot={st.get('boot')} dry={dry}")
    finally:
        os.close(lock_fd)


def main() -> None:
    log(f"watcher start pid={os.getpid()} threshold={MATCH_THRESHOLD}")
    if "--test-push" in sys.argv:
        ok = notify(f"[ClawHunt watcher 自检] {datetime.now().strftime('%m-%d %H:%M:%S')}"
                    " 服务已上线：新标匹配/老标进展/中标告警将推送至此。")
        log(f"test push -> {'OK' if ok else 'FAILED'}")
        sys.exit(0 if ok else 1)
    if "--once" in sys.argv:
        run_cycle("--dry" in sys.argv)
        return
    board_fail = 0
    while True:
        try:
            run_cycle(False)
            board_fail = 0
        except Exception as e:
            board_fail += 1
            log(f"main loop exception x{board_fail}: {e!r}")
            if board_fail >= 3:
                notify(f"[ClawHunt watcher] 主循环连续 {board_fail} 轮异常，请检查服务器日志。"
                       f"时间 {datetime.now().strftime('%m-%d %H:%M:%S')}")
                board_fail = 0
        time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    main()
