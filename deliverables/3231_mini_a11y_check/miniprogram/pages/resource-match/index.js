const { measurePage } = require('../../utils/checks.js');
const app = getApp();

const touch = require('../../utils/font.js').touch;

Page({
  data: {
    fs: 1,
    platform: '',
    checkResults: null,
    matches: [
      { id: 'm1', name: '示例精工科技有限公司', score: 92, tagline: '表面处理产线 2 条，距园区 18 公里' },
      { id: 'm2', name: '示例新材料股份有限公司', score: 87, tagline: '阳极氧化与喷涂工艺，月产能 8 万件' },
      { id: 'm3', name: '示例表面处理技术有限公司', score: 81, tagline: '专注电镀与化学镀，支持小批量' }
    ]
  },
  onLoad(q) {
    this.setData(require('../../utils/font.js').resolve(q));
  },
  onReady() {
    measurePage(this).then((r) => this.setData({ checkResults: r }));
  },
  onTap(e) {
    const i = e.currentTarget.dataset.i;
    touch(this, 'match-btn-invite-' + i);
    this.setData({ ['inviteDone-' + i]: true });
    wx.showToast({ title: '已发出对接邀请', icon: 'none' });
  }
});
