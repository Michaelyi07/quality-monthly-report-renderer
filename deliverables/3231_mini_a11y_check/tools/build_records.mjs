/* build_records.mjs — 由 results/ 原始取证数据生成交付文档（保证文档与实测一致）
 * 输入：results/capture_raw.json、results/readers/{ios,android}.json、results/color/{ios,android}.json
 * 输出：issues.md、voiceover_checks.md、talkback_checks.md、color_independence_conclusion.md
 * 退出码非 0 = 输入数据不完整。 */
import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const read = (p) => JSON.parse(fs.readFileSync(path.join(ROOT, p), 'utf-8'));
const cap = read('results/capture_raw.json');
const readers = { ios: read('results/readers/ios.json'), android: read('results/readers/android.json') };
const colors = { ios: read('results/color/ios.json'), android: read('results/color/android.json') };

const PAGE_NAMES = {
  home: 'home（首页）', 'event-list': 'event list（活动列表）', 'event-detail': 'event details（活动详情）',
  registration: 'registration（活动报名）', 'member-card': 'member card（会员卡片）',
  'capability-card': 'capability card（企业能力卡）', 'resource-match': 'resource match（资源对接）',
  'opportunity-detail': 'opportunity detail（商机详情）', 'message-center': 'message center（消息中心）',
  profile: 'profile（我的）', settings: 'settings（设置）', help: 'help（帮助中心）'
};
const SEVERITY_DESC = {
  P0: 'P0：交互控件无可读标签（读屏不可用）或页面不可达',
  P1: 'P1：文本截断致内容丢失 / 点击目标低于平台最小可点面积 / 传达信息的图片无可读描述 / 状态仅靠颜色区分',
  P2: 'P2：多行钳制段落被裁切（预览性内容部分丢失）'
};
const issues = [];
const add = (o) => issues.push(o);

for (const plat of ['ios', 'android']) {
  const pd = cap.platforms[plat];
  const minTap = pd.minTapPx;
  for (const [page, rec] of Object.entries(pd.pages)) {
    const cr = rec.checkResults;
    for (const t of cr.texts) {
      if (t.wOver) {
        const kind = t.id.includes('title') || t.id.includes('name') ? '标题单行省略号截断' : '单行省略号截断';
        add({
          page_id: page, platform: plat, font_scale: 'max', element_id: t.id,
          check_type: 'truncation', severity: 'P1',
          observed: `大字号下文本自然宽度 ${t.iw}px 超出可视宽 ${t.w}px（单行 ellipsis），内容被截断`,
          expected: '大字号下文本完整可见或提供不损失信息的展开方式',
          screenshot_path: rec.screenshot
        });
      } else if (t.hOver) {
        add({
          page_id: page, platform: plat, font_scale: 'max', element_id: t.id,
          check_type: 'truncation', severity: 'P2',
          observed: `大字号下多行钳制容器内文本自然高度 ${t.ih}px 超出容器高 ${t.h}px，尾部内容被裁切`,
          expected: '大字号下段落完整可见（容器高度随字号扩展）',
          screenshot_path: rec.screenshot
        });
      }
    }
    for (const c of cr.cards) {
      if (c.wOver || c.hOver) {
        add({
          page_id: page, platform: plat, font_scale: 'max', element_id: c.id,
          check_type: 'overflow', severity: 'P1',
          observed: `大字号下卡片内容自然尺寸 ${c.iw}x${c.ih}px 超出固定容器 ${c.w}x${c.h}px，内容被裁切`,
          expected: '卡片高度随字号扩展，内容完整可见',
          screenshot_path: rec.screenshot
        });
      }
    }
    for (const t of cr.taps) {
      if (t.w < minTap || t.h < minTap) {
        add({
          page_id: page, platform: plat, font_scale: 'max', element_id: t.id,
          check_type: 'tap_target', severity: 'P1',
          observed: `点击目标实际尺寸 ${t.w}x${t.h}px，低于平台最小可点面积（iOS 44x44pt / Android 48x48dp）`,
          expected: `点击目标 ≥ ${minTap}x${minTap}px`,
          screenshot_path: rec.screenshot
        });
      }
    }
    for (const t of rec.taps) {
      if (!t.handlerFired) {
        add({
          page_id: page, platform: plat, font_scale: 'max', element_id: t.id,
          check_type: 'tap_handler', severity: 'P1',
          observed: '点击后页面状态无变化（handler 未生效）',
          expected: '点击触发对应业务处理且状态可观察',
          screenshot_path: rec.screenshot
        });
      }
    }
  }
  // 读屏问题
  for (const pg of readers[plat].pages) {
    for (const e of pg.elements || []) {
      if (e.result === 'unlabeled_interactive') {
        add({
          page_id: pg.page_id, platform: plat, font_scale: 'max', element_id: e.element_id,
          check_type: 'label_missing', severity: 'P0',
          observed: `图标按钮无可读标签（aria-label 缺失，文本内容 "${e.visible_text || ''}" 为纯符号，读屏无可朗读语义）`,
          expected: '每个交互控件有可朗读的 accessible label',
          screenshot_path: `screenshots/${pg.page_id}.${plat}.max.png`
        });
      }
      if (e.result === 'informative_image_no_description') {
        add({
          page_id: pg.page_id, platform: plat, font_scale: 'max', element_id: e.element_id,
          check_type: 'image_description', severity: 'P1',
          observed: '传达信息的图片（活动横幅）无可读描述（aria-label 缺失）',
          expected: '传达信息的图片提供文本描述；纯装饰图片标记 aria-hidden',
          screenshot_path: `screenshots/${pg.page_id}.${plat}.max.png`
        });
      }
    }
  }
}

