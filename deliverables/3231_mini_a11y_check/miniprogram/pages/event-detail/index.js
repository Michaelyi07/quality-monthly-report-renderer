const { measurePage } = require('../../utils/checks.js');
const app = getApp();

const touch = require('../../utils/font.js').touch;

Page({
  data: {
    fs: 1,
    platform: '',
    checkResults: null,
    favOn: false,
    signupDone: false
  },
  onLoad(q) {
    this.setData(require('../../utils/font.js').resolve(q));
  },
  onReady() {
    measurePage(this).then((r) => this.setData({ checkResults: r }));
  },
  onTap(e) {
    const act = e.currentTarget.dataset.act;
    if (act === 'fav') {
      touch(this, 'eventdetail-btn-fav');
      this.setData({ favOn: !this.data.favOn });
      wx.showToast({ title: this.data.favOn ? '已收藏' : '已取消收藏', icon: 'none' });
    } else if (act === 'signup') {
      touch(this, 'eventdetail-btn-signup');
      this.setData({ signupDone: true });
      wx.showToast({ title: '已进入报名', icon: 'none' });
    }
  }
});
