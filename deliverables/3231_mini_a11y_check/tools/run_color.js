/* run_color.js — 报名状态色彩独立性检查（registration 页 × 2 平台）
 * 步骤：读取页面 states 数据（文本标签/图标/颜色 token 正源 utils/status.js）
 *   → 逐对（6 对）断言文本标签互异 + 图标互异
 *   → 正常态截图 + grayMode（WXSS filter: grayscale(1)）灰度态截图
 * 输出：results/color/<platform>.json + screenshots/registration.<platform>.max.png（capture 阶段已有）
 *      + screenshots/registration.<platform>.max.gray.png
 * 判据（投标承诺原文）：color removed 后 text/icon pairwise differ → PASS；
 * 任一状态仅靠颜色区分 → FAIL。 */
const automator = require('miniprogram-automator');
setTimeout(() => { console.error('WATCHDOG: script exceeded 420s, exiting'); process.exit(2); }, 420000).unref ? null : null;
setTimeout(() => { console.error('WATCHDOG: script exceeded 420s, exiting'); process.exit(2); }, 420000);
const { getSession, closeSession } = require('./mp_patch.js');

const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const PLATFORMS = {
  ios: { fontSizeSetting: 25.5, scale: 1.5, devicePlatform: 'ios', model: 'iPhone 15 Pro', system: 'iOS 17.5.1', brand: 'Apple' },
  android: { fontSizeSetting: 26, scale: 1.625, devicePlatform: 'android', model: 'Pixel 8', system: 'Android 15', brand: 'google' }
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function main() {
  const mp = await getSession();
  let anyFail = false;
  for (const pname of Object.keys(PLATFORMS)) {
    const cfg = PLATFORMS[pname];
    const page = await mp.reLaunch('/pages/registration/index?__fs=' + cfg.fontSizeSetting + '&__platform=' + cfg.devicePlatform);
    await page.waitFor(1000);
    const data = await page.data();
    const states = data.states || [];
    // 逐对断言
    const pairs = [];
    for (let i = 0; i < states.length; i++) {
      for (let j = i + 1; j < states.length; j++) {
        const a = states[i], b = states[j];
        pairs.push({
          pair: a.key + '|' + b.key,
          textDistinct: a.label !== b.label,
          iconDistinct: a.icon !== b.icon,
          colorDistinct: a.color !== b.color
        });
      }
    }
    const pass = states.length === 4 && pairs.every((p) => p.textDistinct && p.iconDistinct);
    // 灰度态截图
    await page.setData({ grayMode: true });
    await sleep(600);
    const grayShot = path.join(ROOT, 'screenshots', 'registration.' + pname + '.max.gray.png');
    await mp.screenshot({ path: grayShot });
    const out = {
      platform: pname,
      states: states,
      pairs,
      pass,
      conclusion: pass ? 'PASS' : 'FAIL',
      gray_screenshot: 'screenshots/registration.' + pname + '.max.gray.png'
    };
    fs.writeFileSync(path.join(ROOT, 'results', 'color', pname + '.json'), JSON.stringify(out, null, 2));
    console.log(pname + ' color check: ' + out.conclusion);
    if (out.conclusion !== 'PASS') anyFail = true;
  }
  await closeSession(mp);
  process.exit(anyFail ? 1 : 0);
}
main().catch((e) => { console.error('FATAL', e); process.exit(1); });
