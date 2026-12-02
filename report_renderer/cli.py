"""CLI: generate the monthly report samples.

Usage:
  python -m report_renderer.cli --out samples [--eval042 data/eval042_attributions.json] [--no-pdf]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

if sys.stdout is not None:  # GBK-safe output on Windows consoles
    sys.stdout.reconfigure(encoding="utf-8")

from .pipeline import generate  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="Render the quality monthly report (DOCX/PDF/Markdown)")
    ap.add_argument("--out", default="samples", help="output directory")
    ap.add_argument("--eval041", default=None, help="path to EVAL-041 dataset JSON (defaults to packaged fixture)")
    ap.add_argument("--eval042", default=None, help="path to EVAL-042 attributions JSON (defaults to packaged fixture)")
    ap.add_argument("--no-pdf", action="store_true", help="skip LibreOffice PDF conversion")
    args = ap.parse_args()

    result = generate(
        out_dir=Path(args.out),
        eval041_path=args.eval041,
        eval042_path=args.eval042,
        make_pdf=not args.no_pdf,
    )
    print(f"DOCX: {result.docx}")
    print(f"PDF : {result.pdf if result.pdf else '(skipped)'}")
    print(f"MD  : {result.markdown}")
    for c in result.charts:
        print(f"PNG : {c}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
