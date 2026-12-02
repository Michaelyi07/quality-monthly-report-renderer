"""Path resolution: everything resolves relative to the package root (no env deps)."""
from pathlib import Path

PKG_ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = PKG_ROOT / "assets"
FONT_PATH = ASSETS_DIR / "NotoSansCJKsc-Regular.otf"
TEMPLATE_PATH = PKG_ROOT / "report_template" / "template.docx"
DATA_DIR = PKG_ROOT / "data"

EVAL041_PATH = DATA_DIR / "eval041_dataset.json"
EVAL042_PATH = DATA_DIR / "eval042_attributions.json"
EVAL042_P0_NONZERO_PATH = DATA_DIR / "eval042_attributions_p0_nonzero.json"

FONT_FAMILY = "Noto Sans CJK SC"
