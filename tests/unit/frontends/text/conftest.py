from collections.abc import Callable
from typing import Any

import pytest
from textx import metamodel_for_language


@pytest.fixture(scope="session")
def metamodel() -> Any:
    """The BFSL metamodel, found through the textx_languages entry point of bfsl_lang."""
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
