/* mp_patch.js — miniprogram-automator 全局 send 超时护栏
 * 背景：appservice 未就绪/自动化会话老化时，SDK 任意 send 可能无限挂起。
 * 本补丁给 MiniProgram.prototype.send 统一加 45s 超时，超时抛错由上层重试逻辑处理。
 * 必须在 automator.connect 之前 require。 */
const automator = require('miniprogram-automator');
const path = require('path');
const MiniProgram = require('miniprogram-automator/out/MiniProgram.js').default;
if (!MiniProgram.prototype.__sendPatched) {
  const origSend = MiniProgram.prototype.send;
  MiniProgram.prototype.send = async function (method, params = {}) {
    return await Promise.race([
      origSend.call(this, method, params),
      new Promise((_, rej) => setTimeout(() => rej(new Error('automator send timeout (45s): ' + method)), 45000))
    ]);
  };
  MiniProgram.prototype.__sendPatched = true;
}

// 官方姿势（automator.launch 语义）：SDK 负责会话生命周期；Windows 下 SDK 无法直接
// spawn .bat（Node EINVAL），此处等价实现：spawn cli auto（detached）→ 等待自动化端口 → connect。
// 每个取证脚本独立建会话，规避长会话老化。
// https://developers.weixin.qq.com/miniprogram/dev/devtools/auto/automator.html
const { spawn } = require('child_process');
const CLI_PATH = process.env.DEVTOOLS_CLI || 'E:/WechatDevTools/cli.bat';
const PROJECT_PATH = process.env.PROJECT_PATH || path.resolve(__dirname, '..', 'miniprogram');
const sleepMs = (ms) => new Promise((r) => setTimeout(r, ms));

async function tryConnect() {
  const mp = await automator.connect({ wsEndpoint: process.env.AUTOMATOR_WS || 'ws://127.0.0.1:9420' });
  const info = await mp.systemInfo();
  if (!info || !info.SDKVersion) throw new Error('SDKVersion missing');
  return mp;
}

async function getSession() {
  try { return await tryConnect(); } catch (e) { /* fallthrough */ }
  const cp = spawn('cmd.exe', ['/c', CLI_PATH, 'auto', '--project', PROJECT_PATH, '--auto-port', '9420'],
    { stdio: 'ignore', detached: true });
  cp.unref();
  for (let i = 0; i < 48; i++) {
    await sleepMs(5000);
    try { return await tryConnect(); } catch (e) { console.log('waiting automation session (' + (i + 1) + ')'); }
  }
  throw new Error('automation session unavailable after 240s');
}

async function closeSession(mp) {
  try { await mp.disconnect(); } catch (_) {}
}

module.exports = { getSession, closeSession };
