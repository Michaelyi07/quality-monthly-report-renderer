const { measurePage } = require('../../utils/checks.js');
const STATUS = require('../../utils/status.js');
const app = getApp();

const touch = require('../../utils/font.js').touch;

Page({
  data: {
    fs: 1,
    platform: '',
    checkResults: null,
    name: '',
    phone: '',
    count: 0,
    agreed: false,
    submitted: false,
    grayMode: false,
    states: [STATUS.pending, STATUS.confirmed, STATUS.cancelled, STATUS.full]
  },
  onLoad(q) {
    this.setData(require('../../utils/font.js').resolve(q));
  },
  onReady() {
    measurePage(this).then((r) => this.setData({ checkResults: r }));
  },
  onName(e) { this.setData({ name: e.detail.value }); },
  onPhone(e) { this.setData({ phone: e.detail.value }); },
  onAgree(e) { touch(this, 'reg-agree'); this.setData({ agreed: !!(e && e.detail && e.detail.checked) }); },
  onAgreeTap() { touch(this, 'reg-agree'); this.setData({ agreed: !this.data.agreed }); },
  onTap(e) {
    const act = e.currentTarget.dataset.act;
    if (act === 'plus') {
      touch(this, 'reg-count-plus');
      this.setData({ count: this.data.count + 1 });
    } else if (act === 'minus') {
      touch(this, 'reg-count-minus');
      this.setData({ count: Math.max(0, this.data.count - 1) });
    } else if (act === 'submit') {
      touch(this, 'reg-btn-submit');
      this.setData({ submitted: true });
      wx.showToast({ title: '已提交报名', icon: 'none' });
    }
  }
});
