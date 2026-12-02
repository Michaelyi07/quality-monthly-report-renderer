# Verification log — quality-monthly-report-renderer

## Environment (real run, 2026-12-02)

- OS: Windows (win32) x64
- Python 3.13.14 (isolated venv)
- matplotlib 3.11.2, docxtpl 0.20.2, python-docx 1.2.0, pdfminer.six 20260107,
  pymupdf 2.2, pytest 9.2.0
- LibreOffice 26.8.3.1 (headless; file ProductVersion 26.8.3.1), exposed via
  `LIBREOFFICE_PATH=D:/tools/LibreOffice-26.8.3/Program/soffice.com`
- All data is fictional; no client name appears anywhere in this repository.

## Commands actually run (raw outputs in `pytest_output.txt`)

```
LIBREOFFICE_PATH=D:/tools/LibreOffice-26.8.3/Program/soffice.com pytest tests/ -v
# -> 21 passed, exit code 0

python -m report_renderer.cli --out samples
# -> samples/quality_report.docx, quality_report.pdf, quality_report.md,
#    charts/trend.png, charts/rejection_reasons.png

python scripts/make_screenshots.py samples/quality_report.pdf verification/screenshots
# -> page_01.png .. page_04.png (rasterized PDF pages at 150 dpi; PDF is 4 pages)
```

## Acceptance-criteria mapping

| AC | Evidence |
|---|---|
| 1. Sample PDF has 7 sections, Chinese text has no garbled characters (screenshot) | `tests/test_pdf_sections.py::test_pdf_has_seven_headings_in_order` (all 7 headings found in order via position-clustered extraction), `::test_pdf_chinese_roundtrip_no_mojibake` (every CJK character of every rendered string present in pdfminer extraction; zero replacement chars), `::test_pdf_conclusion_paragraphs_contiguous`. Screenshots: `verification/screenshots/page_01.png` .. `page_05.png`. |
| 2. All numbers parsed from the DOCX trace back to their source in the dataset (test assertion) | `tests/test_numbers_provenance.py::test_every_number_traces_to_dataset` — walks the rendered DOCX, extracts every numeric token, and requires each token in the provenance registry (`report_renderer/provenance.py`) built from JSON-pointer sources of the two datasets plus computed-source labels. Companion: `tests/test_template_no_literal_numbers.py` proves the template itself contains zero hand-written digits (Jinja expressions stripped before the audit; P0/P1 severity labels are order terminology). |
| 3. P0=0 and P0>0 datasets each render their corresponding copy (test passed) | `tests/test_p0_copy.py::test_p0_zero_renders_no_failure_copy` asserts the exact copy 「本月无 P0 失败」; `::test_p0_nonzero_renders_count_and_items` renders `data/eval042_attributions_p0_nonzero.json` and asserts the count banner 「本月 P0 失败：2 起」 plus both failed-item titles, and that the zero-copy is absent. |
| 4. low_sample row displayed in gray with a footnote in the table (screenshot) | `tests/test_low_sample_gray_footnote.py` asserts DOCX run color `808080` on all cells of the low-sample rows (会议纪要助手†) in both the capability table and the adoption table, default color on normal rows, † marker present, footnote text carries the threshold. Visual proof: `verification/screenshots/page_01.png` (capability table bottom row gray + footnote 「注：† 标记为低样本行…」) and `page_02.png` (adoption table). |

## Note on PDF text extraction engines

LibreOffice writes PDF text objects in draw order, so plain object-order
extraction (pdfminer) is reliable for character-presence but scrambles
intra-line ordering for some mixed-script lines (visually the PDF is correct —
see screenshots). The tests therefore use pdfminer for the character-level
mojibake/roundtrip check and pymupdf words clustered into lines by y (then
sorted by x) for order-dependent assertions. Both libraries are pinned in
`requirements.txt`.
