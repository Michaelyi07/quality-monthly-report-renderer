"""AC2: every number in the rendered DOCX traces back to the datasets."""
from __future__ import annotations

from .conftest import docx_text, numeric_tokens


def test_every_number_traces_to_dataset(main_render):
    text = docx_text(main_render["docx"])
    tokens = numeric_tokens(text)
    assert tokens, "expected numeric tokens in the rendered report"
    missing = main_render["model"].provenance.missing(set(tokens))
    assert not missing, (
        f"numbers without provenance binding found in DOCX: {missing}"
    )


def test_provenance_registry_has_dataset_sources(main_render):
    sources = [src for bindings in main_render["model"].provenance.bindings.values() for src in bindings]
    assert any(s.startswith("eval041#") for s in sources)
    assert any(s.startswith("eval042#") for s in sources)


def test_no_unrendered_template_tags(main_render):
    text = docx_text(main_render["docx"])
    assert "{{" not in text, "unrendered Jinja tag left in DOCX"
    assert "{%" not in text, "unrendered Jinja tag left in DOCX"
