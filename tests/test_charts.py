"""Charts: committed CJK font registered; PNG outputs are real files."""
from __future__ import annotations

from matplotlib import font_manager

from report_renderer.paths import FONT_FAMILY, FONT_PATH


def test_font_file_committed():
    assert FONT_PATH.is_file(), "committed CJK font missing from assets/"
    assert FONT_PATH.stat().st_size > 1_000_000


def test_font_registered_in_matplotlib():
    from report_renderer.charts import configure_font
    configure_font()
    names = {f.name for f in font_manager.fontManager.ttflist}
    assert FONT_FAMILY in names, f"{FONT_FAMILY} not registered with matplotlib"


def test_charts_generated(main_render):
    for png in main_render["charts"]:
        assert png.is_file() and png.stat().st_size > 10_000, f"chart missing/empty: {png}"
