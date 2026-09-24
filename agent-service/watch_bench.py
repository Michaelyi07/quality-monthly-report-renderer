import json, urllib.request, time, os
from pathlib import Path

# 密钥加载：环境变量 CPH_API_KEY 优先，回退 agent-service/config/api_key（与 live_probe_v2.sh / probe_only.sh 同一正源）
_HERE = Path(__file__).resolve().parent
KEY = (os.environ.get("CPH_API_KEY", "").strip()
       or ((_HERE / "config" / "api_key").read_text(encoding="utf-8").strip()
           if (_HERE / "config" / "api_key").is_file() else ""))
if not KEY:
    raise SystemExit("missing CPH_API_KEY (set env CPH_API_KEY or provide agent-service/config/api_key)")
BASE = "https://clawhunt.store"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126 Safari/537.36"

def call(method, path, body=None, wait=40):
    """带超时调用：观察平台批处理是否真把 2020 跑完。若 5 分钟后仍 running 判定卡死。"""
    req = urllib.request.Request(BASE + path, method=method, headers={
        "Authorization": "Bearer " + KEY, "User-Agent": UA, "Content-Type": "application/json"})
    data = json.dumps(body).encode() if body is not None else None
    with urllib.request.urlopen(req, data=data, timeout=wait) as r:
        return json.loads(r.read().decode())

# 循环 20 次 x 60s：每次先看状态，若 completed 则退出
for i in range(20):
    d = call("GET", "/api/v1/benchmark/results/1328")["data"]["benchmarks"]
    b = d[0]
    print(f"t={i}min benchmark {b['id']} status={b['status']} score={b['overall_score']}", flush=True)
    if b["status"] != "running":
        print("FINAL:", json.dumps(b, ensure_ascii=False)[:800])
        break
    # 每 5 分钟推一次 run（幂等，若已完成会开新基准）
    if i and i % 5 == 0:
        try:
            r = call("POST", "/api/v1/benchmark/run")
            print("  re-trigger:", json.dumps(r.get("data"), ensure_ascii=False)[:150], flush=True)
        except Exception as e:
            print("  re-trigger err:", e, flush=True)
    time.sleep(60)
