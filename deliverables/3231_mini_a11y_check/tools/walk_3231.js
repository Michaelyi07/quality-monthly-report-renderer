/* walk_3231.js — TalkBack/屏幕朗读自动走查（CommonJS + async main）
 * 每元素：adb swipe（NEXT 手势）→ uiautomator dump → accessibility focused 节点文本
 * 全程 adb screenrecord 录屏（焦点框移动+时间戳留证） */
const { execSync, spawn } = require("child_process");
const fs = require("fs");
const path = require("path");

const ADB = "D:/tools/adb-tmp/platform-tools/adb.exe";
const DEV = "ACNP6R2621017371";
const OUT = "D:/WorkBuddyProjects/clawhunt/deliverables/3231_mini_a11y_check/results";
fs.mkdirSync(OUT, { recursive: true });
const ENV = { ...process.env, MSYS_NO_PATHCONV: "1" };

const adb = (cmd) => execSync(`${ADB} -s ${DEV} shell ${cmd}`, { env: ENV, encoding: "utf8", timeout: 30000 });
const tap = (x, y) => adb(`input tap ${x} ${y}`);
const swipeNext = () => adb("input swipe 200 600 850 600 250");

function dumpFocused() {
  adb("uiautomator dump /sdcard/walk_dump.xml");
  const xml = adb("cat /sdcard/walk_dump.xml");
  const nodes = xml.split("<node").filter(s => /focused="true"/.test(s));
  const out = [];
  for (const n of nodes) {
    const text = (n.match(/text="([^"]*)"/) || [])[1] || "";
    const desc = (n.match(/content-desc="([^"]*)"/) || [])[1] || "";
    const cls = (n.match(/class="([^"]*)"/) || [])[1] || "";
    const bounds = (n.match(/bounds="([^"]*)"/) || [])[1] || "";
    if (text || desc) out.push({ text, desc, cls, bounds });
  }
  return out;
}

const sleep = (ms) => new Promise(r => setTimeout(r, ms));

(async () => {
  const rec = spawn("cmd.exe", ["/c", ADB, "-s", DEV, "shell", "screenrecord",
    "--time-limit", "180", "--bit-rate", "4000000", "/sdcard/talkback_walk.mp4"],
    { env: ENV, stdio: "ignore", detached: true });
  rec.unref();
  console.log("screenrecord started (180s)");

  const log = [];
  const t0 = Date.now();
  const pages = [
    { name: "home", elems: 16 },
    { name: "event-detail", elems: 10 },
    { name: "registration", elems: 14 },
  ];
  let idx = 0;
  let stop = false;
  for (const pg of pages) {
    if (stop) break;
    console.log(">>> page:", pg.name);
    for (let i = 0; i < pg.elems; i++) {
      try { swipeNext(); } catch (e) {}
      await sleep(900);
      const f = dumpFocused();
      const ts = Math.round((Date.now() - t0) / 1000);
      log.push({ page: pg.name, idx: i + 1, ts_sec: ts, focus: f });
      console.log(`  [${pg.name} #${i + 1} t=${ts}s]`,
        f.map(x => (x.text || x.desc).slice(0, 40)).join(" | ") || "(no focus text)");
      if (ts > 160) { console.log(">>> 160s 停止（录屏窗口内）"); stop = true; break; }
    }
    if (idx < pages.length - 1 && !stop) {
      adb("input keyevent 4");
      await sleep(1500);
      for (let i = 1; i <= 5; i++) { tap(540, 267); await sleep(400); }
      await sleep(800);
      const nextBtn = { "event-detail": 863, "registration": 982 }[pages[idx + 1].name];
      if (nextBtn) { tap(540, nextBtn); await sleep(300); tap(540, nextBtn); }
      await sleep(2000);
    }
    idx++;
  }
  fs.writeFileSync(path.join(OUT, "talkback_walk_log.json"), JSON.stringify(log, null, 1));
  console.log("WALK DONE. elements:", log.length);
  console.log("note: 录屏 /sdcard/talkback_walk.mp4 稍后 pull");
  process.exit(0);
})().catch(e => { console.error("FATAL", e && e.message || e); process.exit(1); });
