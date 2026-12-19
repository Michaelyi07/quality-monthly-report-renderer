/* capture_3231_real.js v3 — 干净会话 + remote 扫码模式 */
const path = require("path");
const net = require("net");
const fs = require("fs");
const { execSync, spawn } = require("child_process");
const ROOT = "D:/WorkBuddyProjects/clawhunt/deliverables/3231_mini_a11y_check";
require(path.join(ROOT, "tools/mp_patch.js"));
const automator = require("miniprogram-automator");
const CLI = process.env.DEVTOOLS_CLI || "E:/微信web开发者工具/cli.bat";
const SHOT_DIR = path.join(ROOT, "screenshots", "real_device");
fs.mkdirSync(SHOT_DIR, { recursive: true });

const ADB = "D:/tools/adb-tmp/platform-tools/adb.exe";
const DEV = "ACNP6R2621017371";
const PAGES = ["home","event-list","event-detail","registration","member-card",
  "capability-card","resource-match","opportunity-detail","message-center",
  "profile","settings","help"];

function adbShot(name) {
  const env = { ...process.env, MSYS_NO_PATHCONV: "1" };
  execSync(`${ADB} -s ${DEV} shell "screencap -p /sdcard/capture_tmp.png"`, { env });
  execSync(`${ADB} -s ${DEV} pull /sdcard/capture_tmp.png "${path.join(SHOT_DIR, name)}"`, { env });
}

async function freshSession() {
  spawn("cmd.exe", ["/c", CLI, "quit"], { stdio: "ignore" });
  await new Promise(r => setTimeout(r, 6000));
  const cp = spawn("cmd.exe", ["/c", CLI, "auto", "--project",
    "D:/WorkBuddyProjects/clawhunt/deliverables/3231_mini_a11y_check/miniprogram",
    "--auto-port", "9420"], { stdio: "ignore", detached: true });
  cp.unref();
  for (let i = 1; i <= 25; i++) {
    await new Promise(r => setTimeout(r, 3000));
    const up = await new Promise(res => {
      const s = net.connect(9420, "127.0.0.1");
      s.setTimeout(1500);
      s.on("connect", () => { s.destroy(); res(true); });
      s.on("error", () => res(false));
      s.on("timeout", () => { s.destroy(); res(false); });
    });
    if (up) { console.log("auto port up (try " + i + ")"); return; }
  }
  throw new Error("auto port not up");
}

(async () => {
  // freshSession skipped（auto 会话已由前台 cli 起好，干净环境）
  const mp = await automator.connect({ wsEndpoint: "ws://127.0.0.1:9420" });

  // remote：IDE 弹真机调试面板 → 手机微信扫码
  console.log(">>> enableRemoteDebug：IDE 应弹真机调试面板，请用手机微信扫码 …");
  await mp.remote();
  console.log(">>> remote 返回（扫码成功）");
  await new Promise(r => setTimeout(r, 2500));

  const info = await mp.systemInfo();
  console.log("systemInfo:", JSON.stringify({
    platform: info.platform, model: info.model,
    fontSizeSetting: info.fontSizeSetting, SDKVersion: info.SDKVersion
  }));
  if (info.platform === "devtools") {
    console.log(">>> 仍是模拟器——remote 未连上真机");
    process.exit(2);
  }
  console.log(">>> 真机环境确认：" + info.platform);

  const results = [];
  for (const p of PAGES) {
    try {
      const page = await mp.reLaunch("/pages/" + p + "/index");
      await page.waitFor(1200);
      let d = await page.data();
      for (let i = 0; i < 15 && !d.checkResults; i++) {
        await new Promise(r => setTimeout(r, 300));
        d = await page.data();
      }
      if (!d.checkResults) throw new Error("checkResults not ready");
      const cr = d.checkResults;
      const texts = (cr.texts || cr.textResults || []);
      const overflows = texts.filter(x => x.wOver || x.hOver).length;
      const taps = (cr.taps || cr.tapResults || []);
      const smallTaps = taps.filter(x => (x.w || 0) < 20 || (x.h || 0) < 20).length;
      adbShot(p + ".android.max.png");
      results.push({ page: p, ok: true, fs: d.fs, platform: d.platform,
        fontSizeSetting: d.fontSizeSetting, texts: texts.length, overflows,
        taps: taps.length, smallTaps });
      console.log("OK", p, "fs=" + d.fs, "platform=" + d.platform,
        "texts=" + texts.length, "overflows=" + overflows, "smallTaps=" + smallTaps);
    } catch (e) {
      console.log("FAIL", p, String(e && e.message || e).slice(0, 120));
      results.push({ page: p, ok: false, error: String(e && e.message || e).slice(0, 200) });
    }
  }
  fs.writeFileSync(path.join(ROOT, "results", "real_device_capture.json"),
    JSON.stringify({ ts: new Date().toISOString(),
      device: "HUAWEI DIO-AN00 / Android 12 / font_scale=1.45(max)",
      wechat: "8.0.80", results }, null, 2));
  const fails = results.filter(r => !r.ok);
  console.log("CAPTURE DONE. ok=" + (results.length - fails.length) + "/12 fails=" + fails.length);
  process.exit(fails.length ? 1 : 0);
})().catch(e => { console.error("FATAL", e && e.message || e); process.exit(1); });
