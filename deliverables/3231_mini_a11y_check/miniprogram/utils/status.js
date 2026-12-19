// utils/status.js — 报名状态四值：文本标签 + 图标符号 + 颜色 token + TDesign tagTheme（检查单一正源；返工轮 1 组件化）
module.exports = {
  pending:   { key: 'pending',   label: '待审核', icon: '◷', color: '#e37318', tagTheme: 'warning' },
  confirmed: { key: 'confirmed', label: '已报名', icon: '✔', color: '#2ba471', tagTheme: 'success' },
  cancelled: { key: 'cancelled', label: '已取消', icon: '✖', color: '#d54941', tagTheme: 'danger' },
  full:      { key: 'full',      label: '已满员', icon: '⊘', color: '#6b6b6b', tagTheme: 'default' }
};
