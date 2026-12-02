"""AC1: sample PDF has 7 sections and the Chinese text has no garbled characters.

Extraction strategy (documented in VERIFICATION.md):
- pdfminer.six: character-level roundtrip — every CJK character of every
  rendered string must appear in the extracted PDF text with at least the
  expected multiplicity, and no Unicode replacement/garbage markers. LibreOffice
  emits text objects in draw order, so pdfminer's object-order output is only
  reliable for character-presence, not for intra-line ordering.
- pymupdf (position-clustered): reconstructs visual reading order by clustering
  words into lines (y-tolerance) and sorting by x — used for ordered heading
  assertions and strict paragraph containment.
Visual proof: rasterized page screenshots under verification/screenshots/.
"""
from __future__ import annotations

import pytest

import pymupdf
from pdfminer.high_level import extract_text

from report_renderer.model import SECTIONS

from .conftest import docx_text


def _normalize(s: str) -> str:
    return "".join(s.split())


def _pdf_text_pdfminer(pdf_path) -> str:
    return extract_text(str(pdf_path))


def _pdf_text_ordered(pdf_path) -> str:
    """Position-clustered extraction: lines sorted by y, words by x."""
    doc = pymupdf.open(str(pdf_path))
    try:
        parts = []
        for page in doc:
            words = page.get_text("words")
            if not words:
                continue
            heights = sorted(w[3] - w[1] for w in words)
            med_h = heights[len(heights) // 2]
            tol = max(med_h * 0.6, 2.0)
            lines: dict = {}
            for w in words:
                ymid = (w[1] + w[3]) / 2
                placed = False
                for key in lines:
                    if abs(key - ymid) <= tol:
                        lines[key].append(w)
                        placed = True
                        break
                if not placed:
                    lines[ymid] = [w]
            for key in sorted(lines):
                ws = sorted(lines[key], key=lambda w: w[0])
                parts.append(" ".join(w[4] for w in ws))
        return "\n".join(parts)
    finally:
        doc.close()


def _cjk_chars(s: str) -> dict:
    counts = {}
    for ch in s:
        if "\u4e00" <= ch <= "\u9fff" or ch in "、（）†：；％":
            counts[ch] = counts.get(ch, 0) + 1
    return counts


def _rendered_strings(model) -> list:
    """Every string the pipeline injects into the report body."""
    out = []
    out += list(model.conclusion_facts)
    out += [r["tool"] for r in model.capability_rows]
    out += [model.capability_footnote, model.p0_banner_text]
    out += [r["id"] + r["severity"] + r["title"] + r["status"] for r in model.finding_rows]
    out += [i["id"] + i["title"] for i in model.p0_items]
    out += [r["tool"] for r in model.adoption_rows]
    out += [r["reason"] for r in model.rejection_rows]
    out += [r["mode"] + r["reviewed"] for r in model.top_failure_rows]
    out += [i["text"] + i["source"] + i["owner"] for i in model.improvement_items]
    out += [r["metric"] + r["definition"] for r in model.definition_rows]
    out += [model.data_as_of]
    return out


def test_pdf_has_seven_headings_in_order(main_render):
    if main_render["pdf"] is None:
        pytest.fail("LibreOffice (soffice) not available - AC1 requires a real LibreOffice-rendered PDF; set LIBREOFFICE_PATH")
    text = _normalize(_pdf_text_ordered(main_render["pdf"]))
    positions = []
    for h in SECTIONS:
        h_norm = _normalize(h)
        assert h_norm in text, f"missing section heading in PDF: {h}"
        positions.append(text.index(h_norm))
    assert positions == sorted(positions), "section headings out of order"


def test_pdf_chinese_roundtrip_no_mojibake(main_render):
    if main_render["pdf"] is None:
        pytest.fail("LibreOffice (soffice) not available - AC1 requires a real LibreOffice-rendered PDF; set LIBREOFFICE_PATH")
    raw = _pdf_text_pdfminer(main_render["pdf"])
    assert "\ufffd" not in raw, "Unicode replacement character found (mojibake)"
    assert "�" not in raw

    expected = {}
    for s in _rendered_strings(main_render["model"]):
        for ch, n in _cjk_chars(s).items():
            expected[ch] = expected.get(ch, 0) + n
    assert expected, "fixture must contain CJK strings"
    actual = _cjk_chars(raw)
    missing = {ch: (n, actual.get(ch, 0)) for ch, n in expected.items() if actual.get(ch, 0) < n}
    assert not missing, f"Chinese characters lost/garbled in PDF (char: expected, found): {missing}"


def test_pdf_conclusion_paragraphs_contiguous(main_render):
    """Paragraph text (no table interleave) must survive strict containment."""
    if main_render["pdf"] is None:
        pytest.fail("LibreOffice (soffice) not available - AC1 requires a real LibreOffice-rendered PDF; set LIBREOFFICE_PATH")
    text = _normalize(_pdf_text_ordered(main_render["pdf"]))
    for fact in main_render["model"].conclusion_facts:
        assert _normalize(fact) in text, f"conclusion fact garbled in PDF: {fact}"


def test_docx_has_seven_headings_in_order(main_render):
    text = docx_text(main_render["docx"])
    positions = [text.index(h) for h in SECTIONS]
    assert positions == sorted(positions)
