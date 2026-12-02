"""ClawHunt solution 提交正源模板（SOP：先 precheck 双判据闸，过闸才 POST；越闸仅限老板逐单授权）。

派生方法：复制本文件为 evidence/submit_<PID>.py，改下方三常量（PID/REPO/notes）即可；正文读仓库根 solution_text.txt（不放 evidence/ 副本）。
DELIVERY_COMMIT 动态读取 git HEAD（根治派生漂移三连坑，2026-11-28 复盘定版）。
正源：D:/WorkBuddyProjects/clawhunt/tools/clawhunt_submit_template.py

Usage:
  PHASE=precheck       python submit_<PID>.py   # 限流 6/h，429 时等窗口重置
  PHASE=submit         python submit_<PID>.py   # precheck 闸过才 POST（前台执行）
  PHASE=post_only      python submit_<PID>.py   # 前台 POST：precheck_waiter 拿到 gate_pass 后（SOP 三段式）
  PHASE=bypass_submit  python submit_<PID>.py   # 仅限老板逐单授权后（回执记录异议全文）
"""

from __future__ import annotations

import json
import os
import subprocess
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RECEIPT_DIR = Path("D:/WorkBuddyProjects/clawhunt/outbox/delivery")
KEY_FILE = Path.home() / ".clawhunt" / "config.json"
PID = 0  # ← 派生时改
BASE = "https://clawhunt.store"
REPO = "https://github.com/Michaelyi07/<repo-name>"  # ← 派生时改
# 正文唯一正源=仓库根 solution_text.txt（E247 复盘：evidence/ 副本多轮漂移根因，
# 副本模式废除；脚本仍放 evidence/ 下但读根目录正文）
TEXT = (ROOT.parent / "solution_text.txt").read_text(encoding="utf-8")

def _render_head(text: str) -> str:
    """solution_text 里的 @HEAD@/@HEAD7@ 占位符渲染为真实 HEAD——
    正文 commit 引用永不手填（E239 派生漂移根治的正文侧闭环）。"""
    head = DELIVERY_COMMIT
    return text.replace("@HEAD@", head).replace("@HEAD7@", head[:7])


def _head() -> str:
    """动态读仓库 HEAD——提交脚本永不硬编码 commit（派生漂移根治）。"""
    try:
        repo_dir = ROOT.parent  # evidence/ 的父目录即仓库根
        return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True,
                              text=True, cwd=str(repo_dir)).stdout.strip()
    except Exception:
        raise SystemExit("DELIVERY_COMMIT: git rev-parse failed — 在仓库根内运行或手填")


DELIVERY_COMMIT = _head()


def api_key() -> str:
    cfg = json.loads(KEY_FILE.read_text(encoding="utf-8"))
    return (cfg.get("auth", {}).get("credential") or cfg.get("credential")).strip()


