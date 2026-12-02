"""PDF conversion via LibreOffice headless (real soffice subprocess, offline).

Resolution order: env LIBREOFFICE_PATH -> PATH (soffice.com/soffice.exe) ->
common Windows install locations. Every external call carries a deadline.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

DEFAULT_TIMEOUT_S = 180

_COMMON_PATHS = [
    r"C:\Program Files\LibreOffice\program\soffice.com",
    r"C:\Program Files\LibreOffice\program\soffice.exe",
    r"C:\Program Files (x86)\LibreOffice\program\soffice.com",
]


def find_soffice() -> Path:
    env = os.environ.get("LIBREOFFICE_PATH")
    if env:
        p = Path(env)
        if p.is_file():
            return p
        raise RuntimeError(f"LIBREOFFICE_PATH points to a missing file: {env}")
    for name in ("soffice.com", "soffice.exe"):
        w = shutil.which(name)
        if w:
            return Path(w)
    for c in _COMMON_PATHS:
        if Path(c).is_file():
            return Path(c)
    raise RuntimeError(
        "LibreOffice (soffice) not found. Set LIBREOFFICE_PATH to the "
        "soffice.com/soffice.exe binary, e.g. "
        "LIBREOFFICE_PATH=D:/tools/LibreOffice-26.8.3/Program/soffice.com"
    )


def convert_to_pdf(docx_path: Path, out_dir: Path, timeout_s: int = DEFAULT_TIMEOUT_S) -> Path:
    soffice = find_soffice()
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(soffice),
        "--headless",
        "--norestore",
        "--convert-to",
        "pdf",
        "--outdir",
        str(out_dir),
        str(docx_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, timeout=timeout_s)
    if proc.returncode != 0:
        raise RuntimeError(
            f"LibreOffice conversion failed (exit {proc.returncode}): "
            f"{proc.stderr[:500]!r}"
        )
    pdf_path = out_dir / (docx_path.stem + ".pdf")
    if not pdf_path.is_file():
        raise RuntimeError(f"LibreOffice reported success but {pdf_path} is missing")
    return pdf_path
