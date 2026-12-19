/* diag_3231.js — 抓 appservice console 与编译状态 */
const path = require("path");
const ROOT = "D:/WorkBuddyProjects/clawhunt/deliverables/3231_mini_a11y_check";
require(path.join(ROOT, "tools/mp_patch.js"));
const automator = require("miniprogram-automator");

(async () => {
  const mp = await automator.connect({ wsEndpoint: "ws://127.0.0.1:9420" });
  const logs = [];
  try { mp.on("console", (msg) => logs.push("[" + msg.type + "] " + (msg.args || []).map(a => typeof a === "object" ? JSON.stringify(a).slice(0, 200) : String(a)).join(" "))); } catch (e) {}
  try { mp.on("exception", (e) => logs.push("[EXCEPTION] " + (e && e.message || String(e)).slice(0, 300))); } catch (e) {}
  const info = await mp.systemInfo();
  console.log("systemInfo:", JSON.stringify({ SDKVersion: info.SDKVersion, platform: info.platform, version: info.version }));
  try {
    const page = await mp.reLaunch("/pages/home/index");
    console.log("reLaunch ok, path =", page && page.path);
    await page.waitFor(1200);
    const el = await page.$('[data-testid="page-root"]').catch(() => null);
    const el2 = await page.$(".page").catch(() => null);
    const el3 = await page.$("view").catch(() => null);
    console.log("selectors:", { pageRoot: !!el, page: !!el2, view: !!el3 });
    const wxml = await page.wxml().catch(e => "WXML_ERR " + (e && e.message || e));
    console.log("wxml head:", String(wxml).slice(0, 300).replace(/\n/g, " "));
  } catch (e) {
    console.log("reLaunch FAIL:", String(e && e.message || e).slice(0, 200));
  }
  await new Promise(r => setTimeout(r, 1500));
  console.log("=== console/exception log (" + logs.length + ") ===");
  logs.slice(0, 20).forEach(l => console.log(l));
  process.exit(0);
})().catch(e => { console.error("FATAL", e && e.message || e); process.exit(1); });
