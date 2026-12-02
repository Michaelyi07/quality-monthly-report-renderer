"""matplotlib chart rendering with a committed CJK font (offline, deterministic).

The font file (assets/NotoSansCJKsc-Regular.otf, OFL licensed) is registered
explicitly with matplotlib; no system-font fallback guessing is involved.
"""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # headless; no display, no network

from matplotlib import font_manager  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402

from .paths import FONT_FAMILY, FONT_PATH


def configure_font() -> None:
    """Register the committed font file with matplotlib (idempotent)."""
    font_manager.fontManager.addfont(str(FONT_PATH))
    plt.rcParams["font.family"] = FONT_FAMILY
    plt.rcParams["axes.unicode_minus"] = False


def render_capability_trend(tools, out_png: Path) -> Path:
    """Weekly pass-rate trend lines, one line per tool."""
    configure_font()
    fig, ax = plt.subplots(figsize=(7.0, 3.6), dpi=150)
    for t in tools:
        weeks = [p["week"] for p in t["trend"]]
        rates = [p["pass_rate"] * 100 for p in t["trend"]]
        ax.plot(range(len(weeks)), rates, marker="o", linewidth=1.5, label=t["name"])
    ax.set_xticks(range(len(tools[0]["trend"])))
    ax.set_xticklabels([p["week"] for p in tools[0]["trend"]])
    ax.set_ylabel("通过率（%）")
    ax.set_title("各工具通过率趋势")
    ax.grid(True, linestyle="--", alpha=0.4)
    ax.legend(fontsize=8, loc="lower right")
    fig.tight_layout()
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_png)
    plt.close(fig)
    return out_png


def render_rejection_distribution(rejection_rows, out_png: Path) -> Path:
    """Bar chart of rejection reasons aggregated across tools."""
    configure_font()
    labels = [r["reason"] for r in rejection_rows]
    counts = [r["count"] for r in rejection_rows]
    fig, ax = plt.subplots(figsize=(7.0, 3.6), dpi=150)
    ax.bar(range(len(labels)), counts, color="#4C72B0")
    ax.set_xticks(range(len(labels)))
    ax.set_xticklabels(labels, fontsize=9)
    ax.set_ylabel("拒绝次数")
    ax.set_title("建议拒绝原因分布（按工具合计）")
    ax.grid(True, axis="y", linestyle="--", alpha=0.4)
    fig.tight_layout()
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_png)
    plt.close(fig)
    return out_png
