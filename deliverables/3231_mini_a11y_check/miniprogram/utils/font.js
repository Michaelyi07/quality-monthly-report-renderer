// utils/font.js — 大字号检查的参数解析与 tap 状态记录
// fontSizeSetting 模拟机制（自动化验证用，README 如实披露）：
//   微信官方《小程序适老化设计指南》iOS 最大档 fontSizeSetting=25.5px（标准 17px）/
//   Android 最大档 26px（标准 16px）。自动化取证脚本经页面 query 传入
//   __fs=<fontSizeSetting>&__platform=<ios|android>，本模块解析并计算缩放倍率。
//   不传 query 时走 wx.getAppBaseInfo() 真实值（模拟器上即标准档）。
const STANDARD = { ios: 17, android: 16, devtools: 16 };

function resolve(query) {
  const app = getApp();
  app.refreshFontInfo();
  const g = app.globalData;
  let platform = g.platform;
  let fsSetting = g.fontSizeSetting;
  if (query && query.__platform && STANDARD[query.__platform]) platform = query.__platform;
  if (query && query.__fs) fsSetting = parseFloat(query.__fs);
  const standard = STANDARD[platform] || 16;
  const fs = Math.round((fsSetting / standard) * 100) / 100;
  return { fs, platform, fontSizeSetting: fsSetting, standard };
}

// 每次交互在页面 data 记录 lastTap，供自动化脚本验证 handler 确实执行
function touch(page, id) {
  page.setData({ lastTap: String(id) + '#' + Date.now() });
}

module.exports = { resolve, touch, STANDARD };
