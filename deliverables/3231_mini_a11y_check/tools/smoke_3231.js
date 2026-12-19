/* smoke_3231.js v2 — 独立会话版（v1 模式：每脚本 spawn cli auto → connect） */
const path = require("path");
const net = require("net");
const ROOT = "D:/WorkBuddyProjects/clawhunt/deliverables/3231_mini_a11y_check";
require(path.join(ROOT, "tools/mp_patch.js"));
const automator = require("miniprogram-automator");
const { spawn } = require("child_process");
const CLI = process.env.DEVTOOLS_CLI || "E:/微信web开发者工具/cli.bat";

const PAGES = ["home","event-list","event-detail","registration","member-card",
  "capability-card","resource-match","opportunity-detail","message-center",
  "profile","settings","help"];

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
  throw new Error("auto port not up after 75s");
}

(async () => {
  // freshSession skipped (session already up via foreground cli auto)
  const mp = await automator.connect({ wsEndpoint: "ws://127.0.0.1:9420" });
  const errors = [];
  for (let a = 1; a <= 12; a++) {
    try {
      const probe = await mp.reLaunch("/pages/home/index");
      await probe.waitFor(800);
      await probe.data();
      console.log("app ready (attempt " + a + ")");
      break;
    } catch (e) {
      console.log("probe " + a + " failed: " + String(e && e.message || e).slice(0, 80));
      if (a === 12) throw new Error("app not ready after 12 attempts");
      await new Promise(r => setTimeout(r, 8000));
    }
  }
  for (const p of PAGES) {
    try {
      const page = await mp.reLaunch("/pages/" + p + "/index");
      await page.waitFor(900);
      let d = await page.data();
      for (let i = 0; i < 15 && !d.checkResults; i++) {
        await new Promise(r => setTimeout(r, 300));
        d = await page.data();
      }
      if (!d.checkResults) throw new Error("checkResults not ready");
      const cr = d.checkResults;
      const taps = (cr.taps || cr.tapResults || []).length;
      const texts = (cr.texts || cr.textResults || []);
      const overflows = texts.filter(x => x.wOver || x.hOver).length;
      console.log("OK", p, "fs=" + d.fs, "platform=" + d.platform,
        "taps=" + taps, "texts=" + texts.length, "overflows=" + overflows);
      if (p === "home") {
        const shot = path.join(ROOT, "screenshots", "smoke_home_tdesign.png");
        await mp.screenshot({ path: shot });
        console.log("shot:", shot);
      }
    } catch (e) {
      console.log("FAIL", p, String(e && e.message || e).slice(0, 120));
      errors.push(p);
    }
  }
  console.log("SMOKE DONE. failures=" + errors.length + (errors.length ? " -> " + errors.join(",") : ""));
  process.exit(errors.length ? 1 : 0);
})().catch(e => { console.error("FATAL", e && e.message || e); process.exit(1); });
