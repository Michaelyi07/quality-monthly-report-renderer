const { measurePage } = require('../../utils/checks.js');
const app = getApp();

const touch = require('../../utils/font.js').touch;

Page({
  data: {
    fs: 1,
    platform: '',
    checkResults: null,
    faqs: [
      { q: '如何报名活动？', a: '在活动列表选择活动，进入详情页点击「立即报名」，填写报名信息并提交，等待主办方审核。', open: false },
      { q: '报名状态有哪些？', a: '报名状态共四种：待审核、已报名、已取消、已满员，可在报名页与活动卡片上查看。', open: false },
      { q: '如何修改企业能力卡？', a: '在「我的」进入「我的能力卡」编辑页修改，保存后需重新通过审核。', open: false }
    ],
    serviced: false
  },
  onLoad(q) {
    this.setData(require('../../utils/font.js').resolve(q));
  },
  onReady() {
    measurePage(this).then((r) => this.setData({ checkResults: r }));
  },
  onFaq(e) {
    const i = e.currentTarget.dataset.i;
    touch(this, 'faq-q-' + i);
    this.setData({ ['faqs[' + i + '].open']: !this.data.faqs[i].open });
  },
  onTap(e) {
    const act = e.currentTarget.dataset.act;
    if (act === 'service') {
      touch(this, 'help-btn-service');
      this.setData({ serviced: true });
      wx.showToast({ title: '已联系客服', icon: 'none' });
    }
  }
});
