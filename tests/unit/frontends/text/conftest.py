import importlib.util
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from textx import metamodel_for_language

from bfsl.ir import Module

TESTS = Path(__file__).resolve().parents[3]


@pytest.fixture(scope="session")
def metamodel() -> Any:
    """The BFSL metamodel, found through its textx_languages entry point."""
    return metamodel_for_language("bfsl")


@pytest.fixture
def parse(metamodel: Any) -> Callable[[str], Any]:
    return metamodel.model_from_str


@pytest.fixture
def expression(parse: Callable[[str], Any]) -> Callable[[str], Any]:
    """Parse an expression as the where constraint of a field."""

    def parse_expression(text: str) -> Any:
        model = parse(f"struct S {{ x: u8 where {text}; }}")
        return model.declarations[0].members[0].where

    return parse_expression


def _reference_png_module() -> Callable[[], Module]:
    """The PNG reference IR shared with the IR tests (``tests/unit/ir/conftest.py``)."""
    spec = importlib.util.spec_from_file_location("ir_reference", TESTS / "unit" / "ir" / "conftest.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.png_module


@pytest.fixture(name="png_module")
def png_module_fixture() -> Callable[[], Module]:
    return _reference_png_module()
