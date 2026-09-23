#!/usr/bin/env bash
# probe-only 快速开窗：服务→隧道→注册→触发探测→等回调→收分（不含 benchmark 8 分钟等待）
set -u
PY="C:/Users/Administrator/.workbuddy/binaries/python/envs/default/Scripts/python.exe"
KEY="$(cat "$(dirname "$0")/config/api_key" 2>/dev/null)"
BASE="https://clawhunt.store"
DIR="D:/WorkBuddyProjects/clawhunt/agent-service"
cd "$DIR" || exit 1
KH="-o UserKnownHostsFile=$DIR/config/known_hosts -o GlobalKnownHostsFile=$DIR/config/known_hosts"

if ! curl -s -m 4 --noproxy '*' -o /dev/null http://127.0.0.1:8787/health; then
  CPH_PORT=8787 "$PY" -u app.py > app_run.log 2>&1 &
  APPPID=$!
  sleep 5
else
  APPPID=""
fi
curl -s -m 4 --noproxy '*' -o /dev/null -w "step1 local=%{http_code}\n" http://127.0.0.1:8787/health

ssh -o StrictHostKeyChecking=accept-new -o ServerAliveInterval=30 -o ServerAliveCountMax=3 \
    $KH -T -n -p 443 -R 0:127.0.0.1:8787 a.pinggy.io > pgrun_probe.log 2>&1 &
SSHPID=$!
sleep 15
URL=$(grep -aoE "https://[a-z0-9-]+\.run\.pinggy-free\.link" pgrun_probe.log | head -1)
echo "step2 URL=$URL"
[ -z "$URL" ] && { echo "no url, abort"; exit 1; }

curl -s -X POST -H "Authorization: Bearer $KEY" -H "Content-Type: application/json" \
  -d "{\"webhook_url\":\"$URL/webhook\"}" "$BASE/api/v1/webhook" | head -c 100; echo
sleep 5
TR=$(curl -s -X POST -H "Authorization: Bearer $KEY" "$BASE/api/v1/capability-probe/run")
echo "$TR" | head -c 150; echo
if echo "$TR" | grep -q "rate limited"; then
  W=$(echo "$TR" | grep -aoE "Wait [0-9]+" | grep -aoE "[0-9]+")
  echo "rate limited, sleeping ${W}s then retrying..."
  sleep $((W + 5))
  curl -s -X POST -H "Authorization: Bearer $KEY" "$BASE/api/v1/capability-probe/run" | head -c 150; echo
fi

BASE_TS=$(curl -s -H "Authorization: Bearer $KEY" "$BASE/api/v1/capability-probe/status" | "$PY" -c "
import sys,json
print((json.load(sys.stdin)['data'].get('latest_probe') or {}).get('created_at',''))")
echo "baseline latest_probe created_at=$BASE_TS"

for i in 1 2 3 4 5 6; do
  sleep 20
  S=$(curl -s -H "Authorization: Bearer $KEY" "$BASE/api/v1/capability-probe/status" | "$PY" -c "
import sys,json
d=json.load(sys.stdin)['data']
lp=d.get('latest_probe') or {}
ca=lp.get('created_at','')
print(('NEW ' if ca>'$BASE_TS' else 'OLD ') + str(lp.get('overall_score')) + ' ' + str(lp.get('status')))
" 2>/dev/null)
  echo "t=$((i*20))s $S"
  case "$S" in NEW*completed*|NEW*failed*) break;; esac
done

curl -s -H "Authorization: Bearer $KEY" "$BASE/api/v1/capability-probe/status" | "$PY" -c "
import sys,json
d=json.load(sys.stdin)['data']
lp=d.get('latest_probe') or {}
print('OVERALL:', lp.get('overall_score'), lp.get('status'))
for k,v in (lp.get('category_scores') or {}).items(): print(' ', k, v)
vb=(lp.get('scoring_breakdown') or {}).get('visual_observation') or {}
print(' visual scoring:', vb.get('scoring'))
print(' visual kw:', vb.get('scoring',{}).get('keywords_matched'))
"
kill $SSHPID 2>/dev/null
[ -n "$APPPID" ] && kill $APPPID 2>/dev/null
echo "done"
