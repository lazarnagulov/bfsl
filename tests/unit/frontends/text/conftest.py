from collections.abc import Callable
from typing import Any

import pytest
from support import examples
from textx import metamodel_for_language

from bfsl.ir import Module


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


@pytest.fixture
def png_module() -> Callable[[], Module]:
    """The PNG reference IR shared with the other tests (``tests/support/examples.py``)."""
    return examples.png