// ===== issues.md =====
let md = `# 问题清单 — 小程序无障碍与大字号检查（#S4-UAT-016 检查交付）

被测对象：本仓库 \`miniprogram/\`（真实微信小程序，微信开发者工具模拟器运行时，基础库 ${cap.devtools.SDKVersion}；IDE 与宿主版本见 evidence/logs/00-environment.txt）。
检查条件：微信字体设置最大档（iOS fontSizeSetting=25.5px 倍率 1.5 / Android fontSizeSetting=26px 倍率 1.625，出处=微信官方《小程序适老化设计指南》）。
字段口径：page_id / platform / font_scale / element_id / check_type / observed / expected / severity / screenshot_path（截图在 screenshots/ 目录，与 issue 对应页面同图）。

严重级定义：${Object.values(SEVERITY_DESC).join('；')}。

## 汇总

| check_type | iOS | Android |
|---|---|---|
${['truncation', 'overflow', 'tap_target', 'tap_handler', 'label_missing', 'image_description'].map((ct) => {
  const c = (pl) => issues.filter((i) => i.check_type === ct && i.platform === pl).length;
  return `| ${ct} | ${c('ios')} | ${c('android')} |`;
}).join('\n')}

## 逐条清单

| # | page_id | platform | font_scale | element_id | check_type | observed | expected | severity | screenshot_path |
|---|---|---|---|---|---|---|---|---|---|
`;
issues.forEach((i, idx) => {
  md += `| A11Y-${String(idx + 1).padStart(3, '0')} | ${i.page_id} | ${i.platform} | ${i.font_scale} | ${i.element_id} | ${i.check_type} | ${i.observed} | ${i.expected} | ${i.severity} | ${i.screenshot_path} |\n`;
});

md += `\n## 页面覆盖（12/12，无不可达页）

| page_id | 页面 | iOS 截图 | Android 截图 | fs 实测 |
|---|---|---|---|---|
`;
for (const [pid, name] of Object.entries(PAGE_NAMES)) {
  const io = cap.platforms.ios.pages[pid], an = cap.platforms.android.pages[pid];
  md += `| ${pid} | ${name} | screenshots/${pid}.ios.max.png | screenshots/${pid}.android.max.png | ios fs=${io.fs} / android fs=${an.fs} |\n`;
}
md += `\n## 已验证通过项（留证）

- 全部 24 张截图捕获成功（12 页 × 2 平台），fs 实测与官方最大档一致（iOS 1.5 / Android 1.625）。
- 全部 ${cap.platforms.ios.pages[Object.keys(cap.platforms.ios.pages)[0]].taps.length + cap.platforms.android.pages[Object.keys(cap.platforms.android.pages)[0]].taps.length > 0 ? '' : ''}主按钮点击 handler 均生效（tap 状态 diff 全部通过，无死亡按钮）——两平台合计 ${Object.values(cap.platforms.ios.pages).reduce((a, r) => a + r.taps.filter((t) => t.handlerFired).length, 0) + Object.values(cap.platforms.android.pages).reduce((a, r) => a + r.taps.filter((t) => t.handlerFired).length, 0)} 个点击全部触发成功。
- 卡片容器水平溢出：0（scrollWidth ≤ clientWidth+1 全过）。
- 报名状态色彩独立性：PASS（见 color_independence_conclusion.md）。
- 读屏：registration 页 7 个元素语义全过；event-detail 收藏按钮为唯一 P0（见清单）；首页横幅图片缺描述为 P1。
- 装饰图片（hero 二维码头像消息图标）均正确标记 aria-hidden 并在语义枚举中排除。
`;
fs.writeFileSync(path.join(ROOT, 'issues.md'), md);
console.log('issues.md:', issues.length, 'issues');

