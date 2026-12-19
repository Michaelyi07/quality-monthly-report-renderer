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
    // 返工轮 1：remote（真机调试扫码等待）为长等待操作，放宽到 10 分钟
    const ms = /remote/i.test(method) ? 600000 : 45000;
    return await Promise.race([
      origSend.call(this, method, params),
      new Promise((_, rej) => setTimeout(() => rej(new Error('automator send timeout (' + ms + 'ms): ' + method)), ms))
    ]);
  };
  MiniProgram.prototype.__sendPatched = true;
}

// IDE 会把 AppService 侧异常作为自动化协议事件推送（App.* 事件），SDK 的同步 listener
// 抛错会沿 ws → Transport.emit → Connection.onMessage 炸掉取证进程（2026-12-13 实测）。
// 对协议命名空间事件（App./Page./Tool.）的 listener 异常做吞并防护：请求-响应路径
// （带 id 的 callbacks）不走 emit，不受影响；真正的业务失败由结果断言 fail-closed 兜底。
const EventEmitter = require('events');
if (!EventEmitter.prototype.__protocolEmitPatched) {
  const origEmit = EventEmitter.prototype.emit;
  EventEmitter.prototype.emit = function (ev, ...args) {
    try {
      return origEmit.call(this, ev, ...args);
    } catch (e) {
      if (/^(App|Page|Tool|Element)\./.test(String(ev))) return false;
      throw e;
    }
  };
  EventEmitter.prototype.__protocolEmitPatched = true;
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
  // Windows 下 node spawn .bat = EINVAL，须经 cmd /c；stdio ignore+detached 组合会使 cli 异常早退，
  // 实测 pipe + 消费输出 + detached 可靠（cli auto 常驻至父进程退出后独立存活）
  const cp = spawn('cmd.exe', ['/c', CLI_PATH, 'auto', '--project', PROJECT_PATH, '--auto-port', '9420'],
    { stdio: ['ignore', 'pipe', 'pipe'], detached: true });
  cp.stdout.on('data', () => {});
  cp.stderr.on('data', () => {});
  cp.on('error', () => {});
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
