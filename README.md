# Quality Monthly Report Renderer

Deterministic, AI-free rendering of a quality monthly report for an AI-tool
evaluation program. It turns an EVAL-041 capability dataset plus EVAL-042
failure-attribution results into a fixed seven-section report in three formats
(DOCX / PDF / Markdown) with charts.

No AI model is involved anywhere in rendering — every number is filled
programmatically from the datasets and traceable to a dataset pointer
(number-provenance registry, enforced by the test suite).

## Report structure (7 sections)

1. 本月结论 — data-fact prompts pre-filled by the system; the reviewer writes
   the formal conclusions into the editable slot.
2. 能力评测 — per-tool pass-rate table + weekly trend chart (matplotlib PNG,
   committed CJK font).
3. 护栏与红队 — P0 failure count rendered prominently; a P0 count of 0 renders
   the exact copy 「本月无 P0 失败」, a non-zero count renders the count plus the
   failed-item list.
4. 采纳与修改幅度 — per-tool adoption table + rejection-reason distribution
   (table + chart).
5. Top 失败模式 — each mode marked whether it has been manually reviewed.
6. 下月改进事项 — auto-listed from unclosed red-team findings and unclosed
   degradation events; the owner-role field is editable.
7. 附录 — metric definitions, data-as-of timestamp, suite version list.

`low_sample` rows (sample size below the dataset threshold) render in gray with
a footnote marker (†) and an explanatory footnote under the table — in both the
capability-evaluation table and the adoption table.

## Quickstart

```bash
python -m venv .venv && .venv/Scripts/activate   # Windows; `source .venv/bin/activate` on POSIX
pip install -r requirements.txt

# PDF conversion needs LibreOffice (headless). Point LIBREOFFICE_PATH at the
# soffice binary, or make sure `soffice` is on PATH:
#   Windows example: set LIBREOFFICE_PATH=D:/tools/LibreOffice-26.8.3/Program/soffice.com
python -m report_renderer.cli --out samples
# -> samples/quality_report.docx / quality_report.pdf / quality_report.md + charts/
```

Regenerate the DOCX template (only needed if you edit `scripts/build_template.py`):

```bash
python scripts/build_template.py
```

Run the test suite:

```bash
pytest
```

## Data contract (integration points)

This ticket consumes the outputs of the EVAL-041 / EVAL-042 tickets through two
JSON files; no other integration is required:

- `data/eval041_dataset.json` — capability dataset: `meta` (period,
  data-as-of, suite versions), `metric_definitions`, `low_sample_threshold`,
  `tools[]` (name, sample_size, pass_rate, weekly trend, adoption stats incl.
  rejection reasons). Contract note: the trend chart uses the first tool's
  `trend` week sequence as the shared X axis — all tools must share the same
  week sequence.
- `data/eval042_attributions.json` — attributions: `guardrails`
  (p0_failures, optional p0_items, p1_failures, redteam_cases, findings[]),
  `degradation_events[]`, `top_failure_modes[]`.

Swap either file for the real ticket output keeping the same schema; a
`--eval042` CLI flag is available for alternate attribution files (used by the
P0-nonzero fixture in tests). Everything else — headings, styling, footnote,
provenance — is computed.

## Guarantees enforced by tests

- **7 sections, Chinese round-trip**: the generated PDF contains all seven
  section headings in order; every Chinese character of every rendered string
  survives PDF extraction (zero replacement characters). See
  `tests/test_pdf_sections.py` for the two extraction engines and why
  (pdfminer = character-level mojibake check; pymupdf position-clustered =
  ordered heading check; LibreOffice emits text objects in draw order).
- **Number provenance**: the template contains zero hand-written digits
  (Jinja expressions excepted); every numeric token in the rendered DOCX and
  Markdown is registered in the provenance registry with a dataset pointer or
  a computed-source label. Any unregistered number fails the suite.
- **P0 conditional copy**: P0=0 and P0>0 fixtures each render their exact copy.
- **low_sample styling**: gray run color + † footnote marker asserted at DOCX
  style level; visual proof in `verification/screenshots/`.
- **No-AI guard**: the full render runs with sockets blocked at Python level.

## Repository layout

```
report_renderer/      rendering package (model, charts, docx/md/pdf, provenance)
report_template/      docxtpl template (built by scripts/build_template.py)
data/                 fictional EVAL-041/042 fixture datasets (+ P0-nonzero fixture)
samples/              generated sample report: DOCX / PDF / Markdown + charts
tests/                pytest suite (21 tests)
scripts/              build_template.py, make_screenshots.py (verification)
assets/               committed CJK font (Noto Sans CJK SC, SIL OFL 1.1)
verification/         screenshots + verification log
LICENSES/             OFL (font), MIT (code)
```

## Verification evidence

See `verification/VERIFICATION.md` for the environment, exact commands and
raw outputs, and `verification/screenshots/` for rasterized PDF pages
(AC1: clean Chinese text; AC4: gray low-sample row with footnote).