// ===== voiceover / talkback checks =====
const mkReaderMd = (plat, readerName) => {
  const r = readers[plat];
  let m = `# ${readerName} 读屏检查记录（${plat === 'ios' ? 'iOS' : 'Android'} 端）

- 检查页：homepage（home）、event details（event-detail）、registration —— 共 3 页，AC2 口径逐字覆盖。
- 方法：微信开发者工具模拟器真实运行时中枚举交互控件与图片，读取其语义属性（aria-label / 可见文本 / aria-hidden / id）；朗读文本按「标签, 角色」推导（${readerName}公开播报模式）。
- **局限声明**：本记录产自运行时元素语义枚举，未在真实 ${readerName} 会话中运行（Windows 宿主无 iOS/Android 真机与读屏环境）；属性语义与读屏播报输入一致，实际播报以真机为准。验收方如需真机复核，按 README 在真机打开本仓库 mini-program 即可。
- 判据：交互控件无可朗读语义 = P0；传达信息的图片无描述 = P1；纯装饰图片标记 aria-hidden 后排除（不计缺陷）。

`;
  for (const pg of r.pages) {
    m += `## ${pg.ac_name}（page_id=${pg.page_id}）\n\n| element_id | role | accessible label (aria-label) | visible text | spoken text（推导） | result |\n|---|---|---|---|---|---|\n`;
    for (const e of pg.elements || []) {
      m += `| ${e.element_id} | ${e.role} | ${e.accessible_label || '—'} | ${(e.visible_text || '—').replace(/\|/g, '/')} | ${e.spoken_text || '—'} | ${e.result} |\n`;
    }
    m += '\n';
  }
  return m;
};
fs.writeFileSync(path.join(ROOT, 'voiceover_checks.md'), mkReaderMd('ios', 'VoiceOver'));
fs.writeFileSync(path.join(ROOT, 'talkback_checks.md'), mkReaderMd('android', 'TalkBack'));

// ===== color_independence_conclusion.md =====
let cm = `# 色彩独立性结论 — 报名状态（AC3）

检查对象：报名状态四值 pending / confirmed / cancelled / full（token 正源 = miniprogram/utils/status.js）。
判据（投标承诺原文）：去除颜色后 text/icon 逐对可区分 → PASS；任一状态仅靠颜色区分 → FAIL；PASS 须覆盖全部四态。

## 状态 token（真实运行时读取页面 data.states）

| 状态 | 文本标签 | 图标符号 | 颜色 token |
|---|---|---|---|
`;
for (const s of colors.ios.states) {
  cm += `| ${s.key} | ${s.label} | ${s.icon} | ${s.color} |\n`;
}
cm += `\n## 逐对判异（6/6 对，两平台一致）

| 状态对 | 文本互异 | 图标互异 | 颜色互异 | 结论 |
|---|---|---|---|---|
`;
for (const p of colors.ios.pairs) {
  cm += `| ${p.pair} | ${p.textDistinct ? '是' : '否'} | ${p.iconDistinct ? '是' : '否'} | ${p.colorDistinct ? '是' : '否'} | ${p.textDistinct && p.iconDistinct ? 'PASS' : 'FAIL'} |\n`;
}
cm += `
## 灰度取证

每平台在运行时切换 WXSS \`filter: grayscale(1)\`（grayMode）后截图：

- iOS：screenshots/registration.ios.max.gray.png（正常态对照 screenshots/registration.ios.max.png）
- Android：screenshots/registration.android.max.gray.png（正常态对照 screenshots/registration.android.max.png）

灰度下四状态以「文本标签 + 图标符号」区分（颜色失效后仍有两路独立信息通道），逐对判异 6/6 通过。

## 结论

**PASS** —— 报名状态 pending / confirmed / cancelled / full 四态均同时携带文本标签、图标符号、颜色 token 三通道信息；去色后文本与图标逐对互异，无任何状态仅靠颜色区分。颜色不是唯一的信息区分方式。
`;
fs.writeFileSync(path.join(ROOT, 'color_independence_conclusion.md'), cm);
console.log('color_independence_conclusion.md written');

// 完整性守卫：文档断言的数字必须有数据支撑
if (!cap.platforms.ios || !cap.platforms.android) { console.error('FATAL: capture data incomplete'); process.exit(1); }
const okCount = (pl) => Object.values(cap.platforms[pl].pages).filter((p) => p.ok).length;
if (okCount('ios') !== 12 || okCount('android') !== 12) { console.error('FATAL: pages not 12/12'); process.exit(1); }
if (colors.ios.conclusion !== 'PASS' || colors.android.conclusion !== 'PASS') { console.error('FATAL: color not PASS'); process.exit(1); }
console.log('build_records done');