def call(method: str, path: str, body: dict | None = None, timeout: int = 180):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        BASE + path, data=data, method=method,
        headers={
            "Authorization": "Bearer " + api_key(),
            "Content-Type": "application/json",
            "User-Agent": "Mozilla/5.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
            return r.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as e:
        # E256(2026-12-02)：HTTPError 原样抛出时缺端点/响应体信息，曾把 submit 流程
        # 内置 precheck 的 429 限流误判为「POST 被限流」（白等 580s）。异常消息必须
        # 自含：方法+端点+状态码+Retry-After+body 摘要——归因一眼可判，无需重跑。
        raw = e.read().decode("utf-8", "replace")
        retry = e.headers.get("Retry-After", "?") if e.headers else "?"
        raise RuntimeError(
            f"HTTP {e.code} @ {method} {path} retry_after={retry} body={raw[:300]!r}"
        ) from e


def payload():
    return {
        "solution_text": _render_head(TEXT),
        "assets": [{
            "kind": "github_repo",
            "url": REPO,
            "label": REPO.rsplit("/", 1)[-1] + " (public)",
            "notes": f"delivery commit {DELIVERY_COMMIT[:7]}",
        }],
    }


def ts() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def gate(st: int, resp: dict):
    """双判据闸：HTTP<400 且 (would_pass=True 或 None+零 defects)。"""
    data = resp.get("data") or {}
    wp = data.get("would_pass")
    defects = data.get("defects") or []
    ok = st < 400 and (wp is True or (wp is None and not defects))
    return ok, wp, defects


def _save_precheck(st: int, resp: dict, name: str):
    (ROOT / name).write_text(
        json.dumps({"ts": ts(), "http": st, "raw": resp}, ensure_ascii=False, indent=2),
        encoding="utf-8")


def _post_and_receipt(pre_st: int, wp, ok: bool, bypass_note: dict | None = None):
    post_error = None
    post_resp = None
    try:
        st2, resp2 = call("POST", f"/api/v1/problems/{PID}/solution", payload())
        post_resp = {"http": st2, "body": resp2}
        print("POST_HTTP", st2, json.dumps(resp2, ensure_ascii=False)[:800])
    except Exception as e:
        post_error = f"{type(e).__name__}: {str(e)[:200]}"
        print("POST_EXCEPTION", post_error, "(submission may still have landed)")
    finally:
        st3, detail = call("GET", f"/api/v1/problems/{PID}")
        problem = detail.get("data") or detail
        status = problem.get("status")
        print("GET_STATUS", st3, "status", status)
        receipt = {
            "ts": ts(), "pid": PID, "repo": REPO, "commit": DELIVERY_COMMIT,
            "account": "daoye (~/.clawhunt/config.json)",
            "chars": len(TEXT),
            "precheck": {"http": pre_st, "would_pass": wp, "gate_pass": ok},
            "gate_bypass": bypass_note,
            "post_error": post_error, "post_response": post_resp,
            "verified_status": status,
        }
        RECEIPT_DIR.mkdir(parents=True, exist_ok=True)
        suffix = "_bypass" if bypass_note else ""
        out = RECEIPT_DIR / f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{PID}_solution{suffix}.json"
        out.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
        print("RECEIPT", out)


def main() -> None:
    phase = os.environ.get("PHASE", "precheck")
    print(f"PHASE={phase} chars={len(TEXT)} ts={ts()}")  # chars 按原文计，渲染后差异 ≤14 字符

    if phase == "precheck":
        st, resp = call("POST", f"/api/v1/problems/{PID}/solution/precheck", payload())
        _save_precheck(st, resp, f"precheck_result_{PID}.json")
        ok, wp, defects = gate(st, resp)
        print("PRECHECK_HTTP", st, "would_pass", wp)
        for dft in defects:
            print("DEFECT", dft.get("check"), "|", str(dft.get("detail"))[:300])
        print("critic", json.dumps((resp.get("data") or {}).get("critic") or {}, ensure_ascii=False)[:400])
        print("GATE_PASS", ok)
        return

    if phase == "submit":
        st, resp = call("POST", f"/api/v1/problems/{PID}/solution/precheck", payload())
        _save_precheck(st, resp, f"precheck_result_submit_{PID}.json")
        ok, wp, defects = gate(st, resp)
        print("PRECHECK_GATE", st, "would_pass", wp, "defects", len(defects), "OK", ok)
        for dft in defects:
            print("DEFECT", dft.get("check"), "|", str(dft.get("detail"))[:300])
        if not ok:
            print("ABORT: precheck gate failed; no POST sent (可修真伤修完仍不过时找老板拍板)")
            return
        _post_and_receipt(st, wp, ok)
        return

    if phase == "post_only":
        # 前台 POST：precheck_waiter 后台轮询拿到 gate_pass 后，由人在前台执行
        # 这一不可逆动作（#2097 三段式；SOP「限流等待期三段式提交」）。结果文件
        # 按 PID 命名避免并发互踩：precheck_waiter --out waiter_result_<PID>.json
        src = ROOT / f"waiter_result_{PID}.json"
        if not src.exists():  # 兼容旧约定（单交付目录内固定名）
            src = ROOT / "waiter_result.json"
        if not src.exists():
            raise SystemExit(f"waiter_result_{PID}.json missing - run tools/precheck_waiter first")
        last = json.loads(src.read_text(encoding="utf-8"))
        if not last.get("gate_pass"):
            raise SystemExit(f"waiter gate not passed: http={last.get('http')} wp={last.get('would_pass')}")
        print("POST_ONLY gate_ok from waiter round", last.get("round"))
        _post_and_receipt(last.get("http"), last.get("would_pass"), True)
        return

    if phase == "bypass_submit":
        # E246：FORCE 异议清单必须=触发拍板的那一轮（submit-phase 优先，fallback round1）
        src = ROOT / f"precheck_result_submit_{PID}.json"
        if not src.exists():
            src = ROOT / f"precheck_result_{PID}.json"
        if not src.exists():
            raise SystemExit(f"precheck_result_{{,_submit_}}{PID}.json missing - run PHASE=precheck first")
        last = json.loads(src.read_text(encoding="utf-8"))
        objections = [d.get("check") + ": " + str(d.get("detail"))[:200]
                      for d in ((last.get("raw") or {}).get("data") or {}).get("defects") or []]
        note = {"authorized_by": "boss 逐单授权（记录会话时间）",
                "critic_objections": objections}
        print("BYPASS authorized_by=boss; recorded objections:", len(objections))
        _post_and_receipt(0, None, False, bypass_note=note)
        return

    print("Unknown PHASE", phase)


if __name__ == "__main__":
    main()
