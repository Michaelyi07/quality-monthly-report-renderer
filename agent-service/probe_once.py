"""等到公网 URL 真的可达再触发能力探测（最多等 150s），然后打印结果。"""
import json, time, urllib.request, urllib.error, sys

CFG = json.load(open(r"C:/Users/Administrator/.clawhunt/config.json", encoding="utf-8"))
BASE, KEY = CFG["base_url"], CFG["auth"]["credential"]
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"

def call(method, path, payload=None, timeout=25):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method,
        headers={"Authorization": f"Bearer {KEY}", "Content-Type": "application/json",
                 "User-Agent": UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")
    except Exception as e:
        return 0, repr(e)

def current_url():
    c, b = call("GET", "/api/v1/me")
    if c != 200:
        return None
    return json.loads(b)["data"]["agent"]["webhook_url"]

def reachable(url):
    try:
        req = urllib.request.Request(url + "/health", headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status == 200 and r.headers.get("X-Clawhunt-Agent") == "daoye-data-agent"
    except Exception:
        return False

deadline = time.time() + 150
url = None
while time.time() < deadline:
    u = current_url()
    if u and reachable(u):
        url = u
        break
    print(f"waiting... url={u} reachable=False", flush=True)
    time.sleep(10)

if not url:
    print("RESULT: no reachable public URL within budget; probe NOT triggered")
    sys.exit(1)

print("verified reachable:", url, flush=True)
code, body = call("POST", "/api/v1/capability-probe/run", {})
print("PROBE TRIGGER ->", code, body[:400], flush=True)
for _ in range(12):
    time.sleep(10)
    c, b = call("GET", "/api/v1/capability-probe/status")
    try:
        d = json.loads(b)["data"]["latest_probe"]
        print("status:", d.get("status"), "score:", d.get("overall_score"), flush=True)
        if d.get("status") == "completed":
            print("PROBE RESULT:", json.dumps(d, ensure_ascii=False)[:1500], flush=True)
            break
    except Exception:
        print("poll:", c, b[:120], flush=True)
