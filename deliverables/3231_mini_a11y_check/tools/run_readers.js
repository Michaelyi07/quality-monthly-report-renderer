/* run_readers.js — 读屏语义取证（homepage / event details / registration × iOS / Android）
 * 方法：真实小程序运行时枚举交互元素与图片，读取其渲染属性
 *（aria-label / aria-checked / aria-expanded / 文本内容 / id / aria-hidden），
 * 读屏朗读文本按「标签, 角色」推导（VoiceOver/TalkBack 公开播报模式）。
 * 局限（如实声明，README 同步）：Windows 上无 iOS/Android 真机，未在真实 VoiceOver/TalkBack
 * 会话中运行；记录来自运行时元素语义枚举，非真机读屏录音。
 * 字号/平台模拟：页面 query __fs/__platform（同 run_capture）。
 * 输出：results/readers/ios.json、results/readers/android.json
 * fail-closed：枚举失败记 error。 */
const automator = require('miniprogram-automator');
const { getSession, closeSession } = require('./mp_patch.js');
const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const READER_PAGES = [
  { route: 'pages/home/index', page_id: 'home', ac_name: 'homepage' },
  { route: 'pages/event-detail/index', page_id: 'event-detail', ac_name: 'event details' },
  { route: 'pages/registration/index', page_id: 'registration', ac_name: 'registration' }
];
const PLATFORMS = {
  ios: { fontSizeSetting: 25.5, scale: 1.5, devicePlatform: 'ios', reader: 'VoiceOver' },
  android: { fontSizeSetting: 26, scale: 1.625, devicePlatform: 'android', reader: 'TalkBack' }
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function isMeaningfulLabel(s) {
  if (!s) return false;
  // 仅符号（如 ☆/›/⌄）且无 aria-label → 读屏无有效语义
  return /[0-9A-Za-z\u4e00-\u9fff]/.test(s);
}

// automator 的 tag 选择器不命中 wx 内置组件，统一用 class 选择器
const INTERACTIVE_SELECTORS = ['.t-button', '.t-icon-btn', '.entry', '.tab', '.faq-q', '.profile-item', '.switch'];
const IMAGE_SELECTORS = ['.banner-img', '.hero-img', '.member-qr', '.profile-avatar', '.msg-icon'];

async function attr(el, name) {
  try { return await el.attribute(name); } catch (e) { return null; }
}

async function auditPage(mp, cfg, item) {
  const page = await mp.reLaunch('/' + item.route + '?__fs=' + cfg.fontSizeSetting + '&__platform=' + cfg.devicePlatform);
  await page.waitFor(900);
  const elements = [];
  for (const sel of INTERACTIVE_SELECTORS) {
    const els = await page.$$(sel);
    for (const el of els) {
      const id = await attr(el, 'id');
      const ariaLabel = await attr(el, 'aria-label');
      const checked = await attr(el, 'aria-checked');
      const expanded = await attr(el, 'aria-expanded');
      const txt = ((await el.text()) || '').trim();
      const label = ariaLabel || txt;
      const role = sel === '.switch' || checked !== null ? 'switch' : 'button';
      elements.push({
        element_id: id || '(no id)',
        selector: sel,
        role,
        accessible_label: ariaLabel || null,
        visible_text: txt || null,
        spoken_text: isMeaningfulLabel(label) ? label + ', ' + (role === 'switch' ? '开关' : '按钮') : null,
        state: { 'aria-checked': checked, 'aria-expanded': expanded },
        result: isMeaningfulLabel(label) ? 'pass' : 'unlabeled_interactive'
      });
    }
  }
  for (const sel of IMAGE_SELECTORS) {
    const els = await page.$$(sel);
    for (const el of els) {
      const id = await attr(el, 'id');
      const ariaLabel = await attr(el, 'aria-label');
      const hidden = await attr(el, 'aria-hidden');
      elements.push({
        element_id: id || '(no id)',
        selector: sel,
        role: 'image',
        accessible_label: ariaLabel || null,
        visible_text: null,
        spoken_text: isMeaningfulLabel(ariaLabel) ? ariaLabel + ', 图片' : null,
        decorative: hidden === 'true',
        result: ariaLabel ? 'pass' : (hidden === 'true' ? 'decorative_hidden' : 'informative_image_no_description')
      });
    }
  }
  // 报名状态 chip（registration 页）
  const chips = await page.$$('.reg-chip');
  for (const el of chips) {
    const id = await attr(el, 'id');
    const ariaLabel = await attr(el, 'aria-label');
    const txt = ((await el.text()) || '').trim();
    const label = ariaLabel || txt;
    elements.push({
      element_id: id || '(no id)', selector: '.reg-chip', role: 'text',
      accessible_label: ariaLabel || null, visible_text: txt || null,
      spoken_text: isMeaningfulLabel(label) ? label + ', 文本' : null,
      result: isMeaningfulLabel(label) ? 'pass' : 'unlabeled_status'
    });
  }
  return { page_id: item.page_id, ac_name: item.ac_name, route: item.route, elements };
}

async function main() {
  const mp = await getSession();
  // 就绪探测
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
  let pagesFail = false;
  for (const pname of Object.keys(PLATFORMS)) {
    const cfg = PLATFORMS[pname];
    const out = {
      reader: cfg.reader,
      platform: pname,
      fontSizeSetting: cfg.fontSizeSetting,
      method: 'mini-program runtime element semantic enumeration (aria-label / visible text / aria-hidden via class selectors); spoken_text derived as label+role; no physical VoiceOver/TalkBack session on this Windows host — limitation stated in README',
      pages: []
    };
    for (const item of READER_PAGES) {
      try {
        const t0 = Date.now();
        const r = await auditPage(mp, cfg, item);
        out.pages.push(r);
        console.log(pname, item.page_id, 'done in', Date.now() - t0, 'ms, elements:', r.elements.length);
      } catch (e) {
        out.pages.push({ page_id: item.page_id, error: String(e && e.message || e) });
      }
    }
    fs.writeFileSync(path.join(ROOT, 'results', 'readers', pname + '.json'), JSON.stringify(out, null, 2));
    console.log(pname + ' readers done, pages=' + out.pages.length);
    if (out.pages.some((pg) => pg.error)) pagesFail = true;
  }
  await closeSession(mp);
  process.exit(pagesFail ? 1 : 0);
}
main().catch((e) => { console.error('FATAL', e); process.exit(1); });
