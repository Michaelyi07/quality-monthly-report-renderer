const { measurePage } = require('../../utils/checks.js');
const app = getApp();

Page({
  data: {
    fs: 1,
    platform: '',
    checkResults: null,
    messages: [
      { id: 'n1', title: '报名审核通过：供需对接会（第六期）', time: '10:24', unread: true },
      { id: 'n2', title: '您关注的示例精工科技更新了能力卡', time: '昨天', unread: true },
      { id: 'n3', title: '活动提醒：政策申报实务后天开讲', time: '12-10', unread: false },
      { id: 'n4', title: '积分到期提醒', time: '12-08', unread: false }
    ]
  },
  onLoad(q) {
    this.setData(require('../../utils/font.js').resolve(q));
  },
  onReady() {
    measurePage(this).then((r) => this.setData({ checkResults: r }));
  }
});
