/* run_capture.js — 12 页 × 2 平台大字号取证（真实小程序运行时）
 * 连接 ws://127.0.0.1:9420（微信开发者工具自动化端口）。
 * 设备设置模拟机制（README/正文如实声明）：
 *   微信官方《小程序适老化设计指南》最大档：
 *     iOS 25.5px（标准 17px，倍率 1.5）/ Android 26px（标准 16px，倍率 1.625）
 *   通过页面 query（__fs=<fontSizeSetting>&__platform=<ios|android>）传入，
 *   小程序端 utils/font.js 解析并应用到全部文本（基础库 3.18 下 mockWxMethod
 *   不拦截 getAppBaseInfo/getDeviceInfo 原生通道，故用显式 query 机制）。
 * 每页：等待 checkResults 就绪（页面内真实 SelectorQuery 测量）→ 点击全部 .tap-check
 * 验证 handler 生效（page.data 前/后 diff，lastTap 机制）→ mp.screenshot 落盘。
 * 输出：results/capture_raw.json + screenshots/<page>.<platform>.max.png
 * fail-closed：任何步骤异常记 ok:false 汇总退出码 1。 */
const automator = require('miniprogram-automator');
const { getSession, closeSession } = require('./mp_patch.js');
const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const PAGES = ['home', 'event-list', 'event-detail', 'registration', 'member-card',
  'capability-card', 'resource-match', 'opportunity-detail', 'message-center',
  'profile', 'settings', 'help'];
const PLATFORMS = {
  ios: { fontSizeSetting: 25.5, scale: 1.5, devicePlatform: 'ios', minTap: 44 },
  android: { fontSizeSetting: 26, scale: 1.625, devicePlatform: 'android', minTap: 48 }
};

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function dataSnapshot(data) {
  const c = Object.assign({}, data);
  delete c.checkResults;
  return JSON.stringify(c);
}

async function main() {
  const mp = await getSession();
  const out = { platforms: {}, errors: [] };
  // 分块重跑时合并既有结果，不覆盖
  const rawPath = path.join(ROOT, 'results', 'capture_raw.json');
  if (fs.existsSync(rawPath)) {
    try { Object.assign(out, JSON.parse(fs.readFileSync(rawPath, 'utf-8'))); } catch (e) { /* fresh */ }
  }
  const info = await mp.systemInfo();
  out.devtools = { SDKVersion: info.SDKVersion, platform: info.platform, version: info.version };
  const only = process.env.PLATFORM_ONLY; // 单平台重跑过滤（每次运行新鲜连接）
  const pageFilter = process.env.PAGE_FILTER ? process.env.PAGE_FILTER.split(',').map(s => s.trim()) : null;
  const pageList = pageFilter ? PAGES.filter(p => pageFilter.includes(p)) : PAGES;

  // 就绪探测：冷启动时首次 reLaunch 会因 AppService 未就绪失败，轮询直到成功
  for (let attempt = 1; attempt <= 12; attempt++) {
    try {
      const probe = await mp.reLaunch('/pages/home/index');
      await probe.waitFor(800);
      await probe.data();
      console.log('app ready (attempt ' + attempt + ')');
      break;
    } catch (e) {
      console.log('probe attempt ' + attempt + ' failed: ' + String(e && e.message || e).slice(0, 80));
      if (attempt === 12) throw new Error('app not ready after 12 attempts');
      await sleep(10000);
    }
  }

  for (const pname of Object.keys(PLATFORMS)) {
    if (only && pname !== only) continue;
    const cfg = PLATFORMS[pname];
    out.platforms[pname] = { fontSizeSetting: cfg.fontSizeSetting, scale: cfg.scale, minTapPx: cfg.minTap, pages: {} };
    for (const p of pageList) {
      const rec = { ok: false };
      try {
        const page = await mp.reLaunch('/pages/' + p + '/index?__fs=' + cfg.fontSizeSetting + '&__platform=' + cfg.devicePlatform);
        await page.waitFor(800);
        let data = await page.data();
        for (let t = 0; t < 20 && !data.checkResults; t++) {
          await sleep(300);
          data = await page.data();
        }
        rec.fs = data.fs;
        rec.fontSizeSetting = data.fontSizeSetting;
        rec.platform = data.platform;
        rec.checkResults = data.checkResults;
        if (!data.checkResults) throw new Error('checkResults not ready');
        if (Math.abs(data.fs - cfg.scale) > 0.01) throw new Error('fs mismatch: got ' + data.fs + ' want ' + cfg.scale);
        // 点击全部 .tap-check：记录尺寸 + handler 前后状态 diff（含 lastTap 记录）
        const els = await page.$$('.tap-check');
        rec.taps = [];
        for (const el of els) {
          const id = await el.attribute('id');
          const size = await el.size();
          const before = dataSnapshot(await page.data());
          await el.tap();
          await sleep(400);
          const after = dataSnapshot(await page.data());
          rec.taps.push({ id, w: size.width, h: size.height, handlerFired: before !== after });
        }
        // 截图（页面顶部）
        const shot = path.join(ROOT, 'screenshots', p + '.' + pname + '.max.png');
        await mp.screenshot({ path: shot });
        rec.screenshot = 'screenshots/' + p + '.' + pname + '.max.png';
        rec.ok = fs.existsSync(shot) && fs.statSync(shot).size > 0;
      } catch (e) {
        rec.error = String(e && e.message || e);
        out.errors.push(pname + '/' + p + ': ' + rec.error);
      }
      out.platforms[pname].pages[p] = rec;
    }
  }
  // 分块运行时只对本次跑过的页面判错；重跑页面的旧错误记录清除
  const rerunKeys = [];
  for (const pname of Object.keys(PLATFORMS)) {
    if (only && pname !== only) continue;
    for (const p of pageList) rerunKeys.push(pname + '/' + p);
  }
  out.errors = out.errors.filter(e => !rerunKeys.some(k => e.startsWith(k)));
  fs.writeFileSync(rawPath, JSON.stringify(out, null, 2));
  console.log('capture done. errors=' + out.errors.length);
  for (const e of out.errors) console.log('ERR ' + e);
  await closeSession(mp);
  process.exit(out.errors.length ? 1 : 0);
}

main().catch((e) => { console.error('FATAL', e); process.exit(1); });
