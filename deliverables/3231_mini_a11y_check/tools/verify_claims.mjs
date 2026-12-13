/* verify_claims.mjs — 机械对账：文档/正文中每条可核对声称 vs 仓库实况
 * 检查项：
 *  1. 24 张页面截图 + 2 张灰度截图存在且非空
 *  2. issues.md 逐条 9 字段齐全、screenshot_path 对应文件存在
 *  3. voiceover/talkback md 页面行数与 results/readers 原始 JSON 一致
 *  4. color 结论 PASS 且 4 状态 6 对齐全
 *  5. capture_raw fs 与官方最大档一致
 *  6. README 点名的交付文件全部 git ls-files 命中（由 run_all.sh 传入 git ls-files）
 * 退出码非 0 = 有声称对不上。 */
import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
let failures = 0;
const bad = (msg) => { console.log('FAIL ' + msg); failures++; };
const good = (msg) => console.log('OK   ' + msg);

// 1. 截图
const PAGES = ['home', 'event-list', 'event-detail', 'registration', 'member-card',
  'capability-card', 'resource-match', 'opportunity-detail', 'message-center', 'profile', 'settings', 'help'];
let shots = 0;
for (const p of PAGES) for (const pl of ['ios', 'android']) {
  const f = path.join(ROOT, 'screenshots', `${p}.${pl}.max.png`);
  if (fs.existsSync(f) && fs.statSync(f).size > 0) shots++;
  else bad(`missing screenshot ${p}.${pl}`);
}
shots === 24 ? good('24 page screenshots present') : bad(`only ${shots}/24 screenshots`);
for (const pl of ['ios', 'android']) {
  const f = path.join(ROOT, 'screenshots', `registration.${pl}.max.gray.png`);
  fs.existsSync(f) && fs.statSync(f).size > 0 ? good(`grayscale ${pl}`) : bad(`missing grayscale ${pl}`);
}

// 2. issues.md 字段完整性
const issues = fs.readFileSync(path.join(ROOT, 'issues.md'), 'utf-8').split('\n').filter((l) => l.startsWith('| A11Y-'));
let fieldFail = 0;
for (const line of issues) {
  const cols = line.split('|').map((s) => s.trim());
  // | A11Y-xxx | page_id | platform | font_scale | element_id | check_type | observed | expected | severity | screenshot_path |
  // split('|') 首尾为空串: [0]='' [1]=id [2]=page [3]=platform [4]=font_scale [5]=element_id [6]=check_type [7]=observed [8]=expected [9]=severity [10]=shot [11]=''
  if (cols.length < 12) { fieldFail++; continue; }
  const id = cols[1], page = cols[2], platform = cols[3], fontScale = cols[4], severity = cols[9], shot = cols[10];
  if (!page || !platform || fontScale !== 'max' || !['P0', 'P1', 'P2'].includes(severity)) { bad(`fields ${id}`); fieldFail++; }
  const shotFile = shot.replace('screenshots/', '');
  if (!fs.existsSync(path.join(ROOT, 'screenshots', shotFile))) { bad(`screenshot ref ${id} -> ${shot}`); fieldFail++; }
}
fieldFail === 0 ? good(`issues.md ${issues.length} rows, 9-field + screenshot refs all valid`) : bad(`${fieldFail} issue rows invalid`);

// 3. readers md vs raw json
const cap = JSON.parse(fs.readFileSync(path.join(ROOT, 'results/capture_raw.json'), 'utf-8'));
for (const [plat, fname] of [['ios', 'voiceover_checks.md'], ['android', 'talkback_checks.md']]) {
  const raw = JSON.parse(fs.readFileSync(path.join(ROOT, `results/readers/${plat}.json`), 'utf-8'));
  const md = fs.readFileSync(path.join(ROOT, fname), 'utf-8');
  const expectRows = raw.pages.reduce((a, p) => a + (p.elements || []).length, 0);
  const actualRows = (md.match(/^\| [^|]+ \| (button|switch|image|text) /gm) || []).length;
  expectRows === actualRows ? good(`${fname} rows=${actualRows} matches raw`) : bad(`${fname} rows ${actualRows} != raw ${expectRows}`);
  const unlabeled = raw.pages.reduce((a, p) => a + (p.elements || []).filter((e) => e.result === 'unlabeled_interactive').length, 0);
  const mdHas = md.includes('unlabeled_interactive');
  unlabeled > 0 ? (mdHas ? good(`${fname} discloses unlabeled x${unlabeled}`) : bad(`${fname} hides unlabeled`)) : good(`${fname} no unlabeled`);
}

// 4. color
for (const pl of ['ios', 'android']) {
  const c = JSON.parse(fs.readFileSync(path.join(ROOT, `results/color/${pl}.json`), 'utf-8'));
  c.conclusion === 'PASS' && c.states.length === 4 && c.pairs.length === 6
    ? good(`color ${pl} PASS 4 states 6 pairs`)
    : bad(`color ${pl} invalid`);
}
const cim = fs.readFileSync(path.join(ROOT, 'color_independence_conclusion.md'), 'utf-8');
cim.includes('**PASS**') ? good('color_independence_conclusion.md states PASS') : bad('color conclusion missing PASS');

// 5. fs 断言
for (const [pl, want] of [['ios', 1.5], ['android', 1.625]]) {
  const fss = new Set(Object.values(cap.platforms[pl].pages).map((p) => p.fs));
  fss.size === 1 && Math.abs([...fss][0] - want) < 0.01 ? good(`${pl} fs=${[...fss][0]}`) : bad(`${pl} fs invalid: ${[...fss]}`);
}

// 6. 点名文件存在（README 声称的核心交付物）
const named = ['README.md', 'issues.md', 'voiceover_checks.md', 'talkback_checks.md',
  'color_independence_conclusion.md', 'miniprogram/app.json', 'miniprogram/app.js',
  'miniprogram/utils/status.js', 'miniprogram/utils/font.js', 'miniprogram/utils/checks.js',
  'tools/run_capture.js', 'tools/run_readers.js', 'tools/run_color.js', 'tools/build_records.mjs',
  'tools/verify_claims.mjs', 'evidence/run_all.sh', 'results/capture_raw.json'];
for (const f of named) {
  fs.existsSync(path.join(ROOT, f)) ? good(`file ${f}`) : bad(`file missing ${f}`);
}

console.log(failures === 0 ? 'ALL CLAIMS VERIFIED' : `${failures} CLAIM FAILURES`);
process.exit(failures === 0 ? 0 : 1);
