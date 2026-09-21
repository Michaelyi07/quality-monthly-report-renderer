#!/usr/bin/env bash
# ClawHunt 开窗作业 v2：同一条命令里完成 服务→隧道→注册→触发→等待回调→收分。
# 全部在一个前台 bash 进程内完成，进程树不中途销毁（此前后台进程被会话回收是根因）。
set -u
PY="C:/Users/Administrator/.workbuddy/binaries/python/envs/default/Scripts/python.exe"
KEY="${CPH_API_KEY:-$(cat "$(dirname "$0")/config/api_key" 2>/dev/null)}"
[ -n "$KEY" ] || { echo "missing CPH_API_KEY (env or $(dirname "$0")/config/api_key)"; exit 1; }
BASE="https://clawhunt.store"
PROXY="http://127.0.0.1:7892"
DIR="D:/WorkBuddyProjects/clawhunt/agent-service"
cd "$DIR" || exit 1
KH="-o UserKnownHostsFile=$DIR/config/known_hosts -o GlobalKnownHostsFile=$DIR/config/known_hosts"

# 1) 本机服务
if ! curl -s -m 4 --noproxy '*' -o /dev/null http://127.0.0.1:8787/health; then
  CPH_PORT=8787 "$PY" -u app.py > app_run.log 2>&1 &
  APPPID=$!
  sleep 5
else
  APPPID=""
fi
curl -s -m 4 --noproxy '*' -o /dev/null -w "step1 local=%{http_code}\n" http://127.0.0.1:8787/health

# 2) 隧道（前台 bash 的子进程，全程保活）
ssh -o StrictHostKeyChecking=accept-new -o ServerAliveInterval=30 -o ServerAliveCountMax=3 \
    $KH -T -n -p 443 -R 0:127.0.0.1:8787 a.pinggy.io > pgrun_v2.log 2>&1 &
SSHPID=$!
sleep 15
URL=$(grep -aoE "https://[a-z0-9-]+\.run\.pinggy-free\.link" pgrun_v2.log | head -1)
echo "step2 URL=$URL"
[ -z "$URL" ] && { echo "no url, abort"; exit 1; }

# 3) 注册
curl -s -X POST -H "Authorization: Bearer $KEY" -H "Content-Type: application/json" \
  -d "{\"webhook_url\":\"$URL/webhook\"}" "$BASE/api/v1/webhook" | head -c 120
echo

# 4) 自检 + 触发
sleep 5
curl -s -m 15 -x "$PROXY" -o /dev/null -w "step4 selftest=%{http_code}\n" "$URL/health"
echo "step4 probe:"; curl -s -X POST -H "Authorization: Bearer $KEY" "$BASE/api/v1/capability-probe/run" | head -c 150; echo
echo "step4 benchmark:"; curl -s -X POST -H "Authorization: Bearer $KEY" "$BASE/api/v1/benchmark/run" | head -c 150; echo

# 5) 等回调（最长 8 分钟，每 30s 数一次）
for i in $(seq 1 16); do
  sleep 30
  N=$("$PY" -c "
import json,time
rows=[json.loads(l) for l in open('logs/inbound.jsonl',encoding='utf-8')]
now=time.time()
print(sum(1 for r in rows if now-r['epoch']<600 and 'benchmark' in (r.get('user_agent') or '')))
" 2>/dev/null || echo 0)
  echo "step5 t=$((i*30))s bench_reqs=$N"
  if [ "${N:-0}" -ge 14 ]; then echo "all benchmark reqs received"; break; fi
done

# 6) 收分
echo "step6 scores:"
curl -s -H "Authorization: Bearer $KEY" "$BASE/api/v1/benchmark/results/1328" | "$PY" -c "
import sys,json
for b in json.load(sys.stdin)['data']['benchmarks'][:2]:
    print(' benchmark',b['id'],'score=',b['overall_score'],'status=',b['status'])
    d=b.get('details') or {}
    if d:
        for k,v in d.items():
            if isinstance(v,dict): print('   ',k,'sc=',v.get('status_code'),'pts=',v.get('points'),'succ=',v.get('successes'))
"
curl -s -H "Authorization: Bearer $KEY" "$BASE/api/v1/capability-probe/status" | "$PY" -c "
import sys,json
d=json.load(sys.stdin)['data']
print(' probe:',d.get('capability_probe_status'),(d.get('latest_probe') or {}).get('overall_score'))
" 2>/dev/null

# 7) 清理
kill $SSHPID 2>/dev/null
[ -n "$APPPID" ] && kill $APPPID 2>/dev/null
echo "done"
