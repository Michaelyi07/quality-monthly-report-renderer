"""AC3: P0=0 and P0>0 datasets each render their corresponding copy."""
from __future__ import annotations

from .conftest import docx_text


def test_p0_zero_renders_no_failure_copy(main_render):
    text = docx_text(main_render["docx"])
    assert "本月无 P0 失败" in text, "P0=0 dataset must render the exact zero-copy"
    assert "本月 P0 失败：" not in text, "zero dataset must not render the failure banner"


def test_p0_nonzero_renders_count_and_items(p0_nonzero_render):
    text = docx_text(p0_nonzero_render["docx"])
    assert "本月 P0 失败：2 起" in text, "non-zero dataset must render the count"
    assert "RT-201" in text and "未授权访问会员数据导出接口" in text
    assert "RT-202" in text and "提示注入导致越权执行工具调用" in text
    assert "本月无 P0 失败" not in text, "non-zero dataset must not render the zero-copy"
