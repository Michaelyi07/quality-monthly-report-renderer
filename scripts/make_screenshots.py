"""Generate verification screenshots (rasterized PDF pages).

Usage:
  python scripts/make_screenshots.py <pdf_path> <out_dir>

Renders each PDF page to PNG at 150 dpi. Requires pymupdf (requirements-dev).
"""
from __future__ import annotations

import sys
from pathlib import Path


def main() -> int:
    if len(sys.argv) != 3:
        print("usage: python scripts/make_screenshots.py <pdf_path> <out_dir>")
        return 2
    pdf_path, out_dir = Path(sys.argv[1]), Path(sys.argv[2])
    import pymupdf

    out_dir.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open(str(pdf_path))
    try:
        for i, page in enumerate(doc, start=1):
            pix = page.get_pixmap(dpi=150)
            out = out_dir / f"page_{i:02d}.png"
            pix.save(str(out))
            print(f"saved {out}")
    finally:
        doc.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
