"""pytest 公共夹具。"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pytest  # noqa: E402


@pytest.fixture
def example_root() -> Path:
    return Path(__file__).resolve().parent.parent


@pytest.fixture
def example_input(example_root: Path) -> Path:
    return example_root / "examples" / "dirty_orders.xlsx"


@pytest.fixture
def example_config(example_root: Path) -> Path:
    return example_root / "examples" / "rules.orders.yaml"
