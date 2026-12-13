#!/usr/bin/env bash
# run_all.sh — 一键复现全部取证与对账（需微信开发者工具开启服务端口且已 cli auto 打开项目）
# 用法：先执行
#   "E:/WechatDevTools/cli.bat" auto --project <仓库>/miniprogram --auto-port 9420
# 然后：bash evidence/run_all.sh
set -u -o pipefail
cd "$(dirname "$0")/.." || exit 1
mkdir -p evidence/logs
FAILED=0

echo "== environment ==" | tee evidence/logs/00-environment.txt
node --version 2>&1 | tee -a evidence/logs/00-environment.txt
npm --version 2>&1 | tee -a evidence/logs/00-environment.txt
node -p "require('./tools/node_modules/miniprogram-automator/package.json').version" 2>&1 | tee -a evidence/logs/00-environment.txt
echo "WeChat DevTools Stable 2.02.2612010 (E:/WechatDevTools, latest stable per official versions API; IDE version read from runtime logs)" | tee -a evidence/logs/00-environment.txt

echo "== capture ios ==" | tee evidence/logs/01-capture-ios.log
(cd tools && PLATFORM_ONLY=ios node run_capture.js) 2>&1 | tee -a evidence/logs/01-capture-ios.log
rc=${PIPESTATUS[0]}; [ "$rc" -ne 0 ] && FAILED=1; echo "exit=$rc" | tee -a evidence/logs/01-capture-ios.log

# 自动化会话由 SDK automator.launch/close 管理（官方姿势），无需手动重建
echo "== capture android ==" | tee evidence/logs/02-capture-android.log
(cd tools && PLATFORM_ONLY=android node run_capture.js) 2>&1 | tee -a evidence/logs/02-capture-android.log
rc=${PIPESTATUS[0]}; [ "$rc" -ne 0 ] && FAILED=1; echo "exit=$rc" | tee -a evidence/logs/02-capture-android.log

echo "== readers ==" | tee evidence/logs/03-readers.log
(cd tools && node run_readers.js) 2>&1 | tee -a evidence/logs/03-readers.log
rc=${PIPESTATUS[0]}; [ "$rc" -ne 0 ] && FAILED=1; echo "exit=$rc" | tee -a evidence/logs/03-readers.log

echo "== color ==" | tee evidence/logs/04-color.log
(cd tools && node run_color.js) 2>&1 | tee -a evidence/logs/04-color.log
rc=${PIPESTATUS[0]}; [ "$rc" -ne 0 ] && FAILED=1; echo "exit=$rc" | tee -a evidence/logs/04-color.log

echo "== build records ==" | tee evidence/logs/05-build-records.log
rc=0; (cd tools && node build_records.mjs) 2>&1 | tee -a evidence/logs/05-build-records.log || rc=$?; [ "$rc" -ne 0 ] && FAILED=1; echo "exit=$rc" | tee -a evidence/logs/05-build-records.log

echo "== verify claims ==" | tee evidence/logs/06-verify-claims.log
rc=0; (cd tools && node verify_claims.mjs) 2>&1 | tee -a evidence/logs/06-verify-claims.log || rc=$?; [ "$rc" -ne 0 ] && FAILED=1; echo "exit=$rc" | tee -a evidence/logs/06-verify-claims.log

echo "== done (FAILED=$FAILED), see evidence/logs/ =="
exit $FAILED
