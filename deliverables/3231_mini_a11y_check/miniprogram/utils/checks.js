// utils/checks.js — 页面内大字号布局测量（真实运行于小程序运行时）
// 测量原理：wx.createSelectorQuery 对「外层受约束节点」（.text-check/.card-check）
// 与其内部「自然尺寸节点」（-inner）各取 boundingClientRect：
//   inner.width  > outer.width  + 1  → 水平方向被截断（ellipsis 单行溢出）
//   inner.height > outer.height + 1  → 垂直方向被裁切（固定高/行数钳制）
// 点击目标：.tap-check 节点取 boundingClientRect 尺寸，供外层按平台最小可点面积判据校验。
function measurePage(page) {
  return new Promise((resolve) => {
    const q = wx.createSelectorQuery().in(page);
    q.selectAll('.text-check').fields({ id: true, size: true, rect: true }, null);
    q.selectAll('.txt-inner, .txt-inner-block').fields({ id: true, size: true, rect: true }, null);
    q.selectAll('.card-check').fields({ id: true, size: true, rect: true }, null);
    q.selectAll('.card-inner').fields({ id: true, size: true, rect: true }, null);
    q.selectAll('.tap-check').fields({ id: true, size: true, rect: true }, null);
    q.exec((res) => {
      const idx = (arr) => {
        const m = {};
        (arr || []).forEach((n) => { if (n && n.id) m[n.id] = n; });
        return m;
      };
      const outers = idx(res[0]);
      const inners = idx(res[1]);
      const cards = idx(res[2]);
      const cardInners = idx(res[3]);
      const taps = idx(res[4]);
      const texts = [];
      Object.keys(outers).forEach((id) => {
        const inner = inners[id + '-inner'];
        if (!inner) return;
        const o = outers[id];
        texts.push({
          id,
          w: r1(o.width), h: r1(o.height),
          iw: r1(inner.width), ih: r1(inner.height),
          wOver: inner.width > o.width + 1,
          hOver: inner.height > o.height + 1
        });
      });
      const cardResults = [];
      Object.keys(cards).forEach((id) => {
        const inner = cardInners[id + '-inner'];
        if (!inner) return;
        const o = cards[id];
        cardResults.push({
          id,
          w: r1(o.width), h: r1(o.height),
          iw: r1(inner.width), ih: r1(inner.height),
          wOver: inner.width > o.width + 1,
          hOver: inner.height > o.height + 1
        });
      });
      const tapTargets = Object.keys(taps).map((id) => ({
        id,
        w: r1(taps[id].width), h: r1(taps[id].height)
      }));
      resolve({ texts, cards: cardResults, taps: tapTargets });
    });
  });
}
function r1(n) { return Math.round(n * 10) / 10; }
module.exports = { measurePage };
